"""Silver -> Gold: the generic frequency-conversion engine T02 asks for.

`curation/monthly.py::curate_calendar_month_mean` is untouched by this module
and stays the byte-frozen producer of the registered `gold.evds_housing_loan_rate`
artifact (pinned by `tests/ingestion/test_curation_monthly_pin.py`). This module is a
separate, general engine for every other conversion the frequency policy
(`policy/frequency.py`) allows.

`curate_frequency` implements the three *aggregation* methods -- reused across
targets, not just months:

* `calendar_period_end@1` -- the value observed latest within the period; stocks.
* `calendar_period_mean@1` -- the average of native-period values within the
  period; rates, indices, ratios the source reports as an average.
* `calendar_period_sum@1` -- the sum of non-overlapping native-period flows
  within the period.

Three rules carried over from `curate_calendar_month_mean` unchanged: the
window is applied before grouping, by observation date; no partial periods --
every target period in the window needs at least one observation, or the
whole build is refused; and exact arithmetic, `Decimal` rounded once with
`ROUND_HALF_UP`.

`decumulate_cumulative_series` is a separate, pure computation (no Gold
artifact -- there is nothing to write until a real cumulative series exists
in the catalog) for the two *decumulation* methods, `ytd_successive_difference@1`
and `since_inception_difference@1`. It adds the two refusals T02 asks for: a
difference taken across a missing publication is never labelled a
single-period flow, and a negative difference with no declared reset point
(YTD's January) is held as a problem, not silently accepted.
"""

from __future__ import annotations

import csv
import io
import json
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path

from ..contracts.common import Frequency
from ..normalization.materialize import (
    MedallionError,
    canonical_json,
    checksums_text,
    quarantine,
    sha256_bytes,
    write_immutable,
)
from ..normalization.silver_io import (
    TableReadError,
    silver_observation_file,
    silver_observation_rows,
)
from ..policy.frequency import FrequencyMethod
from .monthly import GOLD_ROOT

#: How many months make one target period, and which month within the year
#: (1-based) a period spelled `YYYY-MM` ends at. Only the targets the
#: frequency policy's `allowed_transitions` names as a downsampling target.
_TARGET_STEP: dict[Frequency, int] = {
    Frequency.MONTHLY: 1,
    Frequency.QUARTERLY: 3,
    Frequency.YEARLY: 12,
}

_AGGREGATE_METHODS = frozenset(
    {
        FrequencyMethod.CALENDAR_PERIOD_END,
        FrequencyMethod.CALENDAR_PERIOD_MEAN,
        FrequencyMethod.CALENDAR_PERIOD_SUM,
    }
)

_DECUMULATION_METHODS = frozenset(
    {
        FrequencyMethod.YTD_SUCCESSIVE_DIFFERENCE,
        FrequencyMethod.SINCE_INCEPTION_DIFFERENCE,
    }
)


@dataclass(frozen=True)
class FrequencyGoldSnapshot:
    directory: Path
    observations_relative_path: str
    observations_sha256: str
    periods: tuple[str, ...]
    manifest: dict[str, object]


@dataclass(frozen=True)
class DecumulatedObservation:
    """One native-period flow recovered from a cumulative publication.

    `flow` is the raw cumulative value itself for the series' first
    observation and at every reset (there is nothing to difference against,
    so the accumulated total to date *is* the period's flow) and `flow` is
    `None` only when `problem` is `"missing_publication_gap"` -- a difference
    is never computed across an absent period. `problem` is otherwise `None`
    for a clean result, or `"undeclared_negative_difference"` when the
    cumulative total fell without a declared reset point.
    """

    period: str
    flow: Decimal | None
    problem: str | None


def _read_silver(silver_dir: Path) -> tuple[dict[str, object], bytes, list[dict[str, str]]]:
    """Silver rows, refused unless their bytes are the ones Silver's manifest recorded.

    Deliberately duplicated from `curation/monthly.py` rather than imported: the
    two engines must be free to diverge without either risking the other's
    byte-frozen output, the same reasoning `analytics/change_detection.py`
    documents for its own copy of `_series.py`.
    """

    manifest_path = silver_dir / "normalization_manifest.json"
    observations_name = silver_observation_file(silver_dir)
    if not manifest_path.is_file() or observations_name is None:
        raise MedallionError("gold", "silver_missing", f"{silver_dir.as_posix()} tam bir Silver değil")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    content = (silver_dir / observations_name).read_bytes()
    recorded = (manifest.get("outputs") or {}).get(observations_name) or {}
    if sha256_bytes(content) != recorded.get("sha256"):
        raise MedallionError("gold", "silver_hash_mismatch", "Silver gözlemleri manifestle uyuşmuyor")
    try:
        rows = silver_observation_rows(observations_name, content)
    except TableReadError as exc:
        raise MedallionError("gold", "silver_unreadable", str(exc)) from exc
    if len(rows) != recorded.get("row_count"):
        raise MedallionError("gold", "silver_row_count", "Silver satır sayısı manifestle uyuşmuyor")
    return manifest, content, rows


def _decimal(raw: str, where: str) -> Decimal:
    try:
        return Decimal(raw)
    except InvalidOperation as exc:
        raise MedallionError("gold", "non_numeric_value", f"{where}: sayı değil ({raw!r})") from exc


def _target_step(target: Frequency) -> int:
    step = _TARGET_STEP.get(target)
    if step is None:
        raise MedallionError(
            "gold", "unsupported_target_frequency", f"{target.value} bir curation hedefi değil"
        )
    return step


def _period_key(date: str, step: int) -> str:
    """The target-grain period `date` (an ISO date) falls into, spelled `YYYY-MM` at period end."""

    year, month = int(date[:4]), int(date[5:7])
    end_month = ((month - 1) // step + 1) * step
    return f"{year:04d}-{end_month:02d}"


def _periods_in_window(window_start: str, window_end: str, step: int) -> list[str]:
    """Every target period between `window_start` and `window_end`, inclusive.

    Both bounds must themselves be period boundaries at `step` -- the first
    month of a period for `window_start`, the last for `window_end` -- so a
    caller cannot ask for "half a quarter" by accident.
    """

    start_year, start_month = (int(part) for part in window_start.split("-"))
    end_year, end_month = (int(part) for part in window_end.split("-"))
    if (start_month - 1) % step != 0:
        raise MedallionError(
            "gold", "window_not_period_aligned", f"{window_start} donem basi degil"
        )
    if end_month % step != 0:
        raise MedallionError(
            "gold", "window_not_period_aligned", f"{window_end} donem sonu degil"
        )
    periods: list[str] = []
    year, month = start_year, start_month - 1 + step
    while (year, month) <= (end_year, end_month):
        periods.append(f"{year:04d}-{month:02d}")
        month += step
        if month > 12:
            year, month = year + 1, month - 12
    return periods


def _period_bounds(period: str, step: int) -> tuple[str, str]:
    """`(first_day, last_day)` of one target period, as ISO date strings.

    `-31` as the last day is the same trick `curation/monthly.py` uses: dates
    compare lexicographically and no month has a 32nd day, so it is always a
    safe upper bound without knowing each month's real length.
    """

    year, end_month = int(period[:4]), int(period[5:7])
    start_month = end_month - step + 1
    return f"{year:04d}-{start_month:02d}-01", f"{year:04d}-{end_month:02d}-31"


def curate_frequency(
    repo_root: Path,
    silver_dir: Path,
    *,
    method: FrequencyMethod,
    target: Frequency,
    window_start: str,
    window_end: str,
    places: str,
    value_column: str,
    dataset_path: str,
) -> FrequencyGoldSnapshot:
    """Build one Gold snapshot at `target` frequency using an aggregation `method`.

    `method` must be one of the three aggregation methods; a decumulation
    method belongs to `decumulate_cumulative_series` instead, which has no
    Silver/Gold shape to read or write.
    """

    if method not in _AGGREGATE_METHODS:
        raise MedallionError(
            "gold", "unsupported_method",
            f"{method.value} bir toplama yontemi degil; decumulate_cumulative_series kullanin",
        )
    step = _target_step(target)

    repo_root = repo_root.resolve()
    manifest: dict[str, object] = {}
    silver_bytes = b""
    rows: list[dict[str, str]] = []
    ingest_id = silver_dir.name
    try:
        manifest, silver_bytes, rows = _read_silver(silver_dir)
        ingest_id = str((manifest.get("bronze") or {}).get("ingest_id") or ingest_id)
        periods = _periods_in_window(window_start, window_end, step)
        first_day, _ = _period_bounds(periods[0], step)
        _, last_day = _period_bounds(periods[-1], step)
        grouped: dict[str, list[tuple[str, Decimal]]] = {period: [] for period in periods}
        excluded: list[dict[str, str]] = []
        for row in rows:
            observed = row["period_end"]
            if not first_day <= observed <= last_day:
                excluded.append({"period_end": observed, "source_ref": row["source_ref"]})
                continue
            if row["value"] == "" or row["quality_status"] != "ok":
                raise MedallionError(
                    "gold", "missing_value_in_period",
                    f"{observed}: değeri olmayan gözlem var ({row['source_ref']}); "
                    "kısmi dönem yayımlanmaz",
                )
            grouped[_period_key(observed, step)].append(
                (observed, _decimal(row["value"], row["source_ref"]))
            )
        empty = [period for period, values in grouped.items() if not values]
        if empty:
            raise MedallionError(
                "gold", "period_without_observation",
                f"Gözlemi olmayan dönemler: {', '.join(empty[:6])}",
            )
    except MedallionError as exc:
        quarantine(
            repo_root,
            source=str((manifest.get("bronze") or {}).get("source") or "unknown"),
            ingest_id=ingest_id,
            stage="gold",
            error=exc,
            evidence={"silver_observations_sha256": sha256_bytes(silver_bytes) if silver_bytes else None},
        )
        raise

    quantum = Decimal(places)
    values: dict[str, Decimal] = {}
    for period, observations in grouped.items():
        numbers = [value for _observed, value in observations]
        if method is FrequencyMethod.CALENDAR_PERIOD_MEAN:
            result = sum(numbers, Decimal(0)) / len(numbers)
        elif method is FrequencyMethod.CALENDAR_PERIOD_SUM:
            result = sum(numbers, Decimal(0))
        else:  # CALENDAR_PERIOD_END
            result = max(observations, key=lambda item: item[0])[1]
        values[period] = result.quantize(quantum, rounding=ROUND_HALF_UP)

    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(["period", value_column])
    for period in periods:
        writer.writerow([period, str(values[period])])
    observations_bytes = buffer.getvalue().encode("utf-8")
    quality = {
        "layer": "gold",
        "status": "pass",
        "row_count": len(periods),
        "window": {"start": window_start, "end": window_end},
        "observations_per_period": {
            "min": min(len(v) for v in grouped.values()),
            "max": max(len(v) for v in grouped.values()),
        },
        "excluded_outside_window": len(excluded),
        "checks": [
            "silver_hash_matches_manifest",
            "window_applied_before_grouping",
            "every_period_has_observations",
            "no_missing_value_in_any_period",
            "decimal_round_half_up",
        ],
    }
    quality_bytes = canonical_json(quality)
    directory = repo_root / GOLD_ROOT / dataset_path / ingest_id
    gold_manifest = {
        "layer": "gold",
        "transform": method.value,
        "target_frequency": target.value,
        "native_frequency": manifest.get("native_frequency"),
        "series_id": manifest.get("series_id"),
        "value_column": value_column,
        "unit": manifest.get("unit"),
        "window": {"start": window_start, "end": window_end},
        "rounding": {"places": places, "mode": "ROUND_HALF_UP", "arithmetic": "decimal"},
        "period_assignment": "observation date (period_end)",
        "bronze": manifest.get("bronze"),
        "silver": {
            "path": silver_dir.resolve().relative_to(repo_root).as_posix(),
            "parser": manifest.get("parser"),
            "observations_sha256": sha256_bytes(silver_bytes),
            "row_count": len(rows),
        },
        "gold": {
            "observations_sha256": sha256_bytes(observations_bytes),
            "row_count": len(periods),
            "quality_sha256": sha256_bytes(quality_bytes),
        },
        "excluded_observations": excluded,
    }
    checked = {"observations.csv": observations_bytes, "quality.json": quality_bytes}
    write_immutable(
        directory,
        {
            **checked,
            "gold_manifest.json": canonical_json(gold_manifest),
            "CHECKSUMS.sha256": checksums_text(directory, checked, repo_root),
        },
        stage="gold",
    )
    return FrequencyGoldSnapshot(
        directory=directory,
        observations_relative_path=(directory / "observations.csv").relative_to(repo_root).as_posix(),
        observations_sha256=sha256_bytes(observations_bytes),
        periods=tuple(periods),
        manifest=gold_manifest,
    )


#: The first period-end month of a calendar year, at each supported native
#: cadence -- January itself for a monthly YTD series, the first quarter-end
#: (March) for a quarterly one. A yearly series has no sub-year reset.
_FIRST_PERIOD_END_MONTH: dict[Frequency, int] = {Frequency.MONTHLY: 1, Frequency.QUARTERLY: 3}


def decumulate_cumulative_series(
    observations: tuple[tuple[str, Decimal], ...],
    *,
    method: FrequencyMethod,
    frequency: Frequency,
) -> tuple[DecumulatedObservation, ...]:
    """Turn a cumulative (YTD or since-inception) published series into per-period flows.

    `observations` must already be sorted ascending by period with no
    duplicate periods -- this is a pure computation, not a Silver reader.

    A YTD series resets at its first period of the calendar year (January for
    monthly, the first quarter for quarterly): that period's flow is its own
    published value, not a difference. A since-inception series never resets;
    only its very first observation has no predecessor.
    """

    if method not in _DECUMULATION_METHODS:
        raise ValueError(f"{method} is not a decumulation method")
    step = _target_step(frequency)
    if method is FrequencyMethod.YTD_SUCCESSIVE_DIFFERENCE:
        year_start_month = _FIRST_PERIOD_END_MONTH.get(frequency)
        if year_start_month is None:
            raise MedallionError(
                "gold", "unsupported_target_frequency",
                f"{frequency.value} bir YTD sifirlama noktasi tanimlamiyor",
            )
    else:
        year_start_month = None

    results: list[DecumulatedObservation] = []
    previous_period: str | None = None
    previous_value: Decimal | None = None
    for period, value in observations:
        period_month = int(period[5:7])
        resets = year_start_month is not None and period_month == year_start_month
        if previous_period is None or resets:
            results.append(DecumulatedObservation(period=period, flow=value, problem=None))
        else:
            year, month = int(period[:4]), period_month
            month -= step
            while month <= 0:
                month += 12
                year -= 1
            expected_previous = f"{year:04d}-{month:02d}"
            if previous_period != expected_previous:
                results.append(
                    DecumulatedObservation(period=period, flow=None, problem="missing_publication_gap")
                )
            else:
                flow = value - previous_value  # type: ignore[operator]
                problem = "undeclared_negative_difference" if flow < 0 else None
                results.append(DecumulatedObservation(period=period, flow=flow, problem=problem))
        previous_period, previous_value = period, value
    return tuple(results)
