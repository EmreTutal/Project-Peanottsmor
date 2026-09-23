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
    AnalysisPlan,
    DeliverableSpec,
    ExecutionStatus,
    PlanAgentAction,
    PlannedStep,
    RevisePlanAgentAction,
    ToolAgentAction,
)
from peanottsmor.agent.loop import run_agent

from tests.support.agent import NPL, make_runtime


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
                        required=True, kind="table"),
                ),
                steps=tuple(
                    PlannedStep(
                        id=f"step_{i}",
                        tool="lakehouse",
                        purpose_tr=f"Adım {i}",
                        outputs_for=("tablo",))
                    for i in range(1, 9)
                ),
            )
            return PlanAgentAction(thought_tr="Plan", goal_tr="Analiz planı", plan=plan)

        return ToolAgentAction(
            action="lakehouse",
            thought_tr="Devam ediyorum",
            goal_tr="Yeni tablo",
            planned_step_id=f"step_{self.n - 1}",
            outputs_for=("tablo",),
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
                        required=True, kind="table"),
                ),
                steps=tuple(
                    PlannedStep(
                        id=f"step_{i}",
                        tool="lakehouse",
                        purpose_tr="t",
                        outputs_for=("tablo",))
                    for i in range(1, 9)
                ),
            )
            return PlanAgentAction(thought_tr="Plan", goal_tr="Analiz planı", plan=plan)

        return ToolAgentAction(
            action="lakehouse",
            thought_tr="t",
            goal_tr="g",
            planned_step_id=f"step_{self.n - 1}",
            outputs_for=("tablo",),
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
                        required=True, kind="table"),
                    DeliverableSpec(
                        id="anomali",
                        description_tr="Anomali analizi",
                        required=True, kind="analysis"),
                ),
                steps=(
                    PlannedStep(
                        id="step_lakehouse",
                        tool="lakehouse",
                        purpose_tr="Veri çek",
                        outputs_for=("tablo",)),
                    PlannedStep(
                        id="step_anomaly",
                        tool="anomaly",
                        purpose_tr="Anomali bul",
                        outputs_for=("anomali",)),
                ),
            )
            return PlanAgentAction(thought_tr="Plan", goal_tr="Analiz planı", plan=plan)

        if self.n == 2:
            return ToolAgentAction(
                action="lakehouse",
                thought_tr="t",
                goal_tr="g",
                planned_step_id="step_lakehouse",
                outputs_for=("tablo",),
                arguments={"series_ids": ["gecersiz_seri"], "start_month": "2021-01", "end_month": "2021-02"},
            )

        return ToolAgentAction(
            action="anomaly",
            thought_tr="t",
            goal_tr="g",
            planned_step_id="step_anomaly",
            outputs_for=("anomali",),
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


class RepeatedDeliverableThenOffPlanPlanner:
    """Turn 1 is plan. Turns 2-4 run three *distinct, never-before-completed*
    lakehouse steps that all satisfy the same deliverable ("tablo" is
    re-queried with a wider window each time, a legitimate plan shape).
    `validate_plan_step` already refuses re-selecting a completed step, so
    every step that reaches execution is by construction new; each of these
    three is a genuine success and must count as productive, not merely the
    first. Once the plan's three steps are exhausted, the planner starts
    naming step ids the plan never declared, which is what should actually
    drive the unproductive counter."""

    def __init__(self) -> None:
        self.n = 0

    def plan(self, **kwargs: object) -> AgentAction:
        self.n += 1
        if self.n == 1:
            plan = AnalysisPlan(
                question_summary_tr="Aynı teslimi tekrar besleyen adımlar testi",
                deliverables=(
                    DeliverableSpec(
                        id="tablo",
                        description_tr="Tablo",
                        required=True, kind="table"),
                ),
                steps=(
                    PlannedStep(
                        id="step_1",
                        tool="lakehouse",
                        purpose_tr="İlk veri",
                        outputs_for=("tablo",)),
                    PlannedStep(
                        id="step_2",
                        tool="lakehouse",
                        purpose_tr="İkinci veri",
                        outputs_for=("tablo",)),
                    PlannedStep(
                        id="step_3",
                        tool="lakehouse",
                        purpose_tr="Üçüncü veri",
                        outputs_for=("tablo",)),
                ),
            )
            return PlanAgentAction(thought_tr="Plan", goal_tr="Analiz planı", plan=plan)

        # Turns 2-4 run the three planned steps; turns 5+ name step ids the
        # plan never declared (`step_4`, `step_5`, ...), which
        # `validate_plan_step` refuses as `plan_step_mismatch`.
        return ToolAgentAction(
            action="lakehouse",
            thought_tr="Veri",
            goal_tr="Veri çek",
            planned_step_id=f"step_{self.n - 1}",
            outputs_for=("tablo",),
            arguments={
                "series_ids": [NPL],
                "start_month": "2021-01",
                "end_month": f"2021-{self.n:02d}",
            },
        )


def test_distinct_successful_steps_satisfying_the_same_deliverable_are_all_productive(
    tmp_path: Path,
) -> None:
    """A step that is new and succeeds is productive, whether or not its
    deliverable was already verified by an earlier step -- narrowing this
    further used to end a run with `execution_failed` after three genuinely
    successful, distinct steps (a lakehouse call re-querying a wider window,
    say) simply because none of them was the *first* to satisfy its
    deliverable."""
    runtime = make_runtime(tmp_path)
    result = run_agent(
        "aynı teslimi besleyen üç farklı adım",
        planner=RepeatedDeliverableThenOffPlanPlanner(),
        runtime=runtime,
        budget=AgentBudget(max_agent_steps=10, max_consecutive_unproductive=2),
    )
    # Turns 1-4 (plan, step_1, step_2, step_3) are all OK and all productive,
    # so the unproductive streak never advances past turn 4. Turns 5 and 6
    # name step ids outside the plan and are genuinely unproductive; two of
    # those in a row is what ends the run.
    assert [obs.status for obs in result.transcript[:4]] == [ExecutionStatus.OK] * 4
    assert len(result.transcript) == 6
    assert result.transcript[4].error_code == "plan_step_mismatch"
    assert result.transcript[5].error_code == "plan_step_mismatch"
    assert result.answer.status is ExecutionStatus.INCONCLUSIVE
    assert result.answer.error_code == "plan_step_mismatch"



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
                id="d1", description_tr="Ham tablo", kind="table"),
        ),
        steps=(
            PlannedStep(id="s1", tool="lakehouse", purpose_tr="Tabloyu getir", outputs_for=("d1",)),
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


class ResendsThePlanOncePlanner:
    """Plans, re-sends the same `plan` right after it is accepted, then runs the step.

    Measured live on the demo follow-up (2026-09-23): the model sent `plan`
    again after its plan landed, and the old "unexpected action" warning never
    said the plan was already accepted."""

    def __init__(self, plan: AnalysisPlan) -> None:
        self._plan = plan
        self.calls = 0

    def plan(self, **kwargs: object) -> AgentAction:
        self.calls += 1
        if self.calls <= 2:
            return PlanAgentAction(thought_tr="Plan kuruyorum", goal_tr="Plan", plan=self._plan)
        return ToolAgentAction(
            action="lakehouse",
            thought_tr="Tabloyu getiriyorum",
            goal_tr="Tablo",
            planned_step_id="s1",
            outputs_for=("d1",),
            arguments={"series_ids": [NPL], "start_month": "2021-01", "end_month": "2021-06"},
        )


def test_a_plan_resent_after_acceptance_names_the_open_step_and_the_run_goes_on(
    tmp_path: Path,
) -> None:
    plan = AnalysisPlan(
        question_summary_tr="Planı tekrar gönderen koşu",
        deliverables=(DeliverableSpec(id="d1", description_tr="Ham tablo", kind="table"),),
        steps=(
            PlannedStep(id="s1", tool="lakehouse", purpose_tr="Tabloyu getir", outputs_for=("d1",)),
        ),
    )
    budget = AgentBudget(max_agent_steps=4, max_consecutive_unproductive=2)

    result = run_agent(
        "plan tekrarı",
        planner=ResendsThePlanOncePlanner(plan),
        runtime=make_runtime(tmp_path),
        budget=budget,
    )

    resent = result.transcript[1]
    assert resent.action == "plan"
    assert resent.error_code == "plan_unchanged"
    assert "Plan zaten kabul edildi" in resent.warnings_tr[0]
    assert "s1 (lakehouse)" in resent.warnings_tr[0]
    # The step after it ran: one re-sent plan does not end the run.
    assert result.transcript[2].action == "lakehouse"
    assert result.transcript[2].status is ExecutionStatus.OK


def test_a_different_plan_resent_after_acceptance_points_to_revise_plan(tmp_path: Path) -> None:
    plan = AnalysisPlan(
        question_summary_tr="İlk plan",
        deliverables=(DeliverableSpec(id="d1", description_tr="Ham tablo", kind="table"),),
        steps=(
            PlannedStep(id="s1", tool="lakehouse", purpose_tr="Tabloyu getir", outputs_for=("d1",)),
        ),
    )

    class SendsASecondPlan(ResendsThePlanOncePlanner):
        def plan(self, **kwargs: object) -> AgentAction:
            if self.calls == 1:
                self.calls += 1
                return PlanAgentAction(
                    thought_tr="Yeni plan",
                    goal_tr="Plan",
                    plan=plan.model_copy(update={"question_summary_tr": "Başka plan"}),
                )
            return super().plan(**kwargs)

    result = run_agent(
        "başka plan",
        planner=SendsASecondPlan(plan),
        runtime=make_runtime(tmp_path),
        budget=AgentBudget(max_agent_steps=4, max_consecutive_unproductive=2),
    )

    resent = result.transcript[1]
    assert resent.error_code == "action_invalid"
    assert "revise_plan" in resent.warnings_tr[0]
