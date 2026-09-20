"""Phase 0 consistency checks for the single current capability matrix."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
MATRIX = ROOT / "config" / "capabilities.v1.json"
FIXTURE = ROOT / "tests" / "fixtures" / "agent_questions_v1.json"


def _matrix() -> dict:
    return json.loads(MATRIX.read_text(encoding="utf-8"))


def test_matrix_covers_the_canonical_q01_q21_set_once_and_in_order() -> None:
    matrix_ids = [question["id"] for question in _matrix()["questions"]]
    fixture_ids = [
        question["id"]
        for question in json.loads(FIXTURE.read_text(encoding="utf-8"))["cases"]
    ]

    assert matrix_ids == fixture_ids == [f"Q{index:02d}" for index in range(1, 22)]


def test_matrix_summary_is_derived_from_question_statuses() -> None:
    matrix = _matrix()
    counts = Counter(question["status"] for question in matrix["questions"])

    assert set(counts) <= set(matrix["status_definitions"])
    assert counts == {
        "supported": 2,
        "guardrail": 1,
        "blocked": 18,
    }
    assert matrix["summary"] == {
        "question_count": 21,
        "supported": 2,
        "guardrail": 1,
        "blocked": 18,
        "unsupported": 0,
        "active_behavior_count": 3,
        "full_q01_q21_release": False,
    }


def test_only_verified_product_behaviors_are_active() -> None:
    matrix = _matrix()
    by_status: dict[str, list[str]] = {}
    for question in matrix["questions"]:
        by_status.setdefault(question["status"], []).append(question["id"])

        if question["status"] in {"supported", "guardrail"}:
            assert question["evidence_refs"]
            for evidence_ref in question["evidence_refs"]:
                assert (ROOT / evidence_ref).is_file(), (question["id"], evidence_ref)
        if question["status"] == "blocked":
            assert question["blockers"], question["id"]

    # Q05/Q13/Q14/Q15/Q21 were supported by hard-coded per-question recipes.
    # Those are gone, so the matrix no longer claims them: what remains is what
    # agent-level tests actually demonstrate through the generic tool chain.
    assert by_status["supported"] == ["Q01", "Q02"]
    assert by_status["guardrail"] == ["Q20"]


def test_matrix_pins_the_phase_zero_repository_baseline() -> None:
    assert _matrix()["baseline"] == {
        "branch": "main",
        "commit": "8082a7d",
        "design_version": "1.7",
        "design_status": "locked",
    }
