"""The Lakehouse tool: the first public tool, and the first user of the envelope.

Section 5d settled what this takes and, more importantly, what it does not.
There is no expression language and no SQL from the model: the input is
`series_ids[]` plus a month window, because a query the model invented at run
time has no reference oracle and nothing downstream could recompute it. Column
selection comes from the ids, the period filter from the window, and anything
derived is a named operator in a later step.

What the tool adds over calling `build_series_table` directly is the boundary.
The library raises `LakehouseError` for every refusal it has -- unregistered id,
reviewer-rejected series, panel without an entity, months nobody published --
and the agent has to receive those as a `ToolResult` it can route on. That
translation is `tools/boundary.py`, already tested against synthetic handlers;
this is the first caller to put real refusals through it.

The table does not travel inside the result. `ToolResult.summary` is the only
part that enters model context, so it carries shape -- row count, window, units,
snapshots -- and the table itself goes back to the orchestrator in-process, the
same way `execute_recipe` hands back a `RecipePayload` that is held until
verification passes. Publishing it as an artifact needs a tool-facing writer;
`evidence/artifacts.py` is shaped for recipes today, so that is a separate step
and this tool reports no `artifact_ids` rather than pretending otherwise.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from ..contracts import ExecutionStatus, SeriesMeta, SeriesTable, ToolResult
from ..lakehouse import build_panel_table, build_series_table, reduce_panel_to_series
from .boundary import ToolOutcome, call_tool

TOOL_NAME = "lakehouse"

MONTH_PATTERN = r"^\d{4}-(0[1-9]|1[0-2])$"


class LakehouseToolRequest(BaseModel):
    """Everything this tool accepts. Notably not a query."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    series_ids: tuple[str, ...] = Field(min_length=1)
    start_month: str = Field(pattern=MONTH_PATTERN)
    end_month: str = Field(pattern=MONTH_PATTERN)

    #: Required for panel series and meaningless for the rest. A panel has no
    #: single row per period, so naming the entity is what makes the reduced
    #: table honest about whose numbers it holds.
    entity: str | None = None


@dataclass(frozen=True)
class LakehouseCall:
    """The envelope the agent sees, and the table the orchestrator holds."""

    result: ToolResult
    table: SeriesTable | None = None


def _summary(table: SeriesTable) -> dict[str, object]:
    """Shape, not content, and a size that does not grow with the request.

    Per-series detail is deliberately left out. A twelve-series table would put
    twelve ids, units and rules into a 1 KB budget and the boundary would drop
    the whole digest as oversized -- a legitimate request failing on the shape
    of its own summary. The ids are already in the caller's request and on the
    table; what the model cannot get elsewhere is how much came back.
    """

    units = sorted({column.unit for column in table.columns})
    grains = sorted({column.frequency.value for column in table.columns})
    return {
        "row_count": len(table.rows),
        "series_count": len(table.columns),
        "start_period": table.periods[0] if table.periods else None,
        "end_period": table.periods[-1] if table.periods else None,
        "units": units,
        "grain": grains[0] if len(grains) == 1 else grains,
        "snapshot_ids": list(table.snapshot_ids),
    }


def run_lakehouse(
    request: LakehouseToolRequest,
    *,
    catalog: tuple[SeriesMeta, ...],
    repo_root: Path,
) -> LakehouseCall:
    """Materialise a table for resolved series ids, or refuse inside the envelope."""

    held: dict[str, SeriesTable] = {}

    def handler() -> ToolOutcome:
        if request.entity is None:
            table = build_series_table(
                request.series_ids,
                catalog=catalog,
                repo_root=repo_root,
                start_period=request.start_month,
                end_period=request.end_month,
            )
        else:
            panel = build_panel_table(
                request.series_ids,
                catalog=catalog,
                repo_root=repo_root,
                start_period=request.start_month,
                end_period=request.end_month,
            )
            table = reduce_panel_to_series(panel, request.entity)
        held["table"] = table

        warnings: list[str] = []
        missing = sum(
            1
            for row in table.rows
            for column in table.columns
            if row.get(column.name) is None
        )
        if missing:
            # Section 3: a gap stays NULL and is never filled silently, so the
            # only remaining duty is to say it is there.
            warnings.append(
                f"Tabloda {missing} boş hücre var; eksik gözlem sıfıra çevrilmedi."
            )
        return ToolOutcome(summary=_summary(table), warnings_tr=warnings)

    result = call_tool(TOOL_NAME, handler)
    if result.status is ExecutionStatus.OK:
        return LakehouseCall(result=result, table=held.get("table"))
    return LakehouseCall(result=result)
