from __future__ import annotations

from pathlib import Path

import pytest

from peanottsmor.ui.app import (
    CANONICAL_QUESTIONS_PATH,
    STATUS_MARKS,
    CanonicalQuestionsUnavailable,
    _canonical_questions,
    _clarification_command_id,
    _command_id,
    _question_button_label,
    _session_id,
)

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_session_id_is_created_once_and_reused() -> None:
    state: dict[str, object] = {}

    first = _session_id(state)
    second = _session_id(state)

    assert first.startswith("session_")
    assert second == first


def test_command_id_is_stable_for_the_same_session_question_and_artifact() -> None:
    active = {"artifact_id": "artifact_1", "version": 1}

    first = _command_id("  soru  ", active, "session_1")
    second = _command_id("soru", active, "session_1")

    assert first == second
    assert first.startswith("cmd_")
    assert first != _command_id("soru", active, "session_2")


def test_clarification_command_binds_choice_and_revision() -> None:
    first = _clarification_command_id("clarify_1", "bist100", "session_1", 1)
    assert first == _clarification_command_id("clarify_1", "bist100", "session_1", 1)
    assert first != _clarification_command_id("clarify_1", "xtumy", "session_1", 1)
    assert first != _clarification_command_id("clarify_1", "bist100", "session_1", 2)


def test_canonical_questions_pair_every_case_with_its_recorded_status() -> None:
    as_of, questions = _canonical_questions(REPO_ROOT)

    assert as_of
    assert [question["id"] for question in questions] == [
        f"Q{index:02d}" for index in range(1, 22)
    ]
    # An unmarked question means the two records drifted apart, which the panel
    # shows rather than hides -- but it must not happen on a committed tree.
    assert all(question["status"] in STATUS_MARKS for question in questions)
    assert questions[1]["depends_on"] == "Q01"


def test_question_button_shows_question_before_parenthesized_concept() -> None:
    label = _question_button_label(
        {
            "id": "Q01",
            "status": "supported",
            "question_tr": "Konut kredilerini aylık göster.",
            "title": "Konut kredisi ana tablosu",
        }
    )

    assert label == (
        "✅ Q01 — Konut kredilerini aylık göster. "
        "(Konut kredisi ana tablosu)"
    )


def test_canonical_questions_names_the_file_it_could_not_read(tmp_path) -> None:
    with pytest.raises(CanonicalQuestionsUnavailable) as failure:
        _canonical_questions(tmp_path)

    assert CANONICAL_QUESTIONS_PATH.name in str(failure.value)
