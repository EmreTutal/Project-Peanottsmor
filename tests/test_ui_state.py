from __future__ import annotations

from peanottsmor.ui.app import _command_id, _session_id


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
