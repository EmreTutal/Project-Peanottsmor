"""Faz 4.5: one append invariant is shared by generic and finance recipes."""

from __future__ import annotations

import inspect

import pytest

from peanottsmor.analytics.primitives import AppendSeriesError, append_columns_by_key
from peanottsmor.domains.finance.housing_price_index import append_housing_price_index
from peanottsmor.domains.finance.mortgaged_sales_share import append_mortgaged_sales_share


def test_append_primitive_preserves_parent_bytes_and_order() -> None:
    parent = ({"month_start": "2024-01", "value": "10"},)
    output = append_columns_by_key(
        parent,
        keys=("2024-01",),
        values_by_key={"2024-01": {"extra": 3.5}},
        added_columns=("extra",),
    )
    assert output == [{"month_start": "2024-01", "value": "10", "extra": 3.5}]
    assert parent == ({"month_start": "2024-01", "value": "10"},)


@pytest.mark.parametrize(
    ("parent", "values", "reason"),
    [
        (({"month_start": "2024-01", "extra": 1},), {"2024-01": {"extra": 2}}, "column_exists"),
        (({"month_start": "2024-01"},), {}, "value_missing"),
    ],
)
def test_append_primitive_refuses_overwrite_and_gaps(parent, values, reason) -> None:
    with pytest.raises(AppendSeriesError) as caught:
        append_columns_by_key(
            parent,
            keys=("2024-01",),
            values_by_key=values,
            added_columns=("extra",),
        )
    assert caught.value.reason == reason


def test_kfe_and_q21_call_the_shared_append_primitive() -> None:
    for recipe in (append_housing_price_index, append_mortgaged_sales_share):
        assert "append_columns_by_key(" in inspect.getsource(recipe)
