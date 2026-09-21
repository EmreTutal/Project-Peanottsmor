"""A cumulative series stored as published converts by differencing, then summing.

`curation.frequency.decumulate_cumulative_series` turns a year-to-date
publication back into monthly flows; `lakehouse.frequency_rule_applied` now
uses it when the policy resolves a difference method, so such a series can be
read at a coarser grain. A flow that cannot be known is refused, never guessed.
"""

from __future__ import annotations

import calendar
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import pytest

from peanottsmor.contracts.common import CumulationType, Frequency, MeasureType
from peanottsmor.lakehouse.datasets import DatasetRows, LakehouseError
from peanottsmor.lakehouse.frequency_rule import frequency_rule_applied
from peanottsmor.policy.frequency import load_frequency_policy

ROOT = Path(__file__).resolve().parents[1]


class _Snapshot(SimpleNamespace):
    def model_copy(self, *, update: dict[str, object]) -> "_Snapshot":
        return _Snapshot(**{**vars(self), **update})


def _month_end(period: str) -> str:
    year, month = int(period[:4]), int(period[5:7])
    return f"{period}-{calendar.monthrange(year, month)[1]:02d}"


def _dataset(points: dict[str, str], *, stamp: str | None = None) -> DatasetRows:
    periods = tuple(_month_end(period) for period in sorted(points))
    rows = tuple(
        {"v": points[period], **({"transformation_rule": stamp} if stamp else {})}
        for period in sorted(points)
    )
    return DatasetRows(
        snapshot=_Snapshot(period_grain=Frequency.MONTHLY), rows=rows, periods=periods, columns=("v",)
    )


def _series(rule: str = "ytd_difference") -> SimpleNamespace:
    return SimpleNamespace(
        series_id="test.ytd_flow",
        source_column="v",
        meta=SimpleNamespace(
            measure_type=MeasureType.FLOW,
            cumulation=CumulationType.YEAR_TO_DATE,
            aggregation_rule=rule,
        ),
        snapshot=SimpleNamespace(period_grain=Frequency.MONTHLY),
    )


def _convert(dataset: DatasetRows, start: str, end: str, series=None) -> list[Decimal]:
    converted = frequency_rule_applied(
        dataset,
        series=series or _series(),
        target=Frequency.QUARTERLY,
        policy=load_frequency_policy(ROOT),
        window_start=start,
        window_end=end,
    )
    return [Decimal(row["v"]) for row in converted.rows]


def _ytd(first_year_flow: int, second_year_flow: int, *, start_month: int = 1) -> dict[str, str]:
    """2021 publishes `first_year_flow` a month, 2022 H1 `second_year_flow`."""

    points = {}
    for month in range(start_month, 13):
        points[f"2021-{month:02d}"] = str(first_year_flow * month)
    for month in range(1, 7):
        points[f"2022-{month:02d}"] = str(second_year_flow * month)
    return points


def test_a_year_to_date_series_is_differenced_then_summed_per_quarter() -> None:
    assert _convert(_dataset(_ytd(10, 5)), "2021-01", "2022-06") == [
        Decimal(30), Decimal(30), Decimal(30), Decimal(30), Decimal(15), Decimal(15)
    ]


def test_a_window_starting_mid_year_differences_against_the_prior_publication() -> None:
    assert _convert(_dataset(_ytd(10, 5)), "2021-04", "2021-12") == [
        Decimal(30), Decimal(30), Decimal(30)
    ]


def test_a_first_value_that_is_not_a_reset_is_refused_inside_the_window() -> None:
    # First seen in March: 30 is January to March, not March alone.
    points = _ytd(10, 5, start_month=3)

    with pytest.raises(LakehouseError) as refused:
        _convert(_dataset(points), "2021-01", "2021-06")
    assert refused.value.error_code == "decumulation_unsafe"
    # From April on every flow has its baseline, so a later window converts.
    assert _convert(_dataset(points), "2021-04", "2021-09") == [Decimal(30), Decimal(30)]


def test_a_missing_publication_is_never_differenced_across() -> None:
    points = _ytd(10, 5)
    del points["2021-05"]

    with pytest.raises(LakehouseError) as refused:
        _convert(_dataset(points), "2021-04", "2021-06")
    assert refused.value.error_code == "decumulation_unsafe"


def test_an_undeclared_fall_in_the_running_total_is_refused() -> None:
    points = _ytd(10, 5)
    points["2021-08"] = "40"  # below July's 70 without a reset

    with pytest.raises(LakehouseError) as refused:
        _convert(_dataset(points), "2021-07", "2021-09")
    assert refused.value.error_code == "decumulation_unsafe"


def test_values_already_decumulated_in_silver_are_summed_not_differenced_again() -> None:
    monthly_flows = {f"2021-{month:02d}": "10" for month in range(1, 7)}
    dataset = _dataset(monthly_flows, stamp="year_to_date_difference")

    assert _convert(dataset, "2021-01", "2021-06", series=_series(rule="sum")) == [
        Decimal(30), Decimal(30)
    ]
