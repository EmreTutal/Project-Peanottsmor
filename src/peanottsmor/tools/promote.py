"""The External Series Promotion tool: exposes promotion to the public tool boundary.

Enables promotion of an external monthly series as a registered tool step (step_kind == "tool"),
returning structured ToolResult envelopes bounded under 1 KB and holding PromotionResult
provenance.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict

from ..contracts import ExecutionStatus, MeasureType, ToolResult
from ..lakehouse import (
    PromoteExternalSeriesRequest,
    PromotionResult,
    promote_external_series,
)
from .boundary import ToolOutcome, call_tool

TOOL_NAME = "promote_external_series"


class PromoteToolRequest(BaseModel):
    """Parameters accepted by the promote_external_series tool."""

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


@dataclass(frozen=True)
class PromoteCall:
    """The envelope the agent sees, plus the promotion result reference."""

    result: ToolResult
    promotion_result: PromotionResult | None = None


def _summary(res: PromotionResult) -> dict[str, object]:
    """Digest of promotion result strictly bounded under 1 KB."""
    return {
        "series_id": res.series_id,
        "dataset_id": res.dataset_id,
        "series_name": res.series_name,
        "source": res.source,
        "trust_level": res.trust_level.value,
        "row_count": res.acquisition_result.silver_ref.row_count,
        "quality_status": res.acquisition_result.quality_report.status,
        "raw_path": res.acquisition_result.bronze_ref.raw_path,
        "silver_path": res.acquisition_result.silver_ref.directory_relative_path,
    }


def run_promote_external_series(
    request: PromoteToolRequest,
    *,
    repo_root: Path,
) -> PromoteCall:
    """Execute external series promotion within the public tool envelope."""
    held: dict[str, object] = {}

    def handler() -> ToolOutcome:
        req = PromoteExternalSeriesRequest(
            url=request.url,
            series_name=request.series_name,
            unit=request.unit,
            measure_type=request.measure_type,
            period_label=request.period_label,
            value_label=request.value_label,
            confirmed=request.confirmed,
            expected_content_hint=request.expected_content_hint,
            raw_content=request.raw_content,
            observations=request.observations,
        )
        res = promote_external_series(repo_root=repo_root, request=req)
        held["promotion"] = res
        return ToolOutcome(
            summary=_summary(res),
            sources=("web",),
        )

    result = call_tool(TOOL_NAME, handler)
    if result.status is ExecutionStatus.OK:
        return PromoteCall(
            result=result,
            promotion_result=held.get("promotion"),  # type: ignore[arg-type]
        )
    return PromoteCall(result=result)
