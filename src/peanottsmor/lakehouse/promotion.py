"""Promote one explicitly extracted web series into a session's Bronze, Silver and catalog.

Goal.md §3: external data never enters the core lakehouse. Everything written
here lands under the active session's area (`catalog/session.py`) and is
removed with it.
"""

from __future__ import annotations

import calendar
from datetime import date, timedelta
import json
import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from ..catalog.registration import AcquiredSeriesRegistration, admit_session_series
from ..catalog.session import SessionError, SessionScope, require_session
from ..catalog.resolve import fold
from ..contracts import Frequency, MeasureType, Observation, QualityStatus, SeriesMeta
from ..ingestion.common import StoredResponse, write_raw_and_manifest
from ..normalization import SILVER_OBSERVATIONS, SilverSnapshot, materialize_observations
from ..validation.dataset import file_sha256
from ..web.fetch import redact_url_for_storage
from ..web.monthly_series import MonthlySeriesFetch
from .datasets import LakehouseError


@dataclass(frozen=True)
class ExternalSeriesPromotion:
    """Every durable reference produced by one successful admission."""

    series_id: str
    dataset_id: str
    bronze: StoredResponse
    silver: SilverSnapshot
    series_meta: SeriesMeta


def build_web_series_id(url: str, series_name: str) -> str:
    host = urlsplit(url).hostname or "external"
    host_slug = re.sub(r"[^a-z0-9]+", "_", host.lower()).strip("_") or "external"
    name_slug = "_".join(fold(series_name).split()) or "series"
    return f"web.{host_slug}.{name_slug[:80]}"


def _existing_bronze(
    data_root: Path, *, ingest_id: str, expected_sha256: str
) -> StoredResponse | None:
    raw_path = data_root / "raw" / "web" / "external" / ingest_id / "part-0001.bin"
    manifest_path = data_root / "manifests" / "ingestion" / f"{ingest_id}.json"
    if not raw_path.exists() and not manifest_path.exists():
        return None
    if not raw_path.is_file() or not manifest_path.is_file():
        raise LakehouseError("bronze_incomplete", "Web Bronze kaydı kısmi durumda")
    if file_sha256(raw_path) != expected_sha256:
        raise LakehouseError("bronze_hash_mismatch", "Web Bronze içeriği kaynak hash'iyle uyuşmuyor")
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise LakehouseError("bronze_manifest_missing", "Web Bronze manifesti okunamadı") from exc
    if (
        manifest.get("ingest_id") != ingest_id
        or (manifest.get("response") or {}).get("sha256") != expected_sha256
    ):
        raise LakehouseError("bronze_hash_mismatch", "Web Bronze manifest hash'i uyuşmuyor")
    return StoredResponse(
        ingest_id=ingest_id,
        raw_path=raw_path,
        manifest_path=manifest_path,
        sha256=expected_sha256,
        size_bytes=raw_path.stat().st_size,
    )


def _write_bronze(
    repo_root: Path, fetched, *, dataset_id: str, scope: SessionScope
) -> StoredResponse:
    ingest_id = f"web_{fetched.sha256[:16]}"
    existing = _existing_bronze(
        scope.data_root, ingest_id=ingest_id, expected_sha256=fetched.sha256
    )
    if existing is not None:
        return existing
    return write_raw_and_manifest(
        repo_root=repo_root,
        source="web",
        family="external",
        dataset_id=dataset_id,
        content=fetched.content,
        extension=".bin",
        request_record={
            "method": "GET",
            "url": redact_url_for_storage(fetched.final_url),
            "credentials_included_in_manifest": False,
        },
        response_record={
            "http_status": 200,
            "content_type": fetched.media_type,
            "final_url": redact_url_for_storage(fetched.final_url),
        },
        started_at=fetched.fetched_at,
        ingest_id=ingest_id,
        data_root=scope.data_root,
    )


_FREQUENCY = {
    "daily": Frequency.DAILY,
    "weekly": Frequency.WEEKLY,
    "monthly": Frequency.MONTHLY,
}
#: How a non-monthly external series may later be brought to a coarser grain
#: (`config/policy/frequency.v1.json` aliases). Declared from the measure type
#: the caller gave, never inferred from the numbers.
_AGGREGATION_BY_MEASURE = {
    MeasureType.STOCK: "last_observation",
    MeasureType.FLOW: "sum",
    MeasureType.RATE: "mean",
    MeasureType.RATIO: "mean",
    MeasureType.INDEX: "mean",
}


def _period_bounds(period: str, frequency: str) -> tuple[str, str]:
    """(period_start, period_end) of one extracted period."""

    if frequency == "monthly":
        year, month = (int(part) for part in period.split("-", 1))
        return (
            f"{year:04d}-{month:02d}-01",
            f"{year:04d}-{month:02d}-{calendar.monthrange(year, month)[1]:02d}",
        )
    end = date.fromisoformat(period)
    if frequency == "weekly":
        # A week is identified by its last day, as the source dates it.
        return (end - timedelta(days=6)).isoformat(), end.isoformat()
    return end.isoformat(), end.isoformat()


def _observations(fetch: MonthlySeriesFetch, *, series_id: str, ingest_id: str) -> list[Observation]:
    output: list[Observation] = []
    frequency = fetch.series.frequency
    for item in fetch.series.observations:
        period_start, period_end = _period_bounds(item.period, frequency)
        output.append(
            Observation(
                series_id=series_id,
                source="web",
                period_start=period_start,
                period_end=period_end,
                frequency=_FREQUENCY[frequency],
                value=item.value,
                unit=fetch.series.unit,
                snapshot_id=f"bronze:{fetch.fetched.sha256}",
                source_ref=f"{ingest_id}:{item.locator}",
                quality_status=QualityStatus.OK,
            )
        )
    return output


def promote_external_monthly_series(
    repo_root: Path, fetch: MonthlySeriesFetch
) -> ExternalSeriesPromotion:
    """Persist and admit one extraction into the active session; nothing is visible before the pointer swap."""

    repo_root = repo_root.resolve()
    try:
        scope = require_session(repo_root)
    except SessionError as exc:
        raise LakehouseError(exc.error_code, str(exc)) from exc
    series_id = build_web_series_id(fetch.series.source_url, fetch.series.series_name)
    dataset_id = series_id.replace(".", "_")
    bronze = _write_bronze(repo_root, fetch.fetched, dataset_id=dataset_id, scope=scope)
    silver_directory = scope.data_root / "normalized" / "web" / bronze.ingest_id
    silver = materialize_observations(
        repo_root,
        directory=silver_directory,
        ingest_id=bronze.ingest_id,
        observations=_observations(fetch, series_id=series_id, ingest_id=bronze.ingest_id),
        frequency=_FREQUENCY[fetch.series.frequency],
        manifest_metadata={
            "series_id": series_id,
            "unit": fetch.series.unit,
            "measure_type": fetch.series.measure_type.value,
            "parser": f"web.monthly_series:{fetch.series.extraction_method}",
            "bronze": {
                "ingest_id": bronze.ingest_id,
                "raw_path": bronze.raw_path.relative_to(repo_root).as_posix(),
                "raw_sha256": bronze.sha256,
                "manifest_sha256": file_sha256(bronze.manifest_path),
                "request_url": fetch.series.source_url,
            },
        },
        checks=[
            "bronze_hash_matches_manifest",
            "explicit_labels_bound",
            "unique_periods",
            "missing_values_kept_not_zero_filled",
        ],
    )
    quality = json.loads((silver.directory / "quality.json").read_text(encoding="utf-8"))
    if quality.get("status") not in {"pass", "ok"}:
        raise LakehouseError(
            "promotion_quality_failed", "Web serisi kalite kapısından geçemedi"
        )
    observations_relative = (silver.directory / SILVER_OBSERVATIONS).relative_to(repo_root).as_posix()
    meta = admit_session_series(
        repo_root,
        AcquiredSeriesRegistration(
            series_id=series_id,
            dataset_id=dataset_id,
            series_name=fetch.series.series_name,
            unit=fetch.series.unit,
            measure_type=fetch.series.measure_type,
            coverage_start=str(quality["first_period_end"])[:7],
            coverage_end=str(quality["last_period_end"])[:7],
            observations_relative_path=observations_relative,
            source_url=fetch.series.source_url,
            observations_sha256=silver.observations_sha256,
            aliases=(fetch.series.series_name,),
            frequency=_FREQUENCY[fetch.series.frequency],
            aggregation_rule=(
                "as_is_monthly"
                if fetch.series.frequency == "monthly"
                else _AGGREGATION_BY_MEASURE.get(fetch.series.measure_type, "last_observation")
            ),
        ),
    )
    return ExternalSeriesPromotion(
        series_id=series_id,
        dataset_id=dataset_id,
        bronze=bronze,
        silver=silver,
        series_meta=meta,
    )
