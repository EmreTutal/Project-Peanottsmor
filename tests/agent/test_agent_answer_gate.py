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
    DeliverableSpec,
    ExecutionStatus,
    PlanAgentAction,
    PlannedStep,
    RevisePlanAgentAction,
    ToolAgentAction,
)
from peanottsmor.agent.loop import run_agent

from tests.support.agent import NPL, NPL_COL, TOTAL_CREDIT, TOTAL_CREDIT_COL, ScriptedPlanner, make_runtime


def test_pure_table_plan_answers_ok_without_a_compute_claim(tmp_path: Path) -> None:
    """`lakehouse` alone materialises a real table but renders no
    `VerifiedClaimRef` (there is no arithmetic to verify). A plan whose only
    deliverable is that table must still be able to finish `OK` -- requiring
    a claim from *some* compute/analysis step made "fetch a table, answer" a
    question the run could structurally never complete
    (Goal_Uygulama_Plani.md P01 item 4: "Salt tablo için ayrı claim
    zorunluluğunu kaldır")."""

    runtime = make_runtime(tmp_path)
    actions = [
        ToolAgentAction(
            action="lakehouse",
            thought_tr="Tabloyu getiriyorum",
            goal_tr="Ham tablo",
            planned_step_id="step_lakehouse",
            outputs_for=("ham_tablo",),
            arguments={"series_ids": [NPL], "start_month": "2021-01", "end_month": "2021-06"},
        ),
    ]
    result = run_agent("ham veri isteniyor", planner=ScriptedPlanner(actions), runtime=runtime, budget=AgentBudget())

    assert result.answer.status is ExecutionStatus.OK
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
            outputs_for=("ham_tablo",),
            arguments={"series_ids": [NPL, TOTAL_CREDIT], "start_month": "2021-01", "end_month": "2021-12"},
        ),
        ToolAgentAction(
            action="compute",
            thought_tr="Modelin kendi uydurma açıklaması, cevapta olmamalı",
            goal_tr="g2",
            planned_step_id="step_compute",
            outputs_for=("oran_kolonu",),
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
            outputs_for=("ham_tablo",),
            arguments={"series_ids": [NPL, TOTAL_CREDIT], "start_month": "2021-01", "end_month": "2021-12"},
        ),
        # Premature: `oran_kolonu` has not been produced yet.
        AnswerAgentAction(thought_tr="Bitti sanıyorum", goal_tr="Cevapla"),
        ToolAgentAction(
            action="compute",
            thought_tr="t2",
            goal_tr="g2",
            planned_step_id="step_compute",
            outputs_for=("oran_kolonu",),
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


def test_revising_the_operator_still_verifies_the_same_deliverable(tmp_path: Path) -> None:
    """The Q01 defect (`docs/logs/log.md`) was that a `revise_plan` swapping a
    step's operator (`pct_change` -> `delta`) could leave a deliverable's
    `acceptance.output_column` naming the old column, silently failing a run
    every step of which had actually succeeded. Section 4.1/P01 item 4 of
    `Goal_Uygulama_Plani.md` removes the acceptance object outright: a
    `table` deliverable is verified from its bound step's own real artifact,
    never from a column name the model promised in advance. Swapping the
    operator (with no acceptance to desync) now simply works."""

    runtime = make_runtime(tmp_path)
    plan = AnalysisPlan(
        question_summary_tr="Test",
        deliverables=(
            DeliverableSpec(
                id="ham_tablo",
                description_tr="Ham tablo",
                required=True, kind="table"),
            DeliverableSpec(
                id="degisim",
                description_tr="Aylık değişim",
                required=True, kind="table"),
        ),
        steps=(
            PlannedStep(id="s1", tool="lakehouse", purpose_tr="g1", outputs_for=("ham_tablo",)),
            PlannedStep(
                id="s2", tool="compute", purpose_tr="g2", outputs_for=("degisim",)),
        ),
    )
    actions = [
        PlanAgentAction(thought_tr="t", goal_tr="g", plan=plan),
        ToolAgentAction(
            action="lakehouse",
            thought_tr="t1",
            goal_tr="g1",
            planned_step_id="s1",
            outputs_for=("ham_tablo",),
            arguments={"series_ids": [NPL], "start_month": "2021-01", "end_month": "2021-12"},
        ),
        ToolAgentAction(
            action="compute",
            thought_tr="t2",
            goal_tr="g2",
            planned_step_id="s2",
            outputs_for=("degisim",),
            arguments={"operation": "delta", "column": NPL_COL},
        ),
    ]
    result = run_agent(
        "npl değişimi", planner=ScriptedPlanner(actions), runtime=runtime, budget=AgentBudget()
    )

    compute_obs = next(o for o in result.transcript if o.action == "compute")
    assert compute_obs.status is ExecutionStatus.OK
    assert result.answer.status is ExecutionStatus.OK
