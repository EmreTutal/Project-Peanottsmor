from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from peanottsmor.config import Settings
from peanottsmor.contracts import (
    ExecuteSelection,
    QuestionRequest,
    UnsupportedSelection,
)
from peanottsmor.llm import (
    CircuitBreaker,
    CircuitOpenError,
    SelectorError,
    TwoStageSelector,
    parse_tool_selection,
    tool_selection_output_schema,
)
from peanottsmor.scripts.registry import build_registry


def _valid_tool_selection_json(tool_name: str = "lakehouse") -> str:
    return json.dumps(
        {
            "tool_selection": {
                "decision": "select_tool",
                "tool_name": tool_name,
            }
        }
    )


def _valid_recipe_selection_json() -> str:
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


def test_parse_tool_selection_valid_cases() -> None:
    sel = parse_tool_selection(_valid_tool_selection_json("lakehouse"))
    assert sel.decision == "select_tool"
    assert sel.tool_name == "lakehouse"

    unsupp = parse_tool_selection(
        '{"tool_selection":{"decision":"unsupported","reason_code":"no_matching_script"}}'
    )
    assert unsupp.decision == "unsupported"
    assert unsupp.reason_code == "no_matching_script"

    # Also accept fallback "selection" key
    fallback = parse_tool_selection(
        '{"selection":{"decision":"select_tool","tool_name":"web_url"}}'
    )
    assert fallback.decision == "select_tool"
    assert fallback.tool_name == "web_url"


def test_parse_tool_selection_rejects_duplicates_and_invalid_schema() -> None:
    duplicated = (
        '{"tool_selection":{"decision":"select_tool","tool_name":"lakehouse"},'
        '"tool_selection":{"decision":"select_tool","tool_name":"web_url"}}'
    )
    with pytest.raises(SelectorError) as dup_err:
        parse_tool_selection(duplicated)
    assert dup_err.value.error_code == "selection_invalid"

    with pytest.raises(SelectorError) as malformed:
        parse_tool_selection("```json\n" + _valid_tool_selection_json() + "\n```")
    assert malformed.value.repairable_format is True

    with pytest.raises(SelectorError) as bad_schema:
        parse_tool_selection('{"tool_selection":{"decision":"select_tool"}}')
    assert bad_schema.value.repairable_format is False


def test_tool_selection_output_schema() -> None:
    schema = tool_selection_output_schema(
        has_active_context=True,
        available_tools=("lakehouse", "web_url"),
    )
    defs = schema["properties"]["tool_selection"]["$defs"]
    assert "missing_context" not in defs["UnsupportedToolSelection"]["properties"]["reason_code"]["enum"]
    assert defs["ToolSelection"]["properties"]["tool_name"]["enum"] == ["lakehouse", "web_url"]


class SequentialCompletions:
    def __init__(self, responses: list[str]) -> None:
        self.responses = list(responses)
        self.calls: list[dict] = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        content = self.responses.pop(0)
        message = SimpleNamespace(content=content, tool_calls=None)
        return SimpleNamespace(choices=[SimpleNamespace(message=message)])


def test_two_stage_selector_unsupported_early_exit() -> None:
    completions = SequentialCompletions(
        ['{"tool_selection":{"decision":"unsupported","reason_code":"no_matching_script"}}']
    )
    client = SimpleNamespace(chat=SimpleNamespace(completions=completions))
    settings = Settings(
        repo_root=Path.cwd(),
        mia_api_key="test-only",
        selection_mode="json_prompt",
        enable_format_repair=False,
    )
    selector = TwoStageSelector(settings, client=client)
    descriptors = build_registry().selectable()

    outcome = selector.select(
        QuestionRequest(question_tr="Yarın hava durumu nasıl olacak?"),
        descriptors,
        active_metadata=None,
    )
    assert isinstance(outcome.decision, UnsupportedSelection)
    assert outcome.decision.reason_code == "no_matching_script"
    assert outcome.model_calls == 1
    assert outcome.stage1_tool is None
    assert len(completions.calls) == 1


def test_two_stage_selector_success_routes_to_filtered_stage2() -> None:
    completions = SequentialCompletions(
        [
            _valid_tool_selection_json("lakehouse"),
            _valid_recipe_selection_json(),
        ]
    )
    client = SimpleNamespace(chat=SimpleNamespace(completions=completions))
    settings = Settings(
        repo_root=Path.cwd(),
        mia_api_key="test-only",
        selection_mode="json_prompt",
        enable_format_repair=False,
    )
    selector = TwoStageSelector(settings, client=client)
    descriptors = build_registry().selectable()

    outcome = selector.select(
        QuestionRequest(
            question_tr="2021 Ocak ile 2025 Aralık arasında konut kredisi faizini göster."
        ),
        descriptors,
        active_metadata=None,
    )
    assert isinstance(outcome.decision, ExecuteSelection)
    assert outcome.decision.script_ref.script_id == "analyze_housing_credit_rate"
    assert outcome.model_calls == 2
    assert outcome.stage1_tool == "lakehouse"
    assert len(completions.calls) == 2

    # Verify stage 2 prompt only contained lakehouse descriptors
    stage2_call = completions.calls[1]
    stage2_content = json.loads(stage2_call["messages"][1]["content"])
    stage2_recipes = stage2_content["recipes"]
    assert all(r["public_tool"] == "lakehouse" for r in stage2_recipes)
    assert len(stage2_recipes) == 15


def test_two_stage_selector_format_repair_on_stage1() -> None:
    raw_invalid = "```json\n" + _valid_tool_selection_json("lakehouse") + "\n```"
    repaired_valid = _valid_tool_selection_json("lakehouse")
    stage2_valid = _valid_recipe_selection_json()

    completions = SequentialCompletions([raw_invalid, repaired_valid, stage2_valid])
    client = SimpleNamespace(chat=SimpleNamespace(completions=completions))
    settings = Settings(
        repo_root=Path.cwd(),
        mia_api_key="test-only",
        selection_mode="json_prompt",
        enable_format_repair=True,
    )
    selector = TwoStageSelector(settings, client=client)
    descriptors = build_registry().selectable()

    outcome = selector.select(
        QuestionRequest(question_tr="Konut kredisi faizini ver."),
        descriptors,
        active_metadata=None,
    )
    assert isinstance(outcome.decision, ExecuteSelection)
    assert outcome.model_calls == 3  # 1 initial + 1 repair + 1 stage 2
    assert outcome.stage1_tool == "lakehouse"
    assert len(outcome.warnings_tr) == 1


def test_two_stage_selector_missing_context_validation() -> None:
    completions = SequentialCompletions(
        ['{"tool_selection":{"decision":"unsupported","reason_code":"missing_context"}}']
    )
    client = SimpleNamespace(chat=SimpleNamespace(completions=completions))
    settings = Settings(
        repo_root=Path.cwd(),
        mia_api_key="test-only",
        selection_mode="json_prompt",
        enable_format_repair=False,
    )
    selector = TwoStageSelector(settings, client=client)
    descriptors = build_registry().selectable()

    # Active metadata is provided, so missing_context is a contradiction
    with pytest.raises(SelectorError) as exc:
        selector.select(
            QuestionRequest(question_tr="Bu tabloyu reel hale getir."),
            descriptors,
            active_metadata={"columns": ["month_start"]},
        )
    assert exc.value.error_code == "selection_invalid"


def test_two_stage_selector_circuit_breaker() -> None:
    breaker = CircuitBreaker(failure_threshold=1, cooldown_seconds=3600.0)
    breaker.record_failure()

    client = SimpleNamespace(chat=SimpleNamespace(completions=SequentialCompletions([])))
    settings = Settings(
        repo_root=Path.cwd(),
        mia_api_key="test-only",
        selection_mode="json_prompt",
    )
    selector = TwoStageSelector(settings, client=client, circuit_breaker=breaker)
    descriptors = build_registry().selectable()

    with pytest.raises(SelectorError) as caught:
        selector.select(
            QuestionRequest(question_tr="Hava nasıl?"),
            descriptors,
            active_metadata=None,
        )
    assert caught.value.error_code == "selector_unavailable"


def test_build_default_selector_returns_mia_selector_by_default() -> None:
    from peanottsmor.llm import MiaSelector, build_default_selector

    settings = Settings(repo_root=Path.cwd(), mia_api_key="test-only")
    selector = build_default_selector(settings)
    assert isinstance(selector, MiaSelector)


def test_build_default_selector_returns_two_stage_when_configured() -> None:
    from peanottsmor.llm import build_default_selector

    settings = Settings(
        repo_root=Path.cwd(),
        mia_api_key="test-only",
        selector_kind="two_stage",
    )
    selector = build_default_selector(settings)
    assert isinstance(selector, TwoStageSelector)


def test_settings_selector_kind_validation(monkeypatch) -> None:
    from peanottsmor.config import SettingsError

    monkeypatch.setenv("MIA_SELECTOR_KIND", "two_stage")
    settings = Settings.from_env()
    assert settings.selector_kind == "two_stage"

    monkeypatch.setenv("MIA_SELECTOR_KIND", "unsupported_mode")
    with pytest.raises(SettingsError) as caught:
        Settings.from_env()
    assert "MIA_SELECTOR_KIND must be one of" in str(caught.value)
