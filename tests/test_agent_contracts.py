"""`agent.contracts`: one action per turn, and nothing outside the schema.

Mirrors `tests/test_contracts.py`'s discipline for the recipe-selector's own
`SelectionEnvelope`: an unknown action name, a stray field, a missing
`thought_tr`/`goal_tr`, or a duplicate JSON key must all be refused before the
loop ever sees them, the same way a malformed `SelectionDecision` is refused
one bar up.
"""

from __future__ import annotations

import json

import pytest

from peanottsmor.agent.contracts import (
    AgentActionError,
    AnswerAgentAction,
    StopAgentAction,
    ToolAgentAction,
    action_output_schema,
    parse_agent_action,
)


def _wrap(action: dict[str, object]) -> str:
    return json.dumps({"action": action}, ensure_ascii=False)


def test_a_well_formed_tool_action_parses() -> None:
    action = parse_agent_action(
        _wrap(
            {
                "action": "lakehouse",
                "thought_tr": "İki seriyi tabloya getiriyorum",
                "goal_tr": "Ham tablo",
                "arguments": {"series_ids": ["x"], "start_month": "2021-01", "end_month": "2021-02"},
            }
        )
    )
    assert isinstance(action, ToolAgentAction)
    assert action.action == "lakehouse"
    assert action.arguments["series_ids"] == ["x"]


def test_a_flat_tool_action_parses_the_same_as_the_wrapped_shape() -> None:
    """MIA, measured live, never produces the `{"action": {...}}` wrapper --
    it answers with the action object itself. Both shapes must parse to the
    same result, since a run cannot tell MIA which one it will send."""

    flat = json.dumps(
        {
            "action": "lakehouse",
            "thought_tr": "İki seriyi tabloya getiriyorum",
            "goal_tr": "Ham tablo",
            "arguments": {"series_ids": ["x"], "start_month": "2021-01", "end_month": "2021-02"},
        },
        ensure_ascii=False,
    )
    action = parse_agent_action(flat)
    assert isinstance(action, ToolAgentAction)
    assert action.action == "lakehouse"
    assert action.arguments["series_ids"] == ["x"]


def test_answer_and_stop_parse() -> None:
    answer = parse_agent_action(_wrap({"action": "answer", "thought_tr": "t", "goal_tr": "g"}))
    assert isinstance(answer, AnswerAgentAction)

    stop = parse_agent_action(
        _wrap({"action": "stop", "thought_tr": "t", "goal_tr": "g", "reason_code": "missing_context"})
    )
    assert isinstance(stop, StopAgentAction)
    assert stop.reason_code == "missing_context"


@pytest.mark.parametrize(
    "action",
    [
        {"action": "delete_everything", "thought_tr": "t", "goal_tr": "g"},
        {"action": "stop", "thought_tr": "t", "goal_tr": "g", "reason_code": "because_i_feel_like_it"},
        {"action": "answer", "thought_tr": "t", "goal_tr": "g", "extra_field": "nope"},
        {"action": "answer", "goal_tr": "g"},
        {"action": "answer", "thought_tr": "", "goal_tr": "g"},
        {"action": "answer", "thought_tr": "t" * 500, "goal_tr": "g"},
    ],
)
def test_malformed_actions_are_refused(action: dict[str, object]) -> None:
    with pytest.raises(AgentActionError) as excinfo:
        parse_agent_action(_wrap(action))
    assert excinfo.value.error_code == "action_invalid"


def test_duplicate_top_level_key_is_refused_and_not_repairable() -> None:
    raw = (
        '{"action": {"action":"answer","thought_tr":"t","goal_tr":"g"}, '
        '"action": {"action":"stop","thought_tr":"t","goal_tr":"g","reason_code":"missing_context"}}'
    )
    with pytest.raises(AgentActionError) as excinfo:
        parse_agent_action(raw)
    assert excinfo.value.error_code == "action_invalid"
    assert excinfo.value.repairable_format is False


def test_bad_json_is_repairable() -> None:
    with pytest.raises(AgentActionError) as excinfo:
        parse_agent_action("this is not json")
    assert excinfo.value.repairable_format is True


def test_action_output_schema_refs_resolve_in_the_same_document() -> None:
    """The prior shape nested this schema under `properties.action`, which
    left every `$ref: "#/$defs/..."` pointing at a document root that had no
    `$defs` of its own -- a schema shown to the model on every turn that
    could never actually resolve. It also described the wrapped shape MIA
    never sends. This schema must describe the flat shape and carry its own
    `$defs` at the root the `$ref`s point to."""

    schema = action_output_schema()

    assert "$defs" in schema
    assert {"ToolAgentAction", "AnswerAgentAction", "StopAgentAction"} <= set(schema["$defs"])
    assert "oneOf" in schema
    assert schema.get("discriminator", {}).get("propertyName") == "action"
