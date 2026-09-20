"""The model declares `answer`; it never gets to write one.

`loop._finish_answer` composes the closing text purely from the
`render_verified_payload` sentences the run's own steps produced. This is the
one behaviour every other test file in this package assumes without checking
directly: a run with no verified sentence is `inconclusive` regardless of how
confidently the model asked to answer, and a run with one never lets the
model's own prose stand in for it.
"""

from __future__ import annotations

from pathlib import Path

from peanottsmor.agent.contracts import (
    AgentBudget,
    AnalysisPlan,
    AnswerAgentAction,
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

from support.agent import NPL, NPL_COL, TOTAL_CREDIT, TOTAL_CREDIT_COL, ScriptedPlanner, make_runtime


def test_answer_with_no_verified_step_is_inconclusive_not_a_guess(tmp_path: Path) -> None:
    runtime = make_runtime(tmp_path)
    # `lakehouse` alone materialises a table but renders no claim -- there is
    # nothing here for `answer` to quote.
    actions = [
        ToolAgentAction(
            action="lakehouse",
            thought_tr="Tabloyu getiriyorum",
            goal_tr="Ham tablo",
            planned_step_id="step_lakehouse",
            satisfies=("ham_tablo",),
            arguments={"series_ids": [NPL], "start_month": "2021-01", "end_month": "2021-06"},
        ),
    ]
    result = run_agent("ham veri isteniyor", planner=ScriptedPlanner(actions), runtime=runtime, budget=AgentBudget())

    assert result.answer.status is ExecutionStatus.INCONCLUSIVE
    assert result.answer.error_code == "data_limitation"
    # The model's own words never appear in an answer it wasn't allowed to write.
    assert "Tabloyu getiriyorum" not in result.answer.answer_tr


def test_answer_after_a_verified_step_quotes_only_the_verified_sentence(tmp_path: Path) -> None:
    runtime = make_runtime(tmp_path)
    actions = [
        ToolAgentAction(
            action="lakehouse",
            thought_tr="t1",
            goal_tr="g1",
            planned_step_id="step_lakehouse",
            satisfies=("ham_tablo",),
            arguments={"series_ids": [NPL, TOTAL_CREDIT], "start_month": "2021-01", "end_month": "2021-12"},
        ),
        ToolAgentAction(
            action="compute",
            thought_tr="Modelin kendi uydurma açıklaması, cevapta olmamalı",
            goal_tr="g2",
            planned_step_id="step_compute",
            satisfies=("oran_kolonu",),
            arguments={"operation": "ratio", "column": NPL_COL, "other_column": TOTAL_CREDIT_COL},
        ),
    ]
    result = run_agent("oran nedir", planner=ScriptedPlanner(actions), runtime=runtime, budget=AgentBudget())

    assert result.answer.status is ExecutionStatus.OK
    compute_obs = next(o for o in result.transcript if o.action == "compute")
    verified_sentence = compute_obs.verified_answer_tr
    assert verified_sentence is not None
    # The accepted `answer` itself is now a visible, terminal transcript
    # entry too (it used to vanish -- see `loop.py`'s `AnswerAgentAction`
    # handling), so the transcript's last line is the answer turn, not the
    # compute step whose sentence it is quoting.
    assert result.transcript[-1].action == "answer"
    assert result.transcript[-1].status is ExecutionStatus.OK
    # The answer now opens with a table-scope sentence (period, row count)
    # ahead of the deliverable's own verified sentence -- see
    # `agent/answer_composition.py` -- so it is no longer an exact match, but
    # the verified sentence is still there, verbatim and unaltered.
    assert verified_sentence in result.answer.answer_tr
    assert "uydurma açıklaması" not in result.answer.answer_tr


def test_premature_answer_is_refused_and_the_run_continues(tmp_path: Path) -> None:
    """A model that calls `answer` before its plan's required deliverables are
    verified does not end the run -- it costs a turn and gets told which
    deliverable is still missing, so it can run the remaining step instead of
    the run silently finishing INCONCLUSIVE with a generic reason.

    This is the fix for the run recorded in docs/logs/log.md: every step had
    already succeeded when the model answered, and the only real defect
    (an acceptance field left stale by an earlier revision) was invisible
    until the gate's after-the-fact check -- too late to correct."""

    runtime = make_runtime(tmp_path)
    actions = [
        ToolAgentAction(
            action="lakehouse",
            thought_tr="t1",
            goal_tr="g1",
            planned_step_id="step_lakehouse",
            satisfies=("ham_tablo",),
            arguments={"series_ids": [NPL, TOTAL_CREDIT], "start_month": "2021-01", "end_month": "2021-12"},
        ),
        # Premature: `oran_kolonu` has not been produced yet.
        AnswerAgentAction(thought_tr="Bitti sanıyorum", goal_tr="Cevapla"),
        ToolAgentAction(
            action="compute",
            thought_tr="t2",
            goal_tr="g2",
            planned_step_id="step_compute",
            satisfies=("oran_kolonu",),
            arguments={"operation": "ratio", "column": NPL_COL, "other_column": TOTAL_CREDIT_COL},
        ),
    ]
    result = run_agent(
        "oran nedir", planner=ScriptedPlanner(actions), runtime=runtime, budget=AgentBudget()
    )

    assert result.answer.status is ExecutionStatus.OK

    premature = next(
        o for o in result.transcript if o.action == "answer" and o.status is ExecutionStatus.INVALID
    )
    assert premature.error_code == "deliverable_not_verified"
    assert "oran_kolonu" in premature.warnings_tr[0]

    # The run still finished, and the compute step still ran after the
    # refused answer -- the loop did not treat the premature answer as final.
    assert any(o.action == "compute" and o.status is ExecutionStatus.OK for o in result.transcript)


def test_acceptance_mismatch_is_flagged_the_turn_it_happens(tmp_path: Path) -> None:
    """The Q01 defect, reproduced directly: a step runs `delta` while its
    deliverable's `acceptance.output_column` still names the `_pct_change`
    column an earlier revision meant to replace. The compute step itself
    succeeds -- the mismatch must show up on that very observation, not only
    surface later when the model tries to `answer`. A `revise_plan` that
    fixes the acceptance then lets the run finish `OK`."""

    runtime = make_runtime(tmp_path)
    stale_column = f"{NPL_COL}_pct_change"
    produced_column = f"{NPL_COL}_delta"
    plan = AnalysisPlan(
        question_summary_tr="Test",
        deliverables=(
            DeliverableSpec(
                id="ham_tablo",
                description_tr="Ham tablo",
                required=True,
                acceptance=TableAcceptance(min_row_count=1),
            ),
            DeliverableSpec(
                id="degisim",
                description_tr="Aylık değişim",
                required=True,
                acceptance=ColumnAcceptance(output_column=stale_column),
            ),
        ),
        steps=(
            PlannedStep(id="s1", tool="lakehouse", goal_tr="g1", satisfies=("ham_tablo",)),
            PlannedStep(
                id="s2", tool="compute", goal_tr="g2", satisfies=("degisim",), depends_on=("s1",)
            ),
        ),
    )
    fixed_plan = plan.model_copy(
        update={
            "version": 2,
            "deliverables": (
                plan.deliverables[0],
                DeliverableSpec(
                    id="degisim",
                    description_tr="Aylık değişim",
                    required=True,
                    acceptance=ColumnAcceptance(output_column=produced_column),
                ),
            ),
        }
    )
    actions = [
        PlanAgentAction(thought_tr="t", goal_tr="g", plan=plan),
        ToolAgentAction(
            action="lakehouse",
            thought_tr="t1",
            goal_tr="g1",
            planned_step_id="s1",
            satisfies=("ham_tablo",),
            arguments={"series_ids": [NPL], "start_month": "2021-01", "end_month": "2021-12"},
        ),
        ToolAgentAction(
            action="compute",
            thought_tr="t2",
            goal_tr="g2",
            planned_step_id="s2",
            satisfies=("degisim",),
            arguments={"operation": "delta", "column": NPL_COL},
        ),
        RevisePlanAgentAction(
            thought_tr="Acceptance'ı düzeltiyorum",
            goal_tr="Plan düzeltme",
            reason_code="data_shape_discovered",
            plan=fixed_plan,
        ),
    ]
    result = run_agent(
        "npl değişimi", planner=ScriptedPlanner(actions), runtime=runtime, budget=AgentBudget()
    )

    compute_obs = next(o for o in result.transcript if o.action == "compute")
    assert compute_obs.status is ExecutionStatus.OK
    assert any("acceptance.output_column" in w for w in compute_obs.warnings_tr)
    assert any(stale_column in w for w in compute_obs.warnings_tr)

    # After the revision fixes the acceptance, the run finishes OK -- the
    # model was told about the mismatch in time to correct it.
    assert result.answer.status is ExecutionStatus.OK
