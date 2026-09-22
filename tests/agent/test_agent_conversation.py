"""Sohbet yolu: selam ön filtresi, `reply` aksiyonu ve rakam muhafızı.

"Kimsin?" ya da kapsam dışı bir soru bir arıza raporuyla değil, asistanın
kendi sesiyle cevaplanmalı -- ama o ses doğrulanmamış bir sayı taşıyamaz.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from peanottsmor.agent import AgentBudget, run_agent
from peanottsmor.agent.contracts import (
    AgentConversationState,
    AgentProgressEvent,
    ReplyAgentAction,
    ToolAgentAction,
    parse_agent_action,
)
from peanottsmor.agent.conversation import (
    load_persona,
    normalize_tr,
    prefilter_reply,
    safe_reply,
)
from peanottsmor.agent.loop import advance_conversation_state
from peanottsmor.contracts import ExecutionStatus
from peanottsmor.ui.app import _render_transcript
from tests.support.agent import (
    NPL,
    ROOT,
    TOTAL_CREDIT,
    ScriptedPlanner,
    make_catalogue_free_runtime as make_runtime,
    synthesize_plan_for_actions,
)

PERSONA = load_persona(ROOT)


class _NoPlanner:
    """Fails the test if the loop consults the planner at all."""

    def plan(self, **_kwargs: object):
        raise AssertionError("planner must not be called for small talk")


def _reply(text: str, intent: str = "identity") -> ReplyAgentAction:
    return ReplyAgentAction(
        thought_tr="Bu bir veri sorusu değil",
        goal_tr="Kendimi tanıtmak",
        intent=intent,
        reply_tr=text,
    )


# --- Ön filtre ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("message", "intent"),
    [
        ("Merhaba!", "greeting"),
        ("MERHABA hocam", "greeting"),
        ("İyi akşamlar", "greeting"),
        ("Teşekkürler!!", "thanks"),
        ("tesekkurler", "thanks"),
        ("selam, nasılsın?", "wellbeing"),
        ("görüşürüz", "farewell"),
    ],
)
def test_prefilter_answers_pure_small_talk(message: str, intent: str) -> None:
    matched = prefilter_reply(message, PERSONA, seed="run_1")

    assert matched is not None
    assert matched[0] == intent
    assert matched[1] in PERSONA.prefilter.intents[intent].replies_tr


@pytest.mark.parametrize(
    "message",
    [
        "merhaba, konut kredisi faizini göster",
        "konut faizi?",
        "teşekkürler, şimdi enflasyondan arındır",
        "kimsin",  # identity goes to the model, which introduces itself
        "",
        "   !!! ",
    ],
)
def test_prefilter_sends_anything_else_to_the_planner(message: str) -> None:
    assert prefilter_reply(message, PERSONA, seed="run_1") is None


def test_normalize_folds_turkish_case_and_accents() -> None:
    assert normalize_tr("İYİ Akşamlar!") == normalize_tr("iyi aksamlar")


def test_variant_choice_is_deterministic_per_seed() -> None:
    first = prefilter_reply("merhaba", PERSONA, seed="run_42")
    again = prefilter_reply("merhaba", PERSONA, seed="run_42")

    assert first == again


def test_every_template_passes_its_own_guard() -> None:
    templates = [
        text for texts in PERSONA.fallback_replies_tr.values() for text in texts
    ] + [text for spec in PERSONA.prefilter.intents.values() for text in spec.replies_tr]

    for text in templates:
        assert safe_reply(text, PERSONA) == text


# --- Muhafız -----------------------------------------------------------------


@pytest.mark.parametrize(
    "candidate",
    [
        "",
        "   ",
        "Messi kariyerinde 800 gol attı.",
        "Ben 2021'den beri çalışıyorum.",
        '{"reply_tr": "merhaba"}',
        "Merhaba. " * 200,
    ],
)
def test_safe_reply_rejects_numbers_json_and_runaway_text(candidate: str) -> None:
    assert safe_reply(candidate, PERSONA) is None


# --- Döngü -------------------------------------------------------------------


def test_greeting_never_reaches_the_planner(tmp_path: Path) -> None:
    events: list[AgentProgressEvent] = []

    result = run_agent(
        "Merhaba",
        planner=_NoPlanner(),
        runtime=make_runtime(tmp_path),
        budget=AgentBudget(),
        run_id="run_greeting",
        on_progress=events.append,
    )

    assert result.answer.status is ExecutionStatus.OK
    assert result.answer.conversational is True
    assert result.answer.error_code is None
    assert result.answer.artifacts == []
    assert result.transcript == ()
    assert events[-1].stage == "done"
    assert events[-1].status is ExecutionStatus.OK


def test_identity_question_is_answered_in_the_models_own_words(tmp_path: Path) -> None:
    text = "Ben peanøttsmør; BDDK ve TCMB verileriyle analiz yapan bir asistanım."

    result = run_agent(
        "sen kimsin?",
        planner=ScriptedPlanner([_reply(text)]),
        runtime=make_runtime(tmp_path),
        budget=AgentBudget(),
    )

    assert result.answer.status is ExecutionStatus.OK
    assert result.answer.conversational is True
    assert result.answer.answer_tr == text
    assert [obs.action for obs in result.transcript] == ["reply"]


def test_a_reply_carrying_a_number_falls_back_to_the_template(tmp_path: Path) -> None:
    result = run_agent(
        "Messi kaç gol attı?",
        planner=ScriptedPlanner([_reply("Messi 800 gol attı.", intent="off_topic")]),
        runtime=make_runtime(tmp_path),
        budget=AgentBudget(),
    )

    assert result.answer.conversational is True
    assert "800" not in result.answer.answer_tr
    assert result.answer.answer_tr in PERSONA.fallback_replies_tr["off_topic"]


def test_a_reply_after_a_plan_is_refused_and_the_plan_continues(tmp_path: Path) -> None:
    lakehouse = ToolAgentAction(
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

    plan = synthesize_plan_for_actions([lakehouse])
    assert plan is not None

    result = run_agent(
        "iki seriyi getir",
        planner=ScriptedPlanner([plan, _reply("Merhaba!", intent="smalltalk")], auto_plan=False),
        runtime=make_runtime(tmp_path),
        budget=AgentBudget(),
    )

    reply_obs = next(obs for obs in result.transcript if obs.action == "reply")
    assert reply_obs.status is ExecutionStatus.INVALID
    assert reply_obs.error_code == "action_invalid"
    # The run went on to the scripted `answer` instead of ending as a chat reply.
    assert result.transcript[-1].action == "answer"
    assert result.answer.conversational is False
    assert result.answer.answer_tr != "Merhaba!"


def test_reply_action_parses_from_model_json() -> None:
    raw = json.dumps(
        {
            "thought_tr": "Kimlik sorusu",
            "goal_tr": "Kendimi tanıtmak",
            "action": "reply",
            "intent": "identity",
            "reply_tr": "Ben peanøttsmør.",
        },
        ensure_ascii=False,
    )

    action = parse_agent_action(raw)

    assert isinstance(action, ReplyAgentAction)
    assert action.intent == "identity"


def test_reply_fields_nested_under_arguments_are_lifted() -> None:
    """Measured live: MIA wrapped a reply in the tool envelope's `arguments`."""

    raw = json.dumps(
        {
            "thought_tr": "Yetenek sorusu",
            "goal_tr": "Yeteneklerimi anlatmak",
            "action": "reply",
            "arguments": {"intent": "capabilities", "reply_tr": "Tablo kurabilirim."},
        },
        ensure_ascii=False,
    )

    action = parse_agent_action(raw)

    assert isinstance(action, ReplyAgentAction)
    assert action.reply_tr == "Tablo kurabilirim."


def test_unknown_keys_under_a_reply_arguments_are_still_refused() -> None:
    from peanottsmor.agent.contracts import AgentActionError

    raw = json.dumps(
        {
            "thought_tr": "t",
            "goal_tr": "g",
            "action": "reply",
            "arguments": {"intent": "identity", "reply_tr": "Merhaba.", "sql": "select"},
        }
    )

    with pytest.raises(AgentActionError):
        parse_agent_action(raw)


def test_conversational_run_leaves_the_conversation_state_untouched(tmp_path: Path) -> None:
    state = AgentConversationState(conversation_id="conv_1", revision=3)
    result = run_agent(
        "teşekkürler",
        planner=_NoPlanner(),
        runtime=make_runtime(tmp_path),
        budget=AgentBudget(),
    )

    assert advance_conversation_state(state, result) is state


# --- Arayüz ------------------------------------------------------------------


class _RecordingSt:
    def __init__(self) -> None:
        self.expanders: list[str] = []

    def expander(self, label: str, **_kwargs: object):
        self.expanders.append(label)
        raise AssertionError("a conversational reply must not open the step list")


def test_step_list_is_hidden_for_a_conversational_reply() -> None:
    st = _RecordingSt()

    _render_transcript(st, [{"action": "reply", "status": "ok", "step_index": 1}])

    assert st.expanders == []
