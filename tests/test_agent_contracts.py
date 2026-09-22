"""`agent.contracts`: one action per turn, and nothing outside the schema.

An unknown action name, a stray field, a missing
`thought_tr`/`goal_tr`, or a duplicate JSON key must all be refused before the
loop ever sees them.
"""

from __future__ import annotations

import json

import pytest

from peanottsmor.agent.contracts import (
    AgentActionError,
    AnalysisPlan,
    AnswerAgentAction,
    DeliverableSpec,
    PlanAgentAction,
    PlannedStep,
    RevisePlanAgentAction,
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
                "planned_step_id": "step_1",
                "outputs_for": ["deliv_1"],
                "arguments": {"series_ids": ["x"], "start_month": "2021-01", "end_month": "2021-02"},
            }
        )
    )
    assert isinstance(action, ToolAgentAction)
    assert action.action == "lakehouse"
    assert action.planned_step_id == "step_1"
    assert action.outputs_for == ("deliv_1",)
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
            "planned_step_id": "step_1",
            "outputs_for": ["deliv_1"],
            "arguments": {"series_ids": ["x"], "start_month": "2021-01", "end_month": "2021-02"},
        },
        ensure_ascii=False,
    )
    action = parse_agent_action(flat)
    assert isinstance(action, ToolAgentAction)
    assert action.action == "lakehouse"
    assert action.planned_step_id == "step_1"
    assert action.outputs_for == ("deliv_1",)
    assert action.arguments["series_ids"] == ["x"]


def test_answer_and_stop_parse() -> None:
    answer = parse_agent_action(_wrap({"action": "answer", "thought_tr": "t", "goal_tr": "g"}))
    assert isinstance(answer, AnswerAgentAction)

    stop = parse_agent_action(
        _wrap({"action": "stop", "thought_tr": "t", "goal_tr": "g", "reason_code": "missing_context"})
    )
    assert isinstance(stop, StopAgentAction)
    assert stop.reason_code == "missing_context"


def test_plan_and_revise_plan_parse() -> None:
    plan_dict = {
        "action": "plan",
        "thought_tr": "Planlıyorum",
        "goal_tr": "İlk plan",
        "plan": {
            "version": 1,
            "question_summary_tr": "Test sorusu",
            "deliverables": [
                {
                    "id": "deliv_1",
                    "description_tr": "Ham tablo",
                    "required": True,
                    "kind": "table",
                }
            ],
            "steps": [
                {
                    "id": "step_1",
                    "tool": "lakehouse",
                    "purpose_tr": "Tablo çek",
                    "outputs_for": ["deliv_1"],
                }
            ],
        },
    }
    action = parse_agent_action(json.dumps(plan_dict))
    assert isinstance(action, PlanAgentAction)
    assert action.plan.deliverables[0].id == "deliv_1"
    assert action.plan.deliverables[0].kind == "table"

    revise_dict = {
        "action": "revise_plan",
        "thought_tr": "Planı güncelliyorum",
        "goal_tr": "Revize plan",
        "reason_code": "data_limitation",
        "plan": plan_dict["plan"],
    }
    action_rev = parse_agent_action(json.dumps(revise_dict))
    assert isinstance(action_rev, RevisePlanAgentAction)
    assert action_rev.reason_code == "data_limitation"


def test_complete_plan_with_omitted_discriminator_is_canonicalised() -> None:
    raw = json.dumps(
        {
            "thought_tr": "Plan kuruyorum",
            "goal_tr": "Plan",
            "plan": {
                "question_summary_tr": "Test sorusu",
                "deliverables": [
                    {"id": "d1", "description_tr": "Tablo", "kind": "table"}
                ],
                "steps": [
                    {
                        "id": "s1",
                        "tool": "lakehouse",
                        "purpose_tr": "Tabloyu getir",
                        "outputs_for": ["d1"],
                    }
                ],
            },
        }
    )

    action = parse_agent_action(raw)

    assert isinstance(action, PlanAgentAction)
    assert action.plan.steps[0].id == "s1"


def test_tool_style_arguments_key_around_a_complete_plan_is_canonicalised() -> None:
    raw = json.dumps(
        {
            "action": "plan",
            "thought_tr": "Plan kuruyorum",
            "goal_tr": "Plan",
            "arguments": {
                "question_summary_tr": "Test sorusu",
                "deliverables": [
                    {"id": "d1", "description_tr": "Tablo", "kind": "table"}
                ],
                "steps": [
                    {
                        "id": "s1",
                        "tool": "lakehouse",
                        "purpose_tr": "Tabloyu getir",
                        "outputs_for": ["d1"],
                    }
                ],
            },
        }
    )

    action = parse_agent_action(raw)

    assert isinstance(action, PlanAgentAction)
    assert action.plan.deliverables[0].id == "d1"


def test_analysis_plan_rejects_duplicate_ids() -> None:
    # Duplicate deliverable ID
    with pytest.raises(Exception):
        AnalysisPlan(
            question_summary_tr="test",
            deliverables=(
                DeliverableSpec(id="d1", description_tr="d1", kind="table"),
                DeliverableSpec(id="d1", description_tr="d1 duplicate", kind="table"),
            ),
            steps=(PlannedStep(id="s1", tool="lakehouse", purpose_tr="g", outputs_for=("d1",)),),
        )

    # Duplicate step ID
    with pytest.raises(Exception):
        AnalysisPlan(
            question_summary_tr="test",
            deliverables=(DeliverableSpec(id="d1", description_tr="d1", kind="table"),),
            steps=(
                PlannedStep(id="s1", tool="lakehouse", purpose_tr="g1", outputs_for=("d1",)),
                PlannedStep(id="s1", tool="lakehouse", purpose_tr="g2", outputs_for=("d1",)),
            ),
        )


@pytest.mark.parametrize(
    "action",
    [
        {"action": "delete_everything", "thought_tr": "t", "goal_tr": "g"},
        {"action": "stop", "thought_tr": "t", "goal_tr": "g", "reason_code": "because_i_feel_like_it"},
        {"action": "answer", "thought_tr": "t", "goal_tr": "g", "extra_field": "nope"},
        {"action": "answer", "goal_tr": "g"},
        {"action": "answer", "thought_tr": "", "goal_tr": "g"},
        # A too-long thought_tr is silently truncated, not refused -- see
        # test_an_overlong_thought_tr_is_truncated_not_refused below.
        # ToolAgentAction missing required planned_step_id. `outputs_for` is
        # not required (a discovery step may leave it empty), so a call
        # missing only that field parses fine and is not tested here.
        {"action": "lakehouse", "thought_tr": "t", "goal_tr": "g", "arguments": {}},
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


def test_one_extra_closing_bracket_is_repaired_without_an_llm_round_trip() -> None:
    """The exact malformation MIA produced on a live Q1 planning turn
    (2026-09-20): a complete `action="plan"` reply, `finish_reason="stop"`,
    one closing bracket too many between the last step and the root object.
    Nothing was missing -- only punctuation was wrong -- and the reply cost
    ~90 s to decode, so sending it back for a second ~90 s repair call was the
    difference between a run that answers and one that gives up."""

    raw = (
        '{"thought_tr": "t", "goal_tr": "g", "action": "plan", "plan": '
        '{"question_summary_tr": "ozet", "deliverables": ['
        '{"id": "d1", "description_tr": "tablo", "kind": "table"}], '
        '"steps": [{"id": "s1", "tool": "lakehouse", "purpose_tr": "getir", '
        '"outputs_for": ["d1"]}]}]}}'  # <- the stray "]" MIA wrote
    )

    action = parse_agent_action(raw)

    assert isinstance(action, PlanAgentAction)
    assert [d.id for d in action.plan.deliverables] == ["d1"]
    assert [s.id for s in action.plan.steps] == ["s1"]


def test_a_reply_cut_off_mid_string_is_refused_rather_than_guessed() -> None:
    """Balancing brackets fixes punctuation. A value truncated mid-token is
    missing content, and inventing the rest of it is the one thing this layer
    exists to refuse."""

    raw = '{"thought_tr": "t", "goal_tr": "g", "action": "stop", "reason_code": "missing_c'
    with pytest.raises(AgentActionError) as excinfo:
        parse_agent_action(raw)
    assert excinfo.value.error_code == "action_invalid"


def test_bracket_repair_cannot_rescue_a_schema_violation() -> None:
    """A repaired reply goes through the same discriminated union and
    `extra="forbid"` as an untouched one."""

    raw = '{"thought_tr": "t", "goal_tr": "g", "action": "answer", "uydurma": 1}]'
    with pytest.raises(AgentActionError) as excinfo:
        parse_agent_action(raw)
    assert excinfo.value.error_code == "action_invalid"
    assert excinfo.value.repairable_format is False


def test_bracket_repair_does_not_rescue_a_duplicate_key() -> None:
    raw = (
        '{"thought_tr": "t", "thought_tr": "t2", "goal_tr": "g", '
        '"action": "answer"}]'
    )
    with pytest.raises(AgentActionError) as excinfo:
        parse_agent_action(raw)
    assert excinfo.value.error_code == "action_invalid"


def test_brackets_inside_string_values_are_left_alone() -> None:
    action = parse_agent_action(
        '{"thought_tr": "kapanis ]}[{ isaretleri metinde", "goal_tr": "g", '
        '"action": "answer"}'
    )
    assert isinstance(action, AnswerAgentAction)
    assert action.thought_tr == "kapanis ]}[{ isaretleri metinde"


def test_action_output_schema_refs_resolve_in_the_same_document() -> None:
    schema = action_output_schema()

    assert "$defs" in schema
    assert {"ToolAgentAction", "AnswerAgentAction", "StopAgentAction", "PlanAgentAction", "RevisePlanAgentAction"} <= set(schema["$defs"])
    assert "oneOf" in schema
    assert schema.get("discriminator", {}).get("propertyName") == "action"


def test_a_rejected_action_says_which_field_was_wrong() -> None:
    """The rejection message becomes the observation's `warnings_tr`, which is
    what the next planning turn reads in `steps_so_far` -- a bare "does not
    match the required schema" leaves the model guessing which field to fix
    and it repeats the same mistake. `deliverables` cannot be empty
    (`Field(min_length=1)`, `contracts.py:184`); nothing truncates that."""

    raw = json.dumps(
        {
            "thought_tr": "t",
            "goal_tr": "g",
            "action": "plan",
            "plan": {
                "question_summary_tr": "ozet",
                "deliverables": [],
                "steps": [
                    {
                        "id": "s1",
                        "tool": "lakehouse",
                        "purpose_tr": "getir",
                        "outputs_for": ["d1"],
                    }
                ],
            },
        }
    )

    with pytest.raises(AgentActionError) as excinfo:
        parse_agent_action(raw)

    message = str(excinfo.value)
    assert "deliverables" in message


def test_an_overlong_thought_tr_is_truncated_not_refused() -> None:
    """A too-long `thought_tr`/`goal_tr` is model prose explaining an
    otherwise valid action, not semantic content the action depends on.
    Measured live on 2026-09-20: MIA's first Q1 plan was complete and valid
    except for a 460-character `thought_tr`, and a correct `compute` call was
    separately refused outright for a similarly long one -- both turns ended
    the run rather than running a tool. Clipping to the field's own cap
    (rather than refusing) keeps the action alive; `Field(max_length=...)`
    still enforces the cap, just against the already-clipped text."""

    from peanottsmor.agent.contracts import _GOAL_MAX, _PLAN_THOUGHT_MAX, _THOUGHT_MAX

    action = parse_agent_action(
        json.dumps(
            {
                "action": "compute",
                "thought_tr": "t" * 500,
                "goal_tr": "g" * 300,
                "planned_step_id": "s1",
                "outputs_for": ["d1"],
                "arguments": {"operation": "delta", "column": "c"},
            }
        )
    )
    assert isinstance(action, ToolAgentAction)
    assert len(action.thought_tr) == _THOUGHT_MAX
    assert len(action.goal_tr) == _GOAL_MAX

    plan_action = parse_agent_action(
        json.dumps(
            {
                "thought_tr": "ç" * 900,
                "goal_tr": "g",
                "action": "plan",
                "plan": {
                    "question_summary_tr": "ozet",
                    "deliverables": [
                        {"id": "d1", "description_tr": "tablo", "kind": "table"}
                    ],
                    "steps": [
                        {"id": "s1", "tool": "lakehouse", "purpose_tr": "getir",
                         "outputs_for": ["d1"]}
                    ],
                },
            }
        )
    )
    assert isinstance(plan_action, PlanAgentAction)
    assert len(plan_action.thought_tr) == _PLAN_THOUGHT_MAX


def test_a_planning_turn_may_explain_itself_at_more_than_tool_call_length() -> None:
    """A plan's `thought_tr` summarises a whole `AnalysisPlan`; MIA's runs to
    ~460 characters against the 400 a single tool call was measured to need.
    A tool call keeps the tighter cap: only the plan needs the room, so the
    same 460-character text lands intact on a plan but clipped on a tool call
    (`test_an_overlong_thought_tr_is_truncated_not_refused` covers the clip
    itself)."""

    thought = "ç" * 460
    action = parse_agent_action(
        json.dumps(
            {
                "thought_tr": thought,
                "goal_tr": "g",
                "action": "plan",
                "plan": {
                    "question_summary_tr": "ozet",
                    "deliverables": [
                        {"id": "d1", "description_tr": "tablo", "kind": "table"}
                    ],
                    "steps": [
                        {"id": "s1", "tool": "lakehouse", "purpose_tr": "getir",
                         "outputs_for": ["d1"]}
                    ],
                },
            }
        )
    )

    assert isinstance(action, PlanAgentAction)
    assert action.thought_tr == thought

    # A tool call keeps the tighter cap: only the plan needs the room.
    from peanottsmor.agent.contracts import _THOUGHT_MAX

    tool_action = parse_agent_action(
        json.dumps(
            {
                "thought_tr": thought,
                "goal_tr": "g",
                "action": "lakehouse",
                "planned_step_id": "s1",
                "outputs_for": ["d1"],
                "arguments": {},
            }
        )
    )
    assert isinstance(tool_action, ToolAgentAction)
    assert len(tool_action.thought_tr) == _THOUGHT_MAX


def test_answer_with_an_empty_arguments_object_is_accepted() -> None:
    action = parse_agent_action(
        json.dumps(
            {"action": "answer", "thought_tr": "Yeterli veri var", "goal_tr": "Cevap ver", "arguments": {}}
        )
    )
    assert isinstance(action, AnswerAgentAction)


def test_stop_with_reason_code_inside_arguments_is_flattened() -> None:
    action = parse_agent_action(
        json.dumps(
            {
                "action": "stop",
                "thought_tr": "Veri yok",
                "goal_tr": "Dur",
                "arguments": {"reason_code": "no_matching_data"},
            }
        )
    )
    assert isinstance(action, StopAgentAction)
    assert action.reason_code == "no_matching_data"


def test_revise_plan_with_both_fields_inside_arguments_is_flattened() -> None:
    plan = AnalysisPlan(
        question_summary_tr="ozet",
        deliverables=(DeliverableSpec(id="d1", description_tr="Tablo", kind="table"),),
        steps=(PlannedStep(id="s1", tool="lakehouse", purpose_tr="getir", outputs_for=("d1",)),),
    )
    action = parse_agent_action(
        json.dumps(
            {
                "action": "revise_plan",
                "thought_tr": "Plan değişti",
                "goal_tr": "Revize et",
                "arguments": {
                    "reason_code": "data_shape_discovered",
                    "plan": plan.model_dump(mode="json"),
                },
            }
        )
    )
    assert isinstance(action, RevisePlanAgentAction)
    assert action.reason_code == "data_shape_discovered"
    assert action.plan.deliverables[0].id == "d1"


def test_control_envelope_with_an_unknown_argument_key_is_still_refused() -> None:
    with pytest.raises(AgentActionError):
        parse_agent_action(
            json.dumps(
                {
                    "action": "stop",
                    "thought_tr": "Veri yok",
                    "goal_tr": "Dur",
                    "arguments": {"sebep": "no_matching_data"},
                }
            )
        )


def test_control_envelope_does_not_overwrite_an_existing_top_level_field() -> None:
    with pytest.raises(AgentActionError):
        parse_agent_action(
            json.dumps(
                {
                    "action": "stop",
                    "thought_tr": "Veri yok",
                    "goal_tr": "Dur",
                    "reason_code": "no_matching_data",
                    "arguments": {"reason_code": "missing_context"},
                }
            )
        )


def test_plan_action_with_only_plan_itself_flattened_from_arguments() -> None:
    plan = AnalysisPlan(
        question_summary_tr="ozet",
        deliverables=(DeliverableSpec(id="d1", description_tr="Tablo", kind="table"),),
        steps=(PlannedStep(id="s1", tool="lakehouse", purpose_tr="getir", outputs_for=("d1",)),),
    )
    action = parse_agent_action(
        json.dumps(
            {
                "action": "plan",
                "thought_tr": "Plan kuruyorum",
                "goal_tr": "Plan",
                "arguments": {"plan": plan.model_dump(mode="json")},
            }
        )
    )
    assert isinstance(action, PlanAgentAction)
    assert action.plan.deliverables[0].id == "d1"
