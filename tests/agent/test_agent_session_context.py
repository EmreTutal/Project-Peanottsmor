"""Oturum bağlamı: devam sorusu önceki turların doğrulanmış çıktısını görür.

Goal.md §2 "Oturum Bağlamı": ardışık sorularda önceki analizler ve ara
sonuçlar hatırlanır. Açılıştaki demo zinciri ("faiz düştüğü hâlde kredinin
artmadığı dönemler" → "bu dönemlerde dünya piyasalarında ne oldu?") ikinci
sorunun, birinci sorunun bulduğu dönemleri bilmesini gerektirir.
"""

from __future__ import annotations

from pathlib import Path

from peanottsmor.agent import AgentBudget, run_agent
from peanottsmor.agent.contracts import (
    MAX_CONVERSATION_TURNS,
    AgentConversationState,
    ConversationTurn,
    ToolAgentAction,
)
from peanottsmor.agent.loop import advance_conversation_state
from peanottsmor.agent.planner import MiaAgentPlanner
from peanottsmor.config import Settings
from peanottsmor.contracts import ArtifactRef, ExecutionStatus
from tests.support.agent import (
    NPL,
    NPL_COL,
    ROOT,
    TOTAL_CREDIT,
    ScriptedPlanner,
    make_runtime,
    synthesize_plan_for_actions,
)

FIRST_QUESTION = "2021 ilk yarısında takipteki alacakları ve toplam kredileri getir"


def _lakehouse() -> ToolAgentAction:
    return ToolAgentAction(
        action="lakehouse",
        thought_tr="İki seriyi getiriyorum",
        goal_tr="Ham tablo",
        planned_step_id="step_lakehouse",
        outputs_for=("ham_tablo",),
        arguments={
            "series_ids": [NPL, TOTAL_CREDIT],
            "start_month": "2021-01",
            "end_month": "2021-06",
        },
    )


def _first_turn(tmp_path: Path) -> tuple[AgentConversationState, object]:
    lakehouse = _lakehouse()
    plan = synthesize_plan_for_actions([lakehouse])
    assert plan is not None
    runtime = make_runtime(tmp_path)
    result = run_agent(
        FIRST_QUESTION,
        planner=ScriptedPlanner([plan, lakehouse], auto_plan=False),
        runtime=runtime,
        budget=AgentBudget(),
        run_id="agent_turn_1",
    )
    assert result.answer.status is ExecutionStatus.OK, result.answer.answer_tr
    state = advance_conversation_state(
        AgentConversationState(conversation_id="conv_session"),
        result,
        question_tr=FIRST_QUESTION,
    )
    return state, runtime


def test_a_finished_turn_is_recorded_with_its_tables_and_question(tmp_path: Path) -> None:
    state, _runtime = _first_turn(tmp_path)

    assert len(state.turns) == 1
    turn = state.turns[0]
    assert turn.question_tr == FIRST_QUESTION
    assert turn.status is ExecutionStatus.OK
    assert turn.tables and all(ref.kind == "table" for ref in turn.tables)
    assert state.active_artifact is not None


def test_a_follow_up_planner_sees_the_earlier_turn_and_its_table_ref(tmp_path: Path) -> None:
    state, runtime = _first_turn(tmp_path)
    planner = ScriptedPlanner([], auto_plan=False)

    run_agent(
        "bu tabloda takipteki alacakların artış gösterdiği ayları say",
        planner=planner,
        runtime=runtime,
        budget=AgentBudget(),
        conversation=state,
    )

    context = planner.calls[0]["conversation_context"]
    assert isinstance(context, dict)
    turn = context["turlar"][0]
    assert turn["soru"] == FIRST_QUESTION
    assert turn["tablolar"][0]["ref"] == "t1"
    assert NPL_COL in turn["tablolar"][0]["columns"]
    # The carried-over active table names the same ref a `sql` step can use.
    assert planner.calls[0]["active_metadata"]["ref"] == "t1"


def test_an_earlier_table_ref_is_usable_by_a_follow_up_sql_step(tmp_path: Path) -> None:
    state, runtime = _first_turn(tmp_path)
    sql = ToolAgentAction(
        action="sql",
        thought_tr="Önceki tablodaki artışları sayıyorum",
        goal_tr="Sayım",
        planned_step_id="step_sql",
        outputs_for=("sayim",),
        arguments={
            "inputs": ["t1"],
            "query": (
                f"WITH d AS (SELECT {NPL_COL} - LAG({NPL_COL}) OVER (ORDER BY period) "
                "AS delta FROM t1) SELECT COUNT(*) AS increased FROM d WHERE delta > 0"
            ),
        },
    )
    plan = synthesize_plan_for_actions([sql])
    assert plan is not None

    result = run_agent(
        "önceki tabloda takipteki alacaklar kaç ay arttı?",
        planner=ScriptedPlanner([plan, sql], auto_plan=False),
        runtime=runtime,
        budget=AgentBudget(),
        conversation=state,
    )

    sql_observation = next(obs for obs in result.transcript if obs.action == "sql")
    assert sql_observation.status is ExecutionStatus.OK, sql_observation.error_code


def test_a_new_analysis_starts_without_any_earlier_context(tmp_path: Path) -> None:
    _state, runtime = _first_turn(tmp_path)
    planner = ScriptedPlanner([], auto_plan=False)

    run_agent("yeni bir soru", planner=planner, runtime=runtime, budget=AgentBudget())

    assert "conversation_context" not in planner.calls[0]
    assert planner.calls[0]["active_metadata"] is None


def test_verified_statements_of_a_chain_reach_the_third_question(tmp_path: Path) -> None:
    """Turn 2 found periods; turn 3 asks about "bu dönemler"."""

    state = AgentConversationState(
        conversation_id="conv_chain",
        turns=(
            ConversationTurn(
                run_id="r1",
                question_tr="Konut kredisi ve faiz tablosunu getir",
                status=ExecutionStatus.OK,
            ),
            ConversationTurn(
                run_id="r2",
                question_tr="Faiz düştüğü hâlde kredinin artmadığı dönemler hangileri?",
                status=ExecutionStatus.OK,
                verified_statements_tr=("Koşulu sağlayan dönemler: 2021-03, 2021-06.",),
            ),
        ),
    )
    planner = ScriptedPlanner([], auto_plan=False)

    run_agent(
        "Bu dönemlerde dünya piyasalarında neler oldu?",
        planner=planner,
        runtime=make_runtime(tmp_path),
        budget=AgentBudget(),
        conversation=state,
    )

    turns = planner.calls[0]["conversation_context"]["turlar"]
    assert [turn["tur"] for turn in turns] == [1, 2]
    assert "2021-03" in turns[1]["dogrulanmis_ifadeler"][0]


def test_the_mia_prompt_carries_the_session_history() -> None:
    planner = MiaAgentPlanner(Settings(repo_root=ROOT, mia_api_key="fake-key"), client=object())
    context = {"aciklama": "x", "turlar": [{"tur": 1, "soru": "önceki soru"}]}

    messages = planner._messages(
        "devam sorusu", None, (), 1, {}, conversation_context=context
    )

    assert "oturum_gecmisi" in messages[1]["content"]
    assert "önceki soru" in messages[1]["content"]
    assert "OTURUM" in messages[0]["content"]


def test_only_the_last_turns_are_kept(tmp_path: Path) -> None:
    lakehouse = _lakehouse()
    plan = synthesize_plan_for_actions([lakehouse])
    assert plan is not None
    result = run_agent(
        FIRST_QUESTION,
        planner=ScriptedPlanner([plan, lakehouse], auto_plan=False),
        runtime=make_runtime(tmp_path),
        budget=AgentBudget(),
    )
    state = AgentConversationState(conversation_id="conv_long")
    for number in range(MAX_CONVERSATION_TURNS + 2):
        state = advance_conversation_state(state, result, question_tr=f"soru {number}")

    assert len(state.turns) == MAX_CONVERSATION_TURNS
    assert state.turns[-1].question_tr == f"soru {MAX_CONVERSATION_TURNS + 1}"


def test_a_table_that_no_longer_loads_is_not_offered(tmp_path: Path) -> None:
    missing = ArtifactRef(
        artifact_id="artifact_gone",
        version=1,
        kind="table",
        relative_path="data/artifacts/artifact_gone/v0001/table.csv",
        media_type="text/csv",
        sha256="0" * 64,
    )
    state = AgentConversationState(
        conversation_id="conv_gone",
        turns=(
            ConversationTurn(
                run_id="r1", question_tr="eski soru", status=ExecutionStatus.OK, tables=(missing,)
            ),
        ),
    )
    planner = ScriptedPlanner([], auto_plan=False)

    run_agent(
        "devam", planner=planner, runtime=make_runtime(tmp_path), budget=AgentBudget(),
        conversation=state,
    )

    assert planner.calls[0]["conversation_context"]["turlar"][0]["tablolar"] == []


def test_a_conversational_reply_does_not_add_a_turn(tmp_path: Path) -> None:
    state, runtime = _first_turn(tmp_path)
    result = run_agent(
        "Teşekkürler!", planner=ScriptedPlanner([]), runtime=runtime, budget=AgentBudget()
    )

    advanced = advance_conversation_state(state, result, question_tr="Teşekkürler!")

    assert advanced == state
