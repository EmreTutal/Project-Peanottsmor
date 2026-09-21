"""Convert one bound series' stored column to a coarser target frequency.

This is `lakehouse.frequency_rule_applied`, the hook `SeriesBinding.recompute_dataset_id`
/`recompute_column`/`recomputable` (`contracts/lakehouse.py`) has named since T01
without an implementation. It sits at the dataset-read boundary, strictly
before `tables.py::_require_single_grain` -- `build_series_table` calls it only
when the caller opted in with `target_frequency`, and every series it touches
comes back at that one target grain, so the single-grain rule is satisfied by
construction rather than relaxed.

The method is never chosen here. `policy.resolve` (`policy/frequency.py`)
decides it from the series' own reviewed `measure_type`/`cumulation`/
`aggregation_rule` -- the same declaration `curation/frequency.py` reads,
applied to the lakehouse's wide-table row shape instead of Silver's narrow
observation rows. A `FrequencyPolicyError` becomes a `LakehouseError` with the
same code, so this refusal reaches the agent through the one envelope every
other lakehouse refusal already goes through.
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation

from ..contracts.common import CumulationType, Frequency
from ..curation.frequency import decumulate_cumulative_series
from ..normalization.materialize import MedallionError
from ..normalization.cumulation import DECUMULATED_TRANSFORMATION_RULES
from ..policy.frequency import FrequencyMethod, FrequencyPolicy, FrequencyPolicyError
from .binding import BoundSeries
from .datasets import DatasetRows, LakehouseError

#: How many native months make one target period, keyed the same way
#: `curation/frequency.py` keys its own copy -- deliberately duplicated, not
#: imported, so the two engines stay free to diverge without either risking
#: the other's output. Only the targets the frequency policy's
#: `allowed_transitions` ever names.
_TARGET_STEP: dict[str, int] = {"monthly": 1, "quarterly": 3, "yearly": 12}

_AGGREGATE_METHODS = frozenset(
    {
        FrequencyMethod.CALENDAR_PERIOD_END,
        FrequencyMethod.CALENDAR_PERIOD_MEAN,
        FrequencyMethod.CALENDAR_PERIOD_SUM,
    }
)
#: A cumulative publication stored as published: differenced back to its own
#: period flows first, then summed into the target period.
_DECUMULATION_METHODS = frozenset(
    {
        FrequencyMethod.YTD_SUCCESSIVE_DIFFERENCE,
        FrequencyMethod.SINCE_INCEPTION_DIFFERENCE,
    }
)
#: The native period a year-to-date publication restarts at.
_YEAR_START_MONTH: dict[str, int] = {"monthly": 1, "quarterly": 3}


def _stored_cumulation(dataset: DatasetRows, series: BoundSeries) -> CumulationType:
    """The cumulation of the values actually stored, not of the publication.

    A catalog `cumulation` describes how the source publishes. A Silver
    snapshot that de-cumulated its values stamps every row's
    `transformation_rule`, and those values are per-period flows: resolving the
    policy with the publication's `year_to_date` would pick a difference method
    this module refuses, and applying one would difference them a second time.
    Without that stamp on every row the publication's cumulation stands.
    """

    declared = series.meta.cumulation
    if declared is CumulationType.NONE:
        return declared
    rules = {row.get("transformation_rule") for row in dataset.rows}
    if rules and rules <= DECUMULATED_TRANSFORMATION_RULES:
        return CumulationType.NONE
    return declared


def _decumulated(
    dataset: DatasetRows,
    *,
    series: BoundSeries,
    method: FrequencyMethod,
    window: frozenset[str],
    step: int,
) -> DatasetRows:
    """`dataset` with its cumulative column replaced by each native period's flow.

    The whole stored history is differenced, not just the window, so a window
    that starts mid-year still has the publication it differences against. A
    period whose flow cannot be known is refused by name when it falls inside
    the window: across a missing publication, a fall the source never declared
    as a reset, or the series' first value when that is not a reset point --
    a year-to-date total first seen in March is January to March, not March.
    """

    column = series.source_column
    native = series.snapshot.period_grain
    points: list[tuple[str, Decimal]] = []
    for row, native_period in zip(dataset.rows, dataset.periods, strict=True):
        raw = (row.get(column) or "").strip()
        if not raw:
            continue
        try:
            points.append((native_period[:7], Decimal(raw)))
        except InvalidOperation as exc:
            raise LakehouseError(
                "data_precondition_failed",
                f"{series.series_id}: {native_period} donemindeki deger sayisal degil ({raw!r})",
            ) from exc
    points.sort()
    try:
        flows = decumulate_cumulative_series(tuple(points), method=method, frequency=native)
    except (ValueError, MedallionError) as exc:
        raise LakehouseError("unsupported_method", f"{series.series_id}: {exc}") from exc

    by_period = {item.period: item for item in flows}
    first = flows[0].period if flows else None
    first_is_reset = (
        method is FrequencyMethod.YTD_SUCCESSIVE_DIFFERENCE
        and first is not None
        and int(first[5:7]) == _YEAR_START_MONTH.get(native.value, 0)
    )
    rows: list[dict[str, str]] = []
    for row, native_period in zip(dataset.rows, dataset.periods, strict=True):
        flow = by_period.get(native_period[:7])
        problem = flow.problem if flow is not None else None
        if flow is not None and flow.period == first and not first_is_reset:
            problem = "prior_period_baseline_missing"
        if problem is not None and _period_key(native_period, step) in window:
            raise LakehouseError(
                "decumulation_unsafe",
                f"{series.series_id}: {native_period} doneminin akisi guvenle "
                f"hesaplanamiyor ({problem}); donusum reddedildi",
            )
        value = "" if flow is None or flow.flow is None else str(flow.flow)
        rows.append({**row, column: value})
    return DatasetRows(
        snapshot=dataset.snapshot, rows=tuple(rows), periods=dataset.periods, columns=dataset.columns
    )


def _target_step(target: Frequency) -> int:
    step = _TARGET_STEP.get(target.value)
    if step is None:
        raise LakehouseError(
            "unsupported_target_frequency", f"{target.value} bir lakehouse donusum hedefi degil"
        )
    return step


def _period_key(date: str, step: int) -> str:
    year, month = int(date[:4]), int(date[5:7])
    end_month = ((month - 1) // step + 1) * step
    return f"{year:04d}-{end_month:02d}"


def _periods_in_window(window_start: str, window_end: str, step: int) -> list[str]:
    start_year, start_month = (int(part) for part in window_start.split("-"))
    end_year, end_month = (int(part) for part in window_end.split("-"))
    if (start_month - 1) % step != 0:
        raise LakehouseError(
            "window_not_period_aligned", f"{window_start} donem basi degil"
        )
    if end_month % step != 0:
        raise LakehouseError(
            "window_not_period_aligned", f"{window_end} donem sonu degil"
        )
    periods: list[str] = []
    year, month = start_year, start_month - 1 + step
    while (year, month) <= (end_year, end_month):
        periods.append(f"{year:04d}-{month:02d}")
        month += step
        if month > 12:
            year, month = year + 1, month - 12
    return periods


def frequency_rule_applied(
    dataset: DatasetRows,
    *,
    series: BoundSeries,
    target: Frequency,
    policy: FrequencyPolicy,
    window_start: str,
    window_end: str,
) -> DatasetRows:
    """`dataset`, converted to `target` for `series.source_column` only.

    Every other column `dataset` carries is dropped: a conversion decided for
    one series' `measure_type`/`aggregation_rule` says nothing about a
    different column on the same file, so this never claims to convert one.
    The returned `DatasetRows.periods` are windowed to `[window_start,
    window_end]` at `target` grain; a period in that window with no native
    observation, or with one flagged missing, refuses the whole conversion --
    the same "no partial periods" rule `curation/frequency.py` applies, so a
    query-time conversion cannot quietly be more permissive than a published
    Gold one.
    """

    try:
        method = policy.resolve(
            measure_type=series.meta.measure_type,
            cumulation=_stored_cumulation(dataset, series),
            native=series.snapshot.period_grain,
            target=target,
            declared_rule=series.meta.aggregation_rule,
        )
    except FrequencyPolicyError as exc:
        raise LakehouseError(exc.error_code, str(exc)) from exc
    if method not in _AGGREGATE_METHODS and method not in _DECUMULATION_METHODS:
        raise LakehouseError(
            "unsupported_method",
            f"{method.value} lakehouse donusum sirasinda desteklenmiyor",
        )

    step = _target_step(target)
    periods = _periods_in_window(window_start, window_end, step)
    if method in _DECUMULATION_METHODS:
        dataset = _decumulated(
            dataset, series=series, method=method, window=frozenset(periods), step=step
        )
        method = FrequencyMethod.CALENDAR_PERIOD_SUM
    grouped: dict[str, list[tuple[str, Decimal]]] = {period: [] for period in periods}
    first_period, last_period = periods[0], periods[-1]

    column = series.source_column
    for row, native_period in zip(dataset.rows, dataset.periods, strict=True):
        key = _period_key(native_period, step)
        if key < first_period or key > last_period:
            continue
        raw = (row.get(column) or "").strip()
        if not raw:
            raise LakehouseError(
                "missing_value_in_period",
                f"{series.series_id}: {key} doneminde {native_period} icin deger yok; "
                "kismi donem donusumu reddedildi",
            )
        try:
            value = Decimal(raw)
        except InvalidOperation as exc:
            raise LakehouseError(
                "data_precondition_failed",
                f"{series.series_id}: {native_period} donemindeki deger sayisal degil ({raw!r})",
            ) from exc
        grouped[key].append((native_period, value))

    empty = [period for period, values in grouped.items() if not values]
    if empty:
        raise LakehouseError(
            "period_without_observation",
            f"{series.series_id}: gozlemi olmayan donemler: {', '.join(empty[:6])}",
        )

    converted_rows: list[dict[str, str]] = []
    for period in periods:
        observations = grouped[period]
        numbers = [value for _native_period, value in observations]
        if method is FrequencyMethod.CALENDAR_PERIOD_MEAN:
            result = sum(numbers, Decimal(0)) / len(numbers)
        elif method is FrequencyMethod.CALENDAR_PERIOD_SUM:
            result = sum(numbers, Decimal(0))
        else:  # CALENDAR_PERIOD_END
            result = max(observations, key=lambda item: item[0])[1]
        converted_rows.append({column: str(result)})

    return DatasetRows(
        snapshot=dataset.snapshot.model_copy(update={"period_grain": target}),
        rows=tuple(converted_rows),
        periods=tuple(periods),
        columns=(column,),
    )
