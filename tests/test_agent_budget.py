"""The three guardrails that stop a stuck loop instead of letting it spin:
the step cap, the repeated-call fingerprint, and the consecutive-unproductive
counter. All three end the run honestly -- `inconclusive`, never a crash and
never a silent truncation the caller cannot see -- but not with the same
code: only the step cap is actually a budget question, so `error_code` names
whichever guardrail actually stopped the run (`agent/loop.py:_finish_incomplete`).
"""

from __future__ import annotations

from pathlib import Path

from peanottsmor.agent.contracts import (
    AgentAction,
    AgentBudget,
    AnalysisAcceptance,
    AnalysisPlan,
    DeliverableSpec,
    ExecutionStatus,
    PlanAgentAction,
    PlannedStep,
    RevisePlanAgentAction,
    TableAcceptance,
    ToolAgentAction,
)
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
        if self.n == 1:
            plan = AnalysisPlan(
                question_summary_tr="Bütçe testi",
                deliverables=(
                    DeliverableSpec(
                        id="tablo",
                        description_tr="Tablo",
                        required=True,
                        acceptance=TableAcceptance(min_row_count=1),
                    ),
                ),
                steps=tuple(
                    PlannedStep(
                        id=f"step_{i}",
                        tool="lakehouse",
                        goal_tr=f"Adım {i}",
                        satisfies=("tablo",),
                    )
                    for i in range(1, 10)
                ),
            )
            return PlanAgentAction(thought_tr="Plan", goal_tr="Analiz planı", plan=plan)

        return ToolAgentAction(
            action="lakehouse",
            thought_tr="Devam ediyorum",
            goal_tr="Yeni tablo",
            planned_step_id=f"step_{self.n - 1}",
            satisfies=("tablo",),
            arguments={
                "series_ids": [NPL],
                "start_month": "2021-01",
                "end_month": f"2021-{self.n:02d}",
            },
        )


def test_the_step_cap_ends_a_run_that_never_answers(tmp_path: Path) -> None:
    runtime = make_runtime(tmp_path)
    result = run_agent(
        "hiç cevaplanmayan soru",
        planner=NeverAnswerPlanner(),
        runtime=runtime,
        budget=AgentBudget(max_agent_steps=3),
    )
    assert [obs.status for obs in result.transcript] == [ExecutionStatus.OK] * 3
    assert result.answer.status is ExecutionStatus.INCONCLUSIVE
    assert result.answer.error_code == "budget_exhausted"
    assert len(result.transcript) == 3


class RepeatingPlanner:
    """Issues the exact same `lakehouse` call every turn."""

    def __init__(self) -> None:
        self.n = 0

    def plan(self, **kwargs: object) -> AgentAction:
        self.n += 1
        if self.n == 1:
            plan = AnalysisPlan(
                question_summary_tr="Tekrar çağrı testi",
                deliverables=(
                    DeliverableSpec(
                        id="tablo",
                        description_tr="Tablo",
                        required=True,
                        acceptance=TableAcceptance(min_row_count=1),
                    ),
                ),
                steps=tuple(
                    PlannedStep(
                        id=f"step_{i}",
                        tool="lakehouse",
                        goal_tr="t",
                        satisfies=("tablo",),
                    )
                    for i in range(1, 10)
                ),
            )
            return PlanAgentAction(thought_tr="Plan", goal_tr="Analiz planı", plan=plan)

        return ToolAgentAction(
            action="lakehouse",
            thought_tr="t",
            goal_tr="g",
            planned_step_id=f"step_{self.n - 1}",
            satisfies=("tablo",),
            arguments={"series_ids": [NPL], "start_month": "2021-01", "end_month": "2021-06"},
        )


def test_a_repeated_identical_call_is_refused_without_re_executing(tmp_path: Path) -> None:
    runtime = make_runtime(tmp_path)
    result = run_agent(
        "tekrar eden çağrı", planner=RepeatingPlanner(), runtime=runtime, budget=AgentBudget()
    )
    statuses = [obs.status for obs in result.transcript]
    # First turn is plan (OK), second is first lakehouse (OK); every identical repeat after
    # it is refused, and two refusals in a row trip the unproductive-streak
    # cap before the step cap would.
    assert statuses[0] is ExecutionStatus.OK
    assert statuses[1] is ExecutionStatus.OK
    assert all(status is ExecutionStatus.ERROR for status in statuses[2:])
    assert all(obs.error_code == "execution_failed" for obs in result.transcript[2:])
    assert result.answer.status is ExecutionStatus.INCONCLUSIVE
    # The guardrail that actually stopped this run is the repeated-call
    # fingerprint, not the step budget -- the answer's own code says so.
    assert result.answer.error_code == "execution_failed"
    # Only the one real table exists -- the repeats never touched the store.
    table_refs = [a for a in result.answer.artifacts if a.kind == "table"]
    assert len(table_refs) == 1
    assert table_refs[0].version == 1


class AlwaysInvalidPlanner:
    """Turn 1 is a plan. Turn 2 fails lakehouse. Turn 3 attempts anomaly with no active table."""

    def __init__(self) -> None:
        self.n = 0

    def plan(self, **kwargs: object) -> AgentAction:
        self.n += 1
        if self.n == 1:
            plan = AnalysisPlan(
                question_summary_tr="Hatalı adımlar testi",
                deliverables=(
                    DeliverableSpec(
                        id="tablo",
                        description_tr="Tablo",
                        required=True,
                        acceptance=TableAcceptance(min_row_count=1),
                    ),
                    DeliverableSpec(
                        id="anomali",
                        description_tr="Anomali analizi",
                        required=True,
                        acceptance=AnalysisAcceptance(analysis_type="anomaly"),
                    ),
                ),
                steps=(
                    PlannedStep(
                        id="step_lakehouse",
                        tool="lakehouse",
                        goal_tr="Veri çek",
                        satisfies=("tablo",),
                    ),
                    PlannedStep(
                        id="step_anomaly",
                        tool="anomaly",
                        goal_tr="Anomali bul",
                        satisfies=("anomali",),
                        depends_on=("step_lakehouse",),
                    ),
                ),
            )
            return PlanAgentAction(thought_tr="Plan", goal_tr="Analiz planı", plan=plan)

        if self.n == 2:
            return ToolAgentAction(
                action="lakehouse",
                thought_tr="t",
                goal_tr="g",
                planned_step_id="step_lakehouse",
                satisfies=("tablo",),
                arguments={"series_ids": ["gecersiz_seri"], "start_month": "2021-01", "end_month": "2021-02"},
            )

        return ToolAgentAction(
            action="anomaly",
            thought_tr="t",
            goal_tr="g",
            planned_step_id="step_anomaly",
            satisfies=("anomali",),
            arguments={"column": f"no_such_column_{self.n}"},
        )


def test_consecutive_invalid_steps_stop_the_run_before_the_step_cap(tmp_path: Path) -> None:
    runtime = make_runtime(tmp_path)
    result = run_agent(
        "hep hatalı adımlar",
        planner=AlwaysInvalidPlanner(),
        runtime=runtime,
        budget=AgentBudget(max_agent_steps=8, max_consecutive_unproductive=1),
    )
    assert result.answer.status is ExecutionStatus.INCONCLUSIVE
    assert result.answer.error_code == "series_not_registered"
    assert len(result.transcript) < 8


class UnproductiveOkPlanner:
    """Turn 1 is plan. Turn 2 fulfills the single required deliverable.
    Turns 3 and 4 run distinct successful lakehouse queries that satisfy no new deliverables,
    proving that consecutive_unproductive increments even when status is OK."""

    def __init__(self) -> None:
        self.n = 0

    def plan(self, **kwargs: object) -> AgentAction:
        self.n += 1
        if self.n == 1:
            plan = AnalysisPlan(
                question_summary_tr="Verimsiz adımlar testi",
                deliverables=(
                    DeliverableSpec(
                        id="tablo",
                        description_tr="Tablo",
                        required=True,
                        acceptance=TableAcceptance(min_row_count=1),
                    ),
                ),
                steps=(
                    PlannedStep(
                        id="step_1",
                        tool="lakehouse",
                        goal_tr="İlk veri",
                        satisfies=("tablo",),
                    ),
                    PlannedStep(
                        id="step_2",
                        tool="lakehouse",
                        goal_tr="İkinci veri",
                        satisfies=("tablo",),
                        depends_on=("step_1",),
                    ),
                    PlannedStep(
                        id="step_3",
                        tool="lakehouse",
                        goal_tr="Üçüncü veri",
                        satisfies=("tablo",),
                        depends_on=("step_2",),
                    ),
                ),
            )
            return PlanAgentAction(thought_tr="Plan", goal_tr="Analiz planı", plan=plan)

        return ToolAgentAction(
            action="lakehouse",
            thought_tr="Veri",
            goal_tr="Veri çek",
            planned_step_id=f"step_{self.n - 1}",
            satisfies=("tablo",),
            arguments={
                "series_ids": [NPL],
                "start_month": "2021-01",
                "end_month": f"2021-{self.n:02d}",
            },
        )


def test_unproductive_ok_step_does_not_reset_unproductive_counter(tmp_path: Path) -> None:
    runtime = make_runtime(tmp_path)
    result = run_agent(
        "verimsiz ama başarılı adımlar",
        planner=UnproductiveOkPlanner(),
        runtime=runtime,
        budget=AgentBudget(max_agent_steps=10, max_consecutive_unproductive=2),
    )
    # Turn 1: plan
    # Turn 2: step 1 (productive: tablo verified) -> consecutive_unproductive = 0
    # Turn 3: step 2 (unproductive: tablo was already verified) -> consecutive_unproductive = 1
    # Turn 4: step 3 (unproductive: tablo was already verified) -> consecutive_unproductive = 2 -> STOP
    assert len(result.transcript) == 4
    assert all(obs.status is ExecutionStatus.OK for obs in result.transcript)



class ReRevisesTheSamePlanPlanner:
    """Plans once, then re-sends the identical plan forever.

    The shape MIA fell into live on Q1 (2026-09-20): once a revision had been
    accepted it could not tell that it had landed, so every remaining turn
    re-proposed the same plan and the run ended `budget_exhausted` without
    executing a single step after the first."""

    def __init__(self, plan: AnalysisPlan) -> None:
        self._plan = plan
        self.calls = 0

    def plan(self, **kwargs: object) -> AgentAction:
        self.calls += 1
        if self.calls == 1:
            return PlanAgentAction(
                thought_tr="Plan kuruyorum", goal_tr="Plan", plan=self._plan
            )
        return RevisePlanAgentAction(
            thought_tr="Aynı planı yeniden bildiriyorum",
            goal_tr="Plan",
            reason_code="data_limitation",
            plan=self._plan,
        )


def test_a_revision_that_changes_nothing_is_refused_and_costs_no_revision(tmp_path: Path) -> None:
    plan = AnalysisPlan(
        question_summary_tr="Aynı planı tekrarlayan koşu",
        deliverables=(
            DeliverableSpec(
                id="d1", description_tr="Ham tablo", acceptance=TableAcceptance(min_row_count=1)
            ),
        ),
        steps=(
            PlannedStep(id="s1", tool="lakehouse", goal_tr="Tabloyu getir", satisfies=("d1",)),
        ),
    )
    budget = AgentBudget(max_agent_steps=8, max_plan_revisions=2, max_consecutive_unproductive=2)
    planner = ReRevisesTheSamePlanPlanner(plan)

    result = run_agent(
        "aynı plan tekrarı",
        planner=planner,
        runtime=make_runtime(tmp_path),
        budget=budget,
    )

    assert result.answer.status is ExecutionStatus.INCONCLUSIVE
    assert result.answer.error_code == "plan_unchanged"
    # The loop stopped on the unproductive streak, not by burning the run's
    # step budget on turns that changed nothing.
    assert budget.plan_revisions == 0
    assert budget.agent_steps < budget.max_agent_steps
    assert [obs.error_code for obs in result.transcript[1:]] == ["plan_unchanged"] * 2
