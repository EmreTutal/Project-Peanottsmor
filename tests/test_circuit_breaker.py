"""GUVENLIK_GUARDRAIL_PLANI.md section 8: a single-process circuit breaker
around the MIA selector call. Uses a fake, manually-advanced clock so the
tests exercise real time thresholds without real sleeps.
"""

from __future__ import annotations

import pytest

from peanottsmor.llm.circuit_breaker import CircuitBreaker, CircuitOpenError


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def _breaker(clock: FakeClock) -> CircuitBreaker:
    return CircuitBreaker(
        failure_threshold=5, window_seconds=60.0, cooldown_seconds=30.0, clock=clock
    )


def test_stays_closed_under_the_failure_threshold() -> None:
    clock = FakeClock()
    breaker = _breaker(clock)
    for _ in range(4):
        breaker.before_call()
        breaker.record_failure()
        clock.advance(1.0)
    breaker.before_call()  # 5th call still allowed; only 4 failures recorded so far


def test_opens_after_five_failures_within_the_window() -> None:
    clock = FakeClock()
    breaker = _breaker(clock)
    for _ in range(5):
        breaker.before_call()
        breaker.record_failure()
        clock.advance(1.0)
    with pytest.raises(CircuitOpenError):
        breaker.before_call()


def test_old_failures_outside_the_window_do_not_count() -> None:
    clock = FakeClock()
    breaker = _breaker(clock)
    for _ in range(4):
        breaker.before_call()
        breaker.record_failure()
    clock.advance(61.0)  # first 4 failures are now outside the 60s window
    breaker.before_call()
    breaker.record_failure()  # only 1 failure inside the current window
    breaker.before_call()  # still closed


def test_cooldown_then_single_half_open_trial() -> None:
    clock = FakeClock()
    breaker = _breaker(clock)
    for _ in range(5):
        breaker.before_call()
        breaker.record_failure()
    with pytest.raises(CircuitOpenError):
        breaker.before_call()
    clock.advance(30.0)  # cooldown elapsed
    breaker.before_call()  # the one allowed half-open trial
    with pytest.raises(CircuitOpenError):
        breaker.before_call()  # a second concurrent call must not sneak through


def test_successful_half_open_trial_closes_the_breaker() -> None:
    clock = FakeClock()
    breaker = _breaker(clock)
    for _ in range(5):
        breaker.before_call()
        breaker.record_failure()
    clock.advance(30.0)
    breaker.before_call()
    breaker.record_success()
    breaker.before_call()  # closed again, no restriction


def test_failed_half_open_trial_reopens_for_a_full_cooldown() -> None:
    clock = FakeClock()
    breaker = _breaker(clock)
    for _ in range(5):
        breaker.before_call()
        breaker.record_failure()
    clock.advance(30.0)
    breaker.before_call()
    breaker.record_failure()  # the trial itself failed
    with pytest.raises(CircuitOpenError):
        breaker.before_call()
    clock.advance(29.9)
    with pytest.raises(CircuitOpenError):
        breaker.before_call()
    clock.advance(0.2)
    breaker.before_call()  # new cooldown elapsed, half-open again


def test_success_resets_accumulated_failures() -> None:
    clock = FakeClock()
    breaker = _breaker(clock)
    for _ in range(4):
        breaker.before_call()
        breaker.record_failure()
    breaker.before_call()
    breaker.record_success()
    for _ in range(4):
        breaker.before_call()
        breaker.record_failure()
    breaker.before_call()  # still closed: only 4 failures since the reset
