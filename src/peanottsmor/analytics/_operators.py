"""Shared operator execution for the agent's compute tool.

Section 5d describes a plan step as a composition of named, versioned operators.
A tool that ran an operator inline would have to decide for itself what an
`OperatorError` means to the run and where the operator's warnings go. Both
answers belong to the run rather than to any one tool, so they are written
here once: a refusal keeps the operator's own error code, and warnings are
accumulated across the steps of a run instead of being returned per step -- a
zero denominator in the third step is something the reader of the whole answer
needs told once.
"""

from __future__ import annotations

from collections.abc import Callable

from ..contracts import DerivedTable
from .operators.base import OperatorError, OperatorOutcome
from .runtime import AnalysisError as ScriptExecutionError


def step(
    outcome_factory: Callable[[], OperatorOutcome], warnings: list[str]
) -> DerivedTable:
    """Run one operator, collecting its warnings and translating its refusals."""

    try:
        outcome = outcome_factory()
    except OperatorError as exc:
        raise ScriptExecutionError(exc.error_code, str(exc)) from exc
    warnings.extend(outcome.warnings_tr)
    return outcome.table
