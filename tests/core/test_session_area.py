"""The per-conversation temporary data area (`catalog/session.py`)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from peanottsmor.catalog.session import (
    SESSION_MARKER,
    SESSIONS_RELATIVE,
    SessionError,
    active_session,
    clear_session,
    require_session,
    session_scope,
    sweep_expired_sessions,
)


def test_a_scope_is_active_only_inside_and_only_for_its_root(tmp_path: Path) -> None:
    other = tmp_path / "other"
    other.mkdir()
    assert active_session(tmp_path) is None
    with session_scope(tmp_path, "s_abc123") as scope:
        assert active_session(tmp_path) == scope
        assert active_session(other) is None
        assert (scope.root / SESSION_MARKER).is_file()
    assert active_session(tmp_path) is None


def test_require_session_refuses_without_one(tmp_path: Path) -> None:
    with pytest.raises(SessionError) as excinfo:
        require_session(tmp_path)
    assert excinfo.value.error_code == "session_required"


@pytest.mark.parametrize("bad", ["", "../etc", "S_UPPER", "s_a/b", "abc"])
def test_a_session_id_cannot_escape_the_sessions_directory(tmp_path: Path, bad: str) -> None:
    with pytest.raises(SessionError):
        with session_scope(tmp_path, bad):
            pass
    with pytest.raises(SessionError):
        clear_session(tmp_path, bad)


def test_expired_sessions_are_swept_and_fresh_or_kept_ones_stay(tmp_path: Path) -> None:
    for session_id in ("s_old_one", "s_fresh_one", "s_kept_one"):
        with session_scope(tmp_path, session_id):
            pass
    sessions = tmp_path / SESSIONS_RELATIVE
    for session_id in ("s_old_one", "s_kept_one"):
        marker = sessions / session_id / SESSION_MARKER
        payload = json.loads(marker.read_text(encoding="utf-8"))
        payload["last_used_at"] = 0.0
        marker.write_text(json.dumps(payload), encoding="utf-8")

    removed = sweep_expired_sessions(
        tmp_path, max_age_seconds=3600, keep=frozenset({"s_kept_one"})
    )

    assert removed == ("s_old_one",)
    assert (sessions / "s_fresh_one").is_dir()
    assert (sessions / "s_kept_one").is_dir()


def test_clearing_an_unknown_session_is_a_no_op(tmp_path: Path) -> None:
    assert clear_session(tmp_path, "s_never_made") is False
