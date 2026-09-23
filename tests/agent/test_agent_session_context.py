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


def test_an_off_topic_reply_to_a_follow_up_is_refused_and_planned_instead(tmp_path: Path) -> None:
    """Live demo turn 3: "bu dönemlerde dünya piyasalarında ne oldu?" was
    answered as off-topic small talk. Inside an analysis session the planned
    path wins; the model is told to plan."""

    from peanottsmor.agent.contracts import ReplyAgentAction, StopAgentAction

    state, runtime = _first_turn(tmp_path)
    planner = ScriptedPlanner(
        [
            ReplyAgentAction(
                thought_tr="Genel piyasa haberi", goal_tr="Kapsam dışı", intent="off_topic",
                reply_tr="Bu benim alanımın dışında.",
            ),
        ],
        final=StopAgentAction(thought_tr="Test", goal_tr="Dur", reason_code="missing_context"),
        auto_plan=False,
    )

    result = run_agent(
        "Bu dönemlerde dünya piyasalarında neler oldu?",
        planner=planner, runtime=runtime, budget=AgentBudget(), conversation=state,
    )

    assert result.answer.conversational is False
    refused = result.transcript[0]
    assert refused.action == "reply" and refused.error_code == "plan_required"


def test_an_off_topic_reply_without_a_session_is_still_a_chat_answer(tmp_path: Path) -> None:
    from peanottsmor.agent.contracts import ReplyAgentAction

    result = run_agent(
        "Messi kaç gol attı?",
        planner=ScriptedPlanner(
            [ReplyAgentAction(thought_tr="Spor", goal_tr="Kapsam dışı", intent="off_topic",
                              reply_tr="Bu alanımın dışında.")]
        ),
        runtime=make_runtime(tmp_path),
        budget=AgentBudget(),
    )

    assert result.answer.conversational is True


def test_a_search_between_building_and_extending_keeps_the_working_table(
    tmp_path: Path,
) -> None:
    """Live demo turn 4: a catalog search returned `active=None`, the loop took
    that as "no table", and every extension after it was refused."""

    lakehouse = _lakehouse()
    search = ToolAgentAction(
        action="catalog", thought_tr="TÜFE'yi arıyorum", goal_tr="Seri",
        planned_step_id="step_search", outputs_for=(),
        arguments={"operation": "search", "query": "tüfe"},
    )
    extend = ToolAgentAction(
        action="lakehouse", thought_tr="TÜFE'yi tabloya ekliyorum", goal_tr="Genişletilmiş tablo",
        planned_step_id="step_extend", outputs_for=("genis_tablo",),
        arguments={"series_ids": ["evds.cpi"], "extend_active": True, "start_month": "2021-01", "end_month": "2021-06"},
    )
    from peanottsmor.agent.contracts import AnalysisPlan, DeliverableSpec, PlanAgentAction, PlannedStep

    plan = PlanAgentAction(
        thought_tr="Plan", goal_tr="Plan",
        plan=AnalysisPlan(
            question_summary_tr="Tablo, arama, ekleme",
            deliverables=(
                DeliverableSpec(id="ham_tablo", description_tr="Ham", kind="table"),
                DeliverableSpec(id="genis_tablo", description_tr="Genişletilmiş", kind="table"),
            ),
            steps=(
                PlannedStep(id="step_lakehouse", tool="lakehouse", purpose_tr="Tablo", outputs_for=("ham_tablo",)),
                PlannedStep(id="step_search", tool="catalog", purpose_tr="Ara", outputs_for=()),
                PlannedStep(id="step_extend", tool="lakehouse", purpose_tr="Ekle", outputs_for=("genis_tablo",)),
            ),
        ),
    )

    result = run_agent(
        "tabloyu kur, TÜFE'yi bul ve ekle",
        planner=ScriptedPlanner([plan, lakehouse, search, extend], auto_plan=False),
        runtime=make_runtime(tmp_path),
        budget=AgentBudget(),
    )

    extended = [obs for obs in result.transcript if obs.action == "lakehouse"][-1]
    assert extended.status is ExecutionStatus.OK, (extended.error_code, extended.warnings_tr)
    assert result.answer.status is ExecutionStatus.OK, result.answer.answer_tr
