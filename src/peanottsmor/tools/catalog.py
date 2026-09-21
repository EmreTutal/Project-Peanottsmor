"""The `catalog` tool: bounded discovery over the registered series catalog.

`Goal_Uygulama_Plani.md` P02 item 1: the planner used to see the whole ready
catalog every turn (`agent/catalogue.py:ready_series_catalogue`). This wraps
the same registry with two bounded operations instead -- `search` (free-text,
capped) and `describe` (a named few, in full) -- so a question that only
needs two series does not have to carry every registered one through the
model's context on every turn. `ready_series_catalogue` itself is untouched;
nothing here changes what the full listing means, only how much of it a
single tool call returns.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from ..contracts import ExecutionStatus, SeriesMeta, ToolResult
from .boundary import ToolOutcome, call_tool
from .catalog_lookup import describe_catalog, search_catalog

TOOL_NAME = "catalog"

#: A search returning more than this has no legitimate single-turn use and
#: only grows what the model has to read before picking one.
MAX_SEARCH_RESULTS = 10
#: `describe` is for a few already-named ids, not a second way to list everything.
MAX_DESCRIBE_IDS = 10


class CatalogToolRequest(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    operation: Literal["search", "describe"]
    query: str | None = Field(default=None, min_length=2)
    limit: int = Field(default=MAX_SEARCH_RESULTS, ge=1, le=MAX_SEARCH_RESULTS)
    series_ids: tuple[str, ...] = Field(default=(), max_length=MAX_DESCRIBE_IDS)

    @model_validator(mode="after")
    def _validate_operation_fields(self) -> "CatalogToolRequest":
        if self.operation == "search" and not self.query:
            raise ValueError("search requires query")
        if self.operation == "describe" and not self.series_ids:
            raise ValueError("describe requires series_ids")
        return self


@dataclass(frozen=True)
class CatalogCall:
    result: ToolResult
    rows: tuple[dict[str, object], ...] = ()


def run_catalog(
    request: CatalogToolRequest, *, catalog: tuple[SeriesMeta, ...]
) -> CatalogCall:
    held: dict[str, object] = {}

    def handler() -> ToolOutcome:
        if request.operation == "search":
            rows = search_catalog(request.query or "", limit=request.limit, catalog=catalog)
        else:
            rows = describe_catalog(request.series_ids, catalog=catalog)
        held["rows"] = rows
        summary = {
            "operation": request.operation,
            "result_count": len(rows),
            "results": list(rows),
        }
        return ToolOutcome(summary=summary, status=ExecutionStatus.OK)

    result = call_tool(TOOL_NAME, handler)
    if result.status is ExecutionStatus.OK:
        return CatalogCall(result=result, rows=held.get("rows", ()))
    return CatalogCall(result=result)
