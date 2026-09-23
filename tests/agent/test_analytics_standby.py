"""The warm, reused analytics worker gives the same results cold spawns give (TICKET-PERF-001/003)."""

from __future__ import annotations

import time
from dataclasses import replace
from unittest.mock import patch

import pytest

from peanottsmor.agent import executor
from peanottsmor.agent.contracts import AgentBudget, ToolAgentAction
from peanottsmor.agent.executor import (
    REUSE_ENV,
    STANDBY_ENV,
    execute_action,
    prime_analytics_standby,
)
from peanottsmor.contracts import ExecutionStatus
from peanottsmor.evidence.artifacts import LoadedArtifact
from peanottsmor.tools.registry import TOOL_REGISTRY
from tests.support.agent import NPL, NPL_COL, TOTAL_CREDIT, TOTAL_CREDIT_COL, make_runtime


def _hanging_runner(*args, **kwargs):
    time.sleep(30.0)


def _raising_runner(*args, **kwargs):
    raise ValueError("bench boom")


@pytest.fixture(autouse=True)
def _no_leftover_worker(monkeypatch):
    monkeypatch.delenv(STANDBY_ENV, raising=False)
    monkeypatch.delenv(REUSE_ENV, raising=False)
    _drop_idle()
    yield
    _drop_idle()


def _drop_idle() -> None:
    taken, executor._idle = executor._idle, None
    if taken is not None:
        executor._discard_worker(taken.process, taken.conn)


def _idle_process():
    return executor._idle.process if executor._idle is not None else None


def _budget() -> AgentBudget:
    return AgentBudget(max_tool_runtime_seconds=120.0, max_runtime_seconds=300.0)


def _active(tmp_path, *, start: str = "2022-01", end: str = "2022-06") -> LoadedArtifact:
    """A real two-series table, read in-process (lakehouse runs without a worker)."""

    fetch = ToolAgentAction(
        action="lakehouse",
        thought_tr="Veri getir",
        goal_tr="Ham tablo",
        planned_step_id="s0",
        outputs_for=("d0",),
        arguments={
            "series_ids": [NPL, TOTAL_CREDIT],
            "start_month": start,
            "end_month": end,
        },
    )
    outcome = execute_action(
        fetch, step_index=1, active=None, runtime=make_runtime(tmp_path),
        budget=_budget(), run_id="run_standby",
    )
    assert outcome.active is not None
    return outcome.active


def _ratio_action() -> ToolAgentAction:
    return ToolAgentAction(
        action="compute",
        thought_tr="Oran hesapla",
        goal_tr="Oran kolonu",
        planned_step_id="s1",
        outputs_for=("d1",),
        arguments={"operation": "ratio", "column": NPL_COL, "other_column": TOTAL_CREDIT_COL},
    )


def _run(tmp_path, *, budget: AgentBudget | None = None, action=None, active=None):
    return execute_action(
        action or _ratio_action(),
        step_index=2,
        active=active or _active(tmp_path),
        runtime=make_runtime(tmp_path),
        budget=budget or _budget(),
        run_id="run_standby",
    )


def _comparable(outcome) -> tuple[object, ...]:
    observation = outcome.observation
    rows = outcome.active.rows if outcome.active is not None else None
    return (
        observation.status,
        observation.error_code,
        observation.summary,
        observation.warnings_tr,
        observation.verified_answer_tr,
        rows,
    )


def _analytics_sequence() -> list[ToolAgentAction]:
    ratio = f"{NPL_COL}_share_of_{TOTAL_CREDIT_COL}"

    def act(action, **arguments):
        return ToolAgentAction(
            action=action, thought_tr="t", goal_tr="g", planned_step_id="s1",
            outputs_for=("d1",), arguments=arguments,
        )

    # Every tool that runs in the worker: compute (single and batched),
    # anomaly, change_detection, causality.
    return [
        _ratio_action(),
        act("compute", operation="delta", column=ratio),
        act("compute", operations=[
            {"operation": "pct_change", "column": NPL_COL},
            {"operation": "pct_change", "column": TOTAL_CREDIT_COL},
        ]),
        act("anomaly", column=ratio),
        act("change_detection", column=ratio),
        act(
            "causality", cause_column=NPL_COL, effect_column=TOTAL_CREDIT_COL,
            hypothesis_tr="Takipteki alacaklar toplam kredileri etkiler",
            claim_level="association",
        ),
    ]


def _run_sequence(tmp_path) -> list[tuple[object, ...]]:
    # Long enough that anomaly and change_detection reach a result rather
    # than refusing with insufficient_data.
    active = _active(tmp_path, start="2021-01", end="2025-12")
    results = []
    for action in _analytics_sequence():
        outcome = _run(tmp_path, action=action, active=active)
        results.append(_comparable(outcome))
        active = outcome.active
    return results


def test_a_sequence_on_the_reused_worker_equals_cold_spawns(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv(STANDBY_ENV, "0")
    cold = _run_sequence(tmp_path / "cold")
    assert executor._idle is None

    monkeypatch.setenv(STANDBY_ENV, "1")
    prime_analytics_standby()
    warm = _run_sequence(tmp_path / "warm")

    assert cold[0][0] is ExecutionStatus.OK
    assert warm == cold


def test_consecutive_calls_run_on_the_same_warm_worker(tmp_path) -> None:
    prime_analytics_standby()
    worker = _idle_process()

    _run(tmp_path)
    _run(tmp_path)

    assert _idle_process() is worker
    assert worker.is_alive()


def test_a_dead_idle_worker_falls_back_to_a_fresh_one(tmp_path) -> None:
    prime_analytics_standby()
    _idle_process().terminate()
    _idle_process().join(timeout=5.0)

    outcome = _run(tmp_path)

    assert outcome.observation.status is ExecutionStatus.OK


def test_a_timeout_terminates_the_worker_and_the_next_call_still_works(tmp_path) -> None:
    prime_analytics_standby()
    worker = _idle_process()
    hanging = replace(TOOL_REGISTRY["compute"], handler=_hanging_runner)

    with patch.dict("peanottsmor.tools.registry.TOOL_REGISTRY", {"compute": hanging}):
        outcome = _run(
            tmp_path, budget=AgentBudget(max_tool_runtime_seconds=0.5, max_runtime_seconds=5.0)
        )

    assert outcome.observation.error_code == "timeout"
    assert outcome.published_table is None
    worker.join(timeout=5.0)
    assert not worker.is_alive()
    assert _idle_process() is not worker

    assert _run(tmp_path).observation.status is ExecutionStatus.OK


def test_a_raising_tool_fails_as_before_and_keeps_the_worker(tmp_path, monkeypatch) -> None:
    raising = replace(TOOL_REGISTRY["compute"], handler=_raising_runner)
    with patch.dict("peanottsmor.tools.registry.TOOL_REGISTRY", {"compute": raising}):
        monkeypatch.setenv(STANDBY_ENV, "0")
        cold = _run(tmp_path / "cold")
        monkeypatch.setenv(STANDBY_ENV, "1")
        prime_analytics_standby()
        worker = _idle_process()
        warm = _run(tmp_path / "warm")

    assert cold.observation.error_code == "execution_failed"
    assert _comparable(warm) == _comparable(cold)
    assert _idle_process() is worker


def test_a_busy_worker_is_not_waited_for(tmp_path) -> None:
    prime_analytics_standby()
    job = (_hanging_runner, {}, tmp_path, None, "run", None)

    first = executor._start_worker(job)
    second = executor._start_worker(job)

    try:
        assert first.process is not second.process
    finally:
        for handle in (first, second):
            executor._discard_worker(handle.process, handle.conn)


def test_the_worker_is_recycled_after_its_job_limit(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(executor, "_MAX_JOBS_PER_WORKER", 2)
    prime_analytics_standby()
    worker = _idle_process()

    _run(tmp_path)
    assert _idle_process() is worker
    _run(tmp_path)

    assert _idle_process() is not worker
    worker.join(timeout=5.0)
    assert not worker.is_alive()


def test_the_reuse_switch_restores_single_use_workers(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv(REUSE_ENV, "0")
    prime_analytics_standby()
    worker = _idle_process()

    _run(tmp_path)

    worker.join(timeout=5.0)
    assert not worker.is_alive()  # it ran one job and exited
    assert _idle_process() is not None and _idle_process() is not worker


def test_the_standby_switch_never_starts_a_worker_ahead(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv(STANDBY_ENV, "0")
    prime_analytics_standby()
    assert executor._idle is None

    _run(tmp_path)

    assert executor._idle is None


class _JobPipe:
    def __init__(self, jobs):
        self.jobs = list(jobs)

    def recv(self):
        if not self.jobs:
            raise EOFError
        return self.jobs.pop(0)

    def send(self, _item):
        pass


def _loop_with_fingerprints(monkeypatch, fingerprints, jobs):
    """Run `_worker_loop` in-process; record, per job, whether the catalog was re-read."""

    import peanottsmor.catalog as catalog
    import peanottsmor.verification.series as series

    events: list[str] = []
    values = iter(fingerprints)
    monkeypatch.setattr(executor, "_catalog_fingerprint", lambda: next(values))
    monkeypatch.setattr(series, "default_catalog", lambda: ())
    monkeypatch.setattr(catalog.load_catalog, "cache_clear", lambda: events.append("cleared"))
    monkeypatch.setattr(
        executor, "_execute_job", lambda *job: events.append(f"job:{job[-2]}") or (True, None)
    )

    executor._worker_loop(_JobPipe(jobs))
    return events


def _job(run_id: str) -> tuple[object, ...]:
    return ("runner", {}, "root", None, run_id, None)


def test_a_worker_keeps_its_catalog_while_the_files_are_unchanged(monkeypatch) -> None:
    events = _loop_with_fingerprints(
        monkeypatch, [("a", 1, 1)] * 3, [_job("r1"), _job("r2"), None]
    )

    assert events == ["job:r1", "job:r2"]


def test_a_worker_rereads_the_catalog_when_its_files_changed(monkeypatch) -> None:
    events = _loop_with_fingerprints(
        monkeypatch, [("a", 1, 1), ("a", 1, 1), ("a", 2, 1)], [_job("r1"), _job("r2"), None]
    )

    assert events == ["job:r1", "cleared", "job:r2"]
