"""The pre-started analytics worker gives the same result a cold spawn gives."""

from __future__ import annotations

import time
from dataclasses import replace
from unittest.mock import patch

import pytest

from peanottsmor.agent import executor
from peanottsmor.agent.contracts import AgentBudget, ToolAgentAction
from peanottsmor.agent.executor import STANDBY_ENV, execute_action, prime_analytics_standby
from peanottsmor.contracts import ExecutionStatus
from peanottsmor.evidence.artifacts import LoadedArtifact
from peanottsmor.tools.registry import TOOL_REGISTRY
from tests.support.agent import NPL, NPL_COL, TOTAL_CREDIT, TOTAL_CREDIT_COL, make_runtime


def _hanging_runner(*args, **kwargs):
    time.sleep(30.0)


@pytest.fixture(autouse=True)
def _no_leftover_standby(monkeypatch):
    monkeypatch.delenv(STANDBY_ENV, raising=False)
    _drop_standby()
    yield
    _drop_standby()


def _drop_standby() -> None:
    taken, executor._standby = executor._standby, None
    if taken is not None:
        executor._discard_worker(*taken)


def _budget() -> AgentBudget:
    return AgentBudget(max_tool_runtime_seconds=120.0, max_runtime_seconds=300.0)


def _active(tmp_path) -> LoadedArtifact:
    """A real two-series table, read in-process (lakehouse runs without a worker)."""

    fetch = ToolAgentAction(
        action="lakehouse",
        thought_tr="Veri getir",
        goal_tr="Ham tablo",
        planned_step_id="s0",
        outputs_for=("d0",),
        arguments={
            "series_ids": [NPL, TOTAL_CREDIT],
            "start_month": "2022-01",
            "end_month": "2022-06",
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


def _run(tmp_path, *, budget: AgentBudget | None = None):
    return execute_action(
        _ratio_action(),
        step_index=2,
        active=_active(tmp_path),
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


def test_a_standby_served_call_equals_a_cold_spawned_one(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv(STANDBY_ENV, "0")
    cold = _run(tmp_path / "cold")
    assert executor._standby is None

    monkeypatch.setenv(STANDBY_ENV, "1")
    prime_analytics_standby()
    warm = _run(tmp_path / "warm")

    assert cold.observation.status is ExecutionStatus.OK
    assert _comparable(warm) == _comparable(cold)


def test_each_call_uses_the_waiting_standby_once_and_starts_the_next(tmp_path) -> None:
    prime_analytics_standby()
    first_worker = executor._standby[0]

    _run(tmp_path)

    assert not first_worker.is_alive()  # it ran one job and exited
    assert executor._standby is not None
    assert executor._standby[0] is not first_worker
    assert executor._standby[0].is_alive()


def test_a_dead_standby_falls_back_to_a_cold_spawn(tmp_path) -> None:
    prime_analytics_standby()
    executor._standby[0].terminate()
    executor._standby[0].join(timeout=5.0)

    outcome = _run(tmp_path)

    assert outcome.observation.status is ExecutionStatus.OK


def test_the_kill_switch_never_starts_a_standby(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv(STANDBY_ENV, "0")
    prime_analytics_standby()
    assert executor._standby is None

    _run(tmp_path)

    assert executor._standby is None


def test_a_standby_worker_still_times_out_and_is_terminated(tmp_path) -> None:
    prime_analytics_standby()
    worker = executor._standby[0]
    hanging = replace(TOOL_REGISTRY["compute"], handler=_hanging_runner)

    with patch.dict("peanottsmor.tools.registry.TOOL_REGISTRY", {"compute": hanging}):
        outcome = _run(
            tmp_path, budget=AgentBudget(max_tool_runtime_seconds=0.5, max_runtime_seconds=5.0)
        )

    assert outcome.observation.status is ExecutionStatus.ERROR
    assert outcome.observation.error_code == "timeout"
    assert outcome.published_table is None
    worker.join(timeout=5.0)
    assert not worker.is_alive()


class _OneJobPipe:
    def __init__(self, job):
        self.job = job

    def recv(self):
        return self.job


def _standby_with_fingerprints(monkeypatch, fingerprints):
    """Run `_standby_main` in-process; report whether the catalog cache was dropped."""

    import peanottsmor.catalog as catalog
    import peanottsmor.verification.series as series

    seen = {"cleared": False, "job": None}
    values = iter(fingerprints)
    monkeypatch.setattr(executor, "_catalog_fingerprint", lambda: next(values))
    monkeypatch.setattr(series, "default_catalog", lambda: ())
    monkeypatch.setattr(catalog.load_catalog, "cache_clear", lambda: seen.update(cleared=True))
    monkeypatch.setattr(executor, "_worker_exec", lambda pipe, *job: seen.update(job=job))

    executor._standby_main(_OneJobPipe(("runner", {}, "root", None, "run", None)))
    return seen


def test_a_standby_keeps_its_catalog_when_the_files_are_unchanged(monkeypatch) -> None:
    seen = _standby_with_fingerprints(monkeypatch, [("a", 1, 1), ("a", 1, 1)])

    assert seen["cleared"] is False
    assert seen["job"] == ("runner", {}, "root", None, "run", None)


def test_a_standby_rereads_the_catalog_when_its_files_changed(monkeypatch) -> None:
    seen = _standby_with_fingerprints(monkeypatch, [("a", 1, 1), ("a", 2, 1)])

    assert seen["cleared"] is True
    assert seen["job"] is not None
