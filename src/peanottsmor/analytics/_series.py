"""Input handling shared by the agent's time-series analysis tools.

These are the steps every analytics tool takes before its own method runs:
read the month keys, resolve the window, parse one column, refuse a gap, pick
the transform the registry dictates, and bind the column to its sources. They
were written first inside change_point; that module keeps its own copy so its
verified behaviour is not disturbed by later tools.

Every refusal is a `ScriptExecutionError` whose code the runtime maps to
`invalid`, never a fill or a guess.
"""

from __future__ import annotations

import csv
import hashlib
import io
import math
import re
from collections.abc import Callable
from datetime import date, timedelta
from pathlib import Path

from ..contracts.common import Frequency
from .column_semantics import ColumnSemantics, derived_semantics, lineage
from .primitives import TransformKind, apply_transform
from .runtime import AnalysisError as ScriptExecutionError


MONTH_PATTERN = r"^\d{4}-(0[1-9]|1[0-2])$"
#: Row keys a table may carry: the MVP recipes publish `month_start`, tables the
#: Lakehouse tool produces carry `period`. The first one present is the key.
ROW_KEYS = ("month_start", "period")
ROW_KEY = ROW_KEYS[0]


def row_key(rows: tuple[dict[str, str], ...]) -> str:
    """The month column of this table, or a refusal if it has none."""
    for key in ROW_KEYS:
        if key in rows[0]:
            return key
    raise ScriptExecutionError(
        "data_precondition_failed", "Active table has neither month_start nor period"
    )


def table_sha256(rows: tuple[dict[str, str], ...]) -> str:
    """Hash the rows exactly as `ArtifactStore.publish` serialises them."""

    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return hashlib.sha256(buffer.getvalue().encode("utf-8")).hexdigest()


def period_keys(
    rows: tuple[dict[str, str], ...], frequency: Frequency = Frequency.MONTHLY
) -> list[str]:
    """Canonical period labels at the table's declared frequency.

    Monthly-or-coarser tables use ``YYYY-MM`` (an optional ``-01`` is accepted
    for existing artifacts). Daily and weekly tables retain their full ISO
    date; collapsing them to a month would make several observations share a
    key and made native weekly analytics impossible.
    """

    key = row_key(rows)
    periods: list[str] = []
    for index, row in enumerate(rows):
        raw = str(row.get(key, ""))
        if frequency in (Frequency.DAILY, Frequency.WEEKLY):
            try:
                parsed = date.fromisoformat(raw)
            except ValueError as exc:
                raise ScriptExecutionError(
                    "data_precondition_failed",
                    f"Row {index} has no readable period date: {raw!r}",
                ) from exc
            period = parsed.isoformat()
        else:
            if len(raw) < 7 or raw[4] != "-" or raw[8:10] not in {"", "01"}:
                raise ScriptExecutionError(
                    "data_precondition_failed",
                    f"Row {index} has no readable month_start: {raw!r}",
                )
            period = raw[:7]
        periods.append(period)
    if periods != sorted(periods) or len(set(periods)) != len(periods):
        raise ScriptExecutionError(
            "data_precondition_failed", "Active table periods are not unique and ascending"
        )
    return periods


def month_keys(rows: tuple[dict[str, str], ...]) -> list[str]:
    """Backward-compatible monthly period reader."""

    return period_keys(rows, Frequency.MONTHLY)


def resolve_window(
    months: list[str],
    start_month: str | None,
    end_month: str | None,
    *,
    frequency: Frequency = Frequency.MONTHLY,
) -> tuple[str, str, list[int]]:
    """Return `(start, end, row indices)`; the window must be inside the table and gap-free.

    `frequency` is the active table's own period grain (`table_frequency`),
    never guessed from how `months` is spelled: a quarterly table's periods
    are `YYYY-MM` strings too, at the quarter's end month, indistinguishable
    from a monthly one by pattern alone. Contiguity is checked in that grain's
    steps, so a quarterly table's `2021-03 -> 2021-06` is not read as three
    missing months.
    """

    start = start_month or months[0]
    end = end_month or months[-1]
    if start > end:
        raise ScriptExecutionError("arguments_invalid", "start_month must not be after end_month")
    if frequency in (Frequency.DAILY, Frequency.WEEKLY):
        first_month, last_month = months[0][:7], months[-1][:7]
        requested_start = start_month or first_month
        requested_end = end_month or last_month
        if requested_start < first_month or requested_end > last_month:
            raise ScriptExecutionError(
                "data_out_of_range",
                f"Window {requested_start}..{requested_end} is outside the active table",
            )
        window = [
            index for index, period in enumerate(months)
            if requested_start <= period[:7] <= requested_end
        ]
        if not window:
            raise ScriptExecutionError(
                "data_out_of_range",
                f"Window {requested_start}..{requested_end} is outside the active table",
            )
        start, end = months[window[0]], months[window[-1]]
    else:
        if start not in months or end not in months:
            raise ScriptExecutionError(
                "data_out_of_range", f"Window {start}..{end} is outside the active table"
            )
        window = [index for index, month in enumerate(months) if start <= month <= end]
    for previous, current in zip(window, window[1:]):
        if frequency is Frequency.WEEKLY:
            expected_week = (date.fromisoformat(months[previous]) + timedelta(days=7)).isocalendar()[:2]
            actual_week = date.fromisoformat(months[current]).isocalendar()[:2]
            if actual_week == expected_week:
                continue
        expected = next_period(months[previous], frequency)
        if months[current] != expected:
            raise ScriptExecutionError(
                "missing_observation",
                f"Month {expected} is missing from the active table; the tool never fills gaps",
            )
    return start, end, window


#: How many months make one step forward for month-labelled frequencies.
_PERIOD_STEP: dict[Frequency, int] = {
    Frequency.MONTHLY: 1,
    Frequency.QUARTERLY: 3,
    Frequency.YEARLY: 12,
}


def next_period(period: str, frequency: Frequency = Frequency.MONTHLY) -> str:
    """The next period after `period` at `frequency`'s own step."""

    if frequency in (Frequency.DAILY, Frequency.WEEKLY):
        try:
            current = date.fromisoformat(period)
        except ValueError as exc:
            raise ScriptExecutionError(
                "data_precondition_failed", f"Okunamayan {frequency.value} dönem: {period!r}"
            ) from exc
        days = 1 if frequency is Frequency.DAILY else 7
        return (current + timedelta(days=days)).isoformat()

    step = _PERIOD_STEP.get(frequency)
    if step is None:
        raise ScriptExecutionError(
            "data_precondition_failed",
            f"{frequency.value} bu araçta desteklenmiyor; önce uygun bir frekansa dönüştürün",
        )
    year, month = (int(part) for part in period.split("-"))
    month += step
    while month > 12:
        year, month = year + 1, month - 12
    return f"{year:04d}-{month:02d}"


def next_month(month: str) -> str:
    """Kept for API stability; `resolve_window` now calls `next_period` directly."""

    return next_period(month, Frequency.MONTHLY)


def require_series_column(rows: tuple[dict[str, str], ...], column: str) -> None:
    if column not in rows[0]:
        raise ScriptExecutionError(
            "arguments_invalid", f"Column is not in the active table: {column}"
        )
    if column in ROW_KEYS:
        raise ScriptExecutionError("arguments_invalid", f"{column} is the row key, not a series")


def cell_value(raw: object, column: str, month: str) -> float | None:
    if raw is None:
        return None
    text = str(raw).strip()
    if text == "" or text.lower() == "nan":
        return None
    try:
        value = float(text)
    except ValueError as exc:
        raise ScriptExecutionError(
            "arguments_invalid", f"{column} is not numeric at {month}: {text!r}"
        ) from exc
    return None if math.isnan(value) else value


def column_values(
    rows: tuple[dict[str, str], ...], months: list[str], window: list[int], column: str
) -> list[float | None]:
    return [cell_value(rows[index][column], column, months[index]) for index in window]


def require_no_gaps(
    values: list[float | None], months: list[str], window: list[int], column: str
) -> None:
    for offset, value in enumerate(values):
        if value is None:
            raise ScriptExecutionError(
                "missing_observation",
                f"{column} has no observation for {months[window[offset]]}; "
                "the tool never fills gaps",
            )


def runtime_semantics(context) -> dict[str, object]:
    """Confirmed column semantics inherited from the active artifact."""

    evidence = context.active_evidence or {}
    raw = evidence.get("runtime_column_semantics")
    return dict(raw) if isinstance(raw, dict) else {}


def inherited_runtime_evidence(context) -> dict[str, object]:
    """Fields that must survive every continuation version."""

    evidence = context.active_evidence or {}
    return {
        key: evidence[key]
        for key in ("runtime_column_semantics", "runtime_series", "runtime_frequency")
        if key in evidence
    }


def table_frequency(context) -> Frequency:
    """The active table's own period frequency -- never guessed from period spelling.

    Read from `runtime_frequency` in the active artifact's evidence, the same
    place `runtime_column_semantics` lives, stamped there by whichever
    producer published the table (`tools/lakehouse.py::run_lakehouse` for a
    fetch, carried forward by `inherited_runtime_evidence` for every
    continuation). Its absence means the table predates this field or was
    published by a path that has not been taught to stamp it, and every such
    path today is monthly, so the default matches -- not a guess about *this*
    table, a stated default for tables carrying no claim either way.
    """

    evidence = context.active_evidence or {}
    raw = evidence.get("runtime_frequency")
    if raw is None:
        return Frequency.MONTHLY
    try:
        return Frequency(raw)
    except ValueError as exc:
        raise ScriptExecutionError(
            "data_precondition_failed", f"Tabloda bilinmeyen frekans kaydı var: {raw!r}"
        ) from exc


def active_dataset_sha256(context) -> str:
    """Use the active binding, or hash the active table without assuming a domain."""

    value = (context.active_evidence or {}).get("dataset_sha256")
    if isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value):
        return value
    if context.active_rows:
        return table_sha256(context.active_rows)
    raise ScriptExecutionError(
        "missing_context",
        "Active artifact has neither a dataset binding nor rows to hash",
    )


def resolve_semantics(
    column: str,
    repo_root: Path,
    runtime: dict[str, object] | None = None,
) -> ColumnSemantics | None:
    """Registered or runtime-confirmed semantics, else derived semantics with the derivation's own kind.

    Until 18 Sept this returned the first lineage source for a derived column,
    so a ratio of two stocks was analysed as a stock. `column_semantics.derived_semantics`
    now says what the column is -- a ratio, a change, a deflated stock -- and the
    transform rules read that. Runtime semantics confirmed by the user for an
    onboarded series take precedence, as in `resolve`. All three analytics tools
    go through here, so they cannot disagree about a column.
    """

    return derived_semantics(column, repo_root=repo_root, runtime=runtime)


def choose_transform(
    column: str,
    requested: str,
    semantics: ColumnSemantics | None,
    rule: Callable[[str], TransformKind],
) -> tuple[TransformKind, str]:
    """`(kind, origin)`; `auto` needs registered semantics and a `ready` series."""

    if semantics is not None and semantics.status != "ready":
        raise ScriptExecutionError(
            "arguments_invalid",
            f"{column} is registered with status {semantics.status!r}; only ready "
            "series may be analysed",
        )
    if requested != "auto":
        return requested, "explicit"  # type: ignore[return-value]
    if semantics is None:
        raise ScriptExecutionError(
            "arguments_invalid",
            f"{column} is not a registered series, so 'auto' cannot choose a "
            "transform; state transform explicitly",
        )
    return rule(semantics.stock_or_flow), "registry"


def transformed_series(
    values: list[float], months_in_window: list[str], column: str, kind: TransformKind
) -> tuple[list[float], list[float], list[str], list[int]]:
    """Apply `kind`; drop the undefined first element; refuse any other hole.

    Returns `(transformed, original, months, offsets)` over the analysed rows,
    where `offsets` index into the window.
    """

    transformed = apply_transform(values, kind)
    offsets = [offset for offset in range(len(values)) if offset > 0 or kind == "none"]
    for offset in offsets:
        if transformed[offset] is None:
            raise ScriptExecutionError(
                "transform_undefined",
                f"{kind} is undefined for {column} at {months_in_window[offset]}",
            )
    return (
        [float(transformed[offset]) for offset in offsets],  # type: ignore[arg-type]
        [values[offset] for offset in offsets],
        [months_in_window[offset] for offset in offsets],
        offsets,
    )


def evidence_binding(
    columns: list[str],
    repo_root: Path,
    runtime: dict[str, object] | None = None,
) -> tuple[list[str], list[str]]:
    """`(series_ids, source urls)` for the registered series behind the columns."""

    items = [
        item
        for column in columns
        for item in lineage(column, repo_root=repo_root, runtime=runtime)
    ]
    series_ids = list(dict.fromkeys(item.series_id for item in items))
    sources = list(dict.fromkeys(item.source_url for item in items))
    return series_ids, sources
