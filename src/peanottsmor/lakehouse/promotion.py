"""External Series Promotion: Onboard validated external web series into Lakehouse and Catalog (Phase D).

Guarantees:
- Enforces DecisionKind.CATALOG_WRITE approval discipline (requires confirmation).
- Constructs deterministic series IDs: web.<host_slug>.<name_slug>.
- Persists Bronze raw payload and ingestion manifest under data/raw/web and data/manifests/ingestion.
- Normalizes to Silver using shared materialize_observations producing observations.csv and quality.json.
- Verifies quality checks and structural schema drift baseline.
- Registers into catalog with source="web", TrustLevel.INFERRED, and aliases (name, fold(name)).
"""

from __future__ import annotations

import calendar
import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict

from ..catalog.resolve import fold
from ..contracts import (
    Frequency,
    MeasureType,
    Observation,
    QualityStatus,
    SeriesMeta,
    TrustLevel,
)
from ..contracts.approval import DecisionKind
from ..normalization import canonical_json, materialize_observations
from ..web.fetch import redact_url_for_storage
from .acquisition import AcquisitionResult
from .adapters.protocol import BronzeRef, QualityReport, SilverRef
from .approval import evaluate_approval
from .datasets import LakehouseError


def build_web_series_id(url: str, series_name: str) -> str:
    """Build a deterministic series ID conforming to web.<host_slug>.<name_slug>."""
    parsed = urlsplit(url)
    host = parsed.hostname or "external"
    host_slug = re.sub(r"[^a-zA-Z0-9]+", "_", host).strip("_").lower()
    name_clean = fold(series_name)
    name_slug = re.sub(r"[^a-zA-Z0-9]+", "_", name_clean).strip("_").lower()
    if not name_slug:
        name_slug = "series"
    return f"web.{host_slug}.{name_slug}"


class PromoteExternalSeriesRequest(BaseModel):
    """Parameters for promoting an external web series to the Lakehouse catalog."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    url: str
    series_name: str
    unit: str = "birim"
    measure_type: MeasureType = MeasureType.INDEX
    period_label: str = "dönem"
    value_label: str = "değer"
    confirmed: bool = False
    expected_content_hint: Literal["auto", "html", "text", "excel", "pdf", "image"] = "auto"
    raw_content: bytes | None = None
    observations: tuple[tuple[str, float | None, str], ...] = ()


class PromotionResult(BaseModel):
    """Result of external series promotion."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    series_id: str
    dataset_id: str
    series_name: str
    source: str
    trust_level: TrustLevel
    acquisition_result: AcquisitionResult
    series_meta: SeriesMeta


def promote_external_series(
    repo_root: Path,
    request: PromoteExternalSeriesRequest,
) -> PromotionResult:
    """Promote an external series into Bronze, Silver, and Catalog with approval gate."""
    repo_root = repo_root.resolve()
    series_id = build_web_series_id(request.url, request.series_name)

    # 1. Approval gate. What is being approved is not a fetch -- the bytes may
    #    already be local -- but a permanent catalog write: this series becomes
    #    something future questions can resolve to. The policy's own request is
    #    what the refusal carries, so the caller shows the user the decision the
    #    policy described rather than a sentence written here; and a policy that
    #    auto-allows is honoured instead of being overruled.
    if not request.confirmed:
        approval = evaluate_approval(
            DecisionKind.CATALOG_WRITE,
            impact_details={
                "series_id": series_id,
                "target_url": request.url,
                "series_name": request.series_name,
            },
        )
        if approval is not None:
            raise LakehouseError(
                "approval_required",
                f"{approval.title_tr}: {approval.summary_tr} "
                f"({series_id} / {request.series_name})",
            )

    # 2. Acquire raw content and observations
    if request.observations and request.raw_content is not None:
        observations_tuples = list(request.observations)
        raw_bytes = request.raw_content
        # Whatever the caller hands over, the address that lands in Bronze, in
        # the catalog row and in the evidence is the redacted one. A promoted
        # series is permanent, and an API key in its source column would be too.
        source_url = redact_url_for_storage(request.url)
    else:
        from ..analytics.recipes.external_monthly_series import (
            ExternalMonthlySeriesParams,
            fetch_confirmed_series,
        )

        params = ExternalMonthlySeriesParams(
            url=request.url,
            series_name=request.series_name,
            period_label=request.period_label,
            value_label=request.value_label,
            unit=request.unit,
            measure_type=request.measure_type.value if hasattr(request.measure_type, "value") else str(request.measure_type),
            expected_content_hint=request.expected_content_hint,
            confirmed=True,
        )
        confirmed = fetch_confirmed_series(params)
        raw_bytes = confirmed.fetched.content  # type: ignore[attr-defined]
        observations_tuples = confirmed.observations
        source_url = confirmed.source_url

    if not observations_tuples:
        raise LakehouseError("data_precondition_failed", "Terfi ettirilecek gözlem bulunamadı")

    # 3. Write Bronze layer
    raw_sha256 = hashlib.sha256(raw_bytes).hexdigest()
    ingest_id = f"web_{raw_sha256[:16]}"
    dataset_id = series_id.replace(".", "_")

    raw_dir = repo_root / "data" / "raw" / "web"
    raw_dir.mkdir(parents=True, exist_ok=True)
    raw_file = raw_dir / f"{ingest_id}.bin"
    raw_file.write_bytes(raw_bytes)

    manifest_dir = repo_root / "data" / "manifests" / "ingestion"
    manifest_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = manifest_dir / f"{ingest_id}.json"

    fetched_at = datetime.now(timezone.utc).isoformat()
    manifest_payload = {
        "ingest_id": ingest_id,
        "source": "web",
        "status": "complete",
        "fetched_at": fetched_at,
        "request": {"url": source_url},
        "response": {"sha256": raw_sha256, "size_bytes": len(raw_bytes)},
        "files": [
            {
                "path": raw_file.relative_to(repo_root).as_posix(),
                "role": "raw_response",
                "sha256": raw_sha256,
                "size_bytes": len(raw_bytes),
            }
        ],
    }
    manifest_path.write_bytes(canonical_json(manifest_payload))

    bronze_ref = BronzeRef(
        ingest_id=ingest_id,
        dataset_id=dataset_id,
        raw_sha256=raw_sha256,
        raw_path=raw_file.relative_to(repo_root).as_posix(),
        manifest_path=manifest_path.relative_to(repo_root).as_posix(),
        size_bytes=len(raw_bytes),
        fetched_at=fetched_at,
        request_url=source_url,
        series_id=series_id,
        series_code=series_id.split(".")[-1],
        unit=request.unit,
        frequency=Frequency.MONTHLY,
    )

    # 4. Normalize to Observation models
    obs_list: list[Observation] = []
    for period_str, val, s_ref in observations_tuples:
        # Determine period_start and period_end in ISO YYYY-MM-DD
        if len(period_str) == 7 and period_str[4] == "-":  # YYYY-MM
            y, m = int(period_str[:4]), int(period_str[5:7])
            p_start = f"{y:04d}-{m:02d}-01"
            p_end = f"{y:04d}-{m:02d}-{calendar.monthrange(y, m)[1]:02d}"
        elif len(period_str) == 10 and period_str[4] == "-" and period_str[7] == "-":
            p_end = period_str
            p_start = f"{period_str[:7]}-01"
        else:
            p_end = period_str
            p_start = period_str

        obs_list.append(
            Observation(
                series_id=series_id,
                source="web",
                period_start=p_start,
                period_end=p_end,
                frequency=Frequency.MONTHLY,
                value=float(val) if val is not None else None,
                unit=request.unit,
                snapshot_id=f"bronze:{raw_sha256}",
                source_ref=f"{ingest_id}:{s_ref}",
                quality_status=QualityStatus.OK,
            )
        )

    # 5. Materialize Silver layer using shared materialize_observations
    # Keyed by ingest, not by dataset: Silver directories are written once and
    # refuse different bytes, so a fixed per-series directory would make the
    # second promotion of an updated series impossible. Identical bytes produce
    # the same ingest id and so re-promotion of unchanged data is a no-op.
    silver_dir = repo_root / "data" / "normalized" / "web" / ingest_id
    manifest_metadata = {
        "series_id": series_id,
        "series_code": series_id.split(".")[-1],
        "unit": request.unit,
        "parser": "web.external_monthly_series@1",
        "bronze": {
            "ingest_id": ingest_id,
            "source": "web",
            "raw_path": bronze_ref.raw_path,
            "raw_sha256": bronze_ref.raw_sha256,
            "manifest_sha256": hashlib.sha256(manifest_path.read_bytes()).hexdigest(),
            "request_url": source_url,
        },
    }
    silver_snapshot = materialize_observations(
        repo_root,
        directory=silver_dir,
        ingest_id=ingest_id,
        observations=obs_list,
        frequency=Frequency.MONTHLY,
        manifest_metadata=manifest_metadata,
        quality_status="pass",
        checks=[
            "bronze_hash_matches_manifest",
            "parser_schema_and_dates",
            "unique_periods",
            "missing_values_kept_not_zero_filled",
        ],
    )

    # 6. Quality report, read back from the file the materialiser wrote. Asking
    #    for "pass" and then recording "pass" would make the gate a formality:
    #    duplicate periods, for instance, are detected during materialisation
    #    and downgrade the status there, and that verdict is the one that counts.
    written_quality = json.loads(
        (silver_dir / "quality.json").read_text(encoding="utf-8")
    )
    quality_status = str(written_quality.get("status") or "")
    if not quality_status:
        raise LakehouseError(
            "data_precondition_failed",
            f"{dataset_id} icin kalite raporu durum bildirmiyor",
        )

    silver_ref = SilverRef(
        dataset_id=dataset_id,
        directory_relative_path=silver_dir.relative_to(repo_root).as_posix(),
        observations_sha256=silver_snapshot.observations_sha256,
        row_count=silver_snapshot.row_count,
        frequency=Frequency.MONTHLY,
        quality_status=quality_status,
        bronze_ingest_id=ingest_id,
    )

    report = QualityReport(
        dataset_id=dataset_id,
        status=quality_status,
        total_observations=int(written_quality.get("row_count", len(obs_list))),
        missing_count=int(written_quality.get("missing_value_count", 0)),
        duplicate_count=int(written_quality.get("duplicate_period_count", 0)),
        suspect_count=0,
        checks=tuple(str(item) for item in written_quality.get("checks", ())),
    )
    if report.status not in {"pass", "ok"}:
        raise LakehouseError(
            "promotion_quality_failed",
            f"{series_id} kalite kapisindan gecemedi (durum {report.status!r}); "
            "kataloga terfi ettirilmedi",
        )
    acq_result = AcquisitionResult(
        bronze_ref=bronze_ref,
        silver_ref=silver_ref,
        quality_report=report,
    )

    # 7. Register acquired series into catalog CSVs (with baseline schema snapshot)
    from ..catalog.registration import (
        AcquiredSeriesRegistration,
        register_acquired_series,
    )

    series_meta = register_acquired_series(
        repo_root,
        acq_result,
        registration=AcquiredSeriesRegistration(
            series_id=series_id,
            source="web",
            official_series_code=series_id.split(".")[-1],
            series_name=request.series_name,
            target_frequency=Frequency.MONTHLY,
            unit=request.unit,
            stock_or_flow=request.measure_type,
            source_url=source_url,
            trust=TrustLevel.INFERRED,
            aliases=(request.series_name, fold(request.series_name)),
            notes=f"Promoted external series from {source_url}",
        ),
    )

    return PromotionResult(
        series_id=series_id,
        dataset_id=dataset_id,
        series_name=request.series_name,
        source="web",
        trust_level=TrustLevel.INFERRED,
        acquisition_result=acq_result,
        series_meta=series_meta,
    )
