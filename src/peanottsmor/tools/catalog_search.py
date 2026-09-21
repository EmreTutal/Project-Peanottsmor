"""Bounded semantic search over the governed lakehouse catalogue."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from pydantic import BaseModel, ConfigDict, Field, model_validator

from ..contracts import CatalogStatus, ExecutionStatus, Frequency, ToolResult
from ..lakehouse.discovery import DiscoveryResult, discover_series
from .boundary import SUMMARY_BYTE_LIMIT, ToolOutcome, call_tool, summary_bytes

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


#: A resolver reason longer than this is a list of every tied series name --
#: the candidates themselves already carry those names.
_REASON_MAX_CHARS = 200
_SHORT_REASONS_TR = {
    "ambiguous": "Birden fazla kayıtlı seri eşit derecede uyuyor; ayrımı netleştiren bir sorgu gerekir.",
    "blocked": "Eşleşen seri şu an kullanılabilir durumda değil.",
    "none": "Sorguya uyan kayıtlı bir seri bulunamadı.",
}


def _summary(discovery: DiscoveryResult) -> dict[str, object]:
    """The model-facing digest, built to fit `SUMMARY_BYTE_LIMIT`.

    The boundary drops an oversized summary whole, and measured live an
    ambiguous search over the BDDK monthly backfill produced 1.9-2.5 KB: five
    long Turkish names plus a reason listing every tied series. The agent then
    saw no candidate at all. So candidates are added best-first only while the
    digest still fits, and any left out are counted in
    `omitted_candidate_count` -- never trimmed silently.
    """

    reason = discovery.reason_tr
    if reason and len(reason) > _REASON_MAX_CHARS:
        reason = _SHORT_REASONS_TR.get(discovery.verdict, reason[:_REASON_MAX_CHARS])
    summary: dict[str, object] = {
        "verdict": discovery.verdict,
        "candidate_count": len(discovery.candidates),
        "candidates": [],
        "requires_confirmation": discovery.requires_confirmation,
    }
    if reason:
        summary["reason_tr"] = reason

    shown: list[dict[str, object]] = []
    for item in discovery.candidates:
        candidate = {
            "series_id": item.series_id,
            "name": item.name_tr,
            "source": item.source,
            "frequency": item.frequency.value,
            "unit": item.unit,
            "measure_type": item.measure_type.value,
            "coverage": [item.coverage_start, item.coverage_end],
            "score": item.score,
        }
        trial = {
            **summary,
            "candidates": [*shown, candidate],
            "omitted_candidate_count": len(discovery.candidates) - len(shown) - 1,
        }
        if summary_bytes(trial) > SUMMARY_BYTE_LIMIT:
            break
        shown.append(candidate)
    summary["candidates"] = shown
    omitted = len(discovery.candidates) - len(shown)
    if omitted:
        summary["omitted_candidate_count"] = omitted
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
