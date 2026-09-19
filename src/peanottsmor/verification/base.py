"""What a verifier is given, and how it states a verdict.

This package is not `validation`. That one checks the dataset before a run: is
the input file the one we pinned, are the columns present, is the coverage
right. This one checks a *result* after a run: does the produced table actually
have the properties the answer claims.

The distinction that makes verification worth anything is independence. A
verifier never imports a recipe's helpers and never re-uses its intermediate
values; it is handed the published table and recomputes the property from it. A
check that called the same function as the recipe would agree with it even when
both are wrong.

Three rules the check constructors enforce for free:

* A blocking failure must name a `failure_code`, because the engine routes on
  that code and a failure nobody can route on stops the run for no stated reason.
* A verifier that could not run reports `NOT_TESTABLE`, which counts as
  blocking. Not running is never the same as passing.
* `NOT_APPLICABLE` is for a property the request genuinely does not have — not
  for one we failed to look at.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from decimal import Decimal, InvalidOperation

from pydantic import BaseModel, ConfigDict, Field

from ..contracts import DerivedTable, ScriptRef
from ..contracts.common import AssertionStatus
from ..contracts.orchestration import VerificationCheck


class VerificationInput(BaseModel):
    """Everything a verifier may look at, and nothing the recipe kept privately.

    `parent_rows` is the table this step continued, when there was one: a
    continuation is verified against what it claims to have preserved.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    run_id: str = Field(min_length=1)
    script_ref: ScriptRef
    arguments: dict[str, object] = Field(default_factory=dict)

    table_rows: tuple[dict[str, object], ...] = Field(min_length=1)
    summary: dict[str, object] = Field(default_factory=dict)
    evidence: dict[str, object] = Field(default_factory=dict)
    warnings_tr: tuple[str, ...] = ()
    sources: tuple[str, ...] = ()

    parent_rows: tuple[dict[str, object], ...] | None = None

    #: The produced table with its lineage, when an operator produced it.
    #:
    #: A recipe's properties are all readable from `table_rows`; an operator's
    #: are not. "Is this column the delta of that one" needs to know which
    #: operator claimed it, at which version, from which input and with which
    #: parameters -- and that record lives in `DerivedColumn`, not in the row.
    #: Verifiers still recompute from the rows; this only tells them what the
    #: table says about itself, which is exactly the claim they are checking.
    derived_table: DerivedTable | None = None

    #: The reference month the user actually stated, when the extractor found
    #: exactly one. `None` means the question named no month.
    requested_reference_month: str | None = None
    #: The data root the run read from. `None` means this repository's own; a
    #: generic verifier that re-reads the catalog or the lakehouse must re-read
    #: the root the run used, or it verifies a different lakehouse than it claims.
    repo_root: Path | None = None

    @property
    def columns(self) -> tuple[str, ...]:
        return tuple(self.table_rows[0])

    @property
    def parent_columns(self) -> tuple[str, ...]:
        return tuple(self.parent_rows[0]) if self.parent_rows else ()


Verifier = Callable[[VerificationInput], VerificationCheck]


def passed(
    verifier_id: str, expected_rule: str, *, observed: object = None, **extra: object
) -> VerificationCheck:
    return VerificationCheck(
        check_id=verifier_id,
        verifier_id=verifier_id,
        status=AssertionStatus.PASSED,
        severity="blocking",
        expected_rule=expected_rule,
        observed=_scalar(observed),
        **extra,
    )


def failed(
    verifier_id: str,
    expected_rule: str,
    *,
    failure_code: str,
    observed: object = None,
    **extra: object,
) -> VerificationCheck:
    return VerificationCheck(
        check_id=verifier_id,
        verifier_id=verifier_id,
        status=AssertionStatus.FAILED,
        severity="blocking",
        failure_code=failure_code,
        expected_rule=expected_rule,
        observed=_scalar(observed),
        **extra,
    )


def warned(
    verifier_id: str, expected_rule: str, *, observed: object = None, **extra: object
) -> VerificationCheck:
    """A property worth reporting that does not stop the run."""
    return VerificationCheck(
        check_id=verifier_id,
        verifier_id=verifier_id,
        status=AssertionStatus.WARNING,
        severity="warning",
        expected_rule=expected_rule,
        observed=_scalar(observed),
        **extra,
    )


def not_applicable(
    verifier_id: str, expected_rule: str, *, observed: object = None, **extra: object
) -> VerificationCheck:
    """The request does not have this property to check at all."""
    return VerificationCheck(
        check_id=verifier_id,
        verifier_id=verifier_id,
        status=AssertionStatus.NOT_APPLICABLE,
        severity="warning",
        expected_rule=expected_rule,
        observed=_scalar(observed),
        **extra,
    )


def not_testable(
    verifier_id: str, expected_rule: str, *, failure_code: str, observed: object = None
) -> VerificationCheck:
    """The check could not run. Blocking, so nothing is claimed on its behalf."""
    return VerificationCheck(
        check_id=verifier_id,
        verifier_id=verifier_id,
        status=AssertionStatus.NOT_TESTABLE,
        severity="blocking",
        failure_code=failure_code,
        expected_rule=expected_rule,
        observed=_scalar(observed),
    )


def _scalar(value: object) -> str | int | float | bool | None:
    """Keep `observed` readable: anything structured becomes its own summary."""
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


def month_key(row: dict[str, object]) -> str:
    """`2021-01-01` -> `2021-01`. Raises if the row has no month at all."""
    raw = row.get("month_start")
    if not isinstance(raw, str) or len(raw) < 7:
        raise ValueError(f"month_start okunamadı: {raw!r}")
    return raw[:7]


def decimal_of(value: object) -> Decimal:
    """Read a table cell as an exact decimal, never as binary float arithmetic."""
    try:
        return Decimal(str(value))
    except (InvalidOperation, TypeError) as exc:
        raise ValueError(f"sayı okunamadı: {value!r}") from exc


def month_range(start_month: str, end_month: str) -> tuple[str, ...]:
    """Every month from start to end inclusive, computed without the recipe.

    Written out here rather than imported so the expected row count comes from
    a different source than the one that produced the rows.
    """
    start_year, start_index = (int(part) for part in start_month.split("-"))
    end_year, end_index = (int(part) for part in end_month.split("-"))
    months: list[str] = []
    year, index = start_year, start_index
    while (year, index) <= (end_year, end_index):
        months.append(f"{year:04d}-{index:02d}")
        index += 1
        if index == 13:
            year, index = year + 1, 1
    return tuple(months)
