"""Reviewed BDDK Weekly Bulletin -> Bronze -> Parquet Silver, every party.

The weekly report is an HTML form behind an anti-forgery token. One POST may
ask for several items, parties and value columns; the answer is one table whose
header names each item ("Table / Item") above its value columns, followed by a
block per party ("Sektör", then its Friday rows, then the next party).

Items are named in the response, not numbered, and a few names repeat inside a
table. So each request only groups items whose names are unique within it, and
the response header must list exactly those names in request order -- otherwise
the batch is refused rather than guessed.

Weekly observations are dated to the Friday that ends the week
(`week_anchor="end"`). Every series stays native weekly; Silver keeps one
Parquet file per request with `series_id = <item>.<party>.<column>`. Nothing is
admitted to the catalog here.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import html
import json
import re
import shutil
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta, timezone
from http.cookiejar import CookieJar
from pathlib import Path
from typing import Protocol, Sequence
from urllib.parse import urlencode
from urllib.request import HTTPCookieProcessor, Request, build_opener

from ..contracts import Frequency, Observation, QualityStatus, Source
from ..normalization.materialize import (
    MedallionError,
    canonical_json,
    materialize_observations,
    quarantine,
    read_bronze,
)
from ..normalization.parsers.common import ParseError
from .bddk_monthly_backfill import CLASSIFICATION_PATH, BackfillError, _parties, _slug
from .common import (
    RateLimiter,
    StoredResponse,
    call_with_retries,
    default_repo_root,
    repo_root_type,
    write_raw_and_manifest,
)

LANDING_URL = "https://www.bddk.org.tr/BultenHaftalik/tr/Gelismis"
REPORT_URL = f"{LANDING_URL}/GelismisRaporGetir"
USER_AGENT = "Project-Peanottsmor/0.1 (+traceable-ingestion)"
BACKFILL_ROOT = Path("data") / "manifests" / "bddk_weekly_backfill"
SILVER_ROOT = Path("data") / "normalized" / "bddk" / "weekly_backfill"
PARSER_ID = "bddk.weekly_report_html@1"
TABLE_ID = "TabloExcelGelismis2"
UNITS = {"milyon tl": "TRY_million"}
DATE_RE = re.compile(r"^(\d{1,2})\.(\d{1,2})\.(\d{4})$")


class ReportNotReady(RuntimeError):
    """The server answered without the report table; worth asking again."""


@dataclass(frozen=True)
class WeeklyItem:
    inventory_id: str
    item_code: str
    table_name: str
    item_name: str
    unit: str
    columns: tuple[str, ...]
    parties: tuple[tuple[str, str], ...]

    @property
    def label(self) -> str:
        """The item as the report header names it.

        The landing page prefixes discontinued items with their outline number
        and appends the end date ("3.0.9 - a) ... (Sonlandırılma Tarihi= ...)");
        the report prints only the bare name.
        """
        name = re.sub(r"^\d+(?:\.\d+)*\s*-\s*", "", self.item_name)
        name = re.sub(r"\s*\(Sonland[ıi]r[ıi]lma Tarihi\s*=[^)]*\)\s*$", "", name, flags=re.IGNORECASE)
        return f"{self.table_name} / {name.strip()}"


@dataclass(frozen=True)
class WeeklyBatch:
    batch_id: str
    items: tuple[WeeklyItem, ...]


@dataclass(frozen=True)
class WeeklyPlan:
    plan_id: str
    window_start: str
    window_end: str
    classification_sha256: str
    batches: tuple[WeeklyBatch, ...]


@dataclass(frozen=True)
class BatchResult:
    batch_id: str
    ingest_id: str
    status: str  # complete | quarantined | fetch_failed
    fetched: bool
    item_count: int
    series_count: int = 0
    row_count: int = 0
    silver_path: str = ""
    error: str = ""


def _fold(value: str) -> str:
    return re.sub(r"\s+", " ", _slug(value).replace("_", " ")).strip()


def _columns(value: str, inventory_id: str) -> tuple[str, ...]:
    columns = tuple(part.split(":", 1)[0].strip() for part in value.split("|") if part.strip())
    if not columns:
        raise BackfillError(f"{inventory_id}: reviewed weekly item lists no value columns")
    return columns


def build_weekly_plan(
    repo_root: Path,
    *,
    classification_path: Path = CLASSIFICATION_PATH,
    window_start: date = date(2021, 1, 1),
    window_end: date = date(2026, 6, 30),
    batch_size: int = 10,
) -> WeeklyPlan:
    """Reviewed weekly metrics, batched so no two share a name in one request."""

    if not 1 <= batch_size <= 25:
        raise ValueError("batch_size 1..25 olmalı")
    if window_start > window_end:
        raise ValueError("Pencere başlangıcı bitişten sonra olamaz")
    path = repo_root.resolve() / classification_path
    content = path.read_bytes()
    with path.open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    items: list[WeeklyItem] = []
    for row in rows:
        if (
            row.get("source_family") != "weekly"
            or row.get("item_role") != "metric"
            or row.get("review_status") != "reviewed"
        ):
            continue
        if row.get("cumulation") not in {"none", ""}:
            raise BackfillError(
                f"{row['inventory_id']}: weekly decumulation is not defined ({row.get('cumulation')})"
            )
        if not row["item_code"].isdigit():
            raise BackfillError(f"{row['inventory_id']}: weekly item code must be numeric")
        items.append(
            WeeklyItem(
                inventory_id=row["inventory_id"],
                item_code=row["item_code"],
                table_name=row["table_name"],
                item_name=row["item_name"],
                unit=row["unit"],
                columns=_columns(row["available_value_columns"], row["inventory_id"]),
                parties=_parties(row.get("supported_parties", ""), row["inventory_id"]),
            )
        )
    if not items:
        raise BackfillError("Classification contains no reviewed weekly metrics")
    items.sort(key=lambda item: item.inventory_id)

    batches: list[list[WeeklyItem]] = []
    for item in items:
        for batch in batches:
            same_shape = batch[0].parties == item.parties and batch[0].columns == item.columns
            names = {_fold(member.label) for member in batch}
            if len(batch) < batch_size and same_shape and _fold(item.label) not in names:
                batch.append(item)
                break
        else:
            batches.append([item])

    frozen = tuple(
        WeeklyBatch(
            batch_id="w" + hashlib.sha256(
                "\0".join(member.item_code for member in batch).encode()
            ).hexdigest()[:12],
            items=tuple(batch),
        )
        for batch in batches
    )
    digest = hashlib.sha256(
        canonical_json(
            {
                "classification_sha256": hashlib.sha256(content).hexdigest(),
                "window": [window_start.isoformat(), window_end.isoformat()],
                "batches": [[asdict(item) for item in batch.items] for batch in frozen],
            }
        )
    ).hexdigest()
    return WeeklyPlan(
        plan_id=f"bddk_weekly_{digest[:16]}",
        window_start=window_start.isoformat(),
        window_end=window_end.isoformat(),
        classification_sha256=hashlib.sha256(content).hexdigest(),
        batches=frozen,
    )


# --------------------------------------------------------------------------
# Network
# --------------------------------------------------------------------------


class WeeklyClient(Protocol):
    def report(self, fields: Sequence[tuple[str, str]], *, timeout_seconds: float) -> bytes: ...


class HttpWeeklyClient:
    """Landing page for the token and cookie, then the report POST."""

    def report(self, fields: Sequence[tuple[str, str]], *, timeout_seconds: float) -> bytes:
        opener = build_opener(HTTPCookieProcessor(CookieJar()))
        landing = opener.open(
            Request(LANDING_URL, headers={"User-Agent": USER_AGENT}), timeout=timeout_seconds
        ).read().decode("utf-8")
        token = re.search(
            r'name="__RequestVerificationToken" type="hidden" value="([^"]+)"', landing
        )
        if not token:
            raise ReportNotReady("Haftalık Bülten anti-forgery token bulunamadı")
        body = urlencode([("__RequestVerificationToken", token.group(1)), *fields]).encode("utf-8")
        request = Request(
            REPORT_URL,
            data=body,
            method="POST",
            headers={
                "User-Agent": USER_AGENT,
                "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
            },
        )
        return opener.open(request, timeout=timeout_seconds).read()


def _form_date(value: str) -> str:
    day = date.fromisoformat(value)
    return f"{day.day}.{day.month:02d}.{day.year} 00:00:00"


def request_fields(plan: WeeklyPlan, batch: WeeklyBatch) -> list[tuple[str, str]]:
    first = batch.items[0]
    return [
        ("BaslangicTarihi", _form_date(plan.window_start)),
        ("BitisTarihi", _form_date(plan.window_end)),
        ("dil", "tr"),
        *(("Kalemler", item.item_code) for item in batch.items),
        *(("Taraflar", code) for code, _ in first.parties),
        ("SeciliParalar", "TL"),
        *(("kalemSutun", column) for column in first.columns),
    ]


def batch_ingest_id(plan: WeeklyPlan, batch: WeeklyBatch) -> str:
    payload = canonical_json({"window": [plan.window_start, plan.window_end], "fields": request_fields(plan, batch)})
    return "bddkw_" + hashlib.sha256(payload).hexdigest()[:24]


# --------------------------------------------------------------------------
# Parsing
# --------------------------------------------------------------------------


def _text(cell_html: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", cell_html))).strip()


def _table_rows(content: bytes) -> list[list[str]]:
    try:
        page = content.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ParseError("Haftalık Bülten yanıtı UTF-8 değil") from exc
    table = re.search(
        rf'<table[^>]+id="{TABLE_ID}"[^>]*>(.*?)</table>', page, flags=re.DOTALL | re.IGNORECASE
    )
    if not table:
        raise ReportNotReady(f"Haftalık Bülten yanıtında {TABLE_ID} tablosu yok")
    return [
        [_text(cell) for cell in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", row, flags=re.DOTALL | re.IGNORECASE)]
        for row in re.findall(r"<tr[^>]*>(.*?)</tr>", table.group(1), flags=re.DOTALL | re.IGNORECASE)
    ]


def _number(raw: str) -> float | None:
    text = raw.replace(" ", "")
    if text in {"", "-"}:
        return None
    try:
        return float(text.replace(".", "").replace(",", "."))
    except ValueError as exc:
        raise ParseError(f"Sayı okunamadı: {raw!r}") from exc


def parse_weekly_report(
    content: bytes,
    *,
    ingest_id: str,
    snapshot_id: str,
    batch: WeeklyBatch,
) -> list[Observation]:
    """Observations for every (item, party, column, Friday) in one response."""

    rows = _table_rows(content)
    header_index = next(
        (index for index, row in enumerate(rows) if row and row[0].lower().startswith("birim:")),
        None,
    )
    if header_index is None or header_index + 1 >= len(rows):
        raise ParseError("Haftalık Bülten başlık satırı bulunamadı")
    header, column_row = rows[header_index], rows[header_index + 1]
    unit_label = header[0].split(":", 1)[1].strip().lower()
    items = batch.items
    first = items[0]
    if UNITS.get(unit_label) not in {item.unit for item in items} or len({item.unit for item in items}) != 1:
        raise ParseError(f"Beklenmeyen birim: {header[0]!r}")

    starts = [index for index, label in enumerate(header) if index > 0 and label]
    labels = [header[index] for index in starts]
    if [_fold(label) for label in labels] != [_fold(item.label) for item in items]:
        raise ParseError(f"Yanıttaki kalemler istekle uyuşmuyor: {labels!r}")
    width = len(first.columns)
    for position, start in enumerate(starts):
        got = [_fold(column) for column in column_row[start : start + width]]
        if got != [_fold(column) for column in first.columns]:
            raise ParseError(f"{labels[position]}: beklenmeyen sütunlar {got!r}")
    expected_width = 1 + width * len(items)

    party_by_label = {_fold(label): (code, _slug(label)) for code, label in first.parties}
    observations: list[Observation] = []
    seen: set[tuple[str, str]] = set()
    party: tuple[str, str] | None = None
    for row_index, row in enumerate(rows[header_index + 2 :], start=header_index + 2):
        values = [cell for cell in row if cell]
        if len(values) == 1 and not DATE_RE.match(values[0]):
            party = party_by_label.get(_fold(values[0]))
            if party is None:
                raise ParseError(f"İstenmeyen taraf bloğu: {values[0]!r}")
            continue
        if not row or not DATE_RE.match(row[0]):
            continue
        if party is None:
            raise ParseError("Taraf başlığından önce veri satırı geldi")
        if len(row) != expected_width:
            raise ParseError(f"{row_index}. satırda {expected_width} hücre bekleniyordu: {len(row)}")
        day, month, year = (int(part) for part in DATE_RE.match(row[0]).groups())
        friday = date(year, month, day)
        period_start, period_end = (friday - timedelta(days=6)).isoformat(), friday.isoformat()
        party_code, party_slug = party
        for position, item in enumerate(items):
            for offset, column in enumerate(first.columns):
                series_id = f"{item.inventory_id}.{party_slug}.{_slug(column)}"
                if (series_id, period_end) in seen:
                    raise ParseError(f"{series_id}: {period_end} iki kez geldi")
                seen.add((series_id, period_end))
                cell_index = 1 + position * width + offset
                value = _number(row[cell_index])
                observations.append(
                    Observation(
                        series_id=series_id,
                        source=Source.BDDK,
                        period_start=period_start,
                        period_end=period_end,
                        frequency=Frequency.WEEKLY,
                        value=value,
                        reported_value=value,
                        unit=item.unit,
                        dimensions={"party": party_slug, "currency": column},
                        snapshot_id=snapshot_id,
                        source_ref=f"{ingest_id}:{TABLE_ID}.rows[{row_index}].cells[{cell_index}]",
                        quality_status=QualityStatus.OK if value is not None else QualityStatus.MISSING,
                    )
                )
    if not observations:
        raise ParseError("Haftalık Bülten yanıtından hiçbir gözlem üretilemedi")
    return observations


# --------------------------------------------------------------------------
# Run
# --------------------------------------------------------------------------


def week_key(observed: str) -> str:
    """The Friday of the Monday-Friday week an observation belongs to.

    BDDK dates a week to its Friday, or to the last working day before it when
    the Friday is a holiday (23 April 2021 -> Thursday 22 April). Coverage is
    counted per week, never per exact Friday.
    """
    day = date.fromisoformat(observed)
    return (day + timedelta(days=(4 - day.weekday()) % 7)).isoformat()


def expected_weeks(start: str, end: str) -> set[str]:
    """Week keys whose whole Monday-Friday span lies inside the window."""

    first, last = date.fromisoformat(start), date.fromisoformat(end)
    day = first + timedelta(days=(4 - first.weekday()) % 7)
    result = set()
    while day <= last:
        if day - timedelta(days=4) >= first:
            result.add(day.isoformat())
        day += timedelta(days=7)
    return result


def _stored(repo_root: Path, ingest_id: str) -> StoredResponse | None:
    try:
        bronze = read_bronze(repo_root, ingest_id)
    except MedallionError as exc:
        if exc.error_code != "bronze_manifest_missing":
            raise
        orphan = repo_root / "data" / "raw" / "bddk" / "weekly" / ingest_id
        if orphan.exists():
            shutil.rmtree(orphan)
        return None
    return StoredResponse(
        ingest_id,
        repo_root / bronze.raw_relative_path,
        repo_root / "data" / "manifests" / "ingestion" / f"{ingest_id}.json",
        bronze.raw_sha256,
        len(bronze.content),
    )


def _fetch(
    repo_root: Path,
    plan: WeeklyPlan,
    batch: WeeklyBatch,
    ingest_id: str,
    *,
    client: WeeklyClient,
    limiter: RateLimiter | None,
    timeout_seconds: float,
) -> StoredResponse:
    fields = request_fields(plan, batch)
    started = datetime.now(timezone.utc)

    def fetch() -> bytes:
        content = client.report(fields, timeout_seconds=timeout_seconds)
        _table_rows(content)  # a page without the table is not a Bronze
        return content

    content = call_with_retries(
        fetch, limiter=limiter, retry_on=(OSError, TimeoutError, ReportNotReady)
    )
    return write_raw_and_manifest(
        repo_root=repo_root,
        source="bddk",
        family="weekly",
        dataset_id="bddk_weekly_backfill",
        content=content,
        extension=".html",
        request_record={
            "method": "POST",
            "url": REPORT_URL,
            "landing_page_url": LANDING_URL,
            "parameters": [list(pair) for pair in fields],
            "anti_forgery_token": "fetched per request from the landing page; not stored",
            "credentials_included": False,
        },
        response_record={"http_status": 200, "content_type": "text/html"},
        started_at=started,
        ingest_id=ingest_id,
    )


def _silver(repo_root: Path, plan: WeeklyPlan, batch: WeeklyBatch, bronze: StoredResponse) -> tuple[int, int, str]:
    observations = parse_weekly_report(
        bronze.raw_path.read_bytes(),
        ingest_id=bronze.ingest_id,
        snapshot_id=f"bronze:{bronze.sha256}",
        batch=batch,
    )
    expected = expected_weeks(plan.window_start, plan.window_end)
    periods: dict[str, set[str]] = {}
    valued: dict[str, int] = {}
    for item in observations:
        periods.setdefault(item.series_id, set()).add(week_key(item.period_end))
        valued[item.series_id] = valued.get(item.series_id, 0) + (item.value is not None)
    gaps = {
        series_id: len(expected - found)
        for series_id, found in sorted(periods.items())
        if expected - found
    }
    directory = repo_root / SILVER_ROOT / bronze.ingest_id
    silver = materialize_observations(
        repo_root,
        directory=directory,
        ingest_id=bronze.ingest_id,
        observations=observations,
        frequency=Frequency.WEEKLY,
        manifest_metadata={
            "layer": "silver",
            "source": "bddk",
            "family": "weekly",
            "parser": PARSER_ID,
            "week_anchor": "end",
            "items": [
                {"inventory_id": item.inventory_id, "item_code": item.item_code, "label": item.label}
                for item in batch.items
            ],
            "parties": [list(party) for party in batch.items[0].parties],
            "columns": list(batch.items[0].columns),
            "window": [plan.window_start, plan.window_end],
            "bronze": {
                "ingest_id": bronze.ingest_id,
                "raw_path": bronze.raw_path.relative_to(repo_root).as_posix(),
                "raw_sha256": bronze.sha256,
            },
        },
        extra_quality={
            "series_count": len(periods),
            "expected_weeks": len(expected),
            "series_missing_weeks": gaps,
            "series_without_values": sorted(series for series, count in valued.items() if not count),
        },
        checks=[
            "bronze_hash_matches_manifest",
            "response_items_match_request_order",
            "response_columns_match_request",
            "unit_matches_classification",
            "unique_periods_per_series",
            "missing_values_kept_not_zero_filled",
        ],
    )
    return len(periods), silver.row_count, directory.relative_to(repo_root).as_posix()


def _run_batch(repo_root: Path, plan: WeeklyPlan, batch: WeeklyBatch, **options) -> BatchResult:
    ingest_id = batch_ingest_id(plan, batch)
    base = {"batch_id": batch.batch_id, "ingest_id": ingest_id, "item_count": len(batch.items)}
    try:
        bronze = _stored(repo_root, ingest_id)
        fetched = bronze is None
        if bronze is None:
            bronze = _fetch(repo_root, plan, batch, ingest_id, **options)
    except Exception as exc:
        return BatchResult(**base, status="fetch_failed", fetched=True, error=str(exc))
    try:
        series, rows, path = _silver(repo_root, plan, batch, bronze)
    except (ParseError, ReportNotReady, MedallionError) as exc:
        quarantine(
            repo_root, source="bddk", ingest_id=ingest_id, stage="silver", error=exc,
            evidence={"bronze_sha256": bronze.sha256, "batch_id": batch.batch_id},
        )
        return BatchResult(**base, status="quarantined", fetched=fetched, error=str(exc))
    return BatchResult(
        **base, status="complete", fetched=fetched, series_count=series, row_count=rows, silver_path=path
    )


def run_weekly_backfill(
    repo_root: Path,
    *,
    plan: WeeklyPlan | None = None,
    client: WeeklyClient | None = None,
    workers: int = 2,
    calls_per_minute: int = 12,
    timeout_seconds: float = 300,
    limit: int | None = None,
    progress=None,
) -> tuple[WeeklyPlan, Path, tuple[BatchResult, ...]]:
    repo_root = repo_root.resolve()
    plan = plan or build_weekly_plan(repo_root)
    batches = plan.batches[:limit] if limit is not None else plan.batches
    options = {
        "client": client or HttpWeeklyClient(),
        "limiter": RateLimiter(calls_per_minute),
        "timeout_seconds": timeout_seconds,
    }
    results: list[BatchResult] = []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(_run_batch, repo_root, plan, batch, **options) for batch in batches]
        for done, future in enumerate(as_completed(futures), start=1):
            results.append(future.result())
            if progress is not None:
                progress(done, len(batches), results[-1])
    results.sort(key=lambda item: item.batch_id)
    counts: dict[str, int] = {}
    for item in results:
        counts[item.status] = counts.get(item.status, 0) + 1
    report_path = repo_root / BACKFILL_ROOT / plan.plan_id / "report.json"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_bytes(
        canonical_json(
            {
                "schema_version": "1.0",
                "plan_id": plan.plan_id,
                "generated_at_utc": datetime.now(timezone.utc).isoformat(),
                "window": [plan.window_start, plan.window_end],
                "batch_count": len(plan.batches),
                "item_count": sum(len(batch.items) for batch in plan.batches),
                "requested": len(batches),
                "status_counts": dict(sorted(counts.items())),
                "silver_series": sum(item.series_count for item in results),
                "silver_rows": sum(item.row_count for item in results),
                "results": [asdict(item) for item in results],
            }
        )
    )
    return plan, report_path, tuple(results)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="BDDK Haftalık Bülten: tüm taraflar, Bronze + Parquet Silver")
    parser.add_argument(
        "--repo-root", type=repo_root_type, default=default_repo_root(__file__)
    )
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--calls-per-minute", type=int, default=12)
    parser.add_argument("--batch-size", type=int, default=10)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--plan-only", action="store_true")
    args = parser.parse_args(argv)
    try:
        plan = build_weekly_plan(args.repo_root, batch_size=args.batch_size)
        if args.plan_only:
            print(json.dumps({"plan_id": plan.plan_id, "batches": len(plan.batches),
                              "items": sum(len(b.items) for b in plan.batches)}, ensure_ascii=False))
            return 0

        def progress(done: int, total: int, result: BatchResult) -> None:
            print(f"{done}/{total} {result.status} {result.batch_id} {result.error}"[:240], flush=True)

        _, report_path, results = run_weekly_backfill(
            args.repo_root, plan=plan, workers=args.workers,
            calls_per_minute=args.calls_per_minute, limit=args.limit, progress=progress,
        )
    except (BackfillError, ValueError, OSError) as exc:
        print(f"HATA: {exc}")
        return 1
    statuses = {item.status for item in results}
    print(json.dumps({"report": str(report_path), "statuses": sorted(statuses)}, ensure_ascii=False))
    return 0 if statuses <= {"complete"} else 2


if __name__ == "__main__":
    raise SystemExit(main())
