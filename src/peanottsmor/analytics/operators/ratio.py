"""`ratio@1.0.0`: what share one column is of another.

The operator section 5d put first in its example pipeline --
`ratio(mortgaged, total) -> delta(share)` -- and the first one that takes two
input columns. Both come from the table, so this stays as pure as the rest: the
planner asks the lakehouse for both series, and the operator divides what it was
handed.

`measures.py` carries the two rules that make the output safe to publish: the
columns must be the same kind of measure, and the same unit. The second is the
one that catches real mistakes, because a division always produces a number and
"yüzde" is always a plausible-looking label for it.

The output is a percentage, not a 0-to-1 share. Everything else this project
publishes is in percent -- Q01's `housing_credit_change_percent`, `pct_change`,
the rate series themselves -- and a 0.42 sitting in a column next to a 42.0 is
read wrong far more often than it is read carefully.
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
from .measures import ratio_output

SCRIPT_REF = ScriptRef(script_id="ratio", version="1.0.0")

PLACES = "0.0001"

_HUNDRED = Decimal("100")


def zero_denominator_warning(column: str, periods: int) -> str:
    return (
        f"{column!r} kolonunda {periods} dönemin değeri sıfır; "
        "pay tanımsız olduğu için bu dönemler boş bırakıldı."
    )


def suffix_for(denominator: str) -> str:
    """The denominator belongs in the name, not only in the arguments.

    Two shares of one column against different denominators are different
    quantities, and a header that hid which one this is would make
    `require_free_name` reject the second as a duplicate of the first.
    """

    return f"share_of_{denominator}"


class RatioParams(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    numerator: str = Field(min_length=1)
    denominator: str = Field(min_length=1)


def apply_ratio(params: BaseModel, table: DerivedTable) -> OperatorOutcome:
    if not isinstance(params, RatioParams):
        raise TypeError("RatioParams is required")

    numerator = require_column(table, params.numerator)
    denominator = require_column(table, params.denominator)
    name = derived_name(params.numerator, suffix_for(params.denominator))
    require_free_name(table, name)
    unit, measure_type = ratio_output(numerator, denominator)

    values: list[float | None] = []
    zero_periods = 0
    for row in table.rows:
        top = cell_decimal(row, params.numerator)
        bottom = cell_decimal(row, params.denominator)
        if top is None or bottom is None:
            values.append(None)
        elif bottom == 0:
            # Undefined, not infinite. Same reading as `pct_change` over a zero
            # base, and refusing the whole table over one such period would
            # discard a share that is correct in every other month.
            zero_periods += 1
            values.append(None)
        else:
            values.append(rounded(top / bottom * _HUNDRED, PLACES))

    column = DerivedColumn(
        name=name,
        producer=SCRIPT_REF,
        inputs=(params.numerator, params.denominator),
        unit=unit,
        measure_type=measure_type,
        frequency=numerator.frequency,
    )
    warnings = (
        (zero_denominator_warning(params.denominator, zero_periods),)
        if zero_periods
        else ()
    )
    return OperatorOutcome(
        table=append_derived_column(
            table,
            column=column,
            values=values,
            producer=SCRIPT_REF,
            arguments={
                "numerator": params.numerator,
                "denominator": params.denominator,
            },
        ),
        warnings_tr=warnings,
    )
