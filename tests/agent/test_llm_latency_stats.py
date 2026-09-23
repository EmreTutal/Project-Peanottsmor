"""TICKET-PERF-002: per-call statistics, prompt ordering, per-turn token caps and
the truncation guard, all offline with fake clients."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from peanottsmor.agent.contracts import (
    AgentActionError,
    AnalysisPlan,
    DeliverableSpec,
    PlannedStep,
    ToolAgentAction,
    action_output_schema,
)
from peanottsmor.agent.narration import MiaAnswerNarrator
from peanottsmor.agent.planner import MiaAgentPlanner
from peanottsmor.config import Settings
from peanottsmor.config.settings import DEFAULT_AGENT_PLANNER_MAX_TOKENS
from peanottsmor.llm.call_stats import stats_from_response

ROOT = Path(__file__).resolve().parents[2]

TOOL_REPLY = json.dumps(
    {
        "action": "lakehouse",
        "thought_tr": "veri",
        "goal_tr": "tablo",
        "planned_step_id": "s1",
        "outputs_for": ["tablo"],
        "arguments": {"series_ids": ["bddk.total_credit.month_end"], "start_month": "2024-01", "end_month": "2024-06"},
    }
)
PLAN = AnalysisPlan(
    question_summary_tr="q",
    deliverables=(DeliverableSpec(id="tablo", description_tr="t", kind="table"),),
    steps=(PlannedStep(id="s1", tool="lakehouse", purpose_tr="p", outputs_for=("tablo",)),),
)


def _settings(**overrides: object) -> Settings:
    return replace(Settings(repo_root=ROOT, mia_api_key="fake-key"), **overrides)


class _Completions:
    """A fake provider whose replies carry `usage` and `finish_reason` like MIA's."""

    def __init__(self, content: str, *, finish_reason: str = "stop", usage: bool = True) -> None:
        self.content = content
        self.finish_reason = finish_reason
        self.usage = usage
        self.calls: list[dict[str, object]] = []

    def create(self, **kwargs: object):
        self.calls.append(kwargs)
        usage = (
            SimpleNamespace(prompt_tokens=1234, completion_tokens=56, prompt_tokens_details=None)
            if self.usage
            else None
        )
        return SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(content=self.content), finish_reason=self.finish_reason
                )
            ],
            usage=usage,
        )


class _Client:
    def __init__(self, completions: _Completions) -> None:
        self.chat = SimpleNamespace(completions=completions)


# ------------------------------------------------------------------ call stats


def test_every_planner_call_records_tokens_duration_and_finish_reason() -> None:
    completions = _Completions(TOOL_REPLY)
    planner = MiaAgentPlanner(_settings(), client=_Client(completions))

    action = planner.plan(
        question_tr="q", active_metadata=None, observations=(), step_index=2, current_plan=PLAN
    )

    assert isinstance(action, ToolAgentAction)
    assert planner.last_call is not None
    assert planner.last_call.kind == "planner"
    assert planner.last_call.prompt_tokens == 1234
    assert planner.last_call.completion_tokens == 56
    assert planner.last_call.cached_tokens is None  # MIA reports no prompt_tokens_details
    assert planner.last_call.finish_reason == "stop"
    assert planner.last_call.response_chars == len(TOOL_REPLY)
    assert planner.last_call.duration_ms >= 0.0
    assert planner.call_log == [planner.last_call]


def test_a_reply_without_usage_still_records_the_call() -> None:
    planner = MiaAgentPlanner(_settings(), client=_Client(_Completions(TOOL_REPLY, usage=False)))
    planner.plan(question_tr="q", active_metadata=None, observations=(), step_index=2, current_plan=PLAN)
    assert planner.last_call is not None
    assert planner.last_call.prompt_tokens is None
    assert planner.last_call.completion_tokens is None


def test_stats_read_cached_tokens_when_the_endpoint_reports_them() -> None:
    response = SimpleNamespace(
        choices=[SimpleNamespace(finish_reason="stop")],
        usage=SimpleNamespace(
            prompt_tokens=100, completion_tokens=5, prompt_tokens_details=SimpleNamespace(cached_tokens=64)
        ),
    )
    stats = stats_from_response(response, kind="planner", duration_ms=12.34, max_tokens=99, content="x")
    assert stats.cached_tokens == 64 and stats.prompt_tokens == 100 and stats.max_tokens == 99
    assert stats.as_dict()["duration_ms"] == 12.34


def test_the_narrator_records_its_own_call() -> None:
    completions = _Completions("Toplam krediler 2024-06'da 26.783.572 mn TL oldu.")
    narrator = MiaAnswerNarrator(_settings(), client=_Client(completions))
    text = narrator.narrate(question_tr="q", verified_text="26.783.572")
    assert text.startswith("Toplam")
    assert narrator.last_call is not None and narrator.last_call.kind == "narrator"
    assert narrator.last_call.completion_tokens == 56
    assert narrator.last_call.max_tokens == _settings().agent_narrator_max_tokens


# ------------------------------------------------------------- prompt ordering


def _user_message(planner: MiaAgentPlanner, *, with_plan: bool) -> str:
    messages = planner._messages(
        "soru",
        {"artifact_id": "a", "version": 1, "columns": ["period", "x"]} if with_plan else None,
        (),
        3 if with_plan else 1,
        action_output_schema(),
        PLAN if with_plan else None,
        ("s1",) if with_plan else (),
        ("s1",) if with_plan else (),
        {"tablo": "verified"} if with_plan else None,
        2 if with_plan else None,
    )
    assert messages[0]["role"] == "system" and messages[1]["role"] == "user"
    return messages[1]["content"]


@pytest.mark.parametrize("with_plan", [False, True])
def test_stable_order_changes_only_the_key_sequence_not_the_content(with_plan: bool) -> None:
    fake = _Client(_Completions(TOOL_REPLY))
    sorted_text = _user_message(MiaAgentPlanner(_settings(agent_planner_prompt_order="sorted"), client=fake), with_plan=with_plan)
    stable_text = _user_message(MiaAgentPlanner(_settings(agent_planner_prompt_order="stable"), client=fake), with_plan=with_plan)

    assert json.loads(sorted_text) == json.loads(stable_text)
    assert sorted_text != stable_text
    # The constant blocks lead, in a fixed order, so the shared prefix is as long as it can be.
    assert stable_text.startswith('{"asistan": ')
    keys = list(json.loads(stable_text))
    assert keys[:4] == ["asistan", "actions", "catalogue_policy", "output_schema"]
    assert keys[4:] == sorted(keys[4:])


def test_the_constant_prefix_is_byte_identical_between_turns_under_stable_order() -> None:
    planner = MiaAgentPlanner(_settings(agent_planner_prompt_order="stable"), client=_Client(_Completions(TOOL_REPLY)))
    first = _user_message(planner, with_plan=False)
    later = _user_message(planner, with_plan=True)
    marker = '"active_table"'  # the first turn-specific key after the constant blocks
    assert first[: first.index(marker)] == later[: later.index(marker)]
    assert first.index(marker) > 30_000  # the persona, menu, policy and schema all precede it


def test_sorted_order_is_the_old_rendering_byte_for_byte() -> None:
    planner = MiaAgentPlanner(_settings(agent_planner_prompt_order="sorted"), client=_Client(_Completions(TOOL_REPLY)))
    text = _user_message(planner, with_plan=True)
    assert text == json.dumps(json.loads(text), ensure_ascii=False, sort_keys=True)


# ------------------------------------------------------------ per-turn token cap


def test_first_turn_uses_the_plan_cap_and_later_turns_the_step_cap() -> None:
    completions = _Completions(TOOL_REPLY)
    planner = MiaAgentPlanner(_settings(agent_planner_step_max_tokens=900), client=_Client(completions))

    plan_reply = json.dumps({"action": "plan", "thought_tr": "t", "goal_tr": "g", "plan": PLAN.model_dump(mode="json")})
    completions.content = plan_reply
    planner.plan(question_tr="q", active_metadata=None, observations=(), step_index=1, current_plan=None)
    completions.content = TOOL_REPLY
    planner.plan(question_tr="q", active_metadata=None, observations=(), step_index=2, current_plan=PLAN)

    assert [c["max_tokens"] for c in completions.calls] == [DEFAULT_AGENT_PLANNER_MAX_TOKENS, 900]


def test_no_step_cap_means_the_plan_cap_on_every_turn() -> None:
    completions = _Completions(TOOL_REPLY)
    planner = MiaAgentPlanner(_settings(agent_planner_step_max_tokens=None), client=_Client(completions))
    planner.plan(question_tr="q", active_metadata=None, observations=(), step_index=2, current_plan=PLAN)
    assert completions.calls[0]["max_tokens"] == DEFAULT_AGENT_PLANNER_MAX_TOKENS


def test_step_cap_env_zero_disables_it_and_bad_values_are_refused(monkeypatch) -> None:
    from peanottsmor.config.settings import SettingsError

    monkeypatch.setenv("MIA_AGENT_PLANNER_STEP_MAX_TOKENS", "0")
    assert Settings.from_env(repo_root=ROOT).agent_planner_step_max_tokens is None
    monkeypatch.setenv("MIA_AGENT_PLANNER_STEP_MAX_TOKENS", "640")
    assert Settings.from_env(repo_root=ROOT).agent_planner_step_max_tokens == 640
    monkeypatch.setenv("MIA_AGENT_PLANNER_STEP_MAX_TOKENS", "-3")
    with pytest.raises(SettingsError):
        Settings.from_env(repo_root=ROOT)
    monkeypatch.delenv("MIA_AGENT_PLANNER_STEP_MAX_TOKENS")
    monkeypatch.setenv("MIA_PLANNER_PROMPT_ORDER", "stable")
    assert Settings.from_env(repo_root=ROOT).agent_planner_prompt_order == "stable"
    monkeypatch.setenv("MIA_PLANNER_PROMPT_ORDER", "random")
    with pytest.raises(SettingsError):
        Settings.from_env(repo_root=ROOT)


# ------------------------------------------------------------ truncation guard


TRUNCATED_PLAN = (
    '{"action": "plan", "thought_tr": "uzun", "goal_tr": "plan", "plan": {"question_summary_tr": "q", '
    '"deliverables": [{"id": "tablo", "description_tr": "t", "required": true, "kind": "table"}], '
    '"steps": [{"id": "s1", "tool": "lakehouse", "purpose_tr": "p", "outputs_for": ["tablo"]}, '
    '{"id": "s2", "tool": "compute", "purpose_tr": "ikinci adım bu'
)


def test_a_reply_cut_at_the_token_cap_is_refused_not_balanced_into_a_shorter_plan() -> None:
    completions = _Completions(TRUNCATED_PLAN, finish_reason="length")
    planner = MiaAgentPlanner(_settings(), client=_Client(completions))

    with pytest.raises(AgentActionError) as refused:
        planner.plan(question_tr="q", active_metadata=None, observations=(), step_index=1, current_plan=None)

    assert refused.value.error_code == "action_truncated"
    assert not refused.value.repairable_format
    assert "token" in str(refused.value) and "kısa" in str(refused.value)
    # Exactly one call: no format-repair round trip was spent on a reply that is missing content.
    assert len(completions.calls) == 1


def test_the_truncation_guard_has_a_kill_switch() -> None:
    completions = _Completions(TRUNCATED_PLAN, finish_reason="length")
    planner = MiaAgentPlanner(_settings(agent_planner_truncation_guard=False), client=_Client(completions))
    # Old behaviour: the reply ends inside a string, so balancing fails and the
    # generic invalid-JSON path is taken (repair disabled in these settings).
    with pytest.raises(AgentActionError) as refused:
        planner.plan(question_tr="q", active_metadata=None, observations=(), step_index=1, current_plan=None)
    assert refused.value.error_code == "action_invalid"


def test_a_clean_stop_is_never_treated_as_truncated() -> None:
    planner = MiaAgentPlanner(_settings(), client=_Client(_Completions(TOOL_REPLY, finish_reason="stop")))
    action = planner.plan(question_tr="q", active_metadata=None, observations=(), step_index=2, current_plan=PLAN)
    assert isinstance(action, ToolAgentAction)
