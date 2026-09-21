"""Bounded semantic search over the governed lakehouse catalogue."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from pydantic import BaseModel, ConfigDict, Field, model_validator

from ..contracts import CatalogStatus, ExecutionStatus, Frequency, ToolResult
from ..lakehouse.discovery import DiscoveryResult, discover_series
from .boundary import ToolOutcome, call_tool

TOOL_NAME = "catalog_search"
MONTH_PATTERN = r"^\d{4}-(0[1-9]|1[0-2])$"


class CatalogSearchRequest(BaseModel):
    """A natural-language catalogue query with optional deterministic filters."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    query: str = Field(min_length=3, max_length=300)
    start_month: str | None = Field(default=None, pattern=MONTH_PATTERN)
    end_month: str | None = Field(default=None, pattern=MONTH_PATTERN)
    source: str | None = Field(default=None, min_length=1, max_length=30)
    frequency: Frequency | None = None
    top_k: int = Field(default=3, ge=1, le=5)

    @model_validator(mode="after")
    def _validate_period(self) -> "CatalogSearchRequest":
        if (self.start_month is None) != (self.end_month is None):
            raise ValueError("start_month ve end_month birlikte verilmelidir")
        if self.start_month is not None and self.start_month > self.end_month:
            raise ValueError("start_month end_month'dan sonra olamaz")
        return self


@dataclass(frozen=True)
class CatalogSearchCall:
    result: ToolResult
    discovery: DiscoveryResult | None = None


def _summary(discovery: DiscoveryResult) -> dict[str, object]:
    candidates = [
        {
            "series_id": item.series_id,
            "name": item.name_tr,
            "source": item.source,
            "frequency": item.frequency.value,
            "unit": item.unit,
            "measure_type": item.measure_type.value,
            "coverage": [item.coverage_start, item.coverage_end],
            "score": item.score,
        }
        for item in discovery.candidates
    ]
    summary: dict[str, object] = {
        "verdict": discovery.verdict,
        "candidate_count": len(candidates),
        "candidates": candidates,
        "requires_confirmation": discovery.requires_confirmation,
    }
    if discovery.reason_tr:
        summary["reason_tr"] = discovery.reason_tr
    return summary


def run_catalog_search(
    request: CatalogSearchRequest,
    *,
    repo_root: Path,
) -> CatalogSearchCall:
    """Search the current catalogue; no table or external request is produced."""

    held: dict[str, DiscoveryResult] = {}

    def handler() -> ToolOutcome:
        period = (
            (request.start_month, request.end_month)
            if request.start_month is not None and request.end_month is not None
            else None
        )
        discovery = discover_series(
            repo_root,
            request.query,
            period=period,
            source=request.source,
            frequency=request.frequency,
            status_filter=(CatalogStatus.READY,),
            top_k=request.top_k,
        )
        held["discovery"] = discovery
        status = (
            ExecutionStatus.OK
            if discovery.verdict == "exact"
            else ExecutionStatus.INCONCLUSIVE
        )
        return ToolOutcome(summary=_summary(discovery), status=status)

    result = call_tool(TOOL_NAME, handler)
    return CatalogSearchCall(result=result, discovery=held.get("discovery"))
