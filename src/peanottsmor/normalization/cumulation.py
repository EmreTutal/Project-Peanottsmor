"""Convert reviewed cumulative flow observations at their native frequency.

The source-published running total is always retained as ``reported_value``.
``value`` is the analytically usable period value.  Stock, rate, ratio and
index series are never de-cumulated here; declaring one cumulative is an error.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date

from ..contracts import (
    CumulationType,
    Frequency,
    MeasureType,
    Observation,
    QualityStatus,
    ResetFrequency,
)


#: The `transformation_rule` labels of a value this module turned from a
#: running total into its own period's flow. A snapshot whose every row
#: carries one of these holds per-period values, whatever the publication was.
DECUMULATED_TRANSFORMATION_RULES = frozenset(
    {"year_to_date_difference", "year_to_date_reset", "since_inception_difference"}
)


class CumulationError(ValueError):
    """The semantic contract or period coverage is unsafe to transform."""


@dataclass(frozen=True)
class CumulationReport:
    rule: str
    input_rows: int
    output_rows: int
    reset_count: int
    baseline_missing_count: int
    gap_count: int
    negative_period_value_count: int
    reconstruction_failure_count: int

    @property
    def passed(self) -> bool:
        return self.reconstruction_failure_count == 0


def normalize_cumulation(
    observations: list[Observation],
    *,
    measure_type: MeasureType,
    cumulation: CumulationType,
    reset_frequency: ResetFrequency,
    requires_prior_period: bool,
    output_start: str | None = None,
    tolerance: float = 1e-9,
) -> tuple[list[Observation], CumulationReport]:
    """Return native-period values while retaining every reported source value.

    ``output_start`` permits a caller to fetch one earlier baseline observation
    without publishing it.  If that baseline is absent, the first value that
    cannot be derived is kept as ``None`` and marked suspect; it is never
    silently treated as the period's flow.
    """

    _validate_contract(
        measure_type=measure_type,
        cumulation=cumulation,
        reset_frequency=reset_frequency,
        requires_prior_period=requires_prior_period,
    )
    if not observations:
        raise CumulationError("Kümülatif dönüşüm için gözlem bulunamadı")

    grouped: dict[tuple[tuple[str, str], ...], list[Observation]] = defaultdict(list)
    for item in observations:
        grouped[tuple(sorted(item.dimensions.items()))].append(item)

    converted: list[Observation] = []
    reset_count = 0
    baseline_missing_count = 0
    gap_count = 0
    negative_count = 0

    for items in grouped.values():
        items.sort(key=lambda item: (item.period_start, item.period_end))
        previous: Observation | None = None
        for item in items:
            reported = item.reported_value if item.reported_value is not None else item.value
            flags = list(item.quality_flags)
            status = item.quality_status
            value = reported
            is_reset = False
            rule = "as_published"

            if cumulation is not CumulationType.NONE:
                rule = cumulation.value + "_difference"
                if reported is None:
                    value = None
                    status = QualityStatus.MISSING
                    flags.append("reported_value_missing")
                elif (
                    cumulation is CumulationType.YEAR_TO_DATE
                    and _is_year_reset(item, previous)
                ):
                    value = reported
                    is_reset = True
                    rule = "year_to_date_reset"
                    reset_count += 1
                elif previous is None or _reported(previous) is None:
                    value = None
                    status = QualityStatus.SUSPECT
                    flags.append("prior_period_baseline_missing")
                    baseline_missing_count += 1
                elif not _adjacent(previous, item):
                    value = None
                    status = QualityStatus.SUSPECT
                    flags.append("non_contiguous_periods")
                    gap_count += 1
                else:
                    previous_value = _reported(previous)
                    assert previous_value is not None
                    value = reported - previous_value
                    if value < 0:
                        status = QualityStatus.SUSPECT
                        flags.append("negative_period_value")
                        negative_count += 1

            converted.append(
                item.model_copy(
                    update={
                        "reported_value": reported,
                        "value": value,
                        "quality_status": status,
                        "transformation_rule": rule,
                        "is_reset": is_reset,
                        "quality_flags": tuple(dict.fromkeys(flags)),
                    }
                )
            )
            previous = item.model_copy(update={"reported_value": reported})

    converted.sort(
        key=lambda item: (tuple(sorted(item.dimensions.items())), item.period_start)
    )
    reconstruction_failures = _reconstruction_failures(
        converted, cumulation=cumulation, tolerance=tolerance
    )
    published = [item for item in converted if _at_or_after(item, output_start)]
    if not published:
        raise CumulationError("Çıktı başlangıcından sonra yayımlanabilir gözlem yok")
    report = CumulationReport(
        rule=cumulation.value,
        input_rows=len(observations),
        output_rows=len(published),
        reset_count=reset_count,
        baseline_missing_count=baseline_missing_count,
        gap_count=gap_count,
        negative_period_value_count=negative_count,
        reconstruction_failure_count=reconstruction_failures,
    )
    return published, report


def _validate_contract(
    *,
    measure_type: MeasureType,
    cumulation: CumulationType,
    reset_frequency: ResetFrequency,
    requires_prior_period: bool,
) -> None:
    if cumulation is CumulationType.NONE:
        if reset_frequency is not ResetFrequency.NONE:
            raise CumulationError("Kümülatif olmayan seri reset sıklığı taşıyamaz")
        return
    if measure_type is not MeasureType.FLOW:
        raise CumulationError("Yalnızca akım serileri kümülatiften dönemsele çevrilebilir")
    if cumulation is CumulationType.YEAR_TO_DATE:
        if reset_frequency is not ResetFrequency.YEARLY:
            raise CumulationError("Yıl içi kümülatif seri yearly reset kullanmalıdır")
        return
    if reset_frequency is not ResetFrequency.NEVER:
        raise CumulationError("Başlangıçtan beri kümülatif seri never reset kullanmalıdır")
    if not requires_prior_period:
        raise CumulationError("Başlangıçtan beri kümülatif seri önceki dönem gerektirir")


def _reported(item: Observation) -> float | None:
    return item.reported_value if item.reported_value is not None else item.value


def _is_year_reset(item: Observation, previous: Observation | None) -> bool:
    current_end = date.fromisoformat(item.period_end)
    if previous is not None:
        return date.fromisoformat(previous.period_end).year != current_end.year
    year_start = date(current_end.year, 1, 1)
    return date.fromisoformat(item.period_start) <= year_start <= current_end


def _adjacent(previous: Observation, current: Observation) -> bool:
    if previous.frequency is not current.frequency:
        return False
    before = date.fromisoformat(previous.period_end)
    after = date.fromisoformat(current.period_end)
    if current.frequency is Frequency.DAILY:
        return (after - before).days == 1
    if current.frequency is Frequency.WEEKLY:
        return (after - before).days == 7
    months = (after.year - before.year) * 12 + after.month - before.month
    if current.frequency is Frequency.MONTHLY:
        return months == 1
    if current.frequency is Frequency.QUARTERLY:
        return months == 3
    if current.frequency is Frequency.YEARLY:
        return months == 12
    return False


def _at_or_after(item: Observation, output_start: str | None) -> bool:
    if not output_start:
        return True
    if len(output_start) == 7:
        return item.period_end[:7] >= output_start
    return item.period_end >= output_start


def _reconstruction_failures(
    observations: list[Observation],
    *,
    cumulation: CumulationType,
    tolerance: float,
) -> int:
    if cumulation is CumulationType.NONE:
        return sum(
            1
            for item in observations
            if item.value is not None
            and item.reported_value is not None
            and abs(item.value - item.reported_value) > tolerance
        )

    failures = 0
    running_by_group: dict[tuple[tuple[str, str], ...], float | None] = {}
    for item in observations:
        key = tuple(sorted(item.dimensions.items()))
        reported = item.reported_value
        if item.is_reset:
            running_by_group[key] = item.value
        elif item.value is not None and running_by_group.get(key) is not None:
            running_by_group[key] = running_by_group[key] + item.value  # type: ignore[operator]
        elif item.value is None and reported is not None:
            # A missing baseline/gap starts a new reconstruction anchor for the
            # next period without pretending this period's flow is known.
            running_by_group[key] = reported
            continue
        elif reported is not None and key not in running_by_group:
            running_by_group[key] = reported
            continue
        if (
            reported is not None
            and running_by_group.get(key) is not None
            and abs(running_by_group[key] - reported) > tolerance  # type: ignore[operator]
        ):
            failures += 1
    return failures
