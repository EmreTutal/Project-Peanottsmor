"""The shared transform primitives, checked on lists small enough to do by hand."""

from __future__ import annotations

import math

import pytest

from peanottsmor.analytics.primitives import (
    apply_transform,
    auto_transform_for,
    robust_zscore,
    zscore,
)


def test_auto_transform_follows_the_registry_semantics() -> None:
    assert auto_transform_for("rate") == "none"
    assert auto_transform_for("ratio") == "none"
    assert auto_transform_for("index") == "none"
    assert auto_transform_for("stock") == "pct_change"
    assert auto_transform_for("flow") == "pct_change"
    with pytest.raises(ValueError):
        auto_transform_for("count")


def test_none_transform_copies_values_and_keeps_missing() -> None:
    assert apply_transform([1.0, None, 3.0], "none") == [1.0, None, 3.0]
    assert apply_transform([1.0, float("nan")], "none") == [1.0, None]


def test_pct_change_is_in_percent_and_undefined_first() -> None:
    assert apply_transform([100.0, 110.0, 99.0], "pct_change") == [None, 10.0, -10.0]


def test_diff_and_log_diff() -> None:
    assert apply_transform([1.0, 3.0, 2.0], "diff") == [None, 2.0, -1.0]
    result = apply_transform([1.0, math.e, 1.0], "log_diff")
    assert result[0] is None
    assert result[1] == pytest.approx(1.0)
    assert result[2] == pytest.approx(-1.0)


def test_missing_values_propagate_and_are_never_filled() -> None:
    assert apply_transform([1.0, None, 2.0, 4.0], "pct_change") == [
        None, None, None, 100.0,
    ]
    assert apply_transform([1.0, 0.0, 5.0], "pct_change") == [None, -100.0, None]
    assert apply_transform([1.0, -1.0, 2.0], "log_diff") == [None, None, None]


def test_unknown_kind_is_refused() -> None:
    with pytest.raises(ValueError):
        apply_transform([1.0, 2.0], "square")  # type: ignore[arg-type]


def test_zscore_uses_population_moments_and_ignores_missing() -> None:
    result = zscore([1.0, None, 3.0])
    assert result[1] is None
    assert result[0] == pytest.approx(-1.0)
    assert result[2] == pytest.approx(1.0)


def test_zscore_of_a_constant_series_is_zero_not_an_error() -> None:
    assert zscore([5.0, 5.0, 5.0]) == [0.0, 0.0, 0.0]
    assert zscore([None, None]) == [None, None]


def test_robust_zscore_is_median_and_mad_based() -> None:
    # median 3, |x - 3| = 2, 1, 0, 1, 2 -> MAD 1 -> scale 1.4826
    result = robust_zscore([1.0, 2.0, 3.0, 4.0, 5.0, None])
    assert result[2] == 0.0
    assert result[0] == pytest.approx(-2 / 1.4826)
    assert result[4] == pytest.approx(2 / 1.4826)
    assert result[5] is None


def test_robust_zscore_is_not_masked_by_one_outlier() -> None:
    values = [10.0, 11.0, 9.0, 10.0, 12.0, 8.0, 10.0, 11.0, 9.0, 10.0, 1000.0]
    plain = zscore(values)
    robust = robust_zscore(values)
    assert plain[-1] is not None and robust[-1] is not None
    assert robust[-1] > plain[-1]
    assert robust_zscore([2.0, 2.0, 2.0]) == [0.0, 0.0, 0.0]
