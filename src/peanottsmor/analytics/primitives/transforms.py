"""Deterministic series transforms shared by the analytics tools.

Every analytics tool (change_detection, anomaly, causality) brings a
column onto a comparable scale through exactly these functions. No tool
re-implements a transform, so a rule such as "a stock is analysed as growth"
lives in one place and is tested once.

Missing values are `None` and stay `None`. A differencing transform cannot
define its first element, so that element is `None` as well; the caller decides
whether to drop it (and warn) or to refuse. Nothing here fills or interpolates.
"""

from __future__ import annotations

import math
from statistics import median
from typing import Literal


TransformKind = Literal["none", "pct_change", "log_diff", "diff"]

#: Consistency constant that makes the MAD an unbiased estimate of sigma for a
#: normal distribution.
MAD_TO_SIGMA = 1.4826


def auto_transform_for(stock_or_flow: str) -> TransformKind:
    """Choose the transform the series semantics require.

    Rates, ratios and indices are compared in level; stocks and flows trend
    with the economy and are compared as month-on-month growth. A `change`
    (a delta or growth column a recipe already computed) is a change scale
    itself and is compared in level too.
    """

    if stock_or_flow in {"rate", "ratio", "index", "change"}:
        return "none"
    if stock_or_flow in {"stock", "flow"}:
        return "pct_change"
    raise ValueError(f"No automatic transform for semantics {stock_or_flow!r}")


def auto_transform_for_association(stock_or_flow: str) -> TransformKind:
    """The transform lagged_association applies to both columns.

    Rates are compared as month-on-month differences in percentage points;
    everything else (stocks, flows, indices, ratios) as percent growth, so two
    series of different units meet on comparable change scales.
    """

    if stock_or_flow == "rate":
        return "diff"
    if stock_or_flow == "change":
        return "none"
    if stock_or_flow in {"stock", "flow", "index", "ratio"}:
        return "pct_change"
    raise ValueError(f"No automatic transform for semantics {stock_or_flow!r}")


def apply_transform(
    values: list[float | None], kind: TransformKind
) -> list[float | None]:
    """Transform a series element-wise; differencing kinds yield `None` first.

    `pct_change` is in percent. A percentage change from zero and the
    logarithm of a non-positive value are undefined and become `None`.
    """

    if kind == "none":
        return [None if _is_missing(value) else float(value) for value in values]
    if kind not in {"pct_change", "log_diff", "diff"}:
        raise ValueError(f"Unknown transform kind {kind!r}")

    result: list[float | None] = [None]
    for previous, current in zip(values, values[1:]):
        if _is_missing(previous) or _is_missing(current):
            result.append(None)
            continue
        assert previous is not None and current is not None
        if kind == "diff":
            result.append(float(current) - float(previous))
        elif kind == "pct_change":
            if previous == 0:
                result.append(None)
            else:
                result.append((float(current) - float(previous)) / float(previous) * 100.0)
        else:
            if previous <= 0 or current <= 0:
                result.append(None)
            else:
                result.append(math.log(float(current)) - math.log(float(previous)))
    return result


def zscore(values: list[float | None]) -> list[float | None]:
    """Standardise with the population mean and standard deviation.

    `None` is ignored in the statistics and preserved in the output. A constant
    series has no scale, so every present value maps to 0.0 rather than raising.
    """

    present = [float(value) for value in values if not _is_missing(value)]
    if not present:
        return [None for _ in values]
    mean = sum(present) / len(present)
    variance = sum((value - mean) ** 2 for value in present) / len(present)
    scale = math.sqrt(variance)
    return [
        None if _is_missing(value)
        else 0.0 if scale == 0
        else (float(value) - mean) / scale
        for value in values
    ]


def robust_zscore(values: list[float | None]) -> list[float | None]:
    """Standardise with the median and the scaled median absolute deviation.

    `(x - median) / (1.4826 * MAD)`. Robust to the very outliers the anomaly
    tool is looking for, which an ordinary z-score would mask by inflating the
    standard deviation. A series with zero MAD maps every present value to 0.0.
    """

    present = [float(value) for value in values if not _is_missing(value)]
    if not present:
        return [None for _ in values]
    centre = median(present)
    mad = median(abs(value - centre) for value in present)
    scale = MAD_TO_SIGMA * mad
    return [
        None if _is_missing(value)
        else 0.0 if scale == 0
        else (float(value) - centre) / scale
        for value in values
    ]


def robust_zscore_with_zero_mad_fallback(
    values: list[float | None],
) -> tuple[list[float | None], str]:
    """Score robustly, except disclose an explicit fallback for a zero MAD.

    A truly constant series is still correctly all zero.  A series containing
    different values but with a median absolute deviation of zero is not
    constant -- a single jump among repeated values is the common case.  The
    historical all-zero output silently called that jump ordinary.  This
    helper uses ordinary z-scores only in that defined edge case and returns
    the method label so callers can report the changed assumption.
    """

    present = [float(value) for value in values if not _is_missing(value)]
    if not present:
        return robust_zscore(values), "robust_mad"
    centre = median(present)
    mad = median(abs(value - centre) for value in present)
    if mad == 0 and len(set(present)) > 1:
        return zscore(values), "standard_zscore_zero_mad_fallback"
    return robust_zscore(values), "robust_mad"


def _is_missing(value: float | None) -> bool:
    return value is None or (isinstance(value, float) and math.isnan(value))
