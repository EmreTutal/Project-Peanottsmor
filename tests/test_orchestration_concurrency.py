"""GUVENLIK_GUARDRAIL_PLANI.md section 8: per-identity rate limiting and a
global concurrency cap on new orchestrator runs. Uses a fake, manually
advanced clock so the rate-limiter tests exercise real time windows without
real sleeps.
"""

from __future__ import annotations

import tempfile
import threading
from pathlib import Path

import pytest

from peanottsmor.contracts import ExecuteSelection, QuestionRequest, ScriptRef
from peanottsmor.evidence import ArtifactStore
from peanottsmor.llm import SelectorOutcome
from peanottsmor.orchestration import answer_question
from peanottsmor.orchestration.concurrency import (
    ConcurrencyLimitExceeded,
    GlobalConcurrencyGuard,
    IdentityRateLimiter,
    RateLimitExceeded,
)
from peanottsmor.scripts.registry import build_registry

ROOT = Path(__file__).resolve().parents[1]
Q01 = ScriptRef(script_id="analyze_housing_credit_rate", version="1.0.0")


@pytest.fixture
def tmp_path():
    temp_root = ROOT / "runtime" / "tmp"
    temp_root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="concurrency_", dir=temp_root) as directory:
        yield Path(directory)


class _FixedSelector:
    def select(self, request, descriptors, active_metadata):
        return SelectorOutcome(ExecuteSelection(
            decision="execute", script_ref=Q01,
            arguments={"start_month": "2021-01", "end_month": "2021-02"},
        ))


def _ask(tmp_path, *, session_id, command_id, rate_limiter=None, concurrency_guard=None):
    store = ArtifactStore(ROOT, artifact_root=tmp_path / "artifacts", temp_root=tmp_path / "tmp")
    return answer_question(
        QuestionRequest(question_tr="2021 Ocak–Şubat konut kredisi ve faizini göster."),
        selector=_FixedSelector(),
        registry=build_registry(),
        artifact_store=store,
        repo_root=ROOT,
        session_id=session_id,
        command_id=command_id,
        database_path=tmp_path / "state.sqlite3",
        rate_limiter=rate_limiter,
        concurrency_guard=concurrency_guard,
    )


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


# ---------------------------------------------------------------------------
# IdentityRateLimiter
# ---------------------------------------------------------------------------


def test_stays_under_the_per_window_limit() -> None:
    clock = FakeClock()
    limiter = IdentityRateLimiter(max_per_window=3, window_seconds=60.0, clock=clock)
    for _ in range(3):
        limiter.check_and_record("session_a")
        clock.advance(1.0)


def test_the_fourth_attempt_within_the_window_is_refused() -> None:
    clock = FakeClock()
    limiter = IdentityRateLimiter(max_per_window=3, window_seconds=60.0, clock=clock)
    for _ in range(3):
        limiter.check_and_record("session_a")
    with pytest.raises(RateLimitExceeded):
        limiter.check_and_record("session_a")


def test_old_attempts_outside_the_window_free_up_budget() -> None:
    clock = FakeClock()
    limiter = IdentityRateLimiter(max_per_window=3, window_seconds=60.0, clock=clock)
    for _ in range(3):
        limiter.check_and_record("session_a")
    clock.advance(61.0)
    limiter.check_and_record("session_a")  # would have refused without the advance


def test_identities_have_independent_budgets() -> None:
    clock = FakeClock()
    limiter = IdentityRateLimiter(max_per_window=1, window_seconds=60.0, clock=clock)
    limiter.check_and_record("session_a")
    limiter.check_and_record("session_b")  # different identity, own budget
    with pytest.raises(RateLimitExceeded):
        limiter.check_and_record("session_a")


# ---------------------------------------------------------------------------
# GlobalConcurrencyGuard
# ---------------------------------------------------------------------------


def test_stays_under_the_concurrency_cap() -> None:
    guard = GlobalConcurrencyGuard(max_concurrent=2)
    guard.acquire()
    guard.acquire()


def test_exceeding_the_cap_is_refused() -> None:
    guard = GlobalConcurrencyGuard(max_concurrent=2)
    guard.acquire()
    guard.acquire()
    with pytest.raises(ConcurrencyLimitExceeded):
        guard.acquire()


def test_release_frees_a_slot_for_the_next_acquire() -> None:
    guard = GlobalConcurrencyGuard(max_concurrent=1)
    guard.acquire()
    with pytest.raises(ConcurrencyLimitExceeded):
        guard.acquire()
    guard.release()
    guard.acquire()  # the freed slot is usable again


def test_release_below_zero_does_not_go_negative() -> None:
    guard = GlobalConcurrencyGuard(max_concurrent=1)
    guard.release()  # never acquired -- must not underflow to -1
    guard.acquire()
    with pytest.raises(ConcurrencyLimitExceeded):
        guard.acquire()


def test_concurrent_acquires_never_exceed_the_cap() -> None:
    guard = GlobalConcurrencyGuard(max_concurrent=4)
    accepted = []
    lock = threading.Lock()

    def worker() -> None:
        try:
            guard.acquire()
        except ConcurrencyLimitExceeded:
            return
        with lock:
            accepted.append(1)

    threads = [threading.Thread(target=worker) for _ in range(20)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert len(accepted) == 4


# ---------------------------------------------------------------------------
# Integration: answer_question actually enforces an injected limiter/guard,
# not just the standalone classes above.
# ---------------------------------------------------------------------------


def test_answer_question_refuses_once_the_injected_rate_limit_is_exhausted(tmp_path) -> None:
    limiter = IdentityRateLimiter(max_per_window=1, window_seconds=60.0)
    first = _ask(tmp_path, session_id="s1", command_id="cmd1", rate_limiter=limiter)
    assert first.status.value == "ok"

    second = _ask(tmp_path, session_id="s1", command_id="cmd2", rate_limiter=limiter)
    assert second.error_code == "rate_limited"


def test_answer_question_refuses_once_the_injected_concurrency_cap_is_reached(tmp_path) -> None:
    guard = GlobalConcurrencyGuard(max_concurrent=1)
    guard.acquire()  # simulate a run already in flight
    try:
        blocked = _ask(tmp_path, session_id="s1", command_id="cmd1", concurrency_guard=guard)
        assert blocked.error_code == "rate_limited"
    finally:
        guard.release()


def test_answer_question_releases_the_concurrency_slot_after_a_normal_run(tmp_path) -> None:
    guard = GlobalConcurrencyGuard(max_concurrent=1)
    first = _ask(tmp_path, session_id="s1", command_id="cmd1", concurrency_guard=guard)
    assert first.status.value == "ok"

    # The slot from the first call must already be released -- a second,
    # independent run should not be refused just because the first one ran.
    second = _ask(tmp_path, session_id="s2", command_id="cmd2", concurrency_guard=guard)
    assert second.status.value == "ok"


def test_different_sessions_have_independent_rate_budgets(tmp_path) -> None:
    limiter = IdentityRateLimiter(max_per_window=1, window_seconds=60.0)
    first = _ask(tmp_path, session_id="s1", command_id="cmd1", rate_limiter=limiter)
    assert first.status.value == "ok"

    other_session = _ask(tmp_path, session_id="s2", command_id="cmd2", rate_limiter=limiter)
    assert other_session.status.value == "ok"
