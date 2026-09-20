"""The Source Acquisition tool: connects adapters to the public tool boundary.

Enables source series acquisition as a registered tool step (`step_kind == "tool"`),
returning structured `ToolResult` envelopes with size-bounded summaries (< 1 KB)
and capturing `AcquisitionResult` provenance for downstream orchestrator steps.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, model_validator

from ..contracts import ExecutionStatus, Frequency, ToolResult
from ..lakehouse import AcquisitionResult, SourceFetchRequest, acquire_series
from .boundary import ToolOutcome, call_tool

TOOL_NAME = "acquire_source_series"


class AcquireToolRequest(BaseModel):
    """Parameters accepted by the acquire_source_series tool."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    source_id: str
    dataset_id: str
    series_codes: tuple[str, ...]
    start_date: str
    end_date: str
    series_id: str | None = None
    unit: str = "unit"
    frequency: Frequency = Frequency.MONTHLY
    confirmed: bool = False
    extra_params: dict[str, str] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _validate_codes(self) -> "AcquireToolRequest":
        if not self.series_codes:
            raise ValueError("En az bir seri kodu (series_codes) belirtilmelidir")
        return self


@dataclass(frozen=True)
class AcquireCall:
    """The envelope the agent sees, plus the acquired artifact references."""

    result: ToolResult
    acquisition_result: AcquisitionResult | None = None


def _summary(result: AcquisitionResult) -> dict[str, object]:
    """Digest of acquisition result, strictly bounded under the 1 KB limit."""
    return {
        "dataset_id": result.silver_ref.dataset_id,
        "row_count": result.silver_ref.row_count,
        "quality_status": result.quality_report.status,
        "frequency": result.silver_ref.frequency.value,
        "ingest_id": result.bronze_ref.ingest_id,
        "raw_path": result.bronze_ref.raw_path,
        "silver_path": result.silver_ref.directory_relative_path,
    }


def run_acquire_source_series(
    request: AcquireToolRequest,
    *,
    repo_root: Path,
) -> AcquireCall:
    """Execute source series acquisition within the public tool envelope."""
    held: dict[str, object] = {}

    def handler() -> ToolOutcome:
        fetch_req = SourceFetchRequest(
            source_id=request.source_id,
            dataset_id=request.dataset_id,
            series_id=request.series_id,
            series_codes=request.series_codes,
            start_date=request.start_date,
            end_date=request.end_date,
            unit=request.unit,
            frequency=request.frequency,
            confirmed=request.confirmed,
            extra_params=request.extra_params,
        )
        res = acquire_series(repo_root=repo_root, request=fetch_req)
        held["acquisition"] = res
        return ToolOutcome(
            summary=_summary(res),
            sources=(request.source_id,),
        )

    result = call_tool(TOOL_NAME, handler)
    if result.status is ExecutionStatus.OK:
        return AcquireCall(
            result=result,
            acquisition_result=held.get("acquisition"),  # type: ignore[arg-type]
        )
    return AcquireCall(result=result)
