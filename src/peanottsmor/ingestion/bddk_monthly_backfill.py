"""Reviewed BDDK monthly inventory -> Bronze -> Silver -> catalog.

The source's comma-separated item ids are schema-era alternatives, not one
request value.  Each code is fetched independently until the requested period
is covered; Silver then merges periods by declared code priority.  Only rows
classified ``reviewed`` are eligible, and only complete, quality-passed Silver
series are admitted to the catalog.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import re
import tempfile
import threading
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict, dataclass
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Callable, Mapping, Sequence

from ..catalog import (
    AcquiredSeriesRegistration,
    admit_acquired_series_batch,
    backfill_aggregation_rule,
)
from ..contracts import CumulationType, Frequency, MeasureType, ResetFrequency, TrustLevel
from ..normalization.cumulation import normalize_cumulation
from ..normalization.materialize import (
    Bronze,
    MedallionError,
    SilverSnapshot,
    canonical_json,
    materialize_observations,
    read_bronze,
)
from ..normalization.parsers.bddk import parse_monthly_report
from ..normalization.silver_io import SILVER_OBSERVATIONS
from .bddk import DEFAULT_REPORT_URL, fetch_monthly_raw
from .common import StoredResponse, call_with_retries, default_repo_root, repo_root_type
from .http import HttpResponse, send


CLASSIFICATION_PATH = Path("data") / "catalog" / "bddk_source_classification.csv"
BACKFILL_ROOT = Path("data") / "manifests" / "bddk_monthly_backfill"
SILVER_ROOT = Path("data") / "normalized" / "bddk" / "monthly_backfill"


class BackfillError(RuntimeError):
    """The reviewed monthly backfill could not proceed safely."""


@dataclass(frozen=True)
class MonthlyBackfillItem:
    inventory_id: str
    table_name: str
    item_name: str
    item_codes: tuple[str, ...]
    unit: str
    measure_type: str
    cumulation: str
    reset_frequency: str
    requires_prior_period: bool
    source_url: str
    classification_revision: str
    parties: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class MonthlyBackfillPlan:
    plan_id: str
    scope_id: str
    fetch_start: str
    output_start: str
    output_end: str
    classification_sha256: str
    items: tuple[MonthlyBackfillItem, ...]


@dataclass(frozen=True)
class ItemResult:
    inventory_id: str
    status: str
    bronze_ingest_ids: tuple[str, ...]
    silver_series_ids: tuple[str, ...]
    registrations: tuple[AcquiredSeriesRegistration, ...]
    reason: str = ""


@dataclass(frozen=True)
class MonthlyBackfillResult:
    plan: MonthlyBackfillPlan
    report_path: Path
    item_results: tuple[ItemResult, ...]
    registered_series: int


def _sha256(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def _bool(value: str) -> bool:
    normalized = value.strip().casefold()
    if normalized in {"true", "1", "yes"}:
        return True
    if normalized in {"false", "0", "no", ""}:
        return False
    raise BackfillError(f"Invalid boolean in classification: {value!r}")


def _slug(value: str, *, fallback: str = "value") -> str:
    normalized = unicodedata.normalize("NFKD", value.replace("İ", "I").replace("ı", "i"))
    ascii_value = normalized.encode("ascii", "ignore").decode("ascii").casefold()
    return re.sub(r"[^a-z0-9]+", "_", ascii_value).strip("_") or fallback


def _parties(value: str, inventory_id: str) -> tuple[tuple[str, str], ...]:
    """`10001:Sektör|10002:Mevduat` -> ((code, label), ...), in source order.

    BDDK parties overlap (Sektör contains Mevduat, which contains Mevduat-Kamu;
    Kamu cuts across bank types), so each stays its own series and is never
    summed with another.
    """

    parties: list[tuple[str, str]] = []
    for part in value.split("|"):
        code, _, label = part.partition(":")
        if not code.strip():
            continue
        if not code.strip().isdigit() or not label.strip():
            raise BackfillError(f"{inventory_id}: invalid supported_parties entry {part!r}")
        parties.append((code.strip(), label.strip()))
    if not parties:
        raise BackfillError(f"{inventory_id}: reviewed item lists no supported parties")
    return tuple(parties)


def _month_sequence(start: str, end: str) -> tuple[str, ...]:
    try:
        year, month = map(int, start.split("-"))
        end_year, end_month = map(int, end.split("-"))
        date(year, month, 1)
        date(end_year, end_month, 1)
    except (TypeError, ValueError) as exc:
        raise BackfillError("Backfill periods must use YYYY-MM") from exc
    if (year, month) > (end_year, end_month):
        raise BackfillError("Backfill start is after end")
    result = []
    while (year, month) <= (end_year, end_month):
        result.append(f"{year:04d}-{month:02d}")
        month += 1
        if month == 13:
            year, month = year + 1, 1
    return tuple(result)


def build_monthly_backfill_plan(
    repo_root: Path,
    *,
    classification_path: Path = CLASSIFICATION_PATH,
    fetch_start: str = "2020-12",
    output_start: str = "2021-01",
    output_end: str = "2026-06",
    inventory_ids: set[str] | None = None,
) -> MonthlyBackfillPlan:
    """Select only reviewed monthly metrics and freeze a reproducible plan."""

    repo_root = repo_root.resolve()
    path = repo_root / classification_path
    content = path.read_bytes()
    with path.open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    items: list[MonthlyBackfillItem] = []
    for row in rows:
        if (
            row.get("source_family") != "monthly"
            or row.get("item_role") != "metric"
            or row.get("review_status") != "reviewed"
            or (inventory_ids is not None and row.get("inventory_id") not in inventory_ids)
        ):
            continue
        codes = tuple(part.strip() for part in row["item_code"].split(",") if part.strip())
        if not codes or any(not code.isdigit() for code in codes):
            raise BackfillError(f"Invalid BDDK code chain: {row.get('item_code')!r}")
        items.append(
            MonthlyBackfillItem(
                inventory_id=row["inventory_id"],
                table_name=row["table_name"],
                item_name=row["item_name"],
                item_codes=codes,
                unit=row["unit"],
                measure_type=row["measure_type"],
                cumulation=row["cumulation"],
                reset_frequency=row["reset_frequency"],
                requires_prior_period=_bool(row["requires_prior_period"]),
                source_url=row["source_url"],
                classification_revision=row["classification_revision"],
                parties=_parties(row.get("supported_parties", ""), row["inventory_id"]),
            )
        )
    items.sort(key=lambda item: item.inventory_id)
    if not items:
        raise BackfillError("Classification contains no reviewed monthly metrics")
    if inventory_ids is not None:
        missing_ids = sorted(inventory_ids - {item.inventory_id for item in items})
        if missing_ids:
            raise BackfillError(
                "Requested inventory ids are not reviewed monthly metrics: "
                + ", ".join(missing_ids)
            )
    _month_sequence(fetch_start, output_end)
    _month_sequence(output_start, output_end)
    scope_payload = canonical_json(
        {
            "classification_sha256": _sha256(content),
            "party_mode": "all_supported_parties",
            "currency": "TL",
            "fetch_start": fetch_start,
            "output_start": output_start,
            "output_end": output_end,
        }
    )
    scope_id = f"bddk_monthly_scope_{_sha256(scope_payload)[:16]}"
    digest_payload = canonical_json(
        {
            "scope_id": scope_id,
            "items": [asdict(item) for item in items],
        }
    )
    return MonthlyBackfillPlan(
        plan_id=f"bddk_monthly_{_sha256(digest_payload)[:16]}",
        scope_id=scope_id,
        fetch_start=fetch_start,
        output_start=output_start,
        output_end=output_end,
        classification_sha256=_sha256(content),
        items=tuple(items),
    )


def write_monthly_backfill_plan(repo_root: Path, plan: MonthlyBackfillPlan) -> Path:
    path = repo_root.resolve() / BACKFILL_ROOT / plan.plan_id / "plan.json"
    _replace(path, canonical_json(asdict(plan)))
    return path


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


def _response_periods(content: bytes) -> set[str]:
    try:
        payload = json.loads(content)
        rows = payload["Json"]["data"]["rows"]
    except (UnicodeDecodeError, json.JSONDecodeError, KeyError, TypeError) as exc:
        raise BackfillError("BDDK Bronze response schema is invalid") from exc
    periods = set()
    for row in rows:
        cells = row.get("cell") if isinstance(row, dict) else None
        if isinstance(cells, list) and len(cells) >= 3:
            periods.add(f"{int(cells[1]):04d}-{int(cells[2]):02d}")
    return periods


def _party_periods(content: bytes) -> dict[str, set[str]]:
    """Periods present per party label in one (multi-party) response."""

    try:
        rows = json.loads(content)["Json"]["data"]["rows"]
    except (UnicodeDecodeError, json.JSONDecodeError, KeyError, TypeError) as exc:
        raise BackfillError("BDDK Bronze response schema is invalid") from exc
    periods: dict[str, set[str]] = {}
    for row in rows:
        cells = row.get("cell") if isinstance(row, dict) else None
        if isinstance(cells, list) and len(cells) >= 3:
            label = _slug(str(cells[0]))
            periods.setdefault(label, set()).add(f"{int(cells[1]):04d}-{int(cells[2]):02d}")
    return periods


def _response_columns(content: bytes) -> tuple[str, ...]:
    payload = json.loads(content)
    body = payload.get("Json") if isinstance(payload, dict) else None
    names = body.get("colNames") if isinstance(body, dict) else None
    if not isinstance(names, list):
        raise BackfillError("BDDK response has no colNames")
    columns = tuple(
        str(name).strip()
        for index, name in enumerate(names)
        if index >= 3 and _slug(str(name)) != "sira"
    )
    if not columns:
        return ()
    duplicates = sorted({name for name in columns if columns.count(name) > 1})
    if duplicates:
        raise BackfillError("Ambiguous duplicate BDDK columns: " + ", ".join(duplicates))
    return columns


def _stored_response(repo_root: Path, ingest_id: str) -> StoredResponse | None:
    try:
        bronze = read_bronze(repo_root, ingest_id)
    except MedallionError as exc:
        if exc.error_code == "bronze_manifest_missing":
            return None
        raise
    raw_path = repo_root / bronze.raw_relative_path
    manifest_path = repo_root / "data/manifests/ingestion" / f"{ingest_id}.json"
    return StoredResponse(
        ingest_id=ingest_id,
        raw_path=raw_path,
        manifest_path=manifest_path,
        sha256=bronze.raw_sha256,
        size_bytes=len(bronze.content),
    )


class _RateLimiter:
    def __init__(self, calls_per_minute: int) -> None:
        if calls_per_minute < 1:
            raise ValueError("calls_per_minute must be positive")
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


def _fetch_item(
    repo_root: Path,
    plan: MonthlyBackfillPlan,
    item: MonthlyBackfillItem,
    *,
    timeout_seconds: float,
    http_send: Callable[..., HttpResponse],
    limiter: _RateLimiter | None,
) -> tuple[StoredResponse, ...]:
    required = set(_month_sequence(plan.output_start, plan.output_end))
    covered: dict[str, set[str]] = {}
    stored: list[StoredResponse] = []
    start_year, start_month = map(int, plan.fetch_start.split("-"))
    end_year, end_month = map(int, plan.output_end.split("-"))
    item_hash = item.inventory_id.rsplit(".", 1)[-1]
    for position, code in enumerate(item.item_codes):
        ingest_id = f"bddkm_{plan.scope_id[-8:]}_{item_hash[:8]}_{position}_{code}"
        existing = _stored_response(repo_root, ingest_id)
        if existing is None:
            existing = call_with_retries(
                lambda: fetch_monthly_raw(
                    repo_root=repo_root,
                    dataset_id=f"bddk_m_{item_hash[:12]}_{position}",
                    start_year=start_year,
                    start_month=start_month,
                    end_year=end_year,
                    end_month=end_month,
                    item_column=code,
                    timeout_seconds=timeout_seconds,
                    http_send=http_send,
                    allow_empty=True,
                    ingest_id=ingest_id,
                    parties=[party for party, _ in item.parties],
                ),
                limiter=limiter,
            )
        stored.append(existing)
        for label, periods in _party_periods(existing.raw_path.read_bytes()).items():
            covered.setdefault(label, set()).update(periods)
        # An older code era is only needed while some party still has a gap.
        if all(required <= covered.get(_slug(label), set()) for _, label in item.parties):
            break
    return tuple(stored)


def _merge_column(
    repo_root: Path,
    stored: Sequence[StoredResponse],
    *,
    column: str,
    series_id: str,
    unit: str,
    party_label: str,
) -> tuple[list, tuple[dict[str, str], ...]]:
    by_period = {}
    provenance = []
    for response in stored:
        bronze: Bronze = read_bronze(repo_root, response.ingest_id)
        columns = _response_columns(bronze.content)
        if column not in columns or _slug(party_label) not in _party_periods(bronze.content):
            continue
        observations = parse_monthly_report(
            content=bronze.content,
            ingest_id=response.ingest_id,
            snapshot_id=f"bronze:{bronze.raw_sha256}",
            series_id=series_id,
            unit=unit,
            value_columns=(column,),
            party=_slug(party_label),
            party_label=party_label,
        )
        for observation in observations:
            by_period.setdefault(observation.period_end[:7], observation)
        provenance.append(
            {
                "ingest_id": response.ingest_id,
                "raw_sha256": bronze.raw_sha256,
                "raw_path": bronze.raw_relative_path,
            }
        )
    return [by_period[period] for period in sorted(by_period)], tuple(provenance)


def _normalise_item(
    repo_root: Path,
    plan: MonthlyBackfillPlan,
    item: MonthlyBackfillItem,
    stored: Sequence[StoredResponse],
) -> ItemResult:
    columns: list[str] = []
    for response in stored:
        content = response.raw_path.read_bytes()
        if _response_periods(content):
            for column in _response_columns(content):
                if column not in columns:
                    columns.append(column)
    if not columns:
        return ItemResult(
            item.inventory_id,
            "insufficient_coverage",
            tuple(response.ingest_id for response in stored),
            (),
            (),
            "No observations in requested period",
        )

    expected = set(_month_sequence(plan.output_start, plan.output_end))
    registrations: list[AcquiredSeriesRegistration] = []
    series_ids: list[str] = []
    item_hash = item.inventory_id.rsplit(".", 1)[-1]
    used_slugs: set[str] = set()
    column_slugs: list[tuple[str, str]] = []
    for column in columns:
        column_slug = _slug(column)
        if column_slug in used_slugs:
            column_slug = f"{column_slug}_{_sha256(column.encode('utf-8'))[:6]}"
        used_slugs.add(column_slug)
        column_slugs.append((column, column_slug))
    for party_code, party_label in item.parties:
        party_slug = _slug(party_label)
        for column, column_slug in column_slugs:
            series_id = f"{item.inventory_id}.{party_slug}.{column_slug}"
            observations, provenance = _merge_column(
                repo_root,
                stored,
                column=column,
                series_id=series_id,
                unit=item.unit,
                party_label=party_label,
            )
            if not observations:
                continue
            normalized, report = normalize_cumulation(
                observations,
                measure_type=MeasureType(item.measure_type),
                cumulation=CumulationType(item.cumulation),
                reset_frequency=ResetFrequency(item.reset_frequency),
                requires_prior_period=item.requires_prior_period,
                output_start=plan.output_start,
            )
            actual = {observation.period_end[:7] for observation in normalized}
            missing_periods = sorted(expected - actual)
            unsafe_flags = {"prior_period_baseline_missing", "non_contiguous_periods"}
            unsafe = sum(
                bool(unsafe_flags.intersection(observation.quality_flags))
                for observation in normalized
            ) + report.reconstruction_failure_count
            quality_status = "pass" if not missing_periods and not unsafe else "insufficient_coverage"
            directory = repo_root / SILVER_ROOT / plan.scope_id / item_hash / party_slug / column_slug
            silver: SilverSnapshot = materialize_observations(
                repo_root,
                directory=directory,
                ingest_id=stored[0].ingest_id,
                observations=normalized,
                frequency=Frequency.MONTHLY,
                quality_status=quality_status,
                extra_quality={
                    "expected_start": plan.output_start,
                    "expected_end": plan.output_end,
                    "expected_period_count": len(expected),
                    "missing_periods": missing_periods,
                    "measure_type": item.measure_type,
                    "cumulation": item.cumulation,
                    "reset_frequency": item.reset_frequency,
                    "negative_period_value_count": report.negative_period_value_count,
                    "reconstruction_failure_count": report.reconstruction_failure_count,
                },
                checks=[
                    "bronze_hash_matches_manifest",
                    "reviewed_semantic_classification",
                    "unique_periods",
                    "requested_period_coverage",
                    "native_frequency_decumulation",
                    "reported_values_reconstructed",
                ],
                manifest_metadata={
                    "series_id": series_id,
                    "source_series_codes": list(item.item_codes),
                    "source_value_column": column,
                    "party": {"code": party_code, "label": party_label},
                    "classification_revision": item.classification_revision,
                    "bronze": list(provenance),
                },
            )
            series_ids.append(series_id)
            if quality_status == "pass":
                registrations.append(
                    AcquiredSeriesRegistration(
                        series_id=series_id,
                        dataset_id=f"bddk.monthly.{item_hash}.{party_slug}.{column_slug}",
                        source="bddk",
                        official_series_code=f"{','.join(item.item_codes)}?{column}@taraf={party_code}",
                        series_name=f"{item.table_name} - {item.item_name} - {party_label} - {column}",
                        unit=item.unit,
                        measure_type=MeasureType(item.measure_type),
                        cumulation=CumulationType(item.cumulation),
                        reset_frequency=ResetFrequency(item.reset_frequency),
                        requires_prior_period=item.requires_prior_period,
                        frequency=Frequency.MONTHLY,
                        coverage_start=plan.output_start,
                        coverage_end=plan.output_end,
                        observations_relative_path=(directory / SILVER_OBSERVATIONS).relative_to(repo_root).as_posix(),
                        source_url=item.source_url or DEFAULT_REPORT_URL,
                        observations_sha256=silver.observations_sha256,
                        aliases=(
                            f"{item.item_name} {party_label}",
                            f"{item.table_name} {item.item_name} {party_label}",
                        ),
                        trust=TrustLevel.AUTHORITATIVE,
                        aggregation_rule=backfill_aggregation_rule(
                            MeasureType(item.measure_type)
                        ),
                        notes=(
                            f"BDDK reviewed inventory {item.inventory_id}; "
                            f"classification {item.classification_revision}"
                        ),
                    )
                )
    status = "ready" if registrations and len(registrations) == len(series_ids) else "partial"
    return ItemResult(
        item.inventory_id,
        status,
        tuple(response.ingest_id for response in stored),
        tuple(series_ids),
        tuple(registrations),
        "" if status == "ready" else "One or more value columns lack complete coverage",
    )


def run_monthly_backfill(
    repo_root: Path,
    *,
    classification_path: Path = CLASSIFICATION_PATH,
    fetch_start: str = "2020-12",
    output_start: str = "2021-01",
    output_end: str = "2026-06",
    inventory_ids: set[str] | None = None,
    workers: int = 4,
    calls_per_minute: int = 24,
    timeout_seconds: float = 120,
    register_catalog: bool = True,
    http_send: Callable[..., HttpResponse] = send,
    progress: Callable[[int, int, ItemResult], None] | None = None,
) -> MonthlyBackfillResult:
    """Execute the reviewed monthly backfill; failures remain out of catalog."""

    if not 1 <= workers <= 8:
        raise ValueError("workers must be between 1 and 8")
    repo_root = repo_root.resolve()
    plan = build_monthly_backfill_plan(
        repo_root,
        classification_path=classification_path,
        fetch_start=fetch_start,
        output_start=output_start,
        output_end=output_end,
        inventory_ids=inventory_ids,
    )
    write_monthly_backfill_plan(repo_root, plan)
    limiter = None if http_send is not send else _RateLimiter(calls_per_minute)
    results: list[ItemResult] = []

    def process(item: MonthlyBackfillItem) -> ItemResult:
        try:
            stored = _fetch_item(
                repo_root,
                plan,
                item,
                timeout_seconds=timeout_seconds,
                http_send=http_send,
                limiter=limiter,
            )
            return _normalise_item(repo_root, plan, item, stored)
        except Exception as exc:
            return ItemResult(item.inventory_id, "failed", (), (), (), str(exc))

    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(process, item): item for item in plan.items}
        for future in as_completed(futures):
            item_result = future.result()
            results.append(item_result)
            if progress is not None:
                progress(len(results), len(plan.items), item_result)
    results.sort(key=lambda item: item.inventory_id)
    registrations = tuple(
        registration
        for result in results
        for registration in result.registrations
    )
    registered = 0
    if register_catalog and registrations:
        admit_acquired_series_batch(repo_root, registrations)
        registered = len(registrations)

    report = {
        "schema_version": "1.0",
        "plan_id": plan.plan_id,
        "scope_id": plan.scope_id,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "classification_sha256": plan.classification_sha256,
        "scope": {
            "fetch_start": plan.fetch_start,
            "output_start": plan.output_start,
            "output_end": plan.output_end,
            "reviewed_item_count": len(plan.items),
        },
        "status_counts": {
            status: sum(item.status == status for item in results)
            for status in sorted({item.status for item in results})
        },
        "silver_series_count": sum(len(item.silver_series_ids) for item in results),
        "catalog_eligible_series_count": len(registrations),
        "registered_series_count": registered,
        "items": [
            {
                "inventory_id": item.inventory_id,
                "status": item.status,
                "bronze_ingest_ids": list(item.bronze_ingest_ids),
                "silver_series_ids": list(item.silver_series_ids),
                "reason": item.reason,
            }
            for item in results
        ],
    }
    report_path = repo_root / BACKFILL_ROOT / plan.plan_id / "run.json"
    _replace(report_path, canonical_json(report))
    return MonthlyBackfillResult(plan, report_path, tuple(results), registered)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run reviewed BDDK monthly Bronze/Silver/catalog backfill")
    parser.add_argument(
        "--repo-root", type=repo_root_type, default=default_repo_root(__file__)
    )
    parser.add_argument("--classification", type=Path, default=CLASSIFICATION_PATH)
    parser.add_argument("--fetch-start", default="2020-12")
    parser.add_argument("--output-start", default="2021-01")
    parser.add_argument("--output-end", default="2026-06")
    parser.add_argument("--inventory-id", action="append")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--calls-per-minute", type=int, default=24)
    parser.add_argument("--timeout", type=float, default=120)
    parser.add_argument("--plan-only", action="store_true")
    parser.add_argument("--no-catalog", action="store_true")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        plan = build_monthly_backfill_plan(
            args.repo_root,
            classification_path=args.classification,
            fetch_start=args.fetch_start,
            output_start=args.output_start,
            output_end=args.output_end,
            inventory_ids=set(args.inventory_id) if args.inventory_id else None,
        )
        plan_path = write_monthly_backfill_plan(args.repo_root, plan)
        if args.plan_only:
            print(json.dumps({"plan_id": plan.plan_id, "items": len(plan.items), "path": str(plan_path)}, ensure_ascii=False))
            return 0
        result = run_monthly_backfill(
            args.repo_root,
            classification_path=args.classification,
            fetch_start=args.fetch_start,
            output_start=args.output_start,
            output_end=args.output_end,
            inventory_ids=set(args.inventory_id) if args.inventory_id else None,
            workers=args.workers,
            calls_per_minute=args.calls_per_minute,
            timeout_seconds=args.timeout,
            register_catalog=not args.no_catalog,
            progress=lambda completed, total, item: print(
                json.dumps(
                    {
                        "progress": f"{completed}/{total}",
                        "inventory_id": item.inventory_id,
                        "status": item.status,
                    },
                    ensure_ascii=False,
                ),
                flush=True,
            ) if completed == total or completed % 10 == 0 else None,
        )
    except Exception as exc:
        print(f"ERROR: {exc}")
        return 1
    print(json.dumps({
        "plan_id": result.plan.plan_id,
        "items": len(result.item_results),
        "registered_series": result.registered_series,
        "report_path": str(result.report_path),
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
