from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from peanottsmor.config import Settings
from peanottsmor.contracts import ExecuteSelection, QuestionRequest
from peanottsmor.llm import MiaSelector, SelectorError, parse_selection
from peanottsmor.scripts.registry import build_registry


def _valid_selection_json() -> str:
    return json.dumps(
        {
            "selection": {
                "decision": "execute",
                "script_ref": {
                    "script_id": "analyze_housing_credit_rate",
                    "version": "1.0.0",
                },
                "arguments": {
                    "start_month": "2021-01",
                    "end_month": "2025-12",
                },
            }
        }
    )


class FakeCompletions:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        message = SimpleNamespace(content=_valid_selection_json(), tool_calls=None)
        return SimpleNamespace(choices=[SimpleNamespace(message=message)])


def test_parse_selection_requires_exact_object_envelope() -> None:
    decision = parse_selection(_valid_selection_json())
    assert isinstance(decision, ExecuteSelection)
    with pytest.raises(SelectorError) as invalid_json:
        parse_selection(f"```json\n{_valid_selection_json()}\n```")
    assert invalid_json.value.repairable_format is True
    with pytest.raises(SelectorError) as invalid_schema:
        parse_selection('{"selection":{"decision":"execute"}}')
    assert invalid_schema.value.repairable_format is False


def test_guided_json_mode_sends_vllm_schema_in_extra_body() -> None:
    completions = FakeCompletions()
    client = SimpleNamespace(chat=SimpleNamespace(completions=completions))
    settings = Settings(
        repo_root=Path.cwd(),
        mia_api_key="test-only",
        selection_mode="guided_json",
    )
    selector = MiaSelector(settings, client=client)
    outcome = selector.select(
        QuestionRequest(question_tr="2021-2025 konut kredisi ve faizini göster"),
        build_registry().descriptors(),
        None,
    )
    assert isinstance(outcome.decision, ExecuteSelection)
    assert "guided_json" in completions.calls[0]["extra_body"]
