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

from peanottsmor.agent.contracts import AgentBudget, ExecutionStatus, ToolAgentAction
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
    verified_sentence = result.transcript[-1].verified_answer_tr
    assert verified_sentence is not None
    assert result.answer.answer_tr == verified_sentence
    assert "uydurma açıklaması" not in result.answer.answer_tr
