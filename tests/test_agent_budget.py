"""The three guardrails that stop a stuck loop instead of letting it spin:
the step cap, the repeated-call fingerprint, and the consecutive-unproductive
counter. All three end the run honestly -- `inconclusive`, never a crash and
never a silent truncation the caller cannot see -- but not with the same
code: only the step cap is actually a budget question, so `error_code` names
whichever guardrail actually stopped the run (`agent/loop.py:_finish_incomplete`).
"""

from __future__ import annotations

from pathlib import Path

from peanottsmor.agent.contracts import AgentAction, AgentBudget, ExecutionStatus, ToolAgentAction
from peanottsmor.agent.loop import run_agent

from support.agent import NPL, make_runtime


class NeverAnswerPlanner:
    """Always issues a fresh, successful `lakehouse` call and never answers.

    Each call's `end_month` changes so the fingerprint guardrail never fires;
    every step is a genuine, distinct success, which is what isolates the
    step cap as the only thing that can end this run."""

    def __init__(self) -> None:
        self.n = 0

    def plan(self, **kwargs: object) -> AgentAction:
        self.n += 1
        return ToolAgentAction(
            action="lakehouse", thought_tr="Devam ediyorum", goal_tr="Yeni tablo",
            arguments={
                "series_ids": [NPL], "start_month": "2021-01",
                "end_month": f"2021-{1 + self.n:02d}",
            },
        )


def test_the_step_cap_ends_a_run_that_never_answers(tmp_path: Path) -> None:
    runtime = make_runtime(tmp_path)
    result = run_agent(
        "hiç cevaplanmayan soru", planner=NeverAnswerPlanner(), runtime=runtime,
        budget=AgentBudget(max_agent_steps=3),
    )
    assert [obs.status for obs in result.transcript] == [ExecutionStatus.OK] * 3
    assert result.answer.status is ExecutionStatus.INCONCLUSIVE
    assert result.answer.error_code == "budget_exhausted"
    assert len(result.transcript) == 3


class RepeatingPlanner:
    """Issues the exact same `lakehouse` call every turn."""

    def __init__(self) -> None:
        self.action = ToolAgentAction(
            action="lakehouse", thought_tr="t", goal_tr="g",
            arguments={"series_ids": [NPL], "start_month": "2021-01", "end_month": "2021-06"},
        )

    def plan(self, **kwargs: object) -> AgentAction:
        return self.action


def test_a_repeated_identical_call_is_refused_without_re_executing(tmp_path: Path) -> None:
    runtime = make_runtime(tmp_path)
    result = run_agent(
        "tekrar eden çağrı", planner=RepeatingPlanner(), runtime=runtime, budget=AgentBudget()
    )
    statuses = [obs.status for obs in result.transcript]
    # First call succeeds and publishes a table; every identical repeat after
    # it is refused, and two refusals in a row trip the unproductive-streak
    # cap before the step cap would.
    assert statuses[0] is ExecutionStatus.OK
    assert all(status is ExecutionStatus.ERROR for status in statuses[1:])
    assert all(obs.error_code == "execution_failed" for obs in result.transcript[1:])
    assert result.answer.status is ExecutionStatus.INCONCLUSIVE
    # The guardrail that actually stopped this run is the repeated-call
    # fingerprint, not the step budget -- the answer's own code says so.
    assert result.answer.error_code == "execution_failed"
    # Only the one real table exists -- the repeats never touched the store.
    table_refs = [a for a in result.answer.artifacts if a.kind == "table"]
    assert len(table_refs) == 1
    assert table_refs[0].version == 1


class AlwaysInvalidPlanner:
    """Every call names a column that does not exist. Never succeeds, never answers."""

    def __init__(self) -> None:
        self.n = 0

    def plan(self, **kwargs: object) -> AgentAction:
        self.n += 1
        return ToolAgentAction(
            action="anomaly", thought_tr="t", goal_tr="g",
            arguments={"column": f"no_such_column_{self.n}"},
        )


def test_consecutive_invalid_steps_stop_the_run_before_the_step_cap(tmp_path: Path) -> None:
    runtime = make_runtime(tmp_path)
    result = run_agent(
        "hep hatalı sütun", planner=AlwaysInvalidPlanner(), runtime=runtime,
        budget=AgentBudget(max_agent_steps=8, max_consecutive_unproductive=1),
    )
    assert result.answer.status is ExecutionStatus.INCONCLUSIVE
    # `max_consecutive_unproductive=1` means the run stops well short of the
    # 8-step cap: it never even has an active table (each `anomaly` call
    # refuses with `missing_context`), so two failures in a row are enough --
    # and that refusal, not the step budget, is what the answer's code names.
    assert result.answer.error_code == "missing_context"
    assert len(result.transcript) < 8
