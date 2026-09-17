"""Structural checks for the canonical agent acceptance set.

The suite is now scoped as well as enumerated. Twenty questions were written
before we knew which series and components would exist; four are locked as the
v1 deliverable, one is held at a gate, and the rest are marked out of scope with
the reason kept beside them. These tests keep that record honest: a question
cannot be silently promoted, demoted, or left without a reason.
"""

from __future__ import annotations

import json
from pathlib import Path


FIXTURE = Path(__file__).parent / "fixtures" / "agent_questions_v1.json"

SCOPES = {"locked_v1", "gated_v1", "out_of_scope_v1"}


def _suite() -> dict:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def _cases() -> dict[str, dict]:
    return {case["id"]: case for case in _suite()["cases"]}


def test_question_suite_has_stable_identity_and_order() -> None:
    suite = _suite()
    cases = suite["cases"]

    assert suite["schema_version"] == "1.1"
    assert suite["suite_id"] == "agent_questions_v1"
    assert [case["id"] for case in cases] == [f"Q{i:02d}" for i in range(1, 22)]
    assert len({case["question_tr"] for case in cases}) == len(cases)


def test_every_question_has_executable_acceptance_metadata() -> None:
    allowed_dispositions = {
        "answer",
        "answer_or_data_limitation",
        "data_limitation",
        "clarify",
        # Q20 clarifies and then stops: asking is only half of the behaviour.
        "clarify_then_data_limitation",
    }

    for case in _suite()["cases"]:
        assert case["question_tr"].strip()
        assert case["expected_disposition"] in allowed_dispositions
        assert case["source_families"]
        assert case["tool_families"]
        assert case["required_outputs"]
        assert case["acceptance_focus"]


def test_every_question_declares_a_scope() -> None:
    for case in _suite()["cases"]:
        assert case["scope"] in SCOPES, case["id"]


def test_the_lock_and_the_cases_cannot_drift_apart() -> None:
    suite = _suite()
    lock = suite["scope_lock"]
    by_scope: dict[str, list[str]] = {scope: [] for scope in SCOPES}
    for case in suite["cases"]:
        by_scope[case["scope"]].append(case["id"])

    assert by_scope["locked_v1"] == lock["locked_ids"]
    assert by_scope["gated_v1"] == lock["gated_ids"]
    assert lock["locked_on"]
    assert lock["rationale"].strip()
    assert lock["gate_note"].strip()


def test_an_excluded_question_says_why_and_an_included_one_does_not() -> None:
    for case in _suite()["cases"]:
        if case["scope"] == "out_of_scope_v1":
            # The reason is the point: it tells a reader what would have to
            # exist for the question to come back.
            assert case["out_of_scope_reason"].strip(), case["id"]
        else:
            assert "out_of_scope_reason" not in case, case["id"]


def test_the_locked_set_is_the_four_capabilities_we_ship() -> None:
    cases = _cases()
    locked = _suite()["scope_lock"]["locked_ids"]

    assert locked == ["Q01", "Q02", "Q20", "Q21"]
    assert cases["Q01"]["expected_disposition"] == "answer"
    assert cases["Q02"]["expected_disposition"] == "answer"
    assert cases["Q21"]["expected_disposition"] == "answer"
    # The one locked question whose correct answer is a refusal.
    assert cases["Q20"]["expected_disposition"] == "clarify_then_data_limitation"
    assert "clarification" in cases["Q20"]["required_outputs"]


def test_w2_activation_is_explicit_and_does_not_rewrite_the_historical_lock() -> None:
    cases = _cases()
    activated = [
        case["id"]
        for case in cases.values()
        if case.get("activation_status") == "supported_w2"
    ]

    assert activated == ["Q05", "Q13", "Q14", "Q15"]
    assert cases["Q05"]["scope"] == "out_of_scope_v1"
    assert cases["Q05"]["activation_decision"] == "D2-D029"
    assert cases["Q05"]["activation_note"].strip()
    assert cases["Q13"]["scope"] == "out_of_scope_v1"
    assert cases["Q13"]["activation_decision"] == "D2-D037"
    assert cases["Q13"]["activation_note"].strip()
    assert cases["Q14"]["scope"] == "out_of_scope_v1"
    assert cases["Q14"]["activation_decision"] == "D2-D049"
    assert cases["Q14"]["activation_note"].strip()
    assert cases["Q15"]["scope"] == "out_of_scope_v1"
    assert cases["Q15"]["activation_decision"] == "D2-D063"
    assert cases["Q15"]["activation_note"].strip()


def test_housing_flow_is_a_table_continuation() -> None:
    cases = _cases()

    assert [cases[q]["conversation_id"] for q in ("Q01", "Q02", "Q03", "Q21")] == [
        "housing_demo"
    ] * 4
    assert [cases[q]["turn"] for q in ("Q01", "Q02", "Q03")] == [1, 2, 3]
    assert cases["Q02"]["depends_on"] == "Q01"
    assert cases["Q03"]["depends_on"] == "Q02"


def test_the_locked_continuation_does_not_depend_on_the_gated_one() -> None:
    # Q03 may be cut at its gate. Q21 must still have a table to extend, so it
    # hangs off Q02 rather than off Q03.
    cases = _cases()
    assert cases["Q21"]["depends_on"] == "Q02"
    assert cases["Q03"]["scope"] == "gated_v1"
    assert cases["Q21"]["scope"] == "locked_v1"


def test_the_locked_continuation_uses_series_we_already_hold() -> None:
    # Housing sales were ingested and validated but no question consumed them.
    # Q21 is cheap precisely because its data work is already done.
    case = _cases()["Q21"]
    question = case["question_tr"].lower()
    assert "ipotekli" in question
    assert "konut satış" in question
    assert case["source_families"] == ["evds"]


def test_suite_covers_slide_tool_surface_and_url_formats() -> None:
    cases = _suite()["cases"]
    tools = {tool for case in cases for tool in case["tool_families"]}
    sources = {source for case in cases for source in case["source_families"]}

    assert {
        "lakehouse",
        "web_search",
        "web_url_agent",
        "anomaly",
        "causality",
        "change_detection",
    } <= tools
    assert {
        "web_url_excel",
        "web_url_pdf",
        "web_url_image",
        "web_url_text_or_table",
    } <= sources
