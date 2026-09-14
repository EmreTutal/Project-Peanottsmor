"""Small domain state beside the LangGraph checkpoint.

`SqliteSaver` records how a run moved through the graph. It deliberately knows
nothing about the product: which table a session is holding, whether the user
already submitted this click, or whether the browser tab that sent a command was
looking at a stale screen. Those are domain facts, so they live in two small
tables of our own inside the same database file.

Two guarantees are the reason this module exists at all:

* **A command runs once.** `command_id` is the primary key. A resubmitted
  command is recognised and replayed, not executed a second time.
* **A stale screen cannot write.** Every session carries a revision. A command
  that declares an expected revision is refused when the session has moved on.

Neither is provided by having a checkpointer, which is why the plan calls for
them explicitly. The store keeps no table rows and no user text: sessions point
at artifacts, commands record a payload hash.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


CommandStatus = Literal["reserved", "applied", "failed"]

#: Windows holds file locks longer than POSIX and this database is shared with
#: the checkpointer, so a busy database is waited on rather than failed on.
BUSY_TIMEOUT_MS = 5_000

SCHEMA = (
    """
    CREATE TABLE IF NOT EXISTS sessions (
        session_id           TEXT PRIMARY KEY,
        revision             INTEGER NOT NULL,
        active_artifact_json TEXT,
        pending_run_id       TEXT,
        last_run_id          TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS domain_commands (
        command_id        TEXT PRIMARY KEY,
        session_id        TEXT NOT NULL,
        run_id            TEXT NOT NULL,
        expected_revision INTEGER NOT NULL,
        applied_revision  INTEGER,
        status            TEXT NOT NULL
                          CHECK (status IN ('reserved', 'applied', 'failed')),
        event_type        TEXT NOT NULL,
        payload_hash      TEXT NOT NULL,
        created_at_utc    TEXT NOT NULL
    )
    """,
)


class StateStoreError(RuntimeError):
    def __init__(self, error_code: str, message: str) -> None:
        super().__init__(message)
        self.error_code = error_code


class RevisionConflict(StateStoreError):
    """The caller acted on a session state that has since been superseded."""

    def __init__(self, *, expected: int, actual: int) -> None:
        super().__init__(
            "revision_conflict",
            f"Oturum {actual}. sürümde; komut {expected}. sürüme göre hazırlanmış.",
        )
        self.expected = expected
        self.actual = actual


class SessionRecord(BaseModel):
    """What a session is holding right now.

    Only pointers: an artifact reference, run ids and the revision that orders
    them. The table itself stays in the artifact store.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    session_id: str = Field(min_length=1)
    revision: int = Field(ge=0)
    active_artifact: dict[str, object] | None = None
    pending_run_id: str | None = None
    last_run_id: str | None = None


class CommandReservation(BaseModel):
    """The outcome of claiming a command id.

    `is_replay` is the field callers branch on: it means this exact command was
    already accepted, so the work must not be repeated.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    command_id: str = Field(min_length=1)
    run_id: str = Field(min_length=1)
    session_revision: int = Field(ge=0)
    status: CommandStatus
    is_replay: bool
    applied_revision: int | None = None


class OrchestratorStateStore:
    """Domain tables in `runtime/state/orchestrator.sqlite3`.

    The connection is opened per operation rather than held open. The UI, the
    CLI and the checkpointer all reach for this file, and a long-lived write
    connection would block them for the lifetime of the process.
    """

    def __init__(self, database_path: Path) -> None:
        self.database_path = Path(database_path)

    def initialise(self) -> None:
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as connection:
            # WAL lets the checkpointer read while we write our own tables.
            connection.execute("PRAGMA journal_mode=WAL")
            for statement in SCHEMA:
                connection.execute(statement)

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(
            self.database_path, timeout=BUSY_TIMEOUT_MS / 1000, isolation_level=None
        )
        connection.row_factory = sqlite3.Row
        try:
            connection.execute(f"PRAGMA busy_timeout={BUSY_TIMEOUT_MS}")
            yield connection
        finally:
            connection.close()

    @contextmanager
    def _write(self) -> Iterator[sqlite3.Connection]:
        """Take the write lock up front so two resumes cannot interleave.

        `BEGIN IMMEDIATE` matters here: with SQLite's default deferred
        transaction, two processes could both read the same revision and only
        collide at commit time, by which point one of them has already decided
        it was allowed to proceed.
        """
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            try:
                yield connection
            except BaseException:
                connection.execute("ROLLBACK")
                raise
            connection.execute("COMMIT")

    def read_session(self, session_id: str) -> SessionRecord:
        with self._connect() as connection:
            return self._read_session(connection, session_id)

    @staticmethod
    def _read_session(connection: sqlite3.Connection, session_id: str) -> SessionRecord:
        row = connection.execute(
            "SELECT * FROM sessions WHERE session_id = ?", (session_id,)
        ).fetchone()
        if row is None:
            # An unknown session is an empty one at revision 0, not an error:
            # the first question of a session has nothing to be stale against.
            return SessionRecord(session_id=session_id, revision=0)
        active = row["active_artifact_json"]
        return SessionRecord(
            session_id=row["session_id"],
            revision=row["revision"],
            active_artifact=json.loads(active) if active else None,
            pending_run_id=row["pending_run_id"],
            last_run_id=row["last_run_id"],
        )

    def reserve_command(
        self,
        *,
        command_id: str,
        session_id: str,
        run_id: str,
        event_type: str,
        payload_hash: str,
        expected_revision: int | None = None,
    ) -> CommandReservation:
        """Claim a command id before doing any work.

        Returns a replay reservation when the id was already claimed, so the
        caller can answer from the earlier run instead of executing again.
        """

        with self._write() as connection:
            existing = connection.execute(
                "SELECT * FROM domain_commands WHERE command_id = ?", (command_id,)
            ).fetchone()
            if existing is not None:
                if existing["payload_hash"] != payload_hash:
                    raise StateStoreError(
                        "command_payload_mismatch",
                        f"{command_id!r} daha önce farklı bir yükle kaydedildi.",
                    )
                return CommandReservation(
                    command_id=command_id,
                    run_id=existing["run_id"],
                    session_revision=self._read_session(connection, session_id).revision,
                    status=existing["status"],
                    is_replay=True,
                    applied_revision=existing["applied_revision"],
                )

            session = self._read_session(connection, session_id)
            if expected_revision is not None and expected_revision != session.revision:
                raise RevisionConflict(
                    expected=expected_revision, actual=session.revision
                )
            connection.execute(
                "INSERT INTO domain_commands (command_id, session_id, run_id,"
                " expected_revision, applied_revision, status, event_type,"
                " payload_hash, created_at_utc)"
                " VALUES (?, ?, ?, ?, NULL, 'reserved', ?, ?, ?)",
                (
                    command_id,
                    session_id,
                    run_id,
                    session.revision,
                    event_type,
                    payload_hash,
                    _utc_now(),
                ),
            )
            return CommandReservation(
                command_id=command_id,
                run_id=run_id,
                session_revision=session.revision,
                status="reserved",
                is_replay=False,
            )

    def apply_command(
        self,
        command_id: str,
        *,
        active_artifact: dict[str, object] | None,
        pending_run_id: str | None,
        last_run_id: str | None,
    ) -> SessionRecord:
        """Close a command as applied and move the session to its next revision.

        The whole session state is passed rather than a patch: these rows are
        three pointers, and an explicit new state removes the question of what a
        missing argument means.
        """

        with self._write() as connection:
            command = self._reserved_command(connection, command_id)
            session = self._read_session(connection, command["session_id"])
            # Re-check at close, not only at reserve. Two tabs can both reserve
            # against revision 0 before either finishes; without this the second
            # one would quietly write its stale view over the first result.
            if command["expected_revision"] != session.revision:
                raise RevisionConflict(
                    expected=command["expected_revision"], actual=session.revision
                )
            updated = session.model_copy(
                update={
                    "revision": session.revision + 1,
                    "active_artifact": active_artifact,
                    "pending_run_id": pending_run_id,
                    "last_run_id": last_run_id,
                }
            )
            connection.execute(
                "INSERT INTO sessions (session_id, revision, active_artifact_json,"
                " pending_run_id, last_run_id) VALUES (?, ?, ?, ?, ?)"
                " ON CONFLICT(session_id) DO UPDATE SET revision = excluded.revision,"
                " active_artifact_json = excluded.active_artifact_json,"
                " pending_run_id = excluded.pending_run_id,"
                " last_run_id = excluded.last_run_id",
                (
                    updated.session_id,
                    updated.revision,
                    json.dumps(active_artifact, sort_keys=True)
                    if active_artifact
                    else None,
                    updated.pending_run_id,
                    updated.last_run_id,
                ),
            )
            connection.execute(
                "UPDATE domain_commands SET status = 'applied', applied_revision = ?"
                " WHERE command_id = ?",
                (updated.revision, command_id),
            )
            return updated

    def fail_command(self, command_id: str) -> None:
        """Close a command without touching the session.

        A failed run must not advance the revision, or an unrelated tab would be
        told its view is stale because something else went wrong.
        """

        with self._write() as connection:
            self._reserved_command(connection, command_id)
            connection.execute(
                "UPDATE domain_commands SET status = 'failed' WHERE command_id = ?",
                (command_id,),
            )

    @staticmethod
    def _reserved_command(
        connection: sqlite3.Connection, command_id: str
    ) -> sqlite3.Row:
        row = connection.execute(
            "SELECT * FROM domain_commands WHERE command_id = ?", (command_id,)
        ).fetchone()
        if row is None:
            raise StateStoreError(
                "command_not_reserved", f"{command_id!r} rezerve edilmemiş."
            )
        if row["status"] != "reserved":
            raise StateStoreError(
                "command_already_closed",
                f"{command_id!r} zaten {row['status']!r} durumunda kapatılmış.",
            )
        return row


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")
