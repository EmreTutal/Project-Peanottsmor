"""Reviewed BDDK FinTürk (by province) -> Bronze -> Parquet Silver panel.

FinTürk is a panel: one row per (party, province, quarter). One `VeriGetir`
request returns every requested party for every province of one table and one
quarter, so the plan is simply table x quarter. Values are identified by the
response's `colModels` names (`ToplamNakdiKrediler`, ...), which are the item
codes of the reviewed inventory; column positions are never assumed.

Silver keeps the panel shape: one Parquet file per table covering every quarter,
`series_id = <item>.<party>` and the province in a typed `dim_city` column.
Parties overlap (SEKTÖR contains MEVDUAT ...), so no party is ever a sum of
others here. Nothing is admitted to the catalog.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import shutil
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict, dataclass
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Callable, Sequence
from urllib.parse import urlencode
from urllib.request import Request

from ..contracts import Frequency, Observation, QualityStatus, Source
from ..normalization.materialize import (
    MedallionError,
    canonical_json,
    materialize_observations,
    quarantine,
    read_bronze,
)
from ..normalization.parsers.common import ParseError, parse_number, quarter_bounds
from .bddk_monthly_backfill import CLASSIFICATION_PATH, BackfillError, _parties, _slug
from .common import (
    RateLimiter,
    StoredResponse,
    call_with_retries,
    default_repo_root,
    repo_root_type,
    write_raw_and_manifest,
)
from .http import HttpResponse, send

REPORT_URL = "https://www.bddk.org.tr/BultenFinturk/tr/Home/VeriGetir"
LANDING_URL = "https://www.bddk.org.tr/BultenFinturk/tr"
USER_AGENT = "Project-Peanottsmor/0.1 (+traceable-ingestion)"
BACKFILL_ROOT = Path("data") / "manifests" / "bddk_finturk_backfill"
SILVER_ROOT = Path("data") / "normalized" / "bddk" / "finturk_backfill"
PARSER_ID = "bddk.finturk_verigetir@1"
ALL_CITIES = "HEPSİ"
KEY_COLUMNS = ("EftKodu", "Yil", "Ay", "Sehir")


@dataclass(frozen=True)
class FinturkItem:
    inventory_id: str
    item_code: str
    item_name: str
    unit: str
    measure_type: str


@dataclass(frozen=True)
class FinturkTable:
    table_code: str
    table_name: str
    items: tuple[FinturkItem, ...]
    parties: tuple[tuple[str, str], ...]


@dataclass(frozen=True)
class FinturkPlan:
    plan_id: str
    quarters: tuple[str, ...]  # FinTürk spelling: "2021-3"
    classification_sha256: str
    tables: tuple[FinturkTable, ...]


@dataclass(frozen=True)
class TableResult:
    table_code: str
    status: str  # complete | quarantined | fetch_failed
    bronze_ingest_ids: tuple[str, ...]
    fetched_now: int
    series_count: int = 0
    row_count: int = 0
    silver_path: str = ""
    error: str = ""


def quarters(start: date, end: date) -> tuple[str, ...]:
    """Quarter-end months inside the window, spelled as FinTürk's `donem`."""

    result = []
    year, month = start.year, 3 * ((start.month - 1) // 3) + 3
    while (year, month) <= (end.year, end.month):
        result.append(f"{year}-{month}")
        month += 3
        if month > 12:
            year, month = year + 1, 3
    return tuple(result)


def build_finturk_plan(
    repo_root: Path,
    *,
    classification_path: Path = CLASSIFICATION_PATH,
    window_start: date = date(2021, 1, 1),
    window_end: date = date(2026, 6, 30),
) -> FinturkPlan:
    path = repo_root.resolve() / classification_path
    content = path.read_bytes()
    with path.open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    by_table: dict[str, list[dict[str, str]]] = {}
    for row in rows:
        if (
            row.get("source_family") != "finturk"
            or row.get("item_role") != "metric"
            or row.get("review_status") != "reviewed"
        ):
            continue
        if row.get("cumulation") not in {"none", ""}:
            raise BackfillError(
                f"{row['inventory_id']}: FinTürk decumulation is not defined ({row.get('cumulation')})"
            )
        by_table.setdefault(row["table_code"], []).append(row)
    if not by_table:
        raise BackfillError("Classification contains no reviewed FinTürk metrics")

    tables = []
    for code in sorted(by_table, key=int):
        members = sorted(by_table[code], key=lambda row: row["item_code"])
        parties = {_parties(row.get("supported_parties", ""), row["inventory_id"]) for row in members}
        if len(parties) != 1:
            raise BackfillError(f"FinTürk table {code}: items disagree on supported parties")
        tables.append(
            FinturkTable(
                table_code=code,
                table_name=members[0]["table_name"],
                items=tuple(
                    FinturkItem(
                        inventory_id=row["inventory_id"],
                        item_code=row["item_code"],
                        item_name=row["item_name"],
                        unit=row["unit"],
                        measure_type=row["measure_type"],
                    )
                    for row in members
                ),
                parties=parties.pop(),
            )
        )
    periods = quarters(window_start, window_end)
    digest = hashlib.sha256(
        canonical_json(
            {
                "classification_sha256": hashlib.sha256(content).hexdigest(),
                "quarters": list(periods),
                "tables": [asdict(table) for table in tables],
            }
        )
    ).hexdigest()
    return FinturkPlan(
        plan_id=f"bddk_finturk_{digest[:16]}",
        quarters=periods,
        classification_sha256=hashlib.sha256(content).hexdigest(),
        tables=tuple(tables),
    )


def request_fields(table: FinturkTable, quarter: str) -> list[tuple[str, str]]:
    return [
        ("tabloNo", table.table_code),
        ("donem", quarter),
        *((f"tarafList[{index}]", code) for index, (code, _) in enumerate(table.parties)),
        ("sehirList[0]", ALL_CITIES),
    ]


def request_ingest_id(table: FinturkTable, quarter: str) -> str:
    payload = canonical_json({"url": REPORT_URL, "fields": request_fields(table, quarter)})
    return "bddkf_" + hashlib.sha256(payload).hexdigest()[:24]


def _payload(content: bytes) -> dict:
    try:
        payload = json.loads(content)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ParseError("FinTürk yanıtı geçerli JSON değil") from exc
    if not isinstance(payload, dict) or payload.get("success") is not True:
        raise ParseError("FinTürk yanıtı başarısız")
    body = payload.get("Json")
    if not isinstance(body, dict) or not isinstance(body.get("colModels"), list):
        raise ParseError("FinTürk yanıtında colModels yok")
    rows = (body.get("data") or {}).get("rows")
    if not isinstance(rows, list) or not rows:
        raise ParseError("FinTürk yanıtında satır yok")
    return body


def parse_finturk_response(
    content: bytes,
    *,
    ingest_id: str,
    snapshot_id: str,
    table: FinturkTable,
    quarter: str,
) -> list[Observation]:
    """Observations for every (item, party, province) of one table-quarter."""

    body = _payload(content)
    names = [str((model or {}).get("name") or "") for model in body["colModels"]]
    position = {name: index for index, name in enumerate(names)}
    missing = [name for name in (*KEY_COLUMNS, *(item.item_code for item in table.items)) if name not in position]
    if missing:
        raise ParseError(f"FinTürk tablo {table.table_code}: sütun yok {missing}")
    parties = {code: _slug(label) for code, label in table.parties}
    want_year, want_month = (int(part) for part in quarter.split("-"))
    period_start, period_end = quarter_bounds(want_year, want_month)

    observations: list[Observation] = []
    for row_index, row in enumerate(body["data"]["rows"]):
        cells = row.get("cell") if isinstance(row, dict) else None
        if not isinstance(cells, list) or len(cells) != len(names):
            raise ParseError(f"{row_index}. satır colModels ile aynı uzunlukta değil")
        year, month = int(cells[position["Yil"]]), int(cells[position["Ay"]])
        if (year, month) != (want_year, want_month):
            raise ParseError(f"{row_index}. satır istenen dönemde değil: {year}-{month}")
        party = parties.get(str(cells[position["EftKodu"]]))
        if party is None:
            raise ParseError(f"İstenmeyen taraf: {cells[position['EftKodu']]!r}")
        city = str(cells[position["Sehir"]]).strip()
        if not city:
            raise ParseError(f"{row_index}. satırda il boş")
        for item in table.items:
            index = position[item.item_code]
            value = parse_number(cells[index])
            observations.append(
                Observation(
                    series_id=f"{item.inventory_id}.{party}",
                    source=Source.BDDK,
                    period_start=period_start,
                    period_end=period_end,
                    frequency=Frequency.QUARTERLY,
                    value=value,
                    reported_value=value,
                    unit=item.unit,
                    dimensions={"city": city, "party": party},
                    snapshot_id=snapshot_id,
                    source_ref=f"{ingest_id}:Json.data.rows[{row_index}].cell[{index}]",
                    quality_status=QualityStatus.OK if value is not None else QualityStatus.MISSING,
                )
            )
    return observations


def _stored(repo_root: Path, ingest_id: str) -> StoredResponse | None:
    try:
        bronze = read_bronze(repo_root, ingest_id)
    except MedallionError as exc:
        if exc.error_code != "bronze_manifest_missing":
            raise
        orphan = repo_root / "data" / "raw" / "bddk" / "finturk" / ingest_id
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
    table: FinturkTable,
    quarter: str,
    ingest_id: str,
    *,
    http_send: Callable[..., HttpResponse],
    limiter: RateLimiter | None,
    timeout_seconds: float,
) -> StoredResponse:
    fields = request_fields(table, quarter)
    started = datetime.now(timezone.utc)

    def fetch() -> HttpResponse:
        request = Request(
            REPORT_URL,
            data=urlencode(fields).encode("utf-8"),
            method="POST",
            headers={
                "User-Agent": USER_AGENT,
                "Accept": "application/json",
                "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
            },
        )
        response = http_send(request, timeout_seconds=timeout_seconds)
        _payload(response.content)  # an error page is not a Bronze
        return response

    response = call_with_retries(fetch, limiter=limiter)
    return write_raw_and_manifest(
        repo_root=repo_root,
        source="bddk",
        family="finturk",
        dataset_id="bddk_finturk_backfill",
        content=response.content,
        extension=".json",
        request_record={
            "method": "POST",
            "url": REPORT_URL,
            "landing_page_url": LANDING_URL,
            "parameters": [list(pair) for pair in fields],
            "credentials_included": False,
        },
        response_record={
            "http_status": response.status,
            "content_type": response.content_type,
            "final_url": response.final_url,
        },
        started_at=started,
        ingest_id=ingest_id,
    )


def _run_table(
    repo_root: Path, plan: FinturkPlan, table: FinturkTable, **options
) -> TableResult:
    stored: list[StoredResponse] = []
    fetched = 0
    try:
        for quarter in plan.quarters:
            ingest_id = request_ingest_id(table, quarter)
            bronze = _stored(repo_root, ingest_id)
            if bronze is None:
                bronze = _fetch(repo_root, table, quarter, ingest_id, **options)
                fetched += 1
            stored.append(bronze)
    except Exception as exc:
        return TableResult(
            table.table_code, "fetch_failed", tuple(item.ingest_id for item in stored), fetched,
            error=str(exc),
        )
    ids = tuple(item.ingest_id for item in stored)
    silver_id = "bddkf_t" + table.table_code + "_" + hashlib.sha256("\0".join(ids).encode()).hexdigest()[:16]
    try:
        observations: list[Observation] = []
        cities: dict[str, int] = {}
        for quarter, bronze in zip(plan.quarters, stored, strict=True):
            parsed = parse_finturk_response(
                bronze.raw_path.read_bytes(),
                ingest_id=bronze.ingest_id,
                snapshot_id=f"bronze:{bronze.sha256}",
                table=table,
                quarter=quarter,
            )
            cities[quarter] = len({item.dimensions["city"] for item in parsed})
            observations.extend(parsed)
        directory = repo_root / SILVER_ROOT / silver_id
        silver = materialize_observations(
            repo_root,
            directory=directory,
            ingest_id=silver_id,
            observations=observations,
            frequency=Frequency.QUARTERLY,
            dimension_columns=("city",),
            manifest_metadata={
                "layer": "silver",
                "source": "bddk",
                "family": "finturk",
                "parser": PARSER_ID,
                "table": {"code": table.table_code, "name": table.table_name},
                "items": [asdict(item) for item in table.items],
                "parties": [list(party) for party in table.parties],
                "quarters": list(plan.quarters),
                "bronze": [
                    {
                        "ingest_id": item.ingest_id,
                        "raw_path": item.raw_path.relative_to(repo_root).as_posix(),
                        "raw_sha256": item.sha256,
                    }
                    for item in stored
                ],
            },
            extra_quality={
                "series_count": len({item.series_id for item in observations}),
                "expected_quarters": len(plan.quarters),
                "cities_per_quarter": cities,
                "panel_key": ["series_id", "period_end", "dim_city"],
            },
            checks=[
                "bronze_hash_matches_manifest",
                "columns_bound_by_colmodels_name",
                "rows_in_requested_quarter",
                "parties_match_request",
                "unique_series_period_city",
                "missing_values_kept_not_zero_filled",
            ],
        )
    except (ParseError, MedallionError, ValueError) as exc:
        quarantine(
            repo_root, source="bddk", ingest_id=silver_id, stage="silver", error=exc,
            evidence={"table_code": table.table_code, "bronze_ingest_ids": list(ids)},
        )
        return TableResult(table.table_code, "quarantined", ids, fetched, error=str(exc))
    return TableResult(
        table.table_code, "complete", ids, fetched,
        series_count=len({item.series_id for item in observations}),
        row_count=silver.row_count,
        silver_path=directory.relative_to(repo_root).as_posix(),
    )


def run_finturk_backfill(
    repo_root: Path,
    *,
    plan: FinturkPlan | None = None,
    http_send: Callable[..., HttpResponse] = send,
    workers: int = 2,
    calls_per_minute: int = 24,
    timeout_seconds: float = 180,
    progress=None,
) -> tuple[FinturkPlan, Path, tuple[TableResult, ...]]:
    repo_root = repo_root.resolve()
    plan = plan or build_finturk_plan(repo_root)
    options = {
        "http_send": http_send,
        "limiter": RateLimiter(calls_per_minute),
        "timeout_seconds": timeout_seconds,
    }
    results: list[TableResult] = []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(_run_table, repo_root, plan, table, **options) for table in plan.tables]
        for done, future in enumerate(as_completed(futures), start=1):
            results.append(future.result())
            if progress is not None:
                progress(done, len(plan.tables), results[-1])
    results.sort(key=lambda item: int(item.table_code))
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
                "quarters": list(plan.quarters),
                "table_count": len(plan.tables),
                "request_count": len(plan.tables) * len(plan.quarters),
                "status_counts": dict(sorted(counts.items())),
                "fetched_now": sum(item.fetched_now for item in results),
                "silver_series": sum(item.series_count for item in results),
                "silver_rows": sum(item.row_count for item in results),
                "results": [asdict(item) for item in results],
            }
        )
    )
    return plan, report_path, tuple(results)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="BDDK FinTürk: tüm taraflar ve iller, Bronze + Parquet Silver")
    parser.add_argument(
        "--repo-root", type=repo_root_type, default=default_repo_root(__file__)
    )
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--calls-per-minute", type=int, default=24)
    parser.add_argument("--plan-only", action="store_true")
    args = parser.parse_args(argv)
    try:
        plan = build_finturk_plan(args.repo_root)
        if args.plan_only:
            print(json.dumps({"plan_id": plan.plan_id, "tables": len(plan.tables),
                              "quarters": len(plan.quarters),
                              "requests": len(plan.tables) * len(plan.quarters)}, ensure_ascii=False))
            return 0

        def progress(done: int, total: int, result: TableResult) -> None:
            print(f"{done}/{total} tablo {result.table_code} {result.status} {result.error}"[:240], flush=True)

        _, report_path, results = run_finturk_backfill(
            args.repo_root, plan=plan, workers=args.workers,
            calls_per_minute=args.calls_per_minute, progress=progress,
        )
    except (BackfillError, ValueError, OSError) as exc:
        print(f"HATA: {exc}")
        return 1
    statuses = {item.status for item in results}
    print(json.dumps({"report": str(report_path), "statuses": sorted(statuses)}, ensure_ascii=False))
    return 0 if statuses <= {"complete"} else 2


if __name__ == "__main__":
    raise SystemExit(main())
