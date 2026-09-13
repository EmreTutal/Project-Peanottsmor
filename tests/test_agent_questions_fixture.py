"""Structural checks for the canonical 20-question agent acceptance set."""

from __future__ import annotations

import json
from pathlib import Path


FIXTURE = Path(__file__).parent / "fixtures" / "agent_questions_v1.json"


def _suite() -> dict:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def test_question_suite_has_stable_identity_and_order() -> None:
    suite = _suite()
    cases = suite["cases"]

    assert suite["schema_version"] == "1.0"
    assert suite["suite_id"] == "agent_questions_v1"
    assert [case["id"] for case in cases] == [f"Q{i:02d}" for i in range(1, 21)]
    assert len({case["question_tr"] for case in cases}) == 20


def test_every_question_has_executable_acceptance_metadata() -> None:
    allowed_dispositions = {
        "answer",
        "answer_or_data_limitation",
        "data_limitation",
        "clarify",
    }

    for case in _suite()["cases"]:
        assert case["question_tr"].strip()
        assert case["expected_disposition"] in allowed_dispositions
        assert case["source_families"]
        assert case["tool_families"]
        assert case["required_outputs"]
        assert case["acceptance_focus"]


def test_housing_flow_is_a_three_turn_table_continuation() -> None:
    cases = {case["id"]: case for case in _suite()["cases"]}

    assert [cases[q]["conversation_id"] for q in ("Q01", "Q02", "Q03")] == [
        "housing_demo",
        "housing_demo",
        "housing_demo",
    ]
    assert [cases[q]["turn"] for q in ("Q01", "Q02", "Q03")] == [1, 2, 3]
    assert cases["Q02"]["depends_on"] == "Q01"
    assert cases["Q03"]["depends_on"] == "Q02"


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
