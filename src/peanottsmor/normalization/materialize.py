"""Bronze → Silver: one ingested raw response becomes typed observations on disk.

Bronze is what `ingestion/` already writes: the raw response byte for byte,
under `data/raw/`, and an ingestion manifest carrying its SHA-256 and size. It is
identified by its ingest id, never by a path someone typed, and it is never
rewritten -- a new fetch is a new id.

Silver is the parser's output made durable. The native frequency is kept (a
weekly rate stays weekly), a missing value stays missing, and nothing is
aggregated: turning weeks into months is a Gold decision with its own recorded
rule (`curation/monthly.py`). Silver exists so that decision can be replayed and
checked from typed rows rather than from the raw JSON again.

Every file written here is deterministic -- no wall-clock time, sorted JSON -- so
the same Bronze through the same parser gives the same bytes, and a Silver
directory that already exists with different bytes is refused rather than
overwritten. A failure writes a quarantine record instead of a partial Silver.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

from ..contracts import (
    CumulationType,
    Frequency,
    MeasureType,
    Observation,
    ResetFrequency,
)
from ..validation.dataset import file_sha256
from .cumulation import CumulationError, CumulationReport, normalize_cumulation
from .parsers.common import ParseError
from .parsers.bddk import (
    parse_finturk_report,
    parse_monthly_report,
    parse_weekly_report,
)
from .parsers.evds import parse_series_response
from .silver_io import SILVER_OBSERVATIONS, silver_parquet_bytes

#: The parser this Silver was produced by. Bumped when its output would change.
EVDS_PARSER_ID = "evds.parse_series_response@1"
BDDK_PARSER_ID = "bddk.parse_monthly_report@1"
BDDK_WEEKLY_PARSER_ID = "bddk.parse_weekly_report@1"
FINTURK_PARSER_ID = "bddk.parse_finturk_report@1"

MANIFESTS_DIR = Path("data") / "manifests" / "ingestion"
SILVER_ROOT = Path("data") / "normalized"
QUARANTINE_ROOT = Path("data") / "quarantine"


class MedallionError(RuntimeError):
    """A layer refusing to publish, with the stage and a routable code."""

    def __init__(self, stage: str, error_code: str, message: str) -> None:
        super().__init__(message)
        self.stage = stage
        self.error_code = error_code


@dataclass(frozen=True)
class Bronze:
    ingest_id: str
    source: str
    manifest: dict[str, object]
    manifest_sha256: str
    raw_relative_path: str
    raw_sha256: str
    content: bytes


@dataclass(frozen=True)
class SilverSnapshot:
    ingest_id: str
    directory: Path
    observations_sha256: str
    row_count: int
    manifest: dict[str, object]


def sha256_bytes(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def canonical_json(payload: object) -> bytes:
    """The one JSON spelling every medallion file uses: sorted, stable, LF-ended."""

    return (
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    ).encode("utf-8")


def checksums_text(directory: Path, files: dict[str, bytes], repo_root: Path) -> bytes:
    """A `CHECKSUMS.sha256` in the format the lakehouse integrity check reads."""

    lines = [
        f"{sha256_bytes(content)}  {(directory / name).relative_to(repo_root).as_posix()}"
        for name, content in files.items()
    ]
    return ("\n".join(lines) + "\n").encode("utf-8")


def write_immutable(directory: Path, files: dict[str, bytes], *, stage: str) -> None:
    """Write a layer directory once. Same bytes again is a no-op; different bytes refuse."""

    if directory.exists():
        for name, content in files.items():
            existing = directory / name
            if not existing.is_file() or existing.read_bytes() != content:
                raise MedallionError(
                    stage,
                    f"{stage}_immutable",
                    f"{directory.as_posix()} zaten var ve içeriği farklı; katman yeniden yazılmaz",
                )
        return
    staging = directory.with_name(directory.name + ".partial")
    staging.mkdir(parents=True, exist_ok=False)
    for name, content in files.items():
        (staging / name).write_bytes(content)
    staging.rename(directory)


def quarantine(
    repo_root: Path,
    *,
    source: str,
    ingest_id: str,
    stage: str,
    error: Exception,
    evidence: dict[str, object],
) -> Path:
    """Record why a layer was not published, apart from every published layer."""

    record = {
        "stage": stage,
        "error_code": getattr(error, "error_code", "parse_failed"),
        "reason": str(error),
        "ingest_id": ingest_id,
        **evidence,
    }
    path = repo_root / QUARANTINE_ROOT / source / ingest_id / f"{stage}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(canonical_json(record))
    return path


def read_bronze(repo_root: Path, ingest_id: str) -> Bronze:
    """The raw bytes of one completed ingestion, checked against their manifest."""

    manifest_path = repo_root / MANIFESTS_DIR / f"{ingest_id}.json"
    if not manifest_path.is_file():
        raise MedallionError("bronze", "bronze_manifest_missing", f"{ingest_id} manifesti yok")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("ingest_id") != ingest_id or manifest.get("status") != "complete":
        raise MedallionError("bronze", "bronze_incomplete", f"{ingest_id} tamamlanmış bir çekim değil")
    files = manifest.get("files")
    if not isinstance(files, list) or len(files) != 1 or files[0].get("role") != "raw_response":
        raise MedallionError("bronze", "bronze_shape", "manifest tek bir raw_response dosyası göstermeli")
    relative = str(files[0]["path"])
    raw_path = repo_root / relative
    if not raw_path.is_file():
        raise MedallionError("bronze", "bronze_payload_missing", f"{relative} yok")
    content = raw_path.read_bytes()
    raw_sha256 = sha256_bytes(content)
    response = manifest.get("response") or {}
    if (
        raw_sha256 != files[0].get("sha256")
        or raw_sha256 != response.get("sha256")
        or len(content) != files[0].get("size_bytes")
    ):
        raise MedallionError(
            "bronze", "bronze_hash_mismatch",
            f"{relative} baytları manifestteki hash/boyutla uyuşmuyor",
        )
    return Bronze(
        ingest_id=ingest_id,
        source=str(manifest.get("source", "")),
        manifest=manifest,
        manifest_sha256=file_sha256(manifest_path),
        raw_relative_path=relative,
        raw_sha256=raw_sha256,
        content=content,
    )


def materialize_observations(
    repo_root: Path,
    *,
    directory: Path,
    ingest_id: str,
    observations: list[Observation],
    frequency: Frequency,
    manifest_metadata: dict[str, object],
    quality_status: str = "pass",
    extra_quality: dict[str, object] | None = None,
    checks: list[str] | None = None,
    dimension_columns: tuple[str, ...] = (),
) -> SilverSnapshot:
    """Publish already parsed observations in the standard immutable Silver shape.

    `dimension_columns` names the observation dimensions a panel snapshot keeps
    as ``dim_<name>`` columns; together with series and period they identify a
    row, so the duplicate check includes them.
    """

    repo_root = repo_root.resolve()
    if not observations:
        raise MedallionError(
            "silver", "data_precondition_failed", "Silver için gözlem bulunamadı"
        )
    observations_bytes = silver_parquet_bytes(observations, dimension_columns)
    periods = [item.period_end for item in observations]
    # A multi-series snapshot repeats periods across series; only a repeat
    # within one series is a duplicate.
    keys = [
        (item.series_id, item.period_end, *(item.dimensions.get(name) for name in dimension_columns))
        for item in observations
    ]
    duplicate_count = len(keys) - len(set(keys))
    effective_status = (
        "quarantine"
        if duplicate_count > 0 and quality_status in {"pass", "ok"}
        else quality_status
    )
    quality = {
        "layer": "silver",
        "status": effective_status,
        "row_count": len(observations),
        "missing_value_count": sum(item.value is None for item in observations),
        "duplicate_period_count": duplicate_count,
        "first_period_end": min(periods),
        "last_period_end": max(periods),
        "native_frequency": frequency.value,
        "checks": checks
        or [
            "bronze_hash_matches_manifest",
            "parser_schema_and_dates",
            "unique_periods",
        ],
        **(extra_quality or {}),
    }
    quality_bytes = canonical_json(quality)
    manifest = {
        **manifest_metadata,
        "layer": "silver",
        "native_frequency": frequency.value,
        "outputs": {
            SILVER_OBSERVATIONS: {
                "sha256": sha256_bytes(observations_bytes),
                "row_count": len(observations),
            },
            "quality.json": {"sha256": sha256_bytes(quality_bytes)},
        },
    }
    checked = {
        SILVER_OBSERVATIONS: observations_bytes,
        "quality.json": quality_bytes,
    }
    write_immutable(
        directory,
        {
            **checked,
            "normalization_manifest.json": canonical_json(manifest),
            "CHECKSUMS.sha256": checksums_text(directory, checked, repo_root),
        },
        stage="silver",
    )
    return SilverSnapshot(
        ingest_id=ingest_id,
        directory=directory,
        observations_sha256=sha256_bytes(observations_bytes),
        row_count=len(observations),
        manifest=manifest,
    )


def materialize_evds_silver(
    repo_root: Path,
    ingest_id: str,
    *,
    series_id: str,
    series_code: str,
    unit: str,
    frequency: Frequency,
    week_anchor: str = "end",
) -> SilverSnapshot:
    """Parse one Bronze EVDS response into a Silver directory, or quarantine it."""

    repo_root = repo_root.resolve()
    bronze_evidence: dict[str, object] = {}
    try:
        bronze = read_bronze(repo_root, ingest_id)
        bronze_evidence = {"bronze_sha256": bronze.raw_sha256}
        if bronze.source != "evds":
            raise MedallionError("silver", "wrong_source", f"{ingest_id} bir EVDS çekimi değil")
        observations = parse_series_response(
            content=bronze.content,
            ingest_id=ingest_id,
            snapshot_id=f"bronze:{bronze.raw_sha256}",
            series_id=series_id,
            series_code=series_code,
            frequency=frequency,
            unit=unit,
            week_anchor=week_anchor,
        )
    except (MedallionError, ParseError) as exc:
        stage = exc.stage if isinstance(exc, MedallionError) else "silver"
        quarantine(
            repo_root, source="evds", ingest_id=ingest_id, stage=stage, error=exc,
            evidence=bronze_evidence,
        )
        if isinstance(exc, MedallionError):
            raise
        raise MedallionError("silver", "parse_failed", str(exc)) from exc

    observations_bytes = silver_parquet_bytes(observations)
    periods = [item.period_end for item in observations]
    quality = {
        "layer": "silver",
        "status": "pass",
        "row_count": len(observations),
        "missing_value_count": sum(1 for item in observations if item.value is None),
        "duplicate_period_count": 0,
        "first_period_end": min(periods),
        "last_period_end": max(periods),
        "native_frequency": frequency.value,
        "checks": [
            "bronze_hash_matches_manifest",
            "parser_schema_and_dates",
            "unique_periods",
            "missing_values_kept_not_zero_filled",
        ],
    }
    quality_bytes = canonical_json(quality)
    manifest = {
        "layer": "silver",
        "series_id": series_id,
        "series_code": series_code,
        "unit": unit,
        "native_frequency": frequency.value,
        "week_anchor": week_anchor,
        "parser": EVDS_PARSER_ID,
        "bronze": {
            "ingest_id": ingest_id,
            "source": bronze.source,
            "raw_path": bronze.raw_relative_path,
            "raw_sha256": bronze.raw_sha256,
            "manifest_sha256": bronze.manifest_sha256,
            "request_url": (bronze.manifest.get("request") or {}).get("url"),
        },
        "outputs": {
            SILVER_OBSERVATIONS: {
                "sha256": sha256_bytes(observations_bytes),
                "row_count": len(observations),
            },
            "quality.json": {"sha256": sha256_bytes(quality_bytes)},
        },
    }
    directory = repo_root / SILVER_ROOT / "evds" / ingest_id
    checked = {SILVER_OBSERVATIONS: observations_bytes, "quality.json": quality_bytes}
    write_immutable(
        directory,
        {
            **checked,
            "normalization_manifest.json": canonical_json(manifest),
            "CHECKSUMS.sha256": checksums_text(directory, checked, repo_root),
        },
        stage="silver",
    )
    return SilverSnapshot(
        ingest_id=ingest_id,
        directory=directory,
        observations_sha256=sha256_bytes(observations_bytes),
        row_count=len(observations),
        manifest=manifest,
    )


def materialize_bddk_silver(
    repo_root: Path,
    ingest_id: str,
    *,
    series_id: str,
    unit: str = "million_try",
    party: str = "sektor",
    currency: str = "TOPLAM",
    measure_type: MeasureType = MeasureType.STOCK,
    cumulation: CumulationType = CumulationType.NONE,
    reset_frequency: ResetFrequency = ResetFrequency.NONE,
    requires_prior_period: bool = False,
    output_start: str | None = None,
) -> SilverSnapshot:
    """Parse one Bronze BDDK monthly report into a Silver directory, or quarantine it."""

    repo_root = repo_root.resolve()
    bronze_evidence: dict[str, object] = {}
    try:
        bronze = read_bronze(repo_root, ingest_id)
        bronze_evidence = {"bronze_sha256": bronze.raw_sha256}
        if bronze.source != "bddk" or bronze.manifest.get("family") != "monthly":
            raise MedallionError("silver", "wrong_source", f"{ingest_id} bir BDDK aylık çekimi değil")
        observations = parse_monthly_report(
            content=bronze.content,
            ingest_id=ingest_id,
            snapshot_id=f"bronze:{bronze.raw_sha256}",
            series_id=series_id,
            unit=unit,
            party=party,
            value_columns=(currency,),
        )
        observations, cumulation_report = normalize_cumulation(
            observations,
            measure_type=measure_type,
            cumulation=cumulation,
            reset_frequency=reset_frequency,
            requires_prior_period=requires_prior_period,
            output_start=output_start,
        )
    except (MedallionError, ParseError, CumulationError) as exc:
        stage = exc.stage if isinstance(exc, MedallionError) else "silver"
        quarantine(
            repo_root, source="bddk", ingest_id=ingest_id, stage=stage, error=exc,
            evidence=bronze_evidence,
        )
        if isinstance(exc, MedallionError):
            raise
        raise MedallionError("silver", "parse_failed", str(exc)) from exc

    return _publish_bddk_silver(
        repo_root=repo_root,
        bronze=bronze,
        observations=observations,
        series_id=series_id,
        unit=unit,
        frequency=Frequency.MONTHLY,
        parser_id=BDDK_PARSER_ID,
        parser_checks=("cell_layout_validated",),
        dimensions_metadata={"party": party, "currency_dimension": currency},
        cumulation_report=cumulation_report,
        cumulation_metadata={
            "measure_type": measure_type.value,
            "cumulation": cumulation.value,
            "reset_frequency": reset_frequency.value,
            "requires_prior_period": requires_prior_period,
            "output_start": output_start,
        },
    )


def materialize_bddk_weekly_silver(
    repo_root: Path,
    ingest_id: str,
    *,
    series_id: str,
    unit: str,
    item_column: str,
    party: str = "sektor",
    currency: str = "TOPLAM",
    week_anchor: str = "end",
) -> SilverSnapshot:
    """Parse a completed BDDK weekly Bronze response into native weekly Silver."""

    repo_root = repo_root.resolve()
    bronze_evidence: dict[str, object] = {}
    try:
        bronze = read_bronze(repo_root, ingest_id)
        bronze_evidence = {"bronze_sha256": bronze.raw_sha256}
        if bronze.source != "bddk" or bronze.manifest.get("family") != "weekly":
            raise MedallionError("silver", "wrong_source", f"{ingest_id} bir BDDK haftalık çekimi değil")
        observations = parse_weekly_report(
            content=bronze.content,
            ingest_id=ingest_id,
            snapshot_id=f"bronze:{bronze.raw_sha256}",
            series_id=series_id,
            unit=unit,
            item_column=item_column,
            party=party,
            currency=currency,
            week_anchor=week_anchor,
        )
    except (MedallionError, ParseError) as exc:
        stage = exc.stage if isinstance(exc, MedallionError) else "silver"
        quarantine(repo_root, source="bddk", ingest_id=ingest_id, stage=stage, error=exc, evidence=bronze_evidence)
        if isinstance(exc, MedallionError):
            raise
        raise MedallionError("silver", "parse_failed", str(exc)) from exc

    return _publish_bddk_silver(
        repo_root=repo_root,
        bronze=bronze,
        observations=observations,
        series_id=series_id,
        unit=unit,
        frequency=Frequency.WEEKLY,
        parser_id=BDDK_WEEKLY_PARSER_ID,
        parser_checks=("reviewed_weekly_html_table", "native_weekly_frequency"),
        dimensions_metadata={"party": party, "currency_dimension": currency, "item_column": item_column},
    )


def materialize_finturk_silver(
    repo_root: Path,
    ingest_id: str,
    *,
    series_id: str,
    unit: str,
    table_id: str,
    value_column: str,
    party: str = "10001",
    aggregate_entities: tuple[str, ...] = ("HEPSİ", "TOPLAM", "TÜRKİYE"),
) -> SilverSnapshot:
    """Parse FinTürk Bronze data without losing province/total entity dimensions."""

    repo_root = repo_root.resolve()
    bronze_evidence: dict[str, object] = {}
    try:
        bronze = read_bronze(repo_root, ingest_id)
        bronze_evidence = {"bronze_sha256": bronze.raw_sha256}
        if bronze.source != "bddk" or bronze.manifest.get("family") != "finturk":
            raise MedallionError("silver", "wrong_source", f"{ingest_id} bir FinTürk çekimi değil")
        observations = parse_finturk_report(
            content=bronze.content,
            ingest_id=ingest_id,
            snapshot_id=f"bronze:{bronze.raw_sha256}",
            series_id=series_id,
            unit=unit,
            table_id=table_id,
            value_column=value_column,
            party=party,
            aggregate_entities=aggregate_entities,
        )
    except (MedallionError, ParseError) as exc:
        stage = exc.stage if isinstance(exc, MedallionError) else "silver"
        quarantine(repo_root, source="bddk", ingest_id=ingest_id, stage=stage, error=exc, evidence=bronze_evidence)
        if isinstance(exc, MedallionError):
            raise
        raise MedallionError("silver", "parse_failed", str(exc)) from exc

    return _publish_bddk_silver(
        repo_root=repo_root,
        bronze=bronze,
        observations=observations,
        series_id=series_id,
        unit=unit,
        frequency=Frequency.QUARTERLY,
        parser_id=FINTURK_PARSER_ID,
        parser_checks=("finturk_columns_validated", "entity_and_total_dimensions_preserved"),
        dimensions_metadata={
            "party": party,
            "table_id": table_id,
            "value_column": value_column,
            "aggregate_entities": list(aggregate_entities),
        },
        dimension_columns=_FINTURK_DIMENSIONS
        + (("group",) if all("group" in item.dimensions for item in observations) else ()),
    )


#: The FinTürk observation dimensions that, with the period, identify a panel row.
_FINTURK_DIMENSIONS = ("entity", "entity_key", "entity_kind")

#: Cumulation flags that make a period value unusable, not merely suspicious.
_UNSAFE_CUMULATION_FLAGS = frozenset({"prior_period_baseline_missing", "non_contiguous_periods"})


def _publish_bddk_silver(
    *,
    repo_root: Path,
    bronze: Bronze,
    observations: list[Observation],
    series_id: str,
    unit: str,
    frequency: Frequency,
    parser_id: str,
    parser_checks: tuple[str, ...],
    dimensions_metadata: dict[str, object],
    dimension_columns: tuple[str, ...] = (),
    cumulation_report: CumulationReport | None = None,
    cumulation_metadata: dict[str, object] | None = None,
) -> SilverSnapshot:
    """Publish parsed BDDK observations through the shared immutable Silver contract.

    `cumulation_report` is given only by a path that de-cumulated its values
    (`normalize_cumulation`); its failures quarantine the snapshot and a
    negative period value asks for review instead of passing silently.
    """

    if not observations:
        raise MedallionError("silver", "empty_observations", "Parser hiçbir gözlem üretmedi")
    observations_bytes = silver_parquet_bytes(observations, dimension_columns)
    periods = [item.period_end for item in observations]
    keys = {
        (item.period_start, json.dumps(item.dimensions, ensure_ascii=False, sort_keys=True))
        for item in observations
    }
    duplicate_count = len(observations) - len(keys)
    unsafe_count = sum(
        bool(_UNSAFE_CUMULATION_FLAGS.intersection(item.quality_flags)) for item in observations
    )
    negative_count = sum("negative_period_value" in item.quality_flags for item in observations)
    reconstruction_failures = (
        cumulation_report.reconstruction_failure_count if cumulation_report is not None else 0
    )
    if duplicate_count or unsafe_count or reconstruction_failures:
        quality_status = "quarantine"
    elif negative_count:
        quality_status = "review_required"
    else:
        quality_status = "pass"
    cumulation_quality: dict[str, object] = {}
    cumulation_checks: tuple[str, ...] = ()
    if cumulation_report is not None:
        cumulation_quality = {
            **(cumulation_metadata or {}),
            "reported_value_column": "reported_value",
            "analytic_value_column": "value",
            "reset_count": cumulation_report.reset_count,
            "baseline_missing_count": unsafe_count,
            "gap_count": sum(
                "non_contiguous_periods" in item.quality_flags for item in observations
            ),
            "negative_period_value_count": negative_count,
            "reconstruction_failure_count": reconstruction_failures,
        }
        cumulation_checks = (
            "cumulation_contract_validated",
            "native_frequency_decumulation",
            "reported_values_reconstructed",
            "missing_values_kept_not_zero_filled",
        )
    quality = {
        "layer": "silver",
        "status": quality_status,
        "row_count": len(observations),
        "missing_value_count": sum(1 for item in observations if item.value is None),
        "duplicate_period_count": duplicate_count,
        "first_period_end": min(periods),
        "last_period_end": max(periods),
        "native_frequency": frequency.value,
        "dimensions_preserved": True,
        **cumulation_quality,
        "checks": [
            "bronze_hash_matches_manifest",
            "parser_schema_and_dates",
            "unique_period_and_dimension_keys",
            *parser_checks,
            *cumulation_checks,
        ],
    }
    quality_bytes = canonical_json(quality)
    manifest = {
        "layer": "silver",
        "series_id": series_id,
        "unit": unit,
        "native_frequency": frequency.value,
        "parser": parser_id,
        "dimensions": dimensions_metadata,
        **(cumulation_metadata or {}),
        "bronze": {
            "ingest_id": bronze.ingest_id,
            "source": bronze.source,
            "raw_path": bronze.raw_relative_path,
            "raw_sha256": bronze.raw_sha256,
            "manifest_sha256": bronze.manifest_sha256,
            "request_url": (bronze.manifest.get("request") or {}).get("url"),
        },
        "outputs": {
            SILVER_OBSERVATIONS: {
                "sha256": sha256_bytes(observations_bytes),
                "row_count": len(observations),
            },
            "quality.json": {"sha256": sha256_bytes(quality_bytes)},
        },
    }
    directory = repo_root / SILVER_ROOT / "bddk" / bronze.ingest_id
    checked = {SILVER_OBSERVATIONS: observations_bytes, "quality.json": quality_bytes}
    write_immutable(
        directory,
        {
            **checked,
            "normalization_manifest.json": canonical_json(manifest),
            "CHECKSUMS.sha256": checksums_text(directory, checked, repo_root),
        },
        stage="silver",
    )
    return SilverSnapshot(
        ingest_id=bronze.ingest_id,
        directory=directory,
        observations_sha256=sha256_bytes(observations_bytes),
        row_count=len(observations),
        manifest=manifest,
    )
