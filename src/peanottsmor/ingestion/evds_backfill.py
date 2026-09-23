"""EVDS dry-run plan -> Bronze -> Parquet Silver, resumable, one request at a time.

The plan (`evds_inventory.build_dry_run_plan`) already fixed which series are
asked for together and over which dates. This module executes it:

* **Bronze.** Each request has a deterministic ingest id derived from its series
  codes and dates, so a rerun finds the raw response it already stored and does
  not call EVDS again. A raw file without its manifest is an interrupted write,
  not a Bronze, and is removed before refetching.
* **Silver.** One Parquet snapshot per request, long format (`series_id` per
  row), native frequency kept, missing values kept missing. A response that does
  not parse is quarantined and the run continues with the next request.
* **Catalog.** Nothing is admitted. Every EVDS series is still ``needs_review``
  in the inventory; Silver makes the data available, review makes it citable.

Weekly observations are dated by EVDS to the last day of the week they cover
(`week_anchor="end"`, confirmed for TP.KTF12 in D02). The same anchor is applied
to every weekly group and recorded in each Silver manifest.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import shutil
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Mapping, Sequence

from ..contracts import Frequency
from ..normalization.materialize import (
    MedallionError,
    canonical_json,
    materialize_observations,
    quarantine,
    read_bronze,
)
from ..normalization.parsers.common import ParseError
from ..normalization.parsers.evds import SeriesSpec, parse_multi_series_response
from .common import StoredResponse, default_repo_root, repo_root_type
from .evds import DEFAULT_BASE_URL, fetch_series_raw
from .evds_inventory import DRY_RUN_ROOT, INVENTORY_PATH
from .http import HttpResponse, send

BACKFILL_ROOT = Path("data") / "manifests" / "evds_backfill"
SILVER_ROOT = Path("data") / "normalized" / "evds" / "backfill"
BRONZE_DATASET_ID = "evds_backfill"
PARSER_ID = "evds.parse_multi_series_response@1"
WEEK_ANCHOR = "end"

NATIVE_FREQUENCY: dict[str, Frequency] = {
    "daily": Frequency.DAILY,
    "business_daily": Frequency.DAILY,
    "weekly_friday": Frequency.WEEKLY,
    "weekly_wednesday": Frequency.WEEKLY,
    "monthly": Frequency.MONTHLY,
    "quarterly": Frequency.QUARTERLY,
    "yearly": Frequency.YEARLY,
}


class BackfillError(RuntimeError):
    """The backfill could not start safely."""


@dataclass(frozen=True)
class RequestResult:
    request_id: str
    ingest_id: str
    status: str  # complete | quality_flagged | quarantined | fetch_failed
    fetched: bool
    series_count: int
    row_count: int = 0
    silver_path: str = ""
    error: str = ""


@dataclass(frozen=True)
class BackfillResult:
    plan_id: str
    report_path: Path
    results: tuple[RequestResult, ...]

    @property
    def counts(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for item in self.results:
            counts[item.status] = counts.get(item.status, 0) + 1
        return dict(sorted(counts.items()))


def request_ingest_id(request: Mapping[str, object]) -> str:
    """Same series and dates -> same Bronze, across plans and reruns."""

    payload = canonical_json(
        {
            "series_codes": list(request["series_codes"]),  # type: ignore[arg-type]
            "start_date": request["start_date"],
            "end_date": request["end_date"],
        }
    )
    return "evdsb_" + hashlib.sha256(payload).hexdigest()[:24]


def _latest_plan(repo_root: Path) -> Path:
    plans = sorted(
        (repo_root / DRY_RUN_ROOT).glob("evds_dry_run_*.json"),
        key=lambda path: path.stat().st_mtime,
    )
    if not plans:
        raise BackfillError("EVDS dry-run planı yok; önce evds_inventory çalıştırın")
    return plans[-1]


def load_plan(repo_root: Path, plan_path: Path | None = None) -> dict[str, object]:
    """The plan, refused if the inventory changed after it was made."""

    path = plan_path or _latest_plan(repo_root)
    plan = json.loads(path.read_text(encoding="utf-8"))
    inventory = repo_root / INVENTORY_PATH
    current = hashlib.sha256(inventory.read_bytes()).hexdigest() if inventory.is_file() else None
    if current != (plan.get("parameters") or {}).get("inventory_sha256"):
        raise BackfillError("Plan güncel envantere ait değil; dry-run planını yeniden üretin")
    return plan


def _inventory(repo_root: Path) -> dict[str, dict[str, str]]:
    with (repo_root / INVENTORY_PATH).open(encoding="utf-8-sig", newline="") as handle:
        return {row["series_code"]: row for row in csv.DictReader(handle)}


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


def _stored(repo_root: Path, ingest_id: str) -> StoredResponse | None:
    """The completed Bronze for this id, or None after clearing a torn write."""

    try:
        bronze = read_bronze(repo_root, ingest_id)
    except MedallionError as exc:
        if exc.error_code != "bronze_manifest_missing":
            raise
        orphan = repo_root / "data" / "raw" / "evds" / ingest_id
        if orphan.exists():
            shutil.rmtree(orphan)
        return None
    return StoredResponse(
        ingest_id=ingest_id,
        raw_path=repo_root / bronze.raw_relative_path,
        manifest_path=repo_root / "data" / "manifests" / "ingestion" / f"{ingest_id}.json",
        sha256=bronze.raw_sha256,
        size_bytes=len(bronze.content),
    )


def _fetch(
    repo_root: Path,
    request: Mapping[str, object],
    ingest_id: str,
    *,
    api_key: str,
    base_url: str,
    timeout_seconds: float,
    http_send: Callable[..., HttpResponse],
    limiter: _RateLimiter | None,
    attempts: int = 3,
) -> StoredResponse:
    last_error: Exception | None = None
    for attempt in range(attempts):
        if limiter is not None:
            limiter.wait()
        try:
            return fetch_series_raw(
                repo_root=repo_root,
                dataset_id=BRONZE_DATASET_ID,
                series=list(request["series_codes"]),  # type: ignore[arg-type]
                start_date=str(request["start_date"]),
                end_date=str(request["end_date"]),
                api_key=api_key,
                base_url=base_url,
                timeout_seconds=timeout_seconds,
                http_send=http_send,
                ingest_id=ingest_id,
            )
        except FileExistsError:
            stored = _stored(repo_root, ingest_id)
            if stored is not None:
                return stored
            last_error = RuntimeError("yarım kalmış Bronze temizlendi")
        except Exception as exc:  # Network boundary; keep the last cause.
            last_error = exc
        if attempt + 1 < attempts:
            time.sleep(1.0 * (attempt + 1))
    raise RuntimeError(f"EVDS isteği başarısız: {last_error}") from last_error


def _silver(
    repo_root: Path,
    request: Mapping[str, object],
    bronze: StoredResponse,
    inventory: Mapping[str, Mapping[str, str]],
) -> tuple[str, int, str]:
    """Publish the request's Silver; return (status, row_count, relative path)."""

    ingest_id = bronze.ingest_id
    native = str(request["native_frequency"])
    frequency = NATIVE_FREQUENCY.get(native)
    codes = [str(code) for code in request["series_codes"]]  # type: ignore[union-attr]
    raw = bronze.raw_path.read_bytes()
    try:
        if frequency is None:
            raise ParseError(f"{native!r} frekansı için Silver kuralı yok")
        missing = [code for code in codes if code not in inventory]
        if missing:
            raise ParseError(f"Envanterde olmayan seri: {missing[0]}")
        observations = parse_multi_series_response(
            content=raw,
            ingest_id=ingest_id,
            snapshot_id=f"bronze:{bronze.sha256}",
            series=[
                SeriesSpec(
                    series_id=inventory[code]["inventory_id"],
                    series_code=code,
                    unit=inventory[code]["unit"],
                )
                for code in codes
            ],
            frequency=frequency,
            week_anchor=WEEK_ANCHOR,
        )
        # EVDS can return only the latest 1,000 daily dates for a longer
        # request. A parseable response is not necessarily a complete one.
        if native in {"daily", "business_daily"}:
            periods = {item.period_end for item in observations}
            requested_start = datetime.strptime(str(request["start_date"]), "%d-%m-%Y").date()
            earliest_expected = min(
                (
                    max(requested_start, datetime.fromisoformat(inventory[code]["coverage_start"]).date())
                    for code in codes
                    if inventory[code].get("coverage_start")
                ),
                default=requested_start,
            )
            if len(periods) >= 1000 and periods and min(periods) > earliest_expected.isoformat():
                raise ParseError(
                    "EVDS yanıtı 1.000 günlük tarihte kesilmiş; istenen erken dönem eksik. "
                    "Daha kısa tarih aralıklarıyla yeniden alınmalı"
                )
    except ParseError as exc:
        quarantine(
            repo_root,
            source="evds",
            ingest_id=ingest_id,
            stage="silver",
            error=exc,
            evidence={"bronze_sha256": bronze.sha256, "request_id": request["request_id"]},
        )
        return "quarantined", 0, str(exc)

    observed: dict[str, int] = {code: 0 for code in codes}
    for item in observations:
        if item.value is not None:
            observed[item.series_id.removeprefix("evds.")] += 1
    directory = repo_root / SILVER_ROOT / ingest_id
    silver = materialize_observations(
        repo_root,
        directory=directory,
        ingest_id=ingest_id,
        observations=observations,
        frequency=frequency,
        manifest_metadata={
            "layer": "silver",
            "source": "evds",
            "parser": PARSER_ID,
            "datagroup_code": request["datagroup_code"],
            "source_native_frequency": native,
            "week_anchor": WEEK_ANCHOR if frequency is Frequency.WEEKLY else None,
            "series_ids": [inventory[code]["inventory_id"] for code in codes],
            "requested_window": {"start": request["start_date"], "end": request["end_date"]},
            "bronze": {
                "ingest_id": ingest_id,
                "raw_path": bronze.raw_path.relative_to(repo_root).as_posix(),
                "raw_sha256": bronze.sha256,
            },
        },
        extra_quality={
            "series_count": len(codes),
            "series_without_values": sorted(code for code, count in observed.items() if not count),
            "series_without_unit": sorted(code for code in codes if not inventory[code]["unit"]),
            "periods_outside_requested_window_kept": True,
        },
        checks=[
            "bronze_hash_matches_manifest",
            "parser_schema_and_dates",
            "unique_periods_per_series",
            "missing_values_kept_not_zero_filled",
        ],
    )
    quality = json.loads((directory / "quality.json").read_text(encoding="utf-8"))
    status = "complete" if quality.get("status") in {"pass", "ok"} else "quality_flagged"
    return status, silver.row_count, directory.relative_to(repo_root).as_posix()


def _run_one(
    repo_root: Path,
    request: Mapping[str, object],
    inventory: Mapping[str, Mapping[str, str]],
    **fetch_options: object,
) -> RequestResult:
    ingest_id = request_ingest_id(request)
    base = {
        "request_id": str(request["request_id"]),
        "ingest_id": ingest_id,
        "series_count": len(request["series_codes"]),  # type: ignore[arg-type]
    }
    try:
        bronze = _stored(repo_root, ingest_id)
        fetched = bronze is None
        if bronze is None:
            bronze = _fetch(repo_root, request, ingest_id, **fetch_options)  # type: ignore[arg-type]
    except Exception as exc:
        return RequestResult(**base, status="fetch_failed", fetched=True, error=str(exc))
    try:
        status, rows, detail = _silver(repo_root, request, bronze, inventory)
    except MedallionError as exc:
        return RequestResult(**base, status="quarantined", fetched=fetched, error=str(exc))
    if status == "quarantined":
        return RequestResult(**base, status=status, fetched=fetched, error=detail)
    return RequestResult(
        **base, status=status, fetched=fetched, row_count=rows, silver_path=detail
    )


def run_backfill(
    repo_root: Path,
    *,
    plan_path: Path | None = None,
    api_key: str | None = None,
    base_url: str | None = None,
    workers: int = 4,
    calls_per_minute: int = 60,
    timeout_seconds: float = 120,
    limit: int | None = None,
    http_send: Callable[..., HttpResponse] = send,
    progress: Callable[[int, int, RequestResult], None] | None = None,
) -> BackfillResult:
    repo_root = repo_root.resolve()
    if not 1 <= workers <= 8:
        raise ValueError("worker sayısı 1..8 olmalı")
    plan = load_plan(repo_root, plan_path)
    requests = list(plan["requests"])  # type: ignore[arg-type]
    if limit is not None:
        requests = requests[:limit]
    inventory = _inventory(repo_root)
    key = api_key or os.environ.get("EVDS_API_KEY", "")
    options = {
        "api_key": key,
        "base_url": base_url or os.environ.get("EVDS_BASE_URL", DEFAULT_BASE_URL),
        "timeout_seconds": timeout_seconds,
        "http_send": http_send,
        "limiter": _RateLimiter(calls_per_minute),
    }

    results: list[RequestResult] = []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [
            pool.submit(_run_one, repo_root, request, inventory, **options)
            for request in requests
        ]
        for done, future in enumerate(as_completed(futures), start=1):
            result = future.result()
            results.append(result)
            if progress is not None:
                progress(done, len(requests), result)
    results.sort(key=lambda item: item.request_id)

    report_path = repo_root / BACKFILL_ROOT / str(plan["plan_id"]) / "report.json"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    outcome = BackfillResult(str(plan["plan_id"]), report_path, tuple(results))
    report = {
        "schema_version": "1.0",
        "plan_id": plan["plan_id"],
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "requested": len(requests),
        "plan_request_count": plan["request_count"],
        "status_counts": outcome.counts,
        "fetched_now": sum(item.fetched for item in results if item.status != "fetch_failed"),
        "silver_rows": sum(item.row_count for item in results),
        "results": [asdict(item) for item in results],
    }
    report_path.write_bytes(canonical_json(report))
    return outcome


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="EVDS dry-run planını Bronze ve Parquet Silver'a yükle (kaldığı yerden devam eder)"
    )
    parser.add_argument(
        "--repo-root", type=repo_root_type, default=default_repo_root(__file__)
    )
    parser.add_argument("--plan", type=Path)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--calls-per-minute", type=int, default=60)
    parser.add_argument("--timeout", type=float, default=120)
    parser.add_argument("--limit", type=int, help="Yalnız ilk N isteği çalıştır (deneme için)")
    args = parser.parse_args(argv)

    def progress(done: int, total: int, result: RequestResult) -> None:
        if done % 25 == 0 or done == total or result.status not in {"complete"}:
            print(f"{done}/{total} {result.status} {result.request_id} {result.error}"[:240], flush=True)

    try:
        outcome = run_backfill(
            args.repo_root,
            plan_path=args.plan,
            workers=args.workers,
            calls_per_minute=args.calls_per_minute,
            timeout_seconds=args.timeout,
            limit=args.limit,
            progress=progress,
        )
    except (BackfillError, ValueError, OSError) as exc:
        print(f"HATA: {exc}")
        return 1
    print(
        json.dumps(
            {"plan_id": outcome.plan_id, "status_counts": outcome.counts, "report": str(outcome.report_path)},
            ensure_ascii=False,
        )
    )
    return 0 if set(outcome.counts) <= {"complete", "quality_flagged"} else 2


if __name__ == "__main__":
    raise SystemExit(main())
