"""Faz 5 deterministic candidate narrowing and sealed-fixture coverage."""

from __future__ import annotations

import json
from pathlib import Path

from peanottsmor.contracts import ExecuteSelection, QuestionRequest, ScriptRef
from peanottsmor.llm import SelectorOutcome
from peanottsmor.llm.routing import narrow_routing_candidates
from peanottsmor.orchestration.execution import run_selection
from peanottsmor.scripts.registry import build_registry


ROOT = Path(__file__).resolve().parents[1]
POSITIVE = ROOT / "tests" / "fixtures" / "mia_selector_variants.json"
NEGATIVE = ROOT / "tests" / "fixtures" / "mia_selector_negative_variants.json"


def _cases(path: Path) -> list[dict[str, object]]:
    return json.loads(path.read_text(encoding="utf-8"))["cases"]


def _route(case: dict[str, object]):
    descriptors = build_registry().selectable()
    return narrow_routing_candidates(
        QuestionRequest(question_tr=str(case["question_tr"])),
        descriptors,
        {} if case.get("active") else None,
    )


def test_every_selectable_entry_has_complete_routing_metadata() -> None:
    for spec in build_registry().selectable():
        assert spec.public_tool is not None, spec.script_ref
        assert spec.domain in {"core", "finance"}, spec.script_ref
        assert spec.capability_categories, spec.script_ref
        assert spec.requires_active_artifact is (
            spec.input_kind in {"active_artifact", "active_external_source"}
        ), spec.script_ref


def test_narrowing_never_removes_the_expected_positive_route() -> None:
    for case in _cases(POSITIVE):
        routed = _route(case)
        ids = {item.script_ref.script_id for item in routed.descriptors}
        expected = case.get("expected_script_id") or {
            "Q01": "analyze_housing_credit_rate",
            "Q02": "deflate_housing_credit",
        }[case["family"]]
        assert expected in ids, (case["id"], routed)
        assert routed.descriptors
        assert len(routed.descriptors) <= routed.original_count


def test_missing_context_cases_keep_an_active_recipe_for_the_model_to_name() -> None:
    for case in _cases(NEGATIVE):
        if case.get("expected_reason_code") != "missing_context":
            continue
        routed = _route(case)
        assert routed.descriptors, case["id"]
        assert any(item.requires_active_artifact for item in routed.descriptors), case["id"]


def test_missing_context_and_cross_kind_tool_near_misses_keep_the_full_menu() -> None:
    descriptors = build_registry().selectable()
    cases = {case["id"]: case for case in _cases(NEGATIVE)}

    for case_id in ("N19", "N54", "N55"):
        routed = _route(cases[case_id])
        assert routed.descriptors == descriptors, case_id
        assert routed.applied_filters == (), case_id


def test_sealed_fixture_is_materially_narrowed_without_empty_fallbacks() -> None:
    routed = [_route(case) for case in (*_cases(POSITIVE), *_cases(NEGATIVE))]

    assert sum(item.removed_count > 0 for item in routed) == 75
    assert sum(item.removed_count for item in routed) == 1_385
    assert not any(item.fell_back for item in routed)


def test_explicit_continuation_and_tool_intent_compose() -> None:
    routed = narrow_routing_candidates(
        QuestionRequest(
            question_tr="Bu aktif tablodaki sıra dışı ayları işaretle."
        ),
        build_registry().selectable(),
        {"columns": ["period", "value"]},
    )

    assert [item.script_ref.script_id for item in routed.descriptors] == ["anomaly"]
    assert routed.applied_filters == (
        "input_kind:active_artifact",
        "public_tool:anomaly",
    )


def test_ambiguous_tool_hints_fail_open_to_the_full_menu() -> None:
    descriptors = build_registry().selectable()
    routed = narrow_routing_candidates(
        QuestionRequest(
            question_tr="PDF içindeki seride kırılma noktalarını incele."
        ),
        descriptors,
        None,
    )

    assert routed.descriptors == descriptors
    assert routed.applied_filters == ()
    assert routed.fell_back is False


def test_question_without_a_high_confidence_hint_keeps_the_full_menu() -> None:
    descriptors = build_registry().selectable()
    routed = narrow_routing_candidates(
        QuestionRequest(
            question_tr="2021-2025 döneminde konut kredisi ve faizini göster."
        ),
        descriptors,
        None,
    )

    assert routed.descriptors == descriptors
    assert routed.applied_filters == ()


def test_runtime_keeps_the_full_menu_until_the_live_gate_passes() -> None:
    class RecordingSelector:
        descriptors = ()

        def select(self, request, descriptors, active_metadata):
            self.descriptors = descriptors
            return SelectorOutcome(
                ExecuteSelection(
                    decision="execute",
                    script_ref=ScriptRef(script_id="change_point", version="1.0.0"),
                    arguments={"column": "housing_loans_total_try_million"},
                )
            )

    selector = RecordingSelector()
    outcome = run_selection(
        QuestionRequest(
            question_tr="Konut kredisi serisinde kırılma noktalarını bul."
        ),
        selector=selector,
        registry=build_registry(),
        active=None,
    )

    assert outcome.decision.script_ref.script_id == "change_point"
    assert selector.descriptors == build_registry().selectable()
