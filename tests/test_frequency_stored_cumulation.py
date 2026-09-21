"""A frequency conversion reads the cumulation of the stored values.

The catalog's `cumulation` says how a source publishes. The BDDK backfills
de-cumulate a year-to-date publication when they write Silver
(`normalization/cumulation.py`) and stamp every row's `transformation_rule`, so
the lakehouse holds per-month flows. Resolving the policy with the
publication's `year_to_date` would pick a difference method the lakehouse
refuses -- and a difference applied again would be wrong.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from peanottsmor.contracts.common import CumulationType, Frequency, MeasureType
from peanottsmor.lakehouse.frequency_rule import _stored_cumulation
from peanottsmor.policy.frequency import (
    FrequencyMethod,
    FrequencyPolicyError,
    load_frequency_policy,
)

ROOT = Path(__file__).resolve().parents[1]


def _series(cumulation: CumulationType) -> SimpleNamespace:
    return SimpleNamespace(meta=SimpleNamespace(cumulation=cumulation))


def _dataset(*rules: str | None) -> SimpleNamespace:
    rows = tuple(
        {"value": "5"} if rule is None else {"value": "5", "transformation_rule": rule}
        for rule in rules
    )
    return SimpleNamespace(rows=rows)


def _resolve(cumulation: CumulationType) -> FrequencyMethod:
    return load_frequency_policy(ROOT).resolve(
        measure_type=MeasureType.FLOW,
        cumulation=cumulation,
        native=Frequency.MONTHLY,
        target=Frequency.QUARTERLY,
        declared_rule="sum",
    )


def test_a_decumulated_silver_is_summed_as_a_plain_flow() -> None:
    stored = _stored_cumulation(
        _dataset("year_to_date_reset", "year_to_date_difference", "year_to_date_difference"),
        _series(CumulationType.YEAR_TO_DATE),
    )

    assert stored is CumulationType.NONE
    assert _resolve(stored) is FrequencyMethod.CALENDAR_PERIOD_SUM


@pytest.mark.parametrize(
    "rules",
    [
        (None, None),
        ("as_published", "as_published"),
        ("year_to_date_difference", "as_published"),
        (),
    ],
)
def test_without_a_stamp_on_every_row_the_publication_cumulation_stands(rules) -> None:
    stored = _stored_cumulation(_dataset(*rules), _series(CumulationType.YEAR_TO_DATE))

    assert stored is CumulationType.YEAR_TO_DATE
    with pytest.raises(FrequencyPolicyError):
        _resolve(stored)


def test_a_non_cumulative_series_is_left_alone() -> None:
    stored = _stored_cumulation(_dataset("as_published"), _series(CumulationType.NONE))

    assert stored is CumulationType.NONE


def test_the_backfill_rule_name_is_a_known_no_conversion_marker() -> None:
    with pytest.raises(FrequencyPolicyError) as refused:
        load_frequency_policy(ROOT).resolve(
            measure_type=MeasureType.STOCK,
            cumulation=CumulationType.NONE,
            native=Frequency.MONTHLY,
            target=Frequency.QUARTERLY,
            declared_rule="as_is_monthly",
        )

    assert refused.value.error_code == "frequency_conversion_refused"
