from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from peanottsmor.config import Settings
from peanottsmor.contracts import ExecuteSelection, QuestionRequest
from peanottsmor.llm import (
    CircuitBreaker,
    MiaSelector,
    SelectorError,
    parse_selection,
    selection_output_schema,
)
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


def test_parse_selection_rejects_duplicate_json_keys() -> None:
    """`json.loads` silently keeps the last value for a repeated key -- a
    prompt-injected or malformed provider response could put a benign
    `"selection"` first and a malicious one second (or vice versa) and the
    plain parser would never notice. `GUVENLIK_GUARDRAIL_PLANI.md` section 5
    explicitly requires duplicate root keys to be rejected, not silently
    resolved.
    """

    duplicated = (
        '{"selection":{"decision":"execute","script_ref":'
        '{"script_id":"analyze_housing_credit_rate","version":"1.0.0"},'
        '"arguments":{}},'
        '"selection":{"decision":"execute","script_ref":'
        '{"script_id":"analyze_housing_credit_rate","version":"1.0.0"},'
        '"arguments":{"start_month":"2021-01","end_month":"2025-12"}}}'
    )
    with pytest.raises(SelectorError) as caught:
        parse_selection(duplicated)
    assert caught.value.error_code == "selection_invalid"


def test_tools_mode_rejects_more_than_one_call_instead_of_taking_the_first() -> None:
    """Silently accepting `calls[0]` when the provider returns several tool
    calls is exactly the "take the first and continue" anti-pattern
    `GUVENLIK_GUARDRAIL_PLANI.md` section 5 forbids -- a second, unvalidated
    call could carry different arguments than the one actually inspected.
    """

    first = SimpleNamespace(function=SimpleNamespace(arguments=_valid_selection_json()))
    second = SimpleNamespace(function=SimpleNamespace(arguments=_valid_selection_json()))

    class MultiCallCompletions:
        def create(self, **kwargs):
            message = SimpleNamespace(content=None, tool_calls=[first, second])
            return SimpleNamespace(choices=[SimpleNamespace(message=message)])

    client = SimpleNamespace(chat=SimpleNamespace(completions=MultiCallCompletions()))
    settings = Settings(
        repo_root=Path.cwd(),
        mia_api_key="test-only",
        selection_mode="tools",
    )
    selector = MiaSelector(settings, client=client)
    with pytest.raises(SelectorError) as caught:
        selector.select(
            QuestionRequest(question_tr="2021-2025 konut kredisi ve faizini göster"),
            build_registry().descriptors(),
            None,
        )
    assert caught.value.error_code == "selection_invalid"


def test_repeated_transient_failures_open_the_circuit_breaker() -> None:
    """GUVENLIK_GUARDRAIL_PLANI.md section 8: after enough transient provider
    failures, further calls must be refused locally instead of hitting the
    provider again -- verified here by counting how many times `.create()`
    actually ran.
    """

    class FailingCompletions:
        def __init__(self) -> None:
            self.call_count = 0

        def create(self, **kwargs):
            self.call_count += 1
            raise ConnectionError("provider unreachable")

    completions = FailingCompletions()
    client = SimpleNamespace(chat=SimpleNamespace(completions=completions))
    settings = Settings(
        repo_root=Path.cwd(), mia_api_key="test-only", selection_mode="json_prompt"
    )
    breaker = CircuitBreaker(failure_threshold=3, window_seconds=60.0, cooldown_seconds=30.0)
    selector = MiaSelector(settings, client=client, circuit_breaker=breaker)
    request = QuestionRequest(question_tr="2021-2025 konut kredisi ve faizini göster")
    descriptors = build_registry().descriptors()

    for _ in range(3):
        with pytest.raises(SelectorError) as caught:
            selector.select(request, descriptors, None)
        assert caught.value.error_code == "selector_unavailable"
    assert completions.call_count == 3

    # The breaker should now be open: a further call must not reach the
    # provider at all.
    with pytest.raises(SelectorError) as caught:
        selector.select(request, descriptors, None)
    assert caught.value.error_code == "selector_unavailable"
    assert completions.call_count == 3, "breaker did not short-circuit the provider call"


def test_content_rejections_do_not_open_the_circuit_breaker() -> None:
    """A provider that responds every time, just with an invalid selection
    (e.g. more than one tool call), is reachable -- repeated content
    rejections must not trip the breaker the way real outages do.
    """

    first = SimpleNamespace(function=SimpleNamespace(arguments=_valid_selection_json()))
    second = SimpleNamespace(function=SimpleNamespace(arguments=_valid_selection_json()))

    class MultiCallCompletions:
        def __init__(self) -> None:
            self.call_count = 0

        def create(self, **kwargs):
            self.call_count += 1
            message = SimpleNamespace(content=None, tool_calls=[first, second])
            return SimpleNamespace(choices=[SimpleNamespace(message=message)])

    completions = MultiCallCompletions()
    client = SimpleNamespace(chat=SimpleNamespace(completions=completions))
    settings = Settings(repo_root=Path.cwd(), mia_api_key="test-only", selection_mode="tools")
    breaker = CircuitBreaker(failure_threshold=3, window_seconds=60.0, cooldown_seconds=30.0)
    selector = MiaSelector(settings, client=client, circuit_breaker=breaker)
    request = QuestionRequest(question_tr="2021-2025 konut kredisi ve faizini göster")
    descriptors = build_registry().descriptors()

    for _ in range(5):
        with pytest.raises(SelectorError) as caught:
            selector.select(request, descriptors, None)
        assert caught.value.error_code == "selection_invalid"
    assert completions.call_count == 5, "breaker must not short-circuit content rejections"


def test_active_context_removes_the_impossible_missing_context_reason() -> None:
    default = selection_output_schema()
    active = selection_output_schema(has_active_context=True)

    def reasons(schema):
        return schema["properties"]["selection"]["$defs"][
            "UnsupportedSelection"
        ]["properties"]["reason_code"]["enum"]

    assert "missing_context" in reasons(default)
    assert "missing_context" not in reasons(active)


def test_provider_cannot_report_missing_context_when_metadata_was_supplied() -> None:
    decision = parse_selection(
        '{"selection":{"decision":"unsupported","reason_code":"missing_context"}}'
    )
    with pytest.raises(SelectorError) as caught:
        MiaSelector._validate_context_decision(decision, True)
    assert caught.value.error_code == "selection_invalid"


def test_descriptors_state_q15s_closed_scope_and_q21s_exact_intent() -> None:
    by_id = {item.script_ref.script_id: item for item in build_registry().descriptors()}
    q15 = by_id["analyze_province_sector_concentration"].description_tr.casefold()
    q21 = by_id["append_mortgaged_sales_share"].description_tr.casefold()
    assert "yalnızca turizm" in q15
    assert "dahil başka bir sektör" in q15
    assert "doğrudan ve tam eşleşmedir" in q21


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


def test_selection_request_disables_qwen_thinking() -> None:
    """MIA bills Qwen3 reasoning tokens against max_tokens and starves the answer."""

    completions = FakeCompletions()
    client = SimpleNamespace(chat=SimpleNamespace(completions=completions))
    settings = Settings(
        repo_root=Path.cwd(),
        mia_api_key="test-only",
        selection_mode="json_prompt",
    )
    selector = MiaSelector(settings, client=client)
    selector.select(
        QuestionRequest(question_tr="2021-2025 konut kredisi ve faizini göster"),
        build_registry().descriptors(),
        None,
    )
    thinking = completions.calls[0]["extra_body"]["chat_template_kwargs"]
    assert thinking == {"enable_thinking": False}


def test_guided_json_mode_keeps_thinking_disabled() -> None:
    completions = FakeCompletions()
    client = SimpleNamespace(chat=SimpleNamespace(completions=completions))
    settings = Settings(
        repo_root=Path.cwd(),
        mia_api_key="test-only",
        selection_mode="guided_json",
    )
    MiaSelector(settings, client=client).select(
        QuestionRequest(question_tr="2021-2025 konut kredisi ve faizini göster"),
        build_registry().descriptors(),
        None,
    )
    extra_body = completions.calls[0]["extra_body"]
    assert extra_body["chat_template_kwargs"] == {"enable_thinking": False}
    assert "guided_json" in extra_body


def test_default_selection_mode_is_the_only_served_mode() -> None:
    """json_schema and tool calling returned nothing from MIA on 2026-09-13."""

    assert Settings(repo_root=Path.cwd(), mia_api_key=None).selection_mode == "json_prompt"
