"""The asset this whole package exists for: a model-chosen, multi-step chain.

`lakehouse -> compute(ratio) -> answer` over the real registry, the real
verification pipeline and a real (temp) `ArtifactStore`. Nothing here is
mocked below the planner: every tool call, every verifier and every publish is
the same verified execution path each analytics tool uses, walked in
more than one step and chosen by a scripted stand-in for the model instead of
compiled from one selection.
"""

from __future__ import annotations

from pathlib import Path

from peanottsmor.agent.contracts import AgentBudget, ExecutionStatus, ToolAgentAction
from peanottsmor.agent.loop import run_agent

from tests.support.agent import NPL, NPL_COL, RATIO_COL, TOTAL_CREDIT, TOTAL_CREDIT_COL, ScriptedPlanner, make_runtime


def test_lakehouse_then_compute_produces_a_verified_chained_answer(tmp_path: Path) -> None:
    runtime = make_runtime(tmp_path)
    actions = [
        ToolAgentAction(
            action="lakehouse",
            thought_tr="Oranı kurmak için önce iki seriyi aynı tabloya getiriyorum",
            goal_tr="66 aylık ham tablo",
            planned_step_id="step_lakehouse",
            outputs_for=("ham_tablo",),
            arguments={
                "series_ids": [NPL, TOTAL_CREDIT],
                "start_month": "2021-01",
                "end_month": "2023-12",
            },
        ),
        ToolAgentAction(
            action="compute",
            thought_tr="Soru oranı sorduğu için takipteki krediyi toplam krediye bölüyorum",
            goal_tr="Oran sütunu",
            planned_step_id="step_compute",
            outputs_for=("oran_kolonu",),
            arguments={"operation": "ratio", "column": NPL_COL, "other_column": TOTAL_CREDIT_COL},
        ),
    ]
    planner = ScriptedPlanner(actions)

    result = run_agent(
        "Takipteki kredilerin toplam kredilere oranı nedir?",
        planner=planner,
        runtime=runtime,
        budget=AgentBudget(),
    )

    assert result.answer.status is ExecutionStatus.OK, result.answer.answer_tr
    assert result.answer.error_code is None
    assert RATIO_COL in result.answer.answer_tr

    # Exactly one table lineage, chained: lakehouse published v1, compute
    # continued the same artifact id as v2.
    table_refs = [a for a in result.answer.artifacts if a.kind == "table"]
    assert len(table_refs) == 1
    assert table_refs[0].version == 2

    assert [obs.action for obs in result.transcript] == ["plan", "lakehouse", "compute", "answer"]
    assert all(obs.status is ExecutionStatus.OK for obs in result.transcript)
    # The model's own reasoning survives into the transcript...
    assert result.transcript[1].thought_tr.startswith("Oranı kurmak")
    # ...but the final answer text is the verified sentence, not that reasoning.
    assert "Oranı kurmak" not in result.answer.answer_tr


def test_three_step_chain_keeps_only_the_latest_table_version(tmp_path: Path) -> None:
    runtime = make_runtime(tmp_path)
    actions = [
        ToolAgentAction(
            action="lakehouse",
            thought_tr="t1",
            goal_tr="g1",
            planned_step_id="step_lakehouse",
            outputs_for=("ham_tablo",),
            arguments={"series_ids": [NPL, TOTAL_CREDIT], "start_month": "2021-01", "end_month": "2023-12"},
        ),
        ToolAgentAction(
            action="compute",
            thought_tr="t2",
            goal_tr="g2",
            planned_step_id="step_ratio",
            outputs_for=("oran_kolonu",),
            arguments={"operation": "ratio", "column": NPL_COL, "other_column": TOTAL_CREDIT_COL},
        ),
        ToolAgentAction(
            action="compute",
            thought_tr="t3",
            goal_tr="g3",
            planned_step_id="step_pct",
            outputs_for=("degisim_kolonu",),
            arguments={"operation": "pct_change", "column": TOTAL_CREDIT_COL},
        ),
    ]
    planner = ScriptedPlanner(actions)

    result = run_agent("zincir testi", planner=planner, runtime=runtime, budget=AgentBudget())

    table_refs = [a for a in result.answer.artifacts if a.kind == "table"]
    assert len(table_refs) == 1, "one artifact id, one entry -- not one per intermediate version"
    assert table_refs[0].version == 3
    assert result.answer.status is ExecutionStatus.OK
