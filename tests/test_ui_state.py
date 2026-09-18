from __future__ import annotations

from pathlib import Path

import pytest

from peanottsmor.contracts import (
    AnswerResponse,
    ArtifactRef,
    ExecutionStatus,
    ScriptRef,
)
from peanottsmor.ui.app import (
    CANONICAL_QUESTIONS_PATH,
    STATUS_MARKS,
    CanonicalQuestionsUnavailable,
    _canonical_questions,
    _clarification_command_id,
    _command_id,
    _published_versions,
    _question_button_label,
    _session_id,
    display_table_ref,
    should_update_active_table,
    verified_table_ref,
)


REPO_ROOT = Path(__file__).resolve().parents[1]
_SHA = "b" * 64


def _answer(*, status: ExecutionStatus, kinds: tuple[str, ...], script: str | None = None) -> AnswerResponse:
    artifacts = [
        ArtifactRef(
            artifact_id="art_1",
            version=1,
            kind=kind,  # type: ignore[arg-type]
            relative_path=f"data/artifacts/art_1/v0001/{kind}.bin",
            media_type="application/octet-stream",
            sha256=_SHA,
        )
        for kind in kinds
    ]
    return AnswerResponse(
        run_id="run_ui",
        status=status,
        selected_script=(
            ScriptRef(script_id=script, version="1.0.0") if script else None
        ),
        answer_tr="sonuç metni burada",
        artifacts=artifacts,
        error_code=None if status is ExecutionStatus.OK else "data_limitation_stock_flow",
    )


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


def test_only_verified_ok_table_updates_active_table() -> None:
    ok_table = _answer(status=ExecutionStatus.OK, kinds=("table", "evidence"))
    assert should_update_active_table(ok_table)
    assert verified_table_ref(ok_table) is not None
    assert verified_table_ref(ok_table).kind == "table"

    limitation_table = _answer(
        status=ExecutionStatus.INCONCLUSIVE,
        kinds=("table", "evidence"),
        script="extract_bddk_monthly_web",
    )
    assert not should_update_active_table(limitation_table)
    assert display_table_ref(limitation_table) is not None


def test_document_artifact_does_not_become_active_table() -> None:
    document_only = _answer(status=ExecutionStatus.OK, kinds=("document", "evidence"))
    assert verified_table_ref(document_only) is None
    assert not should_update_active_table(document_only)
    assert display_table_ref(document_only) is None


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
    by_id = {question["id"]: question["status"] for question in questions}
    assert by_id["Q17"] == "guardrail"
    assert by_id["Q18"] == "supported"
    assert by_id["Q19"] == "supported"
    assert by_id["Q20"] == "guardrail"
    assert "destekleniyor denmez" in STATUS_MARKS["blocked"][1]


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


def test_published_versions_are_read_off_the_store(tmp_path) -> None:
    artifacts = tmp_path / "data" / "artifacts" / "artifact_x"
    for name in ("v0001", "v0003", "v0002"):
        (artifacts / name).mkdir(parents=True)
    # Not a version directory, and not a directory at all.
    (artifacts / "notes").mkdir()
    (artifacts / "v0004").write_text("", encoding="utf-8")

    assert _published_versions(tmp_path, "artifact_x") == (1, 2, 3)


def test_published_versions_of_an_unknown_table_are_empty(tmp_path) -> None:
    assert _published_versions(tmp_path, "artifact_missing") == ()
