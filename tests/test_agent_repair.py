"""The observe-and-repair loop: a wrong first attempt is not a dead run.

The planner is scripted to make the same mistake a small model plausibly
would -- naming a series by its catalog id instead of the table column that
id becomes -- see the resulting `invalid` observation, and retry with the
corrected argument on the next turn. Nothing in `loop.py`/`executor.py` is
retry-aware; the repair is entirely the planner reading its own transcript,
which is exactly the capability this whole package exists to prove.
"""

from __future__ import annotations

from pathlib import Path

from peanottsmor.agent.contracts import (
    AgentAction,
    AgentBudget,
    AnalysisPlan,
    ColumnAcceptance,
    DeliverableSpec,
    ExecutionStatus,
    PlanAgentAction,
    PlannedStep,
    RevisePlanAgentAction,
    TableAcceptance,
    ToolAgentAction,
)
from peanottsmor.agent.loop import run_agent

from support.agent import NPL, NPL_COL, TOTAL_CREDIT, TOTAL_CREDIT_COL, make_runtime


class RepairingPlanner:
    """Turn 1 presents a plan.
    Turn 2 names a series id that is not registered at all (a plausible
    small-model slip). Once it sees `series_not_registered` it retries with a
    real one, then derives a claim so the run has something to answer with.
    Asserts on its own transcript so a broken repair fails loudly here rather
    than surfacing only as a wrong final answer."""

    def __init__(self) -> None:
        self.calls = 0

    def plan(self, *, observations, **kwargs: object) -> AgentAction:
        self.calls += 1
        if self.calls == 1:
            plan = AnalysisPlan(
                question_summary_tr="Takipteki alacaklar onarım testi",
                deliverables=(
                    DeliverableSpec(
                        id="ham_tablo",
                        description_tr="Ham veri tablosu",
                        required=True,
                        acceptance=TableAcceptance(min_row_count=1),
                    ),
                    DeliverableSpec(
                        id="oran_kolonu",
                        description_tr="Hesaplanan oran",
                        required=True,
                        acceptance=ColumnAcceptance(output_column=f"{NPL_COL}_share_of_{TOTAL_CREDIT_COL}"),
                    ),
                ),
                steps=(
                    PlannedStep(
                        id="step_lakehouse",
                        tool="lakehouse",
                        goal_tr="Ham tablo",
                        satisfies=("ham_tablo",),
                    ),
                    PlannedStep(
                        id="step_compute",
                        tool="compute",
                        goal_tr="Oran sütunu",
                        satisfies=("oran_kolonu",),
                        depends_on=("step_lakehouse",),
                    ),
                ),
            )
            return PlanAgentAction(thought_tr="Plan oluşturuyorum", goal_tr="Analiz planı", plan=plan)

        if self.calls == 2:
            return ToolAgentAction(
                action="lakehouse",
                thought_tr="Takipteki alacaklar serisini getiriyorum",
                goal_tr="Ham tablo",
                planned_step_id="step_lakehouse",
                satisfies=("ham_tablo",),
                arguments={
                    "series_ids": ["takipteki_alacaklar"],  # not a registered id
                    "start_month": "2021-01",
                    "end_month": "2021-12",
                },
            )
        if self.calls == 3:
            assert observations[-1].status is ExecutionStatus.INVALID
            assert observations[-1].error_code == "series_not_registered"
            return ToolAgentAction(
                action="lakehouse",
                thought_tr="Kayıtlı gerçek seri id'siyle tekrar deniyorum",
                goal_tr="Ham tablo",
                planned_step_id="step_lakehouse",
                satisfies=("ham_tablo",),
                arguments={
                    "series_ids": [NPL, TOTAL_CREDIT],
                    "start_month": "2021-01",
                    "end_month": "2021-12",
                },
            )
        if self.calls == 4:
            assert observations[-1].status is ExecutionStatus.OK
            return ToolAgentAction(
                action="compute",
                thought_tr="Oranı hesaplıyorum",
                goal_tr="Oran sütunu",
                planned_step_id="step_compute",
                satisfies=("oran_kolonu",),
                arguments={"operation": "ratio", "column": NPL_COL, "other_column": TOTAL_CREDIT_COL},
            )
        assert observations[-1].status is ExecutionStatus.OK
        from peanottsmor.agent.contracts import AnswerAgentAction

        return AnswerAgentAction(thought_tr="Oran hesaplandı, cevap veriyorum", goal_tr="Cevap")


def test_a_repaired_series_id_completes_the_run(tmp_path: Path) -> None:
    runtime = make_runtime(tmp_path)
    planner = RepairingPlanner()

    result = run_agent(
        "Takipteki alacaklar hangi seride?", planner=planner, runtime=runtime, budget=AgentBudget()
    )

    assert [obs.status for obs in result.transcript] == [
        ExecutionStatus.OK,  # plan
        ExecutionStatus.INVALID,  # invalid lakehouse call
        ExecutionStatus.OK,  # repaired lakehouse call
        ExecutionStatus.OK,  # compute
        ExecutionStatus.OK,  # answer (now its own visible transcript line)
    ]
    assert [obs.error_code for obs in result.transcript] == [
        None,
        "series_not_registered",
        None,
        None,
        None,
    ]
    assert result.answer.status is ExecutionStatus.OK
    assert result.answer.error_code is None


class DemotingPlanner:
    def __init__(self) -> None:
        self.calls = 0

    def plan(self, **kwargs: object) -> AgentAction:
        self.calls += 1
        if self.calls == 1:
            plan = AnalysisPlan(
                question_summary_tr="İlk plan",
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
                        id="s1",
                        tool="lakehouse",
                        goal_tr="Veri",
                        satisfies=("tablo",),
                    ),
                ),
            )
            return PlanAgentAction(thought_tr="İlk plan", goal_tr="Plan", plan=plan)

        if self.calls == 2:
            # Attempt to demote tablo from required=True to required=False
            revised_plan = AnalysisPlan(
                question_summary_tr="Revize plan",
                deliverables=(
                    DeliverableSpec(
                        id="tablo",
                        description_tr="Tablo",
                        required=False,
                        acceptance=TableAcceptance(min_row_count=1),
                    ),
                ),
                steps=(
                    PlannedStep(
                        id="s1",
                        tool="lakehouse",
                        goal_tr="Veri",
                        satisfies=("tablo",),
                    ),
                ),
            )
            return RevisePlanAgentAction(
                thought_tr="Demote ediyorum",
                goal_tr="Revizyon",
                plan=revised_plan,
                reason_code="data_limitation",
            )

        from peanottsmor.agent.contracts import AnswerAgentAction
        return AnswerAgentAction(thought_tr="Bitti", goal_tr="Cevap")


def test_revising_plan_to_demote_required_deliverable_rejected(tmp_path: Path) -> None:
    runtime = make_runtime(tmp_path)
    planner = DemotingPlanner()

    result = run_agent(
        "Zorunlu teslimi düşürme denemesi",
        planner=planner,
        runtime=runtime,
        budget=AgentBudget(),
    )

    # Turn 2 must be invalid revise_plan with plan_invalid error_code
    revise_obs = result.transcript[1]
    assert revise_obs.status is ExecutionStatus.INVALID
    assert revise_obs.error_code == "plan_invalid"
    assert any("isteğe bağlı (required=False) yapılamaz" in w for w in revise_obs.warnings_tr)

