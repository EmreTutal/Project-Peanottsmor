"""`rebase_index@1.0.0`: express a level against one chosen period.

The only one of the three that takes a period, and therefore the only one that
can be asked for a period the table does not hold. That is a refusal, not a
fallback to the first row: Q02 already records what a silently defaulted
reference month costs -- it deflates against the wrong prices and the answer
looks fine -- and there the default is at least surfaced as a warning because
the user may genuinely not have named one. Here the base is a required argument,
so a base outside the window is a mistake with no honest default.

A base cell that is missing or zero is a different failure and gets a different
code. The period is in the table and the request was reasonable; the data behind
it cannot carry the operation. Nothing the planner asks differently fixes that,
so it is `data_precondition_failed` rather than a repairable refusal.
"""

from __future__ import annotations

from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from ...contracts import DerivedColumn, DerivedTable, ScriptRef
from .base import (
    BASE_PERIOD_OUT_OF_RANGE,
    OperatorError,
    OperatorOutcome,
    append_derived_column,
    cell_decimal,
    derived_name,
    require_column,
    require_free_name,
    rounded,
)
from .measures import rebase_index_output

SCRIPT_REF = ScriptRef(script_id="rebase_index", version="1.0.0")

PLACES = "0.0001"

_HUNDRED = Decimal("100")


def suffix_for(base_period: str) -> str:
    """The base belongs in the column name, not only in the unit.

    Two rebasings of one column differ in nothing else, and a header that hid
    the base would make `require_free_name` reject the second as a duplicate of
    the first.
    """

    return f"index_{base_period.replace('-', '_')}"


class RebaseIndexParams(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    column: str = Field(min_length=1)
    base_period: str = Field(min_length=1)


def apply_rebase_index(params: BaseModel, table: DerivedTable) -> OperatorOutcome:
    if not isinstance(params, RebaseIndexParams):
        raise TypeError("RebaseIndexParams is required")

    source = require_column(table, params.column)
    name = derived_name(params.column, suffix_for(params.base_period))
    require_free_name(table, name)
    unit, measure_type = rebase_index_output(source, params.base_period)

    base_rows = [
        row for row in table.rows if row.get(table.period_column) == params.base_period
    ]
    if not base_rows:
        covered = f"{table.periods[0]}..{table.periods[-1]}" if table.periods else "yok"
        raise OperatorError(
            BASE_PERIOD_OUT_OF_RANGE,
            f"{params.base_period!r} baz dönemi tabloda yok; kapsanan dönem: {covered}",
        )
    base_value = cell_decimal(base_rows[0], params.column)
    if base_value is None or base_value == 0:
        raise OperatorError(
            "data_precondition_failed",
            f"{params.column!r} kolonunun {params.base_period} değeri "
            f"{'boş' if base_value is None else 'sıfır'}; endeks tabanı olamaz",
        )

    values: list[float | None] = []
    for row in table.rows:
        current = cell_decimal(row, params.column)
        values.append(
            None
            if current is None
            else rounded(current / base_value * _HUNDRED, PLACES)
        )

    column = DerivedColumn(
        name=name,
        producer=SCRIPT_REF,
        inputs=(params.column,),
        params={"base_period": params.base_period},
        unit=unit,
        measure_type=measure_type,
        frequency=source.frequency,
    )
    return OperatorOutcome(
        table=append_derived_column(
            table,
            column=column,
            values=values,
            producer=SCRIPT_REF,
            arguments={
                "column": params.column,
                "base_period": params.base_period,
            },
        )
    )
