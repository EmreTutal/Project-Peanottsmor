"""`deflate@1.0.0`: restate a nominal level in one period's prices.

The operator Q02 has been doing by hand, generalised. Q02 reads CPI off the
reviewed dataset itself (`load_housing_dataset`) and hard-codes
`housing_loans_total_try_million`; here the price column is an argument and it
must already be **in the table**.

That is the design decision worth stating. Letting `deflate` open the CPI file
would have been fewer moving parts and would have broken the one invariant this
package rests on: an operator reads no bytes from disk, so `snapshot_ids` is
complete at the moment the lakehouse hands the table over. A CPI read inside the
operator would put a series into a published number whose snapshot nothing
recorded. So the planner asks the lakehouse for the price series alongside the
one it is deflating, and this divides what it was given.

The base period is required, not defaulted. Q02 defaults it to the table's last
month and warns, because there the user may genuinely have named no month and an
answer is still wanted. An operator is named by a plan step, and a plan that did
not decide which prices to use has not decided what the number means.
"""

from __future__ import annotations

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
from .measures import deflate_output

SCRIPT_REF = ScriptRef(script_id="deflate", version="1.0.0")

#: Q02's rounding for the same quantity (`deflate_housing_credit.py`), so the
#: recipe and the operator that generalises it agree digit for digit.
PLACES = "0.01"


def suffix_for(base_period: str) -> str:
    return f"real_{base_period.replace('-', '_')}"


class DeflateParams(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    column: str = Field(min_length=1)
    price_column: str = Field(min_length=1)
    base_period: str = Field(min_length=1)


def apply_deflate(params: BaseModel, table: DerivedTable) -> OperatorOutcome:
    if not isinstance(params, DeflateParams):
        raise TypeError("DeflateParams is required")

    source = require_column(table, params.column)
    prices = require_column(table, params.price_column)
    name = derived_name(params.column, suffix_for(params.base_period))
    require_free_name(table, name)
    unit, measure_type = deflate_output(source, prices, params.base_period)

    base_rows = [
        row for row in table.rows if row.get(table.period_column) == params.base_period
    ]
    if not base_rows:
        covered = f"{table.periods[0]}..{table.periods[-1]}" if table.periods else "yok"
        raise OperatorError(
            BASE_PERIOD_OUT_OF_RANGE,
            f"{params.base_period!r} baz dönemi tabloda yok; kapsanan dönem: {covered}",
        )
    base_price = cell_decimal(base_rows[0], params.price_column)
    if base_price is None or base_price == 0:
        raise OperatorError(
            "data_precondition_failed",
            f"{params.price_column!r} kolonunun {params.base_period} değeri "
            f"{'boş' if base_price is None else 'sıfır'}; fiyat tabanı olamaz",
        )

    values: list[float | None] = []
    for row in table.rows:
        nominal = cell_decimal(row, params.column)
        price = cell_decimal(row, params.price_column)
        if nominal is None or price is None:
            # A month with no price cannot be deflated. Carrying the nominal
            # value through would put a nominal number in a column labelled
            # real, which is the one mistake this operator exists to avoid.
            values.append(None)
        elif price == 0:
            raise OperatorError(
                "data_precondition_failed",
                f"{params.price_column!r} kolonunun "
                f"{row.get(table.period_column)} değeri sıfır; bölünemez",
            )
        else:
            values.append(rounded(nominal * base_price / price, PLACES))

    column = DerivedColumn(
        name=name,
        producer=SCRIPT_REF,
        inputs=(params.column, params.price_column),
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
                "price_column": params.price_column,
                "base_period": params.base_period,
            },
        )
    )
