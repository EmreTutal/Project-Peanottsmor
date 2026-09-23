"""The `sql` tool: one policy-checked, DuckDB-executed SELECT over tables the
agent already holds -- never a file, a URL, or a table the model merely names.

`Goal_Uygulama_Plani.md` P02 item 3: the model supplies `inputs` (short refs
naming previously produced tables) and `query`; nothing here accepts a path,
a URL, or a second table function. `preserve_current_table` says whether the
result is meant to *replace* the working table (parent-preservation is then
the caller's job, the same rule `lakehouse.append` uses) or is a one-off
summary that must leave the current active table untouched -- both are
agent-layer decisions this tool only carries the flag for.
"""

from __future__ import annotations

from dataclasses import dataclass
from collections.abc import Mapping

from pydantic import BaseModel, ConfigDict, Field, model_validator
import pyarrow as pa

from ..contracts import ExecutionStatus, ToolResult
from ..lakehouse.sql import MAX_INPUT_REFS
from ..verification.sql import VerifiedSqlResult, verify_sql_execution
from .boundary import SUMMARY_BYTE_LIMIT, ToolOutcome, call_tool, summary_bytes
from .native_only import NATIVE_ONLY_ERROR, native_only_columns, native_only_warning

TOOL_NAME = "sql"

#: How many output rows travel into the model-facing summary as a preview.
#: The full result stays out of context; only shape and a taste of it do.
#: Kept small on purpose: `tools/boundary.py`'s 1 KB summary budget is shared
#: with `columns`, and a wide continuation table (several appended columns)
#: reaches that cap fast if the preview is any larger.
PREVIEW_ROWS = 3


class SqlToolRequest(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    inputs: tuple[str, ...] = Field(min_length=1, max_length=MAX_INPUT_REFS)
    query: str = Field(min_length=1)
    #: When true, the result is meant to become the new working table and
    #: must preserve every row/key/column the parent table already had
    #: (checked the same way `lakehouse.append` checks it). When false (the
    #: default), the result is a one-off summary/count and the active table
    #: is left exactly as it was.
    preserve_current_table: bool = False
    #: When true, the result becomes the new working table as a *subset* of
    #: it: some of its columns (the period key kept) and some of its rows,
    #: every value unchanged -- "drop the share column", "keep only March to
    #: June". Checked cell by cell against the parent, so a narrowed table is
    #: as verified as the one it came from.
    subset_current_table: bool = False

    @model_validator(mode="after")
    def _one_table_mode(self) -> "SqlToolRequest":
        if self.preserve_current_table and self.subset_current_table:
            raise ValueError(
                "preserve_current_table ve subset_current_table birlikte verilemez"
            )
        return self

    @property
    def publishes_table(self) -> bool:
        return self.preserve_current_table or self.subset_current_table


@dataclass(frozen=True)
class SqlCall:
    result: ToolResult
    verified: VerifiedSqlResult | None = None


def run_sql(
    request: SqlToolRequest,
    *,
    tables: dict[str, pa.Table],
    input_evidence: Mapping[str, Mapping[str, object] | None] | None = None,
) -> SqlCall:
    """Run one policy-checked query over exactly the named input tables."""

    held: dict[str, object] = {}

    def handler() -> ToolOutcome:
        missing = [ref for ref in request.inputs if ref not in tables]
        if missing:
            from ..lakehouse.sql import SqlPolicyError

            raise SqlPolicyError(
                "unknown_table_ref",
                f"Bilinmeyen tablo ref'i: {', '.join(missing)}.",
            )
        native_only = tuple(
            sorted(
                {
                    column
                    for ref in request.inputs
                    for column in native_only_columns(
                        (input_evidence or {}).get(ref)
                    )
                }
            )
        )
        if native_only:
            return ToolOutcome(
                status=ExecutionStatus.INVALID,
                error_code=NATIVE_ONLY_ERROR,
                summary={"native_only_columns": list(native_only)},
                warnings_tr=(native_only_warning(native_only),),
            )
        selected = {ref: tables[ref] for ref in request.inputs}
        verified = verify_sql_execution(selected, request.query)
        held["verified"] = verified

        # `input_refs`/`preserve_current_table` are not repeated here: both
        # are already the model's own request, not new information, and
        # every byte here competes with `columns`/`preview` for the same 1 KB
        # summary budget (`tools/boundary.py`).
        # The preview is the only part whose size the query controls, so it
        # shrinks (never the counts or columns) until the digest fits; how
        # many rows it shows is stated, so a short preview is not read as
        # the whole result. A wide result used to lose its entire summary.
        for shown in range(min(PREVIEW_ROWS, verified.execution.row_count), -1, -1):
            summary: dict[str, object] = {
                "row_count": verified.execution.row_count,
                "columns": list(verified.execution.columns),
                "preview": [dict(row) for row in verified.execution.rows[:shown]],
                "preview_rows_shown": shown,
                "elapsed_ms": round(verified.execution.elapsed_ms, 1),
            }
            try:
                if summary_bytes(summary) <= SUMMARY_BYTE_LIMIT:
                    break
            except (TypeError, ValueError):
                break
        return ToolOutcome(summary=summary, status=ExecutionStatus.OK)

    result = call_tool(TOOL_NAME, handler)
    if result.status is ExecutionStatus.OK:
        return SqlCall(result=result, verified=held.get("verified"))  # type: ignore[arg-type]
    return SqlCall(result=result)
