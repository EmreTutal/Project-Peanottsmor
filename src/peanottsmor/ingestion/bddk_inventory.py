"""Snapshot BDDK source metadata without downloading historical observations.

The three public interfaces expose their schemas differently:

* Monthly Bulletin: concepts are HTML ``option`` elements; their value-column
  tree is returned by the official ``KalemSutunGetir`` JSON endpoint.
* Weekly Bulletin: table/item hierarchy and item ids are server-rendered HTML.
* FinTurk: table ids are HTML options; one latest-period schema probe returns
  ``colNames``/``colModels`` for each table.

This module records those source bytes immutably and emits a review inventory.
No item is guessed to be stock/flow/cumulative: metric rows begin as
``needs_review`` and cannot enter the analytical catalog merely by discovery.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import html
import io
import json
import os
import re
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from typing import Callable, Iterable, Sequence
from urllib.parse import urlencode
from urllib.request import Request

from .common import default_repo_root, repo_root_type
from .http import HttpResponse, send


MONTHLY_URL = "https://www.bddk.org.tr/BultenAylik/tr/Home/Gelismis"
MONTHLY_COLUMNS_URL = (
    "https://www.bddk.org.tr/BultenAylik/tr/Home/KalemSutunGetir"
)
WEEKLY_URL = "https://www.bddk.org.tr/BultenHaftalik/tr/Gelismis"
FINTURK_URL = "https://www.bddk.org.tr/BultenFinturk/tr"
FINTURK_SCHEMA_URL = "https://www.bddk.org.tr/BultenFinturk/tr/Home/VeriGetir"

USER_AGENT = "Project-Peanottsmor/0.1 (+traceable-metadata-inventory)"
RAW_ROOT = Path("data") / "raw" / "bddk" / "inventory"
INVENTORY_PATH = Path("data") / "catalog" / "bddk_source_inventory.csv"
MANIFEST_PATH = (
    Path("data") / "catalog" / "bddk_source_inventory_manifest.json"
)

INVENTORY_COLUMNS = (
    "inventory_id",
    "source_family",
    "table_code",
    "table_name",
    "item_code",
    "item_name",
    "item_role",
    "native_frequency",
    "unit",
    "supported_parties",
    "supported_currencies",
    "available_value_columns",
    "measure_type",
    "cumulation",
    "reset_frequency",
    "requires_prior_period",
    "review_status",
    "source_url",
    "metadata_snapshot_id",
    "notes",
)

DIMENSION_NAMES = {"eftkodu", "yil", "ay", "sehir", "grup"}


class InventoryError(RuntimeError):
    """The public metadata could not be represented safely."""


@dataclass(frozen=True)
class HtmlOption:
    select_id: str
    select_name: str
    group: str
    value: str
    text: str


@dataclass(frozen=True)
class InventoryItem:
    inventory_id: str
    source_family: str
    table_code: str
    table_name: str
    item_code: str
    item_name: str
    item_role: str
    native_frequency: str
    unit: str
    supported_parties: str
    supported_currencies: str
    available_value_columns: str
    measure_type: str
    cumulation: str
    reset_frequency: str
    requires_prior_period: str
    review_status: str
    source_url: str
    metadata_snapshot_id: str = ""
    notes: str = ""


@dataclass(frozen=True)
class InventorySnapshot:
    snapshot_id: str
    raw_directory: Path
    inventory_path: Path
    manifest_path: Path
    row_count: int
    family_counts: dict[str, int]


class _SelectParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.options: list[HtmlOption] = []
        self._select_id = ""
        self._select_name = ""
        self._group = ""
        self._option_value: str | None = None
        self._option_text: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = {key: value or "" for key, value in attrs}
        if tag.lower() == "select":
            self._select_id = values.get("id", "")
            self._select_name = values.get("name", "")
        elif tag.lower() == "optgroup" and self._select_id:
            self._group = values.get("label", "").strip()
        elif tag.lower() == "option" and self._select_id:
            self._option_value = values.get("value", "").strip()
            self._option_text = []

    def handle_data(self, data: str) -> None:
        if self._option_value is not None:
            self._option_text.append(data)

    def handle_endtag(self, tag: str) -> None:
        lowered = tag.lower()
        if lowered == "option" and self._option_value is not None:
            self.options.append(
                HtmlOption(
                    select_id=self._select_id,
                    select_name=self._select_name,
                    group=_clean_text(self._group),
                    value=self._option_value,
                    text=_clean_text("".join(self._option_text)),
                )
            )
            self._option_value = None
            self._option_text = []
        elif lowered == "optgroup":
            self._group = ""
        elif lowered == "select":
            self._select_id = ""
            self._select_name = ""
            self._group = ""


def _clean_text(value: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(value)).strip()


def parse_select_options(content: bytes) -> tuple[HtmlOption, ...]:
    parser = _SelectParser()
    try:
        parser.feed(content.decode("utf-8"))
    except UnicodeDecodeError as exc:
        raise InventoryError("BDDK metadata sayfası UTF-8 değil") from exc
    return tuple(parser.options)


def _options(options: Sequence[HtmlOption], select_id: str) -> tuple[HtmlOption, ...]:
    return tuple(item for item in options if item.select_id == select_id)


def parse_monthly_landing(content: bytes) -> dict[str, tuple[HtmlOption, ...]]:
    options = parse_select_options(content)
    result = {
        "items": _options(options, "ddlTabloKalem"),
        "parties": _options(options, "ddlTaraf"),
        "currencies": _options(options, "ddlParaBirimi"),
        "periods": _options(options, "ddlPeriyot"),
    }
    if not result["items"] or not result["parties"] or not result["currencies"]:
        raise InventoryError("Aylık Bülten metadata kontrolleri bulunamadı")
    return result


def parse_monthly_columns(payload: bytes) -> dict[str, tuple[str, ...]]:
    try:
        roots = json.loads(payload)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise InventoryError("Aylık kalem-sütun yanıtı geçerli JSON değil") from exc
    if not isinstance(roots, list):
        raise InventoryError("Aylık kalem-sütun yanıtı liste değil")
    result: dict[str, tuple[str, ...]] = {}
    for root in roots:
        if not isinstance(root, dict) or not str(root.get("id") or ""):
            raise InventoryError("Aylık kalem-sütun kökü kimlik taşımıyor")
        columns: list[str] = []
        for child in root.get("items") or []:
            if isinstance(child, dict):
                label = _clean_text(str(child.get("text") or ""))
                if label:
                    columns.append(label)
        result[str(root["id"])] = tuple(columns)
    return result


def parse_weekly_landing(content: bytes) -> dict[str, object]:
    try:
        text = content.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise InventoryError("Haftalık Bülten metadata sayfası UTF-8 değil") from exc

    block_pattern = re.compile(
        r'<div\s+id=["\']Kalemler-(\d+)["\'][^>]*>(.*?)(?=<div\s+id=["\']Kalemler-\d+["\']|<div\s+id=["\']divFavorites["\'])',
        re.IGNORECASE | re.DOTALL,
    )
    item_pattern = re.compile(
        r'<td[^>]+id=["\']Kalem-(\d+)["\'][^>]*>(.*?)</td>',
        re.IGNORECASE | re.DOTALL,
    )
    tables: list[dict[str, object]] = []
    for table_code, block in block_pattern.findall(text):
        heading_match = re.search(r"<h4[^>]*>(.*?)</h4>", block, re.IGNORECASE | re.DOTALL)
        heading = _clean_text(re.sub(r"<[^>]+>", " ", heading_match.group(1))) if heading_match else ""
        table_name = re.sub(r"\s+Tablosuna\s+Ait\s+Kalemler$", "", heading, flags=re.IGNORECASE)
        items = []
        for item_code, item_html in item_pattern.findall(block):
            name = _clean_text(re.sub(r"<[^>]+>", " ", item_html))
            if name:
                items.append({"code": item_code, "name": name})
        if items:
            tables.append({"code": table_code, "name": table_name, "items": items})

    parties = []
    for code, party_html in re.findall(
        r'<td[^>]+id=["\']Taraf-(\d+)["\'][^>]*>(.*?)</td>',
        text,
        re.IGNORECASE | re.DOTALL,
    ):
        name = _clean_text(re.sub(r"<[^>]+>", " ", party_html))
        if name:
            parties.append({"code": code, "name": name})

    select_options = parse_select_options(content)
    currencies = [asdict(item) for item in _options(select_options, "CokluPara")]
    value_columns = [asdict(item) for item in _options(select_options, "kalemSutunSec")]
    if not tables or not parties or not currencies or not value_columns:
        raise InventoryError("Haftalık Bülten kalem/taraf/sütun metadata'sı eksik")
    return {
        "tables": tables,
        "parties": parties,
        "currencies": currencies,
        "value_columns": value_columns,
    }


def parse_finturk_landing(content: bytes) -> dict[str, tuple[HtmlOption, ...]]:
    options = parse_select_options(content)
    result = {
        "tables": _options(options, "ddlTablo"),
        "periods": _options(options, "ddlDonem"),
        "parties": _options(options, "ddlTaraf"),
        "cities": _options(options, "ddlSehir"),
    }
    if not all(result.values()):
        raise InventoryError("FinTürk metadata kontrolleri bulunamadı")
    return result


def parse_finturk_schema(payload: bytes) -> tuple[dict[str, object], ...]:
    try:
        parsed = json.loads(payload)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise InventoryError("FinTürk şema yanıtı geçerli JSON değil") from exc
    body = parsed.get("Json") if isinstance(parsed, dict) else None
    names = body.get("colNames") if isinstance(body, dict) else None
    models = body.get("colModels") if isinstance(body, dict) else None
    if not isinstance(names, list) or not isinstance(models, list) or len(names) != len(models):
        raise InventoryError("FinTürk colNames/colModels şeması geçersiz")
    output = []
    for label, model in zip(names, models, strict=True):
        if not isinstance(model, dict) or not str(model.get("name") or ""):
            raise InventoryError("FinTürk kolon modeli kimlik taşımıyor")
        output.append(
            {
                "code": str(model["name"]),
                "name": _clean_text(str(label)),
                "hidden": bool(model.get("hidden", False)),
                "formatter": str(model.get("formatter") or ""),
            }
        )
    return tuple(output)


def _joined_options(options: Iterable[HtmlOption]) -> str:
    return "|".join(f"{item.value}:{item.text}" for item in options)


def _joined_records(records: Iterable[dict[str, object]]) -> str:
    return "|".join(f"{item['code']}:{item['name']}" for item in records)


def _id(family: str, table_code: str, item_code: str) -> str:
    digest = hashlib.sha256(
        f"{family}\0{table_code}\0{item_code}".encode("utf-8")
    ).hexdigest()[:16]
    return f"bddk.{family}.{digest}"


def _unknown_metric(**values: str) -> InventoryItem:
    return InventoryItem(
        **values,
        item_role="metric",
        measure_type="unknown",
        cumulation="unknown",
        reset_frequency="unknown",
        requires_prior_period="unknown",
        review_status="needs_review",
    )


def build_inventory(
    *,
    monthly: dict[str, tuple[HtmlOption, ...]],
    monthly_columns: dict[str, tuple[str, ...]],
    weekly: dict[str, object],
    finturk: dict[str, tuple[HtmlOption, ...]],
    finturk_schemas: dict[str, tuple[dict[str, object], ...]],
) -> list[InventoryItem]:
    rows: list[InventoryItem] = []
    monthly_parties = _joined_options(monthly["parties"])
    monthly_currencies = _joined_options(monthly["currencies"])
    for item in monthly["items"]:
        table_name = item.group or item.text.split("-", 1)[0]
        prefix = f"{table_name}-"
        item_name = item.text[len(prefix):] if item.text.startswith(prefix) else item.text
        columns = monthly_columns.get(item.value, ())
        rows.append(
            _unknown_metric(
                inventory_id=_id("monthly", table_name, item.value),
                source_family="monthly",
                table_code=table_name,
                table_name=table_name,
                item_code=item.value,
                item_name=item_name,
                native_frequency="monthly",
                unit="unknown",
                supported_parties=monthly_parties,
                supported_currencies=monthly_currencies,
                available_value_columns="|".join(columns),
                source_url=MONTHLY_URL,
                notes=("KalemSutunGetir sütunları bulunamadı" if not columns else ""),
            )
        )

    weekly_parties = _joined_records(weekly["parties"])  # type: ignore[arg-type]
    weekly_currencies = _joined_options(
        HtmlOption(**item) for item in weekly["currencies"]  # type: ignore[union-attr]
    )
    weekly_columns = _joined_options(
        HtmlOption(**item) for item in weekly["value_columns"]  # type: ignore[union-attr]
    )
    for table in weekly["tables"]:  # type: ignore[union-attr]
        table_code = str(table["code"])
        table_name = str(table["name"])
        for item in table["items"]:
            rows.append(
                _unknown_metric(
                    inventory_id=_id("weekly", table_code, str(item["code"])),
                    source_family="weekly",
                    table_code=table_code,
                    table_name=table_name,
                    item_code=str(item["code"]),
                    item_name=str(item["name"]),
                    native_frequency="weekly",
                    unit="unknown",
                    supported_parties=weekly_parties,
                    supported_currencies=weekly_currencies,
                    available_value_columns=weekly_columns,
                    source_url=WEEKLY_URL,
                )
            )

    finturk_parties = _joined_options(finturk["parties"])
    table_units = {
        "1": "TRY_thousand",
        "2": "TRY_thousand",
        "3": "TRY_thousand",
        "4": "TRY_thousand",
        "5": "percent",
        "6": "mixed",
        "7": "TRY_thousand",
    }
    for table in finturk["tables"]:
        schema = finturk_schemas.get(table.value, ())
        for column in schema:
            code = str(column["code"])
            role = "dimension" if code.casefold() in DIMENSION_NAMES else "metric"
            common = {
                "inventory_id": _id("finturk", table.value, code),
                "source_family": "finturk",
                "table_code": table.value,
                "table_name": table.text,
                "item_code": code,
                "item_name": str(column["name"]),
                "item_role": role,
                "native_frequency": "quarterly",
                "unit": "not_applicable" if role == "dimension" else table_units.get(table.value, "unknown"),
                "supported_parties": finturk_parties,
                "supported_currencies": "not_applicable",
                "available_value_columns": code,
                "measure_type": "not_applicable" if role == "dimension" else "unknown",
                "cumulation": "not_applicable" if role == "dimension" else "unknown",
                "reset_frequency": "not_applicable" if role == "dimension" else "unknown",
                "requires_prior_period": "false" if role == "dimension" else "unknown",
                "review_status": "not_applicable" if role == "dimension" else "needs_review",
                "source_url": FINTURK_URL,
                "notes": "hidden source dimension" if column.get("hidden") else "",
            }
            rows.append(InventoryItem(**common))

    rows.sort(key=lambda item: (item.source_family, item.table_name, item.item_name, item.item_code))
    if not rows:
        raise InventoryError("BDDK kaynak envanteri boş üretildi")
    return rows


def _request(
    url: str,
    *,
    data: bytes | None = None,
    accept: str = "text/html,application/json",
) -> Request:
    headers = {"User-Agent": USER_AGENT, "Accept": accept}
    if data is not None:
        headers["Content-Type"] = "application/x-www-form-urlencoded; charset=UTF-8"
    return Request(url, data=data, method="POST" if data is not None else "GET", headers=headers)


def _send_with_retry(
    request: Request,
    *,
    timeout_seconds: float,
    http_send: Callable[..., HttpResponse],
    attempts: int = 3,
) -> HttpResponse:
    last_error: Exception | None = None
    for attempt in range(attempts):
        try:
            response = http_send(request, timeout_seconds=timeout_seconds)
            if response.status != 200:
                raise InventoryError(f"BDDK metadata HTTP {response.status}: {request.full_url}")
            return response
        except Exception as exc:  # Network boundary; preserve the final cause.
            last_error = exc
            if attempt + 1 < attempts:
                time.sleep(0.25 * (attempt + 1))
    raise InventoryError(f"BDDK metadata alınamadı: {request.full_url}: {last_error}") from last_error


def _chunks(values: Sequence[str], size: int) -> Iterable[tuple[str, ...]]:
    for index in range(0, len(values), size):
        yield tuple(values[index : index + size])


def fetch_inventory_sources(
    *,
    timeout_seconds: float = 60,
    workers: int = 4,
    monthly_batch_size: int = 5,
    http_send: Callable[..., HttpResponse] = send,
) -> tuple[
    dict[str, bytes],
    dict[str, tuple[HtmlOption, ...]],
    dict[str, tuple[str, ...]],
    dict[str, object],
    dict[str, tuple[HtmlOption, ...]],
    dict[str, tuple[dict[str, object], ...]],
]:
    if not 1 <= monthly_batch_size <= 5:
        raise ValueError("Aylık metadata batch boyutu arayüz sınırı gereği 1..5 olmalı")
    if not 1 <= workers <= 8:
        raise ValueError("Metadata worker sayısı 1..8 olmalı")

    landing_requests = {
        "monthly.html": _request(MONTHLY_URL),
        "weekly.html": _request(WEEKLY_URL),
        "finturk.html": _request(FINTURK_URL),
    }
    raw: dict[str, bytes] = {}
    with ThreadPoolExecutor(max_workers=min(workers, 3)) as pool:
        futures = {
            pool.submit(
                _send_with_retry,
                request,
                timeout_seconds=timeout_seconds,
                http_send=http_send,
            ): name
            for name, request in landing_requests.items()
        }
        for future in as_completed(futures):
            raw[futures[future]] = future.result().content

    monthly = parse_monthly_landing(raw["monthly.html"])
    weekly = parse_weekly_landing(raw["weekly.html"])
    finturk = parse_finturk_landing(raw["finturk.html"])

    monthly_codes = [item.value for item in monthly["items"]]
    monthly_columns: dict[str, tuple[str, ...]] = {}
    batch_records: list[dict[str, object]] = []

    def fetch_monthly_batch(codes: tuple[str, ...]) -> tuple[tuple[str, ...], bytes]:
        query = urlencode([("kalemNoList", code) for code in codes])
        response = _send_with_retry(
            _request(f"{MONTHLY_COLUMNS_URL}?{query}", accept="application/json"),
            timeout_seconds=timeout_seconds,
            http_send=http_send,
        )
        return codes, response.content

    batches = tuple(_chunks(monthly_codes, monthly_batch_size))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(fetch_monthly_batch, batch): batch for batch in batches}
        for future in as_completed(futures):
            codes, content = future.result()
            parsed = parse_monthly_columns(content)
            monthly_columns.update(parsed)
            batch_records.append(
                {
                    "requested_codes": list(codes),
                    "response_sha256": hashlib.sha256(content).hexdigest(),
                    "response": json.loads(content),
                }
            )
    raw["monthly_columns_batches.json"] = _json_bytes(
        sorted(batch_records, key=lambda item: tuple(item["requested_codes"]))
    )

    latest_period = finturk["periods"][0].value
    finturk_schemas: dict[str, tuple[dict[str, object], ...]] = {}

    def fetch_finturk_schema(table: HtmlOption) -> tuple[str, bytes]:
        form = urlencode(
            [
                ("tabloNo", table.value),
                ("donem", latest_period),
                ("tarafList[0]", "10001"),
                ("sehirList[0]", "HEPSİ"),
            ]
        ).encode("utf-8")
        response = _send_with_retry(
            _request(FINTURK_SCHEMA_URL, data=form, accept="application/json"),
            timeout_seconds=timeout_seconds,
            http_send=http_send,
        )
        return table.value, response.content

    with ThreadPoolExecutor(max_workers=min(workers, len(finturk["tables"]))) as pool:
        futures = {
            pool.submit(fetch_finturk_schema, table): table
            for table in finturk["tables"]
        }
        for future in as_completed(futures):
            table_code, content = future.result()
            raw[f"finturk_schema_{table_code}.json"] = content
            finturk_schemas[table_code] = parse_finturk_schema(content)

    missing_monthly = sorted(set(monthly_codes) - set(monthly_columns))
    if missing_monthly:
        raise InventoryError(
            f"{len(missing_monthly)} aylık kalem için sütun metadata'sı dönmedi; "
            f"ilk kalem: {missing_monthly[0]}"
        )
    return raw, monthly, monthly_columns, weekly, finturk, finturk_schemas


def _json_bytes(payload: object) -> bytes:
    return (
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    ).encode("utf-8")


def _csv_bytes(rows: Sequence[InventoryItem]) -> bytes:
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=INVENTORY_COLUMNS, lineterminator="\n")
    writer.writeheader()
    for item in rows:
        writer.writerow(asdict(item))
    return buffer.getvalue().encode("utf-8")


def _snapshot_digest(files: dict[str, bytes]) -> str:
    digest = hashlib.sha256()
    for name in sorted(files):
        digest.update(name.encode("utf-8"))
        digest.update(b"\0")
        digest.update(files[name])
        digest.update(b"\0")
    return digest.hexdigest()


def _write_raw_snapshot(directory: Path, files: dict[str, bytes]) -> None:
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


def snapshot_bddk_inventory(
    repo_root: Path,
    *,
    timeout_seconds: float = 60,
    workers: int = 4,
    monthly_batch_size: int = 5,
    http_send: Callable[..., HttpResponse] = send,
    generated_at: datetime | None = None,
) -> InventorySnapshot:
    """Fetch source metadata, preserve raw bytes, and publish a review inventory."""

    repo_root = repo_root.resolve()
    raw, monthly, monthly_columns, weekly, finturk, finturk_schemas = (
        fetch_inventory_sources(
            timeout_seconds=timeout_seconds,
            workers=workers,
            monthly_batch_size=monthly_batch_size,
            http_send=http_send,
        )
    )
    digest = _snapshot_digest(raw)
    snapshot_id = f"bddk_inventory_{digest[:16]}"
    raw_directory = repo_root / RAW_ROOT / snapshot_id
    _write_raw_snapshot(raw_directory, raw)

    rows = build_inventory(
        monthly=monthly,
        monthly_columns=monthly_columns,
        weekly=weekly,
        finturk=finturk,
        finturk_schemas=finturk_schemas,
    )
    rows = [
        InventoryItem(**{**asdict(item), "metadata_snapshot_id": snapshot_id})
        for item in rows
    ]
    family_counts = {
        family: sum(item.source_family == family for item in rows)
        for family in ("monthly", "weekly", "finturk")
    }
    inventory_bytes = _csv_bytes(rows)
    current = generated_at or datetime.now(timezone.utc)
    manifest = {
        "schema_version": "1.0",
        "snapshot_id": snapshot_id,
        "generated_at_utc": current.isoformat(),
        "scope": "source metadata only; no historical observation download",
        "row_count": len(rows),
        "family_counts": family_counts,
        "review_status_counts": {
            status: sum(item.review_status == status for item in rows)
            for status in sorted({item.review_status for item in rows})
        },
        "source_controls": {
            "monthly": {
                "concept_count": len(monthly["items"]),
                "party_count": len(monthly["parties"]),
                "currencies": [item.value for item in monthly["currencies"]],
                "period_options": [item.value for item in monthly["periods"]],
            },
            "weekly": {
                "table_count": len(weekly["tables"]),  # type: ignore[arg-type]
                "party_count": len(weekly["parties"]),  # type: ignore[arg-type]
            },
            "finturk": {
                "table_count": len(finturk["tables"]),
                "latest_schema_probe_period": finturk["periods"][0].value,
                "party_count": len(finturk["parties"]),
                "city_option_count": len(finturk["cities"]),
            },
        },
        "raw_files": {
            name: {
                "path": (raw_directory / name).relative_to(repo_root).as_posix(),
                "sha256": hashlib.sha256(content).hexdigest(),
                "size_bytes": len(content),
            }
            for name, content in sorted(raw.items())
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
        family_counts=family_counts,
    )


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="BDDK Aylık/Haftalık/FinTürk kaynak metadata snapshot'ı üret"
    )
    parser.add_argument(
        "--repo-root", type=repo_root_type, default=default_repo_root(__file__)
    )
    parser.add_argument("--timeout", type=float, default=60)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--monthly-batch-size", type=int, default=5)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        snapshot = snapshot_bddk_inventory(
            args.repo_root,
            timeout_seconds=args.timeout,
            workers=args.workers,
            monthly_batch_size=args.monthly_batch_size,
        )
    except Exception as exc:
        print(f"HATA: {exc}")
        return 1
    print(
        json.dumps(
            {
                "snapshot_id": snapshot.snapshot_id,
                "row_count": snapshot.row_count,
                "family_counts": snapshot.family_counts,
                "inventory_path": str(snapshot.inventory_path),
                "manifest_path": str(snapshot.manifest_path),
                "raw_directory": str(snapshot.raw_directory),
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
