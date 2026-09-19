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

from peanottsmor.agent.contracts import AnswerAgentAction, ToolAgentAction
from peanottsmor.agent.planner import MiaAgentPlanner
from peanottsmor.config import Settings

ROOT = Path(__file__).resolve().parents[1]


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


def test_plan_returns_a_tool_action_with_its_arguments_intact() -> None:
    payload = {
        "action": {
            "action": "lakehouse",
            "thought_tr": "t",
            "goal_tr": "g",
            "arguments": {"series_ids": ["x"], "start_month": "2021-01", "end_month": "2021-02"},
        }
    }
    client = FakeClient(json.dumps(payload))
    planner = MiaAgentPlanner(_settings(), client=client)

    action = planner.plan(question_tr="q", active_metadata=None, observations=(), step_index=1)

    assert isinstance(action, ToolAgentAction)
    assert action.action == "lakehouse"
    assert action.arguments["series_ids"] == ["x"]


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
        '"action": "lakehouse",\n  "arguments": {\n    "series_ids": [\n      '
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
    assert action.arguments["series_ids"] == [
        "bddk.nonperforming_loans.month_end", "bddk.total_credit.month_end",
    ]
    assert action.arguments["start_month"] == "2021-01"
    assert action.arguments["end_month"] == "2024-12"


def test_plan_prompt_carries_the_series_catalogue_and_active_table() -> None:
    client = FakeClient(_answer_action_json())
    catalogue = ({"id": "evds.housing_loan_rate", "ad": "Konut kredisi faizi", "birim": "percent", "kapsam": "2021-01..2026-06"},)
    planner = MiaAgentPlanner(_settings(), client=client, series_catalogue=catalogue)

    planner.plan(
        question_tr="soru", active_metadata={"columns": ["period", "x"]}, observations=(), step_index=1
    )

    sent = client.chat.completions.calls[0]["messages"][1]["content"]
    context = json.loads(sent)
    assert context["series_catalogue"] == list(catalogue)
    assert context["active_table"] == {"columns": ["period", "x"]}
