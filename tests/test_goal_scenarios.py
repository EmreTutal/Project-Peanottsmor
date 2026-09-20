"""Core Goal_Uygulama_Plani.md acceptance scenarios (bölüm 7), covered with the
real tool chain -- `run_agent` over the actual executor, lakehouse reads,
compute operators, and artifact store, never a stubbed verifier.

Only the scenarios coverable with P01's tool set (`lakehouse`, `compute`,
`web_search`, `web_url`, `anomaly`, `change_detection`, `causality`) are
exercised here. G02 (SQL), G12-G14 (structured document extraction) and the
other SQL/OCR-dependent scenarios wait for `tools/sql.py` and
`tools/document.py` (P02/P03) and are not stubbed here as empty or skipped
tests -- AGENTS.md and this plan both rule that out.

Runtime decisions in `agent/` never read this file, its fixtures, or any
question text; any evaluation JSON this file's runs are compared against
lives under `runtime/evaluations/`, never inside the plan validation or
completion logic itself.
"""

from __future__ import annotations

import json
from pathlib import Path

from peanottsmor.agent.contracts import (
    AgentBudget,
    AnswerAgentAction,
    ExecutionStatus,
    RevisePlanAgentAction,
    ToolAgentAction,
)
from peanottsmor.agent.loop import run_agent

from support.agent import (
    NPL,
    NPL_COL,
    TOTAL_CREDIT,
    TOTAL_CREDIT_COL,
    ScriptedPlanner,
    make_runtime,
    synthesize_plan_for_actions,
)

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures" / "agentic"


def test_g02_g04_fixture_matches_the_documented_oracle() -> None:
    """The fixture this file's future SQL/compute scenarios (P02) will read
    is exactly the table `Goal_Uygulama_Plani.md` bölüm 7 fixes as the
    numeric oracle -- not derived, so it can be compared against, not
    trusted as self-consistent."""

    payload = json.loads((FIXTURES_DIR / "g02_g04_credit_rate_cpi.json").read_text())
    rows = payload["rows"]
    periods = [r["period"] for r in rows]
    assert periods == ["2021-01", "2021-02", "2021-03", "2021-04", "2021-05", "2021-06"]

    rate_diffs = [None if i == 0 else rows[i]["rate"] - rows[i - 1]["rate"] for i in range(len(rows))]
    credit_diffs = [None if i == 0 else rows[i]["credit"] - rows[i - 1]["credit"] for i in range(len(rows))]
    assert rate_diffs == payload["expected"]["rate_diffs"]
    assert credit_diffs == payload["expected"]["credit_diffs"]

    rate_down = sum(1 for d in rate_diffs if d is not None and d < 0)
    credit_not_up = sum(
        1 for dr, dc in zip(rate_diffs, credit_diffs) if dr is not None and dr < 0 and dc is not None and dc <= 0
    )
    assert rate_down == payload["expected"]["rate_down_period_count"]
    assert credit_not_up == payload["expected"]["rate_down_credit_not_up_period_count"]


def test_g01_pure_table_fetch_answers_ok_without_unnecessary_compute(tmp_path: Path) -> None:
    """G01: salt tablo fetch -> kapsam -> answer; gereksiz compute yok.

    A plan whose only deliverable is a fetched table must reach `OK` from
    the real lakehouse tool alone -- no compute/analysis step is required to
    manufacture a claim (Goal_Uygulama_Plani.md P01 item 4)."""

    runtime = make_runtime(tmp_path)
    actions = [
        ToolAgentAction(
            action="lakehouse",
            thought_tr="Kredi tablosunu getiriyorum",
            goal_tr="Ham tablo",
            planned_step_id="step_lakehouse",
            outputs_for=("ham_tablo",),
            arguments={
                "series_ids": [NPL, TOTAL_CREDIT],
                "start_month": "2021-01",
                "end_month": "2021-06",
            },
        ),
    ]
    result = run_agent(
        "kredi ve tahsili gecikmiş alacak tablosunu getir",
        planner=ScriptedPlanner(actions),
        runtime=runtime,
        budget=AgentBudget(),
    )

    assert result.answer.status is ExecutionStatus.OK
    assert result.answer.error_code is None
    # No compute/analysis step ran; the only tool action was the fetch itself.
    tool_actions = [o for o in result.transcript if o.action not in ("plan", "answer")]
    assert [o.action for o in tool_actions] == ["lakehouse"]
    table_refs = [a for a in result.answer.artifacts if a.kind == "table"]
    assert len(table_refs) == 1


def test_g09_early_answer_with_missing_required_deliverable_is_not_accepted(tmp_path: Path) -> None:
    """G09: eksik zorunlu teslimle erken answer kabul edilmez.

    A model that calls `answer` before a required deliverable's own step has
    run does not end the run there -- the premature `answer` is refused with
    the missing deliverable named, and the run only reaches `OK` once that
    step actually executes."""

    runtime = make_runtime(tmp_path)
    actions = [
        ToolAgentAction(
            action="lakehouse",
            thought_tr="Tabloyu getiriyorum",
            goal_tr="Ham tablo",
            planned_step_id="step_lakehouse",
            outputs_for=("ham_tablo",),
            arguments={"series_ids": [NPL, TOTAL_CREDIT], "start_month": "2021-01", "end_month": "2021-12"},
        ),
        # Premature: the ratio deliverable's own step has not run yet.
        AnswerAgentAction(thought_tr="Bitti sanıyorum", goal_tr="Cevapla"),
        ToolAgentAction(
            action="compute",
            thought_tr="Oranı hesaplıyorum",
            goal_tr="Oran kolonu",
            planned_step_id="step_compute",
            outputs_for=("oran_kolonu",),
            arguments={"operation": "ratio", "column": NPL_COL, "other_column": TOTAL_CREDIT_COL},
        ),
    ]
    result = run_agent(
        "npl oranı nedir", planner=ScriptedPlanner(actions), runtime=runtime, budget=AgentBudget()
    )

    premature = next(
        o for o in result.transcript if o.action == "answer" and o.status is ExecutionStatus.INVALID
    )
    assert premature.error_code == "deliverable_not_verified"
    assert "oran_kolonu" in premature.warnings_tr[0]
    assert result.answer.status is ExecutionStatus.OK
    assert any(o.action == "compute" and o.status is ExecutionStatus.OK for o in result.transcript)


def test_g10_revision_cannot_delete_a_required_deliverable_to_fake_success(tmp_path: Path) -> None:
    """G10 (teslim silme başarı olmaz): a `revise_plan` that simply drops the
    still-unverified required `oran_kolonu` deliverable -- rather than
    running its step or reporting why it can't -- must be refused, not
    quietly accepted as a way to reach `answer` early."""

    runtime = make_runtime(tmp_path)
    lakehouse_step = ToolAgentAction(
        action="lakehouse",
        thought_tr="Tabloyu getiriyorum",
        goal_tr="Ham tablo",
        planned_step_id="step_lakehouse",
        outputs_for=("ham_tablo",),
        arguments={"series_ids": [NPL, TOTAL_CREDIT], "start_month": "2021-01", "end_month": "2021-06"},
    )
    compute_step = ToolAgentAction(
        action="compute",
        thought_tr="Oranı hesaplıyorum",
        goal_tr="Oran kolonu",
        planned_step_id="step_compute",
        outputs_for=("oran_kolonu",),
        arguments={"operation": "ratio", "column": NPL_COL, "other_column": TOTAL_CREDIT_COL},
    )
    original_plan = synthesize_plan_for_actions([lakehouse_step, compute_step]).plan
    assert any(d.required for d in original_plan.deliverables if d.id != "ham_tablo")

    shrunk_plan = original_plan.model_copy(
        update={
            "version": 2,
            "deliverables": tuple(d for d in original_plan.deliverables if d.id == "ham_tablo"),
            "steps": tuple(s for s in original_plan.steps if "oran_kolonu" not in s.outputs_for),
        }
    )

    class DropsRequiredDeliverablePlanner:
        def __init__(self) -> None:
            self.calls = 0

        def plan(self, **kwargs: object):
            self.calls += 1
            if self.calls == 1:
                from peanottsmor.agent.contracts import PlanAgentAction

                return PlanAgentAction(thought_tr="t", goal_tr="g", plan=original_plan)
            if self.calls == 2:
                return lakehouse_step
            return RevisePlanAgentAction(
                thought_tr="Zor teslimi kaldırıyorum",
                goal_tr="Plan revizyonu",
                reason_code="data_limitation",
                plan=shrunk_plan,
            )

    result = run_agent(
        "npl oranı nedir", planner=DropsRequiredDeliverablePlanner(), runtime=runtime, budget=AgentBudget()
    )
    rejected_revision = next(
        o for o in result.transcript if o.action == "revise_plan" and o.status is ExecutionStatus.INVALID
    )
    assert rejected_revision.error_code == "plan_invalid"
    assert "silemez" in rejected_revision.warnings_tr[0]
    assert result.answer.status is not ExecutionStatus.OK
