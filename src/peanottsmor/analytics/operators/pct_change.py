"""`pct_change@1.0.0`: the change from one period to the next, relatively.

Accepts levels only. A rate's relative change is refused in `measures.py` and
the reason is there; what belongs here is the other refusal this operator does
*not* make.

A zero previous value has no relative change -- the division is undefined, not
large. The cell becomes `None` and a warning says how many months that happened
in. Raising instead would throw away a table that is correct everywhere else
because one month happened to be zero, and the planner's only repair would be to
ask for a narrower window it has no way to know it needs.
"""

from __future__ import annotations

from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from ...contracts import DerivedColumn, DerivedTable, ScriptRef
from .base import (
    OperatorOutcome,
    append_derived_column,
    cell_decimal,
    derived_name,
    require_column,
    require_free_name,
    rounded,
)
from .measures import pct_change_output

SCRIPT_REF = ScriptRef(script_id="pct_change", version="1.0.0")

#: Q01's rounding for a percentage (`housing_credit_change_percent`).
PLACES = "0.0001"

SUFFIX = "pct_change"

_HUNDRED = Decimal("100")


def zero_base_warning(column: str, months: int) -> str:
    return (
        f"{column!r} kolonunda {months} ayın bir önceki değeri sıfır; "
        "yüzde değişim tanımsız olduğu için bu aylar boş bırakıldı."
    )


class PctChangeParams(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    column: str = Field(min_length=1)


def apply_pct_change(params: BaseModel, table: DerivedTable) -> OperatorOutcome:
    if not isinstance(params, PctChangeParams):
        raise TypeError("PctChangeParams is required")

    source = require_column(table, params.column)
    name = derived_name(params.column, SUFFIX)
    require_free_name(table, name)
    unit, measure_type = pct_change_output(source)

    values: list[float | None] = []
    zero_base_months = 0
    previous = None
    for row in table.rows:
        current = cell_decimal(row, params.column)
        if previous is None or current is None:
            values.append(None)
        elif previous == 0:
            zero_base_months += 1
            values.append(None)
        else:
            values.append(rounded((current - previous) / previous * _HUNDRED, PLACES))
        previous = current

    column = DerivedColumn(
        name=name,
        producer=SCRIPT_REF,
        inputs=(params.column,),
        unit=unit,
        measure_type=measure_type,
        frequency=source.frequency,
    )
    warnings = (
        (zero_base_warning(params.column, zero_base_months),)
        if zero_base_months
        else ()
    )
    return OperatorOutcome(
        table=append_derived_column(
            table,
            column=column,
            values=values,
            producer=SCRIPT_REF,
            arguments={"column": params.column},
        ),
        warnings_tr=warnings,
    )
