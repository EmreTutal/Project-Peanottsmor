"""Snapshot EVDS3 series metadata and plan a backfill without downloading data.

EVDS3 publishes its schema through three keyed JSON endpoints:

* ``categories``: the topic tree (``CATEGORY_ID`` / ``UST_CATEGORY_ID``).
* ``datagroups/mode=0``: every data group with frequency, unit and source.
* ``serieList/code=<datagroup>``: the series of one data group.

This module records those bytes immutably and emits a review inventory. As in
the BDDK inventory, no series is guessed to be stock/flow/cumulative: every row
begins as ``needs_review``. The API key travels only as a request header and is
never written to raw files, the inventory or the manifest.

The dry-run plan is computed offline from the inventory: which requests a
backfill window needs and how many rows each is expected to return.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import math
import os
import re
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict, dataclass, fields
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Iterable, Mapping, Sequence
from urllib.parse import quote
from urllib.request import Request

from .common import default_repo_root, repo_root_type
from .evds import DEFAULT_BASE_URL
from .http import HttpResponse, send


USER_AGENT = "Project-Peanottsmor/0.1 (+traceable-metadata-inventory)"
RAW_ROOT = Path("data") / "raw" / "evds" / "inventory"
INVENTORY_PATH = Path("data") / "catalog" / "evds_source_inventory.csv"
MANIFEST_PATH = Path("data") / "catalog" / "evds_source_inventory_manifest.json"
DRY_RUN_ROOT = Path("data") / "manifests" / "dry_run"

DATAGROUP_CODE_RE = re.compile(r"^[A-Za-z0-9_.]+$")

# EVDS FREQUENCY code -> (inventory frequency, catalog Frequency value or "").
# Weekly groups share code 5; the weekday is only in FREQUENCY_STR.
_FREQUENCY_BY_CODE: dict[int, tuple[str, str]] = {
    1: ("daily", "daily"),
    2: ("business_daily", "daily"),
    7: ("semimonthly", ""),
    9: ("monthly", "monthly"),
    13: ("quarterly", "quarterly"),
    17: ("semiannual", ""),
    21: ("yearly", "yearly"),
}
_WEEKLY_BY_LABEL: dict[str, str] = {
    "HAFTALIK(CUMA)": "weekly_friday",
    "HAFTALIK(ÇARŞAMBA)": "weekly_wednesday",
}
_WEEKDAY = {"weekly_friday": 4, "weekly_wednesday": 2}


class InventoryError(RuntimeError):
    """The public metadata could not be represented safely."""


@dataclass(frozen=True)
class EvdsCategory:
    category_id: int
    parent_id: int
    level: int
    title_tr: str
    title_eng: str


@dataclass(frozen=True)
class EvdsDatagroup:
    code: str
    category_id: int
    name_tr: str
    name_eng: str
    frequency_code: int
    frequency_label: str
    native_frequency: str
    catalog_frequency: str
    datasource: str
    unit_tr: str
    unit_eng: str
    start_date: str
    end_date: str
    last_updated: str
    metadata_link: str


@dataclass(frozen=True)
class EvdsSeriesItem:
    inventory_id: str
    series_code: str
    series_name: str
    series_name_eng: str
    datagroup_code: str
    datagroup_name: str
    category_id: str
    category_path: str
    category_path_eng: str
    native_frequency: str
    catalog_frequency: str
    source_frequency_code: str
    source_frequency_label: str
    unit: str
    unit_eng: str
    default_aggregation: str
    datasource: str
    parent_series_code: str
    series_level: str
    coverage_start: str
    coverage_end: str
    datagroup_last_updated: str
    measure_type: str
    cumulation: str
    reset_frequency: str
    requires_prior_period: str
    review_status: str
    metadata_link: str
    metadata_snapshot_id: str = ""
    notes: str = ""


INVENTORY_COLUMNS = tuple(field.name for field in fields(EvdsSeriesItem))


@dataclass(frozen=True)
class InventorySnapshot:
    snapshot_id: str
    raw_directory: Path
    inventory_path: Path
    manifest_path: Path
    row_count: int
    datagroup_count: int
    frequency_counts: dict[str, int]


@dataclass(frozen=True)
class DryRunPlan:
    plan_id: str
    path: Path
    series_in_window: int
    request_count: int
    expected_cells: int


# --------------------------------------------------------------------------
# Parsing
# --------------------------------------------------------------------------


def _clean(value: object) -> str:
    if value is None:
        return ""
    return re.sub(r"\s+", " ", str(value)).strip()


def _int(value: object, *, field: str) -> int:
    if isinstance(value, bool) or value is None:
        raise InventoryError(f"EVDS metadata alanı sayısal değil: {field}={value!r}")
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise InventoryError(f"EVDS metadata alanı sayısal değil: {field}={value!r}") from exc
    if not number.is_integer():
        raise InventoryError(f"EVDS metadata alanı tamsayı değil: {field}={value!r}")
    return int(number)


def _iso_date(value: object, *, field: str) -> str:
    text = _clean(value)
    if not text:
        return ""
    try:
        return datetime.strptime(text, "%d-%m-%Y").date().isoformat()
    except ValueError as exc:
        raise InventoryError(f"EVDS tarihi gg-aa-yyyy değil: {field}={text!r}") from exc


def _json_list(content: bytes, *, what: str) -> list[dict[str, object]]:
    try:
        payload = json.loads(content)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise InventoryError(f"EVDS {what} yanıtı geçerli JSON değil") from exc
    if not isinstance(payload, list) or not all(isinstance(item, dict) for item in payload):
        raise InventoryError(f"EVDS {what} yanıtı nesne listesi değil")
    return payload


def _frequency(code: int, label: str) -> tuple[str, str]:
    if code == 5:
        native = _WEEKLY_BY_LABEL.get(label)
        if native is None:
            raise InventoryError(f"Tanınmayan EVDS haftalık frekansı: {label!r}")
        return native, "weekly"
    try:
        return _FREQUENCY_BY_CODE[code]
    except KeyError as exc:
        raise InventoryError(f"Tanınmayan EVDS frekans kodu: {code} ({label!r})") from exc


def parse_categories(content: bytes) -> dict[int, EvdsCategory]:
    result: dict[int, EvdsCategory] = {}
    for item in _json_list(content, what="kategori"):
        category = EvdsCategory(
            category_id=_int(item.get("CATEGORY_ID"), field="CATEGORY_ID"),
            parent_id=_int(item.get("UST_CATEGORY_ID"), field="UST_CATEGORY_ID"),
            level=_int(item.get("SEVIYE"), field="SEVIYE"),
            title_tr=_clean(item.get("TOPIC_TITLE_TR")),
            title_eng=_clean(item.get("TOPIC_TITLE_ENG")),
        )
        if category.category_id in result:
            raise InventoryError(f"EVDS kategori kimliği tekrarlanıyor: {category.category_id}")
        result[category.category_id] = category
    if not result:
        raise InventoryError("EVDS kategori listesi boş")
    return result


def parse_datagroups(content: bytes) -> dict[str, EvdsDatagroup]:
    result: dict[str, EvdsDatagroup] = {}
    for item in _json_list(content, what="veri grubu"):
        code = _clean(item.get("DATAGROUP_CODE"))
        if not DATAGROUP_CODE_RE.fullmatch(code):
            raise InventoryError(f"Geçersiz EVDS veri grubu kodu: {code!r}")
        if code in result:
            raise InventoryError(f"EVDS veri grubu kodu tekrarlanıyor: {code}")
        frequency_code = _int(item.get("FREQUENCY"), field=f"{code}.FREQUENCY")
        label = _clean(item.get("FREQUENCY_STR"))
        native, catalog = _frequency(frequency_code, label)
        result[code] = EvdsDatagroup(
            code=code,
            category_id=_int(item.get("CATEGORY_ID"), field=f"{code}.CATEGORY_ID"),
            name_tr=_clean(item.get("DATAGROUP_NAME")),
            name_eng=_clean(item.get("DATAGROUP_NAME_ENG")),
            frequency_code=frequency_code,
            frequency_label=label,
            native_frequency=native,
            catalog_frequency=catalog,
            datasource=_clean(item.get("DATASOURCE")),
            unit_tr=_clean(item.get("BIRIMI")),
            unit_eng=_clean(item.get("BIRIMI_EN")),
            start_date=_iso_date(item.get("START_DATE"), field=f"{code}.START_DATE"),
            end_date=_iso_date(item.get("END_DATE"), field=f"{code}.END_DATE"),
            last_updated=_iso_date(item.get("LAST_UPDATED"), field=f"{code}.LAST_UPDATED"),
            metadata_link=_clean(item.get("METADATA_LINK")),
        )
    if not result:
        raise InventoryError("EVDS veri grubu listesi boş")
    return result


def parse_series_list(content: bytes, *, datagroup_code: str) -> tuple[dict[str, object], ...]:
    """Validate one ``serieList`` response; every row must belong to its group."""

    rows = _json_list(content, what=f"{datagroup_code} seri listesi")
    for row in rows:
        code = _clean(row.get("SERIE_CODE"))
        if not code:
            raise InventoryError(f"{datagroup_code}: seri kodu boş")
        if _clean(row.get("DATAGROUP_CODE")) != datagroup_code:
            raise InventoryError(
                f"{datagroup_code}: {code} başka bir veri grubuna ait "
                f"({row.get('DATAGROUP_CODE')!r})"
            )
    return tuple(rows)


def _category_path(
    categories: Mapping[int, EvdsCategory], category_id: int, *, english: bool
) -> str:
    parts: list[str] = []
    seen: set[int] = set()
    current = categories.get(category_id)
    while current is not None:
        if current.category_id in seen:
            raise InventoryError(f"EVDS kategori ağacında döngü: {category_id}")
        seen.add(current.category_id)
        parts.append(current.title_eng if english else current.title_tr)
        current = categories.get(current.parent_id)
    return " > ".join(reversed(parts))


def build_inventory(
    *,
    categories: Mapping[int, EvdsCategory],
    datagroups: Mapping[str, EvdsDatagroup],
    series_lists: Mapping[str, Sequence[Mapping[str, object]]],
) -> list[EvdsSeriesItem]:
    missing = sorted(set(datagroups) - set(series_lists))
    if missing:
        raise InventoryError(
            f"{len(missing)} veri grubunun seri listesi yok; ilk grup: {missing[0]}"
        )
    rows: list[EvdsSeriesItem] = []
    owner: dict[str, str] = {}
    for code in sorted(datagroups):
        group = datagroups[code]
        if group.category_id not in categories:
            raise InventoryError(f"{code}: bilinmeyen kategori {group.category_id}")
        path_tr = _category_path(categories, group.category_id, english=False)
        path_eng = _category_path(categories, group.category_id, english=True)
        for series in series_lists[code]:
            series_code = _clean(series.get("SERIE_CODE"))
            if series_code in owner:
                raise InventoryError(
                    f"EVDS seri kodu iki veri grubunda: {series_code} "
                    f"({owner[series_code]}, {code})"
                )
            owner[series_code] = code
            parent = _clean(series.get("UST_SERIE_CODE"))
            rows.append(
                EvdsSeriesItem(
                    inventory_id=f"evds.{series_code}",
                    series_code=series_code,
                    series_name=_clean(series.get("SERIE_NAME")),
                    series_name_eng=_clean(series.get("SERIE_NAME_ENG")),
                    datagroup_code=code,
                    datagroup_name=group.name_tr,
                    category_id=str(group.category_id),
                    category_path=path_tr,
                    category_path_eng=path_eng,
                    native_frequency=group.native_frequency,
                    catalog_frequency=group.catalog_frequency,
                    source_frequency_code=str(group.frequency_code),
                    source_frequency_label=group.frequency_label,
                    unit=group.unit_tr,
                    unit_eng=group.unit_eng,
                    default_aggregation=_clean(series.get("DEFAULT_AGG_METHOD")),
                    datasource=_clean(series.get("DATASOURCE")) or group.datasource,
                    parent_series_code="" if parent in {"", "-1"} else parent,
                    series_level=_clean(series.get("SEVIYE")),
                    coverage_start=_iso_date(
                        series.get("START_DATE"), field=f"{series_code}.START_DATE"
                    ),
                    coverage_end=_iso_date(
                        series.get("END_DATE"), field=f"{series_code}.END_DATE"
                    ),
                    datagroup_last_updated=group.last_updated,
                    measure_type="unknown",
                    cumulation="unknown",
                    reset_frequency="unknown",
                    requires_prior_period="unknown",
                    review_status="needs_review",
                    metadata_link=_clean(series.get("METADATA_LINK")) or group.metadata_link,
                )
            )
    if not rows:
        raise InventoryError("EVDS kaynak envanteri boş üretildi")
    rows.sort(key=lambda item: (item.datagroup_code, item.series_code))
    return rows


# --------------------------------------------------------------------------
# Fetching and snapshot
# --------------------------------------------------------------------------


class _RateLimiter:
    def __init__(self, calls_per_minute: int) -> None:
        if calls_per_minute < 1:
            raise ValueError("calls_per_minute pozitif olmalı")
        self._interval = 60.0 / calls_per_minute
        self._next = 0.0
        self._lock = threading.Lock()

    def wait(self) -> None:
        with self._lock:
            now = time.monotonic()
            delay = max(0.0, self._next - now)
            self._next = max(now, self._next) + self._interval
        if delay:
            time.sleep(delay)


def _request(base_url: str, path: str, api_key: str) -> Request:
    return Request(
        f"{base_url.rstrip('/')}/{path}",
        method="GET",
        headers={"key": api_key, "Accept": "application/json", "User-Agent": USER_AGENT},
    )


def _send_with_retry(
    request: Request,
    *,
    timeout_seconds: float,
    http_send: Callable[..., HttpResponse],
    limiter: _RateLimiter | None,
    attempts: int = 3,
) -> HttpResponse:
    last_error: Exception | None = None
    for attempt in range(attempts):
        if limiter is not None:
            limiter.wait()
        try:
            response = http_send(request, timeout_seconds=timeout_seconds)
            if response.status != 200:
                raise InventoryError(f"EVDS metadata HTTP {response.status}")
            return response
        except Exception as exc:  # Network boundary; preserve the final cause.
            last_error = exc
            if attempt + 1 < attempts:
                time.sleep(0.5 * (attempt + 1))
    # The URL carries no credential, but keep the message to the path anyway.
    path = request.full_url.rsplit("/", 1)[-1]
    raise InventoryError(f"EVDS metadata alınamadı: {path}: {last_error}") from last_error


def _series_list_name(datagroup_code: str) -> str:
    return f"serielist_{datagroup_code}.json"


def fetch_inventory_sources(
    *,
    api_key: str,
    base_url: str = DEFAULT_BASE_URL,
    timeout_seconds: float = 60,
    workers: int = 4,
    calls_per_minute: int = 60,
    http_send: Callable[..., HttpResponse] = send,
    progress: Callable[[int, int], None] | None = None,
) -> tuple[
    dict[str, bytes],
    dict[int, EvdsCategory],
    dict[str, EvdsDatagroup],
    dict[str, tuple[dict[str, object], ...]],
]:
    if not api_key:
        raise InventoryError("EVDS_API_KEY tanımlı değil")
    if not 1 <= workers <= 8:
        raise ValueError("Metadata worker sayısı 1..8 olmalı")
    limiter = _RateLimiter(calls_per_minute)

    def get(path: str) -> bytes:
        return _send_with_retry(
            _request(base_url, path, api_key),
            timeout_seconds=timeout_seconds,
            http_send=http_send,
            limiter=limiter,
        ).content

    raw: dict[str, bytes] = {
        "categories.json": get("categories/type=json"),
        "datagroups.json": get("datagroups/mode=0&type=json"),
    }
    categories = parse_categories(raw["categories.json"])
    datagroups = parse_datagroups(raw["datagroups.json"])

    series_lists: dict[str, tuple[dict[str, object], ...]] = {}
    codes = sorted(datagroups)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {
            pool.submit(get, f"serieList/type=json&code={quote(code, safe='._')}"): code
            for code in codes
        }
        for done, future in enumerate(as_completed(futures), start=1):
            code = futures[future]
            content = future.result()
            series_lists[code] = parse_series_list(content, datagroup_code=code)
            raw[_series_list_name(code)] = content
            if progress is not None:
                progress(done, len(codes))
    return raw, categories, datagroups, series_lists


def _json_bytes(payload: object) -> bytes:
    return (
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    ).encode("utf-8")


def _csv_bytes(rows: Sequence[EvdsSeriesItem]) -> bytes:
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=INVENTORY_COLUMNS, lineterminator="\n")
    writer.writeheader()
    for item in rows:
        writer.writerow(asdict(item))
    return buffer.getvalue().encode("utf-8")


def _snapshot_digest(files: Mapping[str, bytes]) -> str:
    digest = hashlib.sha256()
    for name in sorted(files):
        digest.update(name.encode("utf-8"))
        digest.update(b"\0")
        digest.update(files[name])
        digest.update(b"\0")
    return digest.hexdigest()


def _write_raw_snapshot(directory: Path, files: Mapping[str, bytes]) -> None:
    if directory.exists():
        for name, content in files.items():
            path = directory / name
            if not path.is_file() or path.read_bytes() != content:
                raise InventoryError("Aynı metadata snapshot kimliğinde farklı ham içerik var")
        return
    directory.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=".inventory-", dir=directory.parent))
    try:
        for name, content in files.items():
            (staging / name).write_bytes(content)
        staging.rename(directory)
    except Exception:
        import shutil

        shutil.rmtree(staging, ignore_errors=True)
        raise


def _replace(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(handle, "wb") as stream:
            stream.write(content)
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def _counts(values: Iterable[str]) -> dict[str, int]:
    result: dict[str, int] = {}
    for value in values:
        result[value] = result.get(value, 0) + 1
    return dict(sorted(result.items()))


def snapshot_evds_inventory(
    repo_root: Path,
    *,
    api_key: str | None = None,
    base_url: str | None = None,
    timeout_seconds: float = 60,
    workers: int = 4,
    calls_per_minute: int = 60,
    http_send: Callable[..., HttpResponse] = send,
    generated_at: datetime | None = None,
    progress: Callable[[int, int], None] | None = None,
) -> InventorySnapshot:
    """Fetch EVDS metadata, preserve raw bytes, and publish a review inventory."""

    repo_root = repo_root.resolve()
    raw, categories, datagroups, series_lists = fetch_inventory_sources(
        api_key=api_key or os.environ.get("EVDS_API_KEY", ""),
        base_url=base_url or os.environ.get("EVDS_BASE_URL", DEFAULT_BASE_URL),
        timeout_seconds=timeout_seconds,
        workers=workers,
        calls_per_minute=calls_per_minute,
        http_send=http_send,
        progress=progress,
    )
    digest = _snapshot_digest(raw)
    snapshot_id = f"evds_inventory_{digest[:16]}"
    raw_directory = repo_root / RAW_ROOT / snapshot_id
    _write_raw_snapshot(raw_directory, raw)

    rows = [
        EvdsSeriesItem(**{**asdict(item), "metadata_snapshot_id": snapshot_id})
        for item in build_inventory(
            categories=categories, datagroups=datagroups, series_lists=series_lists
        )
    ]
    frequency_counts = _counts(item.native_frequency for item in rows)
    inventory_bytes = _csv_bytes(rows)
    current = generated_at or datetime.now(timezone.utc)
    manifest = {
        "schema_version": "1.0",
        "snapshot_id": snapshot_id,
        "generated_at_utc": current.isoformat(),
        "scope": "source metadata only; no historical observation download",
        "credential_transport": "key request header; never persisted",
        "row_count": len(rows),
        "category_count": len(categories),
        "datagroup_count": len(datagroups),
        "empty_datagroups": sorted(code for code, items in series_lists.items() if not items),
        "frequency_counts": frequency_counts,
        "review_status_counts": _counts(item.review_status for item in rows),
        "raw_snapshot": {
            "directory": raw_directory.relative_to(repo_root).as_posix(),
            "file_count": len(raw),
            "sha256": digest,
        },
        "raw_files": {
            name: {
                "sha256": hashlib.sha256(raw[name]).hexdigest(),
                "size_bytes": len(raw[name]),
            }
            for name in ("categories.json", "datagroups.json")
        },
        "inventory": {
            "path": INVENTORY_PATH.as_posix(),
            "sha256": hashlib.sha256(inventory_bytes).hexdigest(),
        },
    }
    inventory_path = repo_root / INVENTORY_PATH
    manifest_path = repo_root / MANIFEST_PATH
    _replace(inventory_path, inventory_bytes)
    _replace(manifest_path, _json_bytes(manifest))
    return InventorySnapshot(
        snapshot_id=snapshot_id,
        raw_directory=raw_directory,
        inventory_path=inventory_path,
        manifest_path=manifest_path,
        row_count=len(rows),
        datagroup_count=len(datagroups),
        frequency_counts=frequency_counts,
    )


# --------------------------------------------------------------------------
# Dry-run plan
# --------------------------------------------------------------------------


def _weekday_count(start: date, end: date, weekday: int) -> int:
    first = start + timedelta(days=(weekday - start.weekday()) % 7)
    return 0 if first > end else (end - first).days // 7 + 1


def _period_index(day: date, native_frequency: str) -> int:
    months = day.year * 12 + day.month - 1
    if native_frequency == "monthly":
        return months
    if native_frequency == "semimonthly":
        return months * 2 + (day.day > 15)
    if native_frequency == "quarterly":
        return months // 3
    if native_frequency == "semiannual":
        return months // 6
    if native_frequency == "yearly":
        return day.year
    raise InventoryError(f"Dönem indeksi tanımsız: {native_frequency}")


def expected_rows(start: date, end: date, native_frequency: str) -> int:
    """Rows EVDS returns for one series over ``start..end`` (an upper bound on
    non-null observations: EVDS returns a row per period even when empty)."""

    if start > end:
        return 0
    if native_frequency == "daily":
        return (end - start).days + 1
    if native_frequency == "business_daily":
        return sum(_weekday_count(start, end, weekday) for weekday in range(5))
    if native_frequency in _WEEKDAY:
        return _weekday_count(start, end, _WEEKDAY[native_frequency])
    return _period_index(end, native_frequency) - _period_index(start, native_frequency) + 1


def _read_inventory(path: Path) -> tuple[bytes, list[dict[str, str]]]:
    if not path.is_file():
        raise InventoryError(f"EVDS envanteri bulunamadı: {path}; önce snapshot üretin")
    content = path.read_bytes()
    with path.open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    missing = set(INVENTORY_COLUMNS) - set(rows[0] if rows else {})
    if not rows or missing:
        raise InventoryError(f"EVDS envanteri beklenen sütunları taşımıyor: {sorted(missing)}")
    return content, rows


def _date_chunks(start: date, end: date, max_range_months: int) -> list[tuple[date, date]]:
    chunks: list[tuple[date, date]] = []
    cursor = start
    while cursor <= end:
        month_index = cursor.year * 12 + cursor.month - 1 + max_range_months
        next_start = date(month_index // 12, month_index % 12 + 1, 1)
        chunks.append((cursor, min(end, next_start - timedelta(days=1))))
        cursor = next_start
    return chunks


def build_dry_run_plan(
    repo_root: Path,
    *,
    window_start: date = date(2021, 1, 1),
    window_end: date = date(2026, 6, 30),
    max_series_per_request: int = 50,
    max_range_months: int = 120,
    inventory_path: Path = INVENTORY_PATH,
) -> DryRunPlan:
    """Freeze the requests a backfill of ``window_start..window_end`` needs.

    Requests group series of one data group (hence one frequency), at most
    ``max_series_per_request`` codes each, split into date chunks of at most
    ``max_range_months``. Each series' window is clipped to its published
    coverage, so series that ended before the window cost nothing.
    """

    if window_start > window_end:
        raise ValueError("Pencere başlangıcı bitişten sonra olamaz")
    if not 1 <= max_series_per_request <= 100:
        raise ValueError("İstek başına seri sayısı 1..100 olmalı")
    if max_range_months < 1:
        raise ValueError("max_range_months pozitif olmalı")
    repo_root = repo_root.resolve()
    content, rows = _read_inventory(repo_root / inventory_path)

    by_group: dict[str, list[dict[str, str]]] = {}
    series_cells: dict[str, int] = {}
    excluded = {"no_coverage": 0, "ends_before_window": 0, "starts_after_window": 0}
    for row in rows:
        if not row["coverage_start"] or not row["coverage_end"]:
            excluded["no_coverage"] += 1
            continue
        coverage_start = date.fromisoformat(row["coverage_start"])
        coverage_end = date.fromisoformat(row["coverage_end"])
        if coverage_end < window_start:
            excluded["ends_before_window"] += 1
            continue
        if coverage_start > window_end:
            excluded["starts_after_window"] += 1
            continue
        series_cells[row["series_code"]] = expected_rows(
            max(window_start, coverage_start),
            min(window_end, coverage_end),
            row["native_frequency"],
        )
        by_group.setdefault(row["datagroup_code"], []).append(row)

    chunks = _date_chunks(window_start, window_end, max_range_months)
    requests: list[dict[str, object]] = []
    for group_code in sorted(by_group):
        members = sorted(by_group[group_code], key=lambda row: row["series_code"])
        for batch_index in range(math.ceil(len(members) / max_series_per_request)):
            batch = members[
                batch_index * max_series_per_request : (batch_index + 1) * max_series_per_request
            ]
            for chunk_start, chunk_end in chunks:
                # A series with no period inside this chunk is left out of it.
                cells = {
                    row["series_code"]: expected_rows(
                        max(chunk_start, date.fromisoformat(row["coverage_start"])),
                        min(chunk_end, date.fromisoformat(row["coverage_end"])),
                        row["native_frequency"],
                    )
                    for row in batch
                }
                codes = [code for code, count in cells.items() if count]
                if not codes:
                    continue
                requests.append(
                    {
                        "request_id": (
                            f"{group_code}.b{batch_index:03d}."
                            f"{chunk_start:%Y%m%d}-{chunk_end:%Y%m%d}"
                        ),
                        "datagroup_code": group_code,
                        "native_frequency": batch[0]["native_frequency"],
                        "series_codes": codes,
                        "start_date": f"{chunk_start:%d-%m-%Y}",
                        "end_date": f"{chunk_end:%d-%m-%Y}",
                        "expected_cells": sum(cells.values()),
                    }
                )

    by_frequency: dict[str, dict[str, int]] = {}
    by_top_category: dict[str, dict[str, int]] = {}
    for group_rows in by_group.values():
        for row in group_rows:
            cells = series_cells[row["series_code"]]
            entry = by_frequency.setdefault(
                row["native_frequency"], {"series": 0, "expected_cells": 0, "requests": 0}
            )
            entry["series"] += 1
            entry["expected_cells"] += cells
            top = row["category_path"].split(" > ", 1)[0] or "?"
            category = by_top_category.setdefault(top, {"series": 0, "expected_cells": 0})
            category["series"] += 1
            category["expected_cells"] += cells
    for request in requests:
        by_frequency[str(request["native_frequency"])]["requests"] += 1

    parameters = {
        "window_start": window_start.isoformat(),
        "window_end": window_end.isoformat(),
        "max_series_per_request": max_series_per_request,
        "max_range_months": max_range_months,
        "inventory_sha256": hashlib.sha256(content).hexdigest(),
    }
    plan_id = "evds_dry_run_" + hashlib.sha256(
        json.dumps({"parameters": parameters, "requests": requests}, sort_keys=True).encode()
    ).hexdigest()[:16]
    total_cells = sum(series_cells.values())
    payload = {
        "schema_version": "1.0",
        "plan_id": plan_id,
        "source": "evds",
        "scope": "dry run; nothing is fetched",
        "parameters": parameters,
        "metadata_snapshot_ids": sorted({row["metadata_snapshot_id"] for row in rows}),
        "inventory_series": len(rows),
        "series_in_window": len(series_cells),
        "excluded_series": excluded,
        "datagroups_in_window": len(by_group),
        "date_chunks": len(chunks),
        "request_count": len(requests),
        "expected_cells": total_cells,
        "expected_cells_note": (
            "EVDS returns one row per period even when a value is missing; "
            "this is an upper bound on non-null observations."
        ),
        "by_frequency": dict(sorted(by_frequency.items())),
        "by_top_category": dict(sorted(by_top_category.items())),
        "requests": requests,
    }
    path = repo_root / DRY_RUN_ROOT / f"{plan_id}.json"
    _replace(path, _json_bytes(payload))
    return DryRunPlan(
        plan_id=plan_id,
        path=path,
        series_in_window=len(series_cells),
        request_count=len(requests),
        expected_cells=total_cells,
    )


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="EVDS3 seri metadata snapshot'ı ve backfill dry-run planı üret"
    )
    parser.add_argument(
        "--repo-root", type=repo_root_type, default=default_repo_root(__file__)
    )
    parser.add_argument("--timeout", type=float, default=60)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--calls-per-minute", type=int, default=60)
    parser.add_argument(
        "--dry-run-only",
        action="store_true",
        help="Ağa çıkmadan mevcut envanterden yalnız dry-run planı üret",
    )
    parser.add_argument("--window-start", type=date.fromisoformat, default=date(2021, 1, 1))
    parser.add_argument("--window-end", type=date.fromisoformat, default=date(2026, 6, 30))
    parser.add_argument("--max-series-per-request", type=int, default=50)
    return parser


def _print_progress(done: int, total: int) -> None:
    if done % 50 == 0 or done == total:
        print(f"serieList {done}/{total}", flush=True)


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    result: dict[str, object] = {}
    try:
        if not args.dry_run_only:
            snapshot = snapshot_evds_inventory(
                args.repo_root,
                timeout_seconds=args.timeout,
                workers=args.workers,
                calls_per_minute=args.calls_per_minute,
                progress=_print_progress,
            )
            result["snapshot"] = {
                "snapshot_id": snapshot.snapshot_id,
                "row_count": snapshot.row_count,
                "datagroup_count": snapshot.datagroup_count,
                "frequency_counts": snapshot.frequency_counts,
                "inventory_path": str(snapshot.inventory_path),
                "manifest_path": str(snapshot.manifest_path),
            }
        plan = build_dry_run_plan(
            args.repo_root,
            window_start=args.window_start,
            window_end=args.window_end,
            max_series_per_request=args.max_series_per_request,
        )
        result["dry_run"] = {
            "plan_id": plan.plan_id,
            "series_in_window": plan.series_in_window,
            "request_count": plan.request_count,
            "expected_cells": plan.expected_cells,
            "path": str(plan.path),
        }
    except Exception as exc:
        print(f"HATA: {exc}")
        return 1
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
