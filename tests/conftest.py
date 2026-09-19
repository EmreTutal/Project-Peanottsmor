"""Test-suite-wide fixtures.

`orchestration/langgraph_adapter.py` keeps two process-wide singletons (an
`IdentityRateLimiter` and a `GlobalConcurrencyGuard`, GUVENLIK_GUARDRAIL_PLANI.md
section 8) so the limits they enforce mean something across real calls in one
running process. A test suite is not that: dozens of test files call
`answer_question` independently, and letting one test's calls count against
another's budget makes the pass/fail of an unrelated test depend on run
order. Reset both to fresh instances before every test so each test gets its
own budget, the same as a fresh process would.
"""

from __future__ import annotations

import pytest

from peanottsmor.orchestration import langgraph_adapter


@pytest.fixture(autouse=True)
def _fresh_run_budgets(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        langgraph_adapter, "_DEFAULT_RATE_LIMITER", langgraph_adapter.IdentityRateLimiter()
    )
    monkeypatch.setattr(
        langgraph_adapter,
        "_DEFAULT_CONCURRENCY_GUARD",
        langgraph_adapter.GlobalConcurrencyGuard(),
    )
