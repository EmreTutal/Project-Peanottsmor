"""The temporary, per-conversation data area Goal.md §3 asks for.

External data (a web page, a URL's table, an uploaded document) is never
written into the core lakehouse. It lands in `runtime/sessions/<session_id>/`:
its own Bronze/Silver files, its own artifacts and its own small catalog
bundle. While a session is active the catalog, binding and dataset loaders
read that bundle *on top of* the core one, so a follow-up question in the same
conversation can join a web series with a BDDK series. Another conversation
never sees it, and clearing the session deletes it.

The active session is a `ContextVar`: Streamlit runs each browser session's
script in its own thread, so two users of one server process never share it.
A tool that runs in a spawned worker receives the session explicitly and
re-enters it (`agent/executor.py`).
"""

from __future__ import annotations

import json
import re
import shutil
import time
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path

SESSIONS_RELATIVE = Path("runtime") / "sessions"
SESSION_MARKER = "session.json"
#: Sessions untouched for longer than this are removed by `sweep_expired_sessions`.
DEFAULT_SESSION_TTL_SECONDS = 12 * 60 * 60

_SESSION_ID = re.compile(r"^[a-z0-9][a-z0-9_]{5,79}$")


class SessionError(RuntimeError):
    def __init__(self, error_code: str, message: str) -> None:
        super().__init__(message)
        self.error_code = error_code


@dataclass(frozen=True)
class SessionScope:
    """Where one conversation's temporary data lives."""

    repo_root: Path
    session_id: str

    @property
    def relative(self) -> Path:
        return SESSIONS_RELATIVE / self.session_id

    @property
    def root(self) -> Path:
        return self.repo_root / self.relative

    @property
    def catalog_relative(self) -> Path:
        """The session's catalog bundle root, in the acquired-bundle layout."""

        return self.relative / "catalog"

    @property
    def data_root(self) -> Path:
        """Bronze/Silver of external data, mirroring the core `data/` layout."""

        return self.root / "data"

    @property
    def artifact_root(self) -> Path:
        return self.root / "artifacts"


_ACTIVE: ContextVar[SessionScope | None] = ContextVar("peanottsmor_session", default=None)


def validate_session_id(session_id: str) -> str:
    if not _SESSION_ID.fullmatch(session_id):
        raise SessionError("invalid_session_id", f"Geçersiz oturum kimliği: {session_id!r}")
    return session_id


def new_session_id() -> str:
    import uuid

    return f"s_{uuid.uuid4().hex}"


def _touch(scope: SessionScope) -> None:
    scope.root.mkdir(parents=True, exist_ok=True)
    marker = scope.root / SESSION_MARKER
    now = time.time()
    if marker.is_file():
        try:
            payload = json.loads(marker.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError):
            payload = {}
    else:
        payload = {"session_id": scope.session_id, "created_at": now}
    payload["last_used_at"] = now
    marker.write_text(json.dumps(payload, sort_keys=True) + "\n", encoding="utf-8")


@contextmanager
def session_scope(repo_root: Path, session_id: str) -> Iterator[SessionScope]:
    """Make `session_id` the active session for everything run inside."""

    scope = SessionScope(repo_root.resolve(), validate_session_id(session_id))
    _touch(scope)
    token = _ACTIVE.set(scope)
    try:
        yield scope
    finally:
        _ACTIVE.reset(token)


def active_session(repo_root: Path | None = None) -> SessionScope | None:
    """The active session, only when it belongs to `repo_root` (if given).

    A loader called for a different root (a test fixture, the health-domain
    catalog) must not pick up a session opened for the product repository.
    """

    scope = _ACTIVE.get()
    if scope is None:
        return None
    if repo_root is not None and scope.repo_root != repo_root.resolve():
        return None
    return scope


def require_session(repo_root: Path) -> SessionScope:
    scope = active_session(repo_root)
    if scope is None:
        raise SessionError(
            "session_required",
            "Dış veri yalnız etkin bir oturumun geçici alanına alınabilir; oturum yok",
        )
    return scope


def clear_session(repo_root: Path, session_id: str) -> bool:
    """Delete one session's whole area. True when something was removed."""

    scope = SessionScope(repo_root.resolve(), validate_session_id(session_id))
    sessions = (scope.repo_root / SESSIONS_RELATIVE).resolve()
    target = scope.root.resolve()
    if target.parent != sessions or not target.is_dir():
        return False
    shutil.rmtree(target)
    _clear_loader_caches()
    return True


def sweep_expired_sessions(
    repo_root: Path,
    *,
    max_age_seconds: float = DEFAULT_SESSION_TTL_SECONDS,
    now: float | None = None,
    keep: frozenset[str] = frozenset(),
) -> tuple[str, ...]:
    """Remove sessions nobody used for `max_age_seconds`; return their ids.

    Streamlit gives no reliable "session ended" event, so expiry is how an
    abandoned browser tab's data is eventually cleaned up.
    """

    sessions = repo_root.resolve() / SESSIONS_RELATIVE
    if not sessions.is_dir():
        return ()
    now = time.time() if now is None else now
    removed: list[str] = []
    for directory in sorted(sessions.iterdir()):
        if not directory.is_dir() or directory.name in keep:
            continue
        if not _SESSION_ID.fullmatch(directory.name):
            continue
        marker = directory / SESSION_MARKER
        try:
            last_used = float(json.loads(marker.read_text(encoding="utf-8"))["last_used_at"])
        except (OSError, UnicodeError, json.JSONDecodeError, KeyError, TypeError, ValueError):
            last_used = directory.stat().st_mtime
        if now - last_used > max_age_seconds:
            shutil.rmtree(directory)
            removed.append(directory.name)
    if removed:
        _clear_loader_caches()
    return tuple(removed)


def _clear_loader_caches() -> None:
    from ..lakehouse.binding import load_bindings
    from ..lakehouse.datasets import load_datasets
    from .loader import load_catalog

    load_catalog.cache_clear()
    load_bindings.cache_clear()
    load_datasets.cache_clear()
