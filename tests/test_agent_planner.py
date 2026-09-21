"""`MiaAgentPlanner` itself, with a fake OpenAI client standing in for MIA.

Every other test in this package drives the loop with `ScriptedPlanner`, which
never calls `MiaAgentPlanner._messages`/`_call` at all. That gap is exactly how
a `NameError` in `_messages` (an unthreaded `step_index` parameter) reached a
live run before it reached a test: nothing here exercised the real planner
building its own prompt. This file closes that gap.
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from openai import APITimeoutError

from peanottsmor.agent.contracts import (
    AgentActionError,
    AnalysisPlan,
    AnswerAgentAction,
    DeliverableSpec,
    PlannedStep,
    TOOL_ACTION_NAMES,
    ToolAgentAction,
)
from peanottsmor.agent.loop import run_agent
from peanottsmor.agent.planner import MiaAgentPlanner, PlannerUnavailableError
from peanottsmor.config import Settings
from peanottsmor.config.settings import (
    DEFAULT_AGENT_PLANNER_MAX_TOKENS,
    DEFAULT_AGENT_PLANNER_TIMEOUT_SECONDS,
)

ROOT = Path(__file__).resolve().parents[1]

from support.agent import NPL, TOTAL_CREDIT, make_runtime


class FakeCompletions:
    def __init__(self, content: str) -> None:
        self.content = content
        self.calls: list[dict[str, object]] = []

    def create(self, **kwargs: object):
        self.calls.append(kwargs)
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=self.content))]
        )


class FakeClient:
    def __init__(self, content: str) -> None:
        self.chat = SimpleNamespace(completions=FakeCompletions(content))


class SequencedCompletions:
    """Fake provider replies that still travel through MIA's prompt/parser path."""

    def __init__(self, contents: list[str]) -> None:
        self.contents = list(contents)
        self.calls: list[dict[str, object]] = []

    def create(self, **kwargs: object):
        self.calls.append(kwargs)
        if not self.contents:
            raise AssertionError("fake provider received an unexpected extra request")
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=self.contents.pop(0)))]
        )


class SequencedFakeClient:
    def __init__(self, contents: list[str]) -> None:
        self.chat = SimpleNamespace(completions=SequencedCompletions(contents))


def _settings() -> Settings:
    return Settings(repo_root=ROOT, mia_api_key="fake-key")


def _answer_action_json() -> str:
    return json.dumps({"action": {"action": "answer", "thought_tr": "t", "goal_tr": "g"}})


def test_plan_builds_a_real_prompt_and_parses_the_reply_at_every_step_index() -> None:
    client = FakeClient(_answer_action_json())
    planner = MiaAgentPlanner(_settings(), client=client)

    for step_index in (1, 2, 5):
        action = planner.plan(
            question_tr="test sorusu", active_metadata=None, observations=(), step_index=step_index
        )
        assert isinstance(action, AnswerAgentAction)

    # Confirms `_messages` actually ran (and included `step_index`) for every
    # call, rather than raising before the request was ever sent.
    assert len(client.chat.completions.calls) == 3
    sent_context = json.loads(client.chat.completions.calls[-1]["messages"][1]["content"])
    assert sent_context["step_index"] == 5


def test_full_series_catalogue_is_not_injected_on_planner_turns() -> None:
    client = FakeClient(_answer_action_json())
    planner = MiaAgentPlanner(_settings(), client=client)
    planner.plan(question_tr="q", active_metadata=None, observations=(), step_index=1)
    planner.plan(question_tr="q", active_metadata=None, observations=(), step_index=2)

    first = json.loads(client.chat.completions.calls[0]["messages"][1]["content"])
    second = json.loads(client.chat.completions.calls[1]["messages"][1]["content"])
    assert "series_catalogue" not in first
    assert "series_catalogue" not in second
    assert first["catalogue_policy"]["discovery_action"] == "catalog.search"
    assert second["catalogue_policy"]["full_catalogue_in_prompt"] is False


def test_plan_returns_a_tool_action_with_its_arguments_intact() -> None:
    payload = {
        "action": {
            "action": "lakehouse",
            "thought_tr": "t",
            "goal_tr": "g",
            "planned_step_id": "step_1",
            "outputs_for": ["deliv_1"],
            "arguments": {"series_ids": ["x"], "start_month": "2021-01", "end_month": "2021-02"},
        }
    }
    client = FakeClient(json.dumps(payload))
    planner = MiaAgentPlanner(_settings(), client=client)

    action = planner.plan(question_tr="q", active_metadata=None, observations=(), step_index=1)

    assert isinstance(action, ToolAgentAction)
    assert action.action == "lakehouse"
    assert action.planned_step_id == "step_1"
    assert action.outputs_for == ("deliv_1",)
    assert action.arguments["series_ids"] == ["x"]


def test_missing_tool_envelope_is_bound_from_the_unique_ready_plan_step() -> None:
    """Plan-owned metadata must not make a valid tool choice model-dependent.

    This is the failure shape from ``docs/logs/log.md``: after lakehouse
    succeeded, MIA selected ``compute`` with valid arguments but omitted both
    ``planned_step_id`` and ``satisfies``.  The validated plan has exactly one
    ready compute step, so the harness can bind both fields without guessing.
    """

    plan = AnalysisPlan(
        question_summary_tr="Kredi ve faiz tablosunu işaretle",
        deliverables=(
            DeliverableSpec(
                id="table",
                description_tr="Ham tablo", kind="table"),
            DeliverableSpec(
                id="flag",
                description_tr="Koşul işareti", kind="table"),
        ),
        steps=(
            PlannedStep(
                id="s1",
                tool="lakehouse",
                purpose_tr="Tabloyu getir",
                outputs_for=("table",)),
            PlannedStep(
                id="s2",
                tool="compute",
                purpose_tr="Koşulu hesapla",
                outputs_for=("flag",)),
        ),
    )
    client = FakeClient(
        json.dumps(
            {
                "action": "compute",
                "thought_tr": "Planın ikinci adımını çalıştırıyorum",
                "goal_tr": "Koşul sütununu üret",
                "arguments": {"operation": "delta", "column": "credit"},
            }
        )
    )
    planner = MiaAgentPlanner(_settings(), client=client)

    action = planner.plan(
        question_tr="soru",
        active_metadata={"columns": ["credit"]},
        observations=(),
        step_index=3,
        current_plan=plan,
        completed_step_ids=("s1",),
    )

    assert isinstance(action, ToolAgentAction)
    assert action.planned_step_id == "s2"
    assert action.outputs_for == ("flag",)
    assert action.arguments == {"operation": "delta", "column": "credit"}


@pytest.mark.parametrize("tool_name", sorted(TOOL_ACTION_NAMES))
def test_plan_binding_applies_to_every_tool_action(tool_name: str) -> None:
    """The fallback is a plan-envelope rule, not a Q1/compute special case."""

    plan = AnalysisPlan(
        question_summary_tr="Tek araç adımı",
        deliverables=(
            DeliverableSpec(
                id="result",
                description_tr="Araç sonucu", kind="table"),
        ),
        steps=(
            PlannedStep(
                id="only_step",
                tool=tool_name,
                purpose_tr="Sonucu üret",
                outputs_for=("result",)),
        ),
    )
    client = FakeClient(
        json.dumps(
            {
                "action": tool_name,
                "thought_tr": "Planın tek adımını çalıştırıyorum",
                "goal_tr": "Sonucu üret",
                "arguments": {},
            }
        )
    )
    planner = MiaAgentPlanner(_settings(), client=client)

    action = planner.plan(
        question_tr="soru",
        active_metadata=None,
        observations=(),
        step_index=2,
        current_plan=plan,
    )

    assert isinstance(action, ToolAgentAction)
    assert action.action == tool_name
    assert action.planned_step_id == "only_step"
    assert action.outputs_for == ("result",)


def test_missing_step_id_is_not_guessed_when_multiple_tool_steps_are_ready() -> None:
    """Two ready steps for the same tool are genuinely ambiguous."""

    plan = AnalysisPlan(
        question_summary_tr="İki hesap yap",
        deliverables=(
            DeliverableSpec(
                id="first",
                description_tr="İlk sütun", kind="table"),
            DeliverableSpec(
                id="second",
                description_tr="İkinci sütun", kind="table"),
        ),
        steps=(
            PlannedStep(
                id="s1",
                tool="compute",
                purpose_tr="İlk hesabı yap",
                outputs_for=("first",)),
            PlannedStep(
                id="s2",
                tool="compute",
                purpose_tr="İkinci hesabı yap",
                outputs_for=("second",)),
        ),
    )
    client = FakeClient(
        json.dumps(
            {
                "action": "compute",
                "thought_tr": "Bir hesap yapıyorum",
                "goal_tr": "Bir sütun üret",
                "arguments": {"operation": "delta", "column": "credit"},
            }
        )
    )
    planner = MiaAgentPlanner(_settings(), client=client)

    with pytest.raises(AgentActionError) as excinfo:
        planner.plan(
            question_tr="soru",
            active_metadata={"columns": ["credit"]},
            observations=(),
            step_index=2,
            current_plan=plan,
        )

    assert "planned_step_id" in str(excinfo.value)


def test_plan_accepts_the_flat_shape_mia_actually_returns() -> None:
    """MIA, measured live against `MIA_MODEL`/`MIA_BASE_URL`, never wraps its
    action in `{"action": {...}}` -- it answers with the action object itself.
    Before `parse_agent_action` accepted this shape, every one of MIA's turns
    failed with `action_invalid` and a run ended `inconclusive` /
    `budget_exhausted` without a single tool ever running. This is the
    verbatim shape of that live reply (series ids, field names, `null`
    included) -- not a shape anyone here decided to write a test around."""

    raw = (
        '{\n  "thought_tr": "Soruyu cevaplamak için takipteki alacaklar ve '
        'toplam krediler serilerini 2021-2024 aralığında '
        'lakehouse\'a çekmem gerekiyor.",\n  "goal_tr": "İlgili iki '
        'seriyi tek tablo halinde aktif tablo olarak oluşturmak.",\n  '
        '"action": "lakehouse",\n  "planned_step_id": "step_1",\n  "outputs_for": ["deliv_1"],\n  "arguments": {\n    "series_ids": [\n      '
        '"bddk.nonperforming_loans.month_end",\n      '
        '"bddk.total_credit.month_end"\n    ],\n    "start_month": "2021-01",\n'
        '    "end_month": "2024-12",\n    "entity": null\n  }\n}'
    )
    client = FakeClient(raw)
    planner = MiaAgentPlanner(_settings(), client=client)

    action = planner.plan(
        question_tr="Takipteki alacakların toplam kredilere oranı nasıl değişti?",
        active_metadata=None, observations=(), step_index=1,
    )

    assert isinstance(action, ToolAgentAction)
    assert action.action == "lakehouse"
    assert action.planned_step_id == "step_1"
    assert action.outputs_for == ("deliv_1",)
    assert action.arguments["series_ids"] == [
        "bddk.nonperforming_loans.month_end", "bddk.total_credit.month_end",
    ]
    assert action.arguments["start_month"] == "2021-01"
    assert action.arguments["end_month"] == "2024-12"


def test_plan_prompt_carries_catalogue_search_policy_and_active_table() -> None:
    client = FakeClient(_answer_action_json())
    planner = MiaAgentPlanner(_settings(), client=client)

    planner.plan(
        question_tr="soru", active_metadata={"columns": ["period", "x"]}, observations=(), step_index=1
    )

    sent = client.chat.completions.calls[0]["messages"][1]["content"]
    context = json.loads(sent)
    assert "series_catalogue" not in context
    assert context["catalogue_policy"] == {
        "full_catalogue_in_prompt": False,
        "discovery_action": "catalog.search",
        "lakehouse_input": "catalog search exact candidate id",
    }
    assert context["active_table"] == {"columns": ["period", "x"]}


def test_mock_mia_provider_drives_a_real_plan_tool_observation_answer_loop(tmp_path: Path) -> None:
    """A fake provider is not a scripted planner: prompt construction, JSON
    parsing, plan binding, context feedback, and the real lakehouse call all
    execute before the deterministic completion gate accepts the answer."""

    plan = {
        "version": 1,
        "question_summary_tr": "Kredi tablosunu getir",
        "deliverables": [
            {"id": "table", "description_tr": "Kredi tablosu", "required": True, "kind": "table"},
        ],
        "steps": [
            {"id": "s1", "tool": "lakehouse", "purpose_tr": "Tabloyu getir", "outputs_for": ["table"]},
        ],
    }
    replies = [
        json.dumps({"action": "plan", "thought_tr": "Plan kuruyorum", "goal_tr": "Plan", "plan": plan}),
        json.dumps(
            {
                "action": "lakehouse",
                "thought_tr": "Kayıtlı serileri getiriyorum",
                "goal_tr": "Tablo",
                "planned_step_id": "s1",
                "outputs_for": ["table"],
                "arguments": {
                    "series_ids": [NPL, TOTAL_CREDIT],
                    "start_month": "2021-01",
                    "end_month": "2021-06",
                },
            }
        ),
        json.dumps({"action": "answer", "thought_tr": "Teslim tamam", "goal_tr": "Cevap"}),
    ]
    client = SequencedFakeClient(replies)
    planner = MiaAgentPlanner(_settings(), client=client)

    result = run_agent(
        "kredi tablosunu getir",
        planner=planner,
        runtime=make_runtime(tmp_path),
    )

    assert result.answer.status.value == "ok"
    assert [observation.action for observation in result.transcript] == ["plan", "lakehouse", "answer"]
    assert len(client.chat.completions.calls) == 3
    second_context = json.loads(client.chat.completions.calls[1]["messages"][1]["content"])
    third_context = json.loads(client.chat.completions.calls[2]["messages"][1]["content"])
    assert second_context["current_plan"] == plan
    assert third_context["steps_so_far"][-1]["action"] == "lakehouse"
    assert third_context["steps_so_far"][-1]["table_ref"] == "t1"


class RaisingCompletions:
    def __init__(self, exc: Exception) -> None:
        self.exc = exc

    def create(self, **kwargs: object):
        raise self.exc


class RaisingClient:
    def __init__(self, exc: Exception) -> None:
        self.chat = SimpleNamespace(completions=RaisingCompletions(exc))


def test_the_token_budget_fits_a_whole_plan_not_just_one_tool_call() -> None:
    """A plan-first turn emits an entire `AnalysisPlan`. Measured live against
    MIA on 2026-09-20, Q1's plan was 904 completion tokens -- the previous
    768-token cap truncated it mid-string on every attempt, so no run ever got
    past its first turn. The cap costs nothing on short turns: a tool action
    still stops at its own EOS."""

    client = FakeClient(_answer_action_json())
    planner = MiaAgentPlanner(_settings(), client=client)

    planner.plan(question_tr="q", active_metadata=None, observations=(), step_index=1)

    assert client.chat.completions.calls[0]["max_tokens"] == DEFAULT_AGENT_PLANNER_MAX_TOKENS
    assert DEFAULT_AGENT_PLANNER_MAX_TOKENS >= 2048


def test_the_request_deadline_is_long_enough_for_the_measured_decode_rate() -> None:
    """MIA decodes at ~11 tokens/second regardless of prompt length. The
    default budget must therefore leave room for a full-length reply; the old
    30 s client timeout cut Q1's 93 s planning turn off three times over and
    the run reported `planner_unavailable` against a provider that was up."""

    settings = _settings()
    assert (
        settings.agent_planner_timeout_seconds
        >= settings.agent_planner_max_tokens / 11.0
    )
    assert settings.agent_planner_timeout_seconds == DEFAULT_AGENT_PLANNER_TIMEOUT_SECONDS


def test_a_timeout_is_reported_as_a_timeout_not_as_an_unreachable_provider() -> None:
    planner = MiaAgentPlanner(
        _settings(), client=RaisingClient(APITimeoutError(request=None))
    )

    with pytest.raises(PlannerUnavailableError) as excinfo:
        planner.plan(question_tr="q", active_metadata=None, observations=(), step_index=1)

    assert excinfo.value.error_code == "planner_timeout"


def test_a_transport_failure_is_still_reported_as_unavailable() -> None:
    planner = MiaAgentPlanner(
        _settings(), client=RaisingClient(RuntimeError("connection refused"))
    )

    with pytest.raises(PlannerUnavailableError) as excinfo:
        planner.plan(question_tr="q", active_metadata=None, observations=(), step_index=1)

    assert excinfo.value.error_code == "planner_unavailable"


def test_the_system_prompt_states_the_plan_first_protocol_the_loop_enforces() -> None:
    """`loop.py` refuses any first action that is not `plan`, and every tool
    action that does not name its planned step. A model told neither rule can
    only discover them by being refused, which costs two turns -- the whole
    unproductive budget -- before the run ends."""

    client = FakeClient(_answer_action_json())
    planner = MiaAgentPlanner(_settings(), client=client)

    planner.plan(question_tr="q", active_metadata=None, observations=(), step_index=1)

    system_prompt = client.chat.completions.calls[0]["messages"][0]["content"]
    assert 'action="plan"' in system_prompt
    assert "planned_step_id" in system_prompt
    assert "outputs_for" in system_prompt
    assert "revise_plan" in system_prompt


def test_the_prompt_carries_the_plan_the_loop_validates_against() -> None:
    """`loop.py` refuses any tool action whose `planned_step_id`/`satisfies`
    do not match the current plan exactly, and the plan observation's summary
    keeps only counts. Measured live on Q1 (2026-09-20): with the plan absent
    from its context the model wrote a deliverable called `tbl`, then called
    `lakehouse` claiming `d1`, and burned a plan revision and two turns
    recovering the ids it had authored itself."""

    from peanottsmor.agent.contracts import (
        AnalysisPlan,
        DeliverableSpec,
        PlannedStep,
    )

    plan = AnalysisPlan(
        question_summary_tr="ozet",
        deliverables=(
            DeliverableSpec(id="tbl", description_tr="tablo", kind="table"),
        ),
        steps=(PlannedStep(id="s1", tool="lakehouse", purpose_tr="getir", outputs_for=("tbl",)),),
    )
    client = FakeClient(_answer_action_json())
    planner = MiaAgentPlanner(_settings(), client=client)

    planner.plan(
        question_tr="q", active_metadata=None, observations=(), step_index=2,
        current_plan=plan, completed_step_ids=("s1",),
    )

    context = json.loads(client.chat.completions.calls[0]["messages"][1]["content"])
    assert context["current_plan"]["deliverables"][0]["id"] == "tbl"
    assert context["current_plan"]["steps"][0]["outputs_for"] == ["tbl"]
    assert context["completed_step_ids"] == ["s1"]


def test_the_prompt_says_there_is_no_plan_yet_on_the_first_turn() -> None:
    client = FakeClient(_answer_action_json())
    planner = MiaAgentPlanner(_settings(), client=client)

    planner.plan(question_tr="q", active_metadata=None, observations=(), step_index=1)

    context = json.loads(client.chat.completions.calls[0]["messages"][1]["content"])
    assert context["current_plan"] is None
    assert context["completed_step_ids"] == []
