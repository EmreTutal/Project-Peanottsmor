"""`filter_months@1.0.0`: keep the periods a named predicate accepts.

Section 5d gave this one its shape in advance: `filter_months(predicate_id,
threshold)` -- "a named predicate, not an expression". The distinction is not
cosmetic. A closed set of six predicates over one column and one scalar is
something a verifier can re-evaluate; `value > 0.5 and month.endswith('-12')` is
not, and once one comparison is accepted as a string there is no principled
place to stop.

Two of the six take no threshold. `increased` and `decreased` read a delta
column, which is how Q01's "faiz kaç ayda düştü" is expressed here:
`delta(rate) -> filter_months(rate_delta, decreased)`.

This is the first operator that changes rows rather than adding a column, which
is why `OperatorStep.produced_column` was allowed to be empty from the start.

**A period with no value is dropped and counted.** It cannot satisfy a
predicate, and keeping it would put a row in a "months where X" table that does
not meet X. The count travels as a warning, because silently dropping months is
how a table starts under-reporting without anyone seeing a reason.
"""

from __future__ import annotations

from collections.abc import Callable
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from ...contracts import DerivedTable, ScriptRef
from .base import (
    FILTER_MATCHED_NO_PERIOD,
    PREDICATE_UNKNOWN,
    OperatorError,
    OperatorOutcome,
    cell_decimal,
    replace_rows,
    require_column,
)

SCRIPT_REF = ScriptRef(script_id="filter_months", version="1.0.0")

_ZERO = Decimal("0")

#: The closed set. A predicate needing a threshold is paired with `True` here,
#: so asking for one without it -- or supplying one to `increased` -- is a
#: refusal rather than a silently ignored argument.
PREDICATES: dict[str, tuple[Callable[[Decimal, Decimal | None], bool], bool]] = {
    "above": (lambda value, threshold: value > threshold, True),
    "below": (lambda value, threshold: value < threshold, True),
    "at_least": (lambda value, threshold: value >= threshold, True),
    "at_most": (lambda value, threshold: value <= threshold, True),
    "increased": (lambda value, _threshold: value > _ZERO, False),
    "decreased": (lambda value, _threshold: value < _ZERO, False),
}


def missing_value_warning(column: str, periods: int) -> str:
    return (
        f"{column!r} kolonunda {periods} dönemin değeri olmadığı için koşul "
        "değerlendirilemedi ve bu dönemler tabloda tutulmadı."
    )


class FilterMonthsParams(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    column: str = Field(min_length=1)
    predicate_id: str = Field(min_length=1)

    #: Required by four of the six predicates and refused by the other two.
    threshold: float | None = None


def apply_filter_months(params: BaseModel, table: DerivedTable) -> OperatorOutcome:
    if not isinstance(params, FilterMonthsParams):
        raise TypeError("FilterMonthsParams is required")

    require_column(table, params.column)
    entry = PREDICATES.get(params.predicate_id)
    if entry is None:
        known = ", ".join(sorted(PREDICATES))
        raise OperatorError(
            PREDICATE_UNKNOWN,
            f"{params.predicate_id!r} tanımlı bir koşul değil; "
            f"kullanılabilir koşullar: {known}",
        )
    predicate, needs_threshold = entry
    if needs_threshold and params.threshold is None:
        raise OperatorError(
            "arguments_invalid",
            f"{params.predicate_id!r} koşulu bir eşik değeri gerektirir",
        )
    if not needs_threshold and params.threshold is not None:
        # An ignored argument is how a planner comes to believe a threshold was
        # applied when it never was.
        raise OperatorError(
            "arguments_invalid",
            f"{params.predicate_id!r} koşulu eşik değeri almaz",
        )

    threshold = None if params.threshold is None else Decimal(str(params.threshold))
    kept: list[dict[str, str | float | None]] = []
    missing = 0
    for row in table.rows:
        value = cell_decimal(row, params.column)
        if value is None:
            missing += 1
            continue
        if predicate(value, threshold):
            kept.append(dict(row))

    if not kept:
        # A refusal rather than an empty table, and the trade is stated because
        # it is a real one. "No month met it" is a true finding, but a zero-row
        # table breaks every operator after this one and the artifact store
        # cannot hold it. The evaluated count travels in the message so the
        # narrator can say the condition held nowhere -- not that the question
        # was wrong -- and the planner can widen the threshold or the window.
        raise OperatorError(
            FILTER_MATCHED_NO_PERIOD,
            f"{params.column!r} kolonunda {params.predicate_id!r} koşulunu "
            f"sağlayan dönem yok; {len(table.rows) - missing} dönem değerlendirildi",
        )

    arguments: dict[str, str | float] = {
        "column": params.column,
        "predicate_id": params.predicate_id,
    }
    if params.threshold is not None:
        arguments["threshold"] = params.threshold

    warnings = (missing_value_warning(params.column, missing),) if missing else ()
    return OperatorOutcome(
        table=replace_rows(table, rows=kept, producer=SCRIPT_REF, arguments=arguments),
        warnings_tr=warnings,
    )
