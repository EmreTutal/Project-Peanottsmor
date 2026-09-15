"""`delta@1.0.0`: the change from one period to the next.

The simplest operator, and the one that fixes the naming. Q01 computes this
inline for two of its columns and publishes it as
`housing_credit_delta_try_million` and `housing_rate_delta_percentage_point` --
two hand-written names for one rule, with the percentage-point distinction
carried in a string a person remembered to type. Here the rule is named once and
the unit comes from `measures.py`.

The first row is `None`, not `0`. There is no earlier period to have changed
from, and a zero there reads as "no change" -- which is a claim about data that
does not exist.
"""

from __future__ import annotations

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
from .measures import delta_output

SCRIPT_REF = ScriptRef(script_id="delta", version="1.0.0")

#: Q01's rounding for the same quantity (`housing_credit_rate.py`), kept so the
#: operator and the recipe it generalises agree digit for digit.
PLACES = "0.01"

SUFFIX = "delta"


class DeltaParams(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    column: str = Field(min_length=1)


def apply_delta(params: BaseModel, table: DerivedTable) -> OperatorOutcome:
    if not isinstance(params, DeltaParams):
        raise TypeError("DeltaParams is required")

    source = require_column(table, params.column)
    name = derived_name(params.column, SUFFIX)
    require_free_name(table, name)
    unit, measure_type = delta_output(source)

    values: list[float | None] = []
    previous = None
    for row in table.rows:
        current = cell_decimal(row, params.column)
        if previous is None or current is None:
            # Either there is no earlier period, or one of the two months has no
            # observation. A difference needs both; the gap stays a gap.
            values.append(None)
        else:
            values.append(rounded(current - previous, PLACES))
        previous = current

    column = DerivedColumn(
        name=name,
        producer=SCRIPT_REF,
        inputs=(params.column,),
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
            arguments={"column": params.column},
        )
    )
