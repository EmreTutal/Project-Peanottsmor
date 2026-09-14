"""What the checkpointer does not give us: once-only commands and stale writes.

These tests describe a user with two browser tabs and an impatient finger. A
double-submitted command must not run twice, and a tab that is looking at an
old answer must not be allowed to overwrite a newer one.
"""

from __future__ import annotations

import sqlite3
import tempfile
import unittest
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from peanottsmor.orchestration.state_store import (
    OrchestratorStateStore,
    RevisionConflict,
    StateStoreError,
)


ARTIFACT = {"artifact_id": "artifact_a", "version": 1}


class StateStoreTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self._directory = tempfile.TemporaryDirectory(prefix="state_store_")
        self.addCleanup(self._directory.cleanup)
        self.database = Path(self._directory.name) / "orchestrator.sqlite3"
        self.store = OrchestratorStateStore(self.database)
        self.store.initialise()

    def _reserve(self, command_id: str, **overrides: object):
        payload: dict[str, object] = {
            "command_id": command_id,
            "session_id": "sess_1",
            "run_id": f"run_{command_id}",
            "event_type": "ask_question",
            "payload_hash": f"hash_{command_id}",
        }
        payload.update(overrides)
        return self.store.reserve_command(**payload)  # type: ignore[arg-type]

    def _apply(self, command_id: str, **overrides: object):
        payload: dict[str, object] = {
            "active_artifact": ARTIFACT,
            "pending_run_id": None,
            "last_run_id": f"run_{command_id}",
        }
        payload.update(overrides)
        return self.store.apply_command(command_id, **payload)  # type: ignore[arg-type]


class SessionPointerTests(StateStoreTestCase):
    def test_an_unknown_session_is_empty_rather_than_an_error(self) -> None:
        session = self.store.read_session("never_seen")
        self.assertEqual(session.revision, 0)
        self.assertIsNone(session.active_artifact)

    def test_applying_a_command_moves_the_session_forward(self) -> None:
        self._reserve("c1", expected_revision=0)
        applied = self._apply("c1")
        self.assertEqual(applied.revision, 1)
        self.assertEqual(applied.active_artifact, ARTIFACT)
        self.assertEqual(applied.last_run_id, "run_c1")

    def test_the_session_survives_a_new_process(self) -> None:
        self._reserve("c1", expected_revision=0)
        self._apply("c1")
        reopened = OrchestratorStateStore(self.database).read_session("sess_1")
        self.assertEqual(reopened.revision, 1)
        self.assertEqual(reopened.active_artifact, ARTIFACT)

    def test_initialising_an_existing_database_keeps_its_rows(self) -> None:
        self._reserve("c1", expected_revision=0)
        self._apply("c1")
        reopened = OrchestratorStateStore(self.database)
        reopened.initialise()
        self.assertEqual(reopened.read_session("sess_1").revision, 1)


class CommandRunsOnceTests(StateStoreTestCase):
    def test_a_resubmitted_command_is_replayed_not_repeated(self) -> None:
        self._reserve("c1", expected_revision=0)
        self._apply("c1")
        replay = self._reserve("c1")
        self.assertTrue(replay.is_replay)
        self.assertEqual(replay.status, "applied")
        self.assertEqual(replay.applied_revision, 1)
        # The caller answers from this run instead of starting a second one.
        self.assertEqual(replay.run_id, "run_c1")
        self.assertEqual(self.store.read_session("sess_1").revision, 1)

    def test_a_command_still_in_flight_is_also_recognised(self) -> None:
        self._reserve("c1", expected_revision=0)
        replay = self._reserve("c1")
        self.assertTrue(replay.is_replay)
        self.assertEqual(replay.status, "reserved")
        self.assertIsNone(replay.applied_revision)

    def test_reusing_an_id_for_different_work_is_refused(self) -> None:
        self._reserve("c1", expected_revision=0)
        with self.assertRaises(StateStoreError) as refused:
            self._reserve("c1", payload_hash="a_different_question")
        self.assertEqual(refused.exception.error_code, "command_payload_mismatch")

    def test_a_command_cannot_be_closed_twice(self) -> None:
        self._reserve("c1", expected_revision=0)
        self._apply("c1")
        with self.assertRaises(StateStoreError) as refused:
            self._apply("c1")
        self.assertEqual(refused.exception.error_code, "command_already_closed")

    def test_an_unreserved_command_cannot_be_closed(self) -> None:
        with self.assertRaises(StateStoreError) as refused:
            self._apply("never_reserved")
        self.assertEqual(refused.exception.error_code, "command_not_reserved")


class StaleWritesAreRefusedTests(StateStoreTestCase):
    def test_a_command_built_on_an_old_revision_is_refused(self) -> None:
        self._reserve("c1", expected_revision=0)
        self._apply("c1")
        with self.assertRaises(RevisionConflict) as refused:
            self._reserve("c2", expected_revision=0)
        self.assertEqual((refused.exception.expected, refused.exception.actual), (0, 1))

    def test_two_tabs_reserving_at_once_cannot_both_apply(self) -> None:
        # Both tabs read revision 0 before either finished, so both reservations
        # succeed. The second close is where the conflict must surface.
        self._reserve("c1", expected_revision=0)
        self._reserve("c2", expected_revision=0)
        self._apply("c1")
        with self.assertRaises(RevisionConflict):
            self._apply("c2")
        session = self.store.read_session("sess_1")
        self.assertEqual(session.revision, 1)
        self.assertEqual(session.last_run_id, "run_c1")

    def test_a_refused_close_leaves_the_command_open_for_failure(self) -> None:
        self._reserve("c1", expected_revision=0)
        self._reserve("c2", expected_revision=0)
        self._apply("c1")
        with self.assertRaises(RevisionConflict):
            self._apply("c2")
        # Rolled back, not half-written: the loser can still be closed honestly.
        self.store.fail_command("c2")
        self.assertEqual(self.store.read_session("sess_1").revision, 1)

    def test_a_command_without_an_expectation_is_allowed(self) -> None:
        # The first question of a session has nothing to be stale against.
        self._reserve("c1")
        self.assertEqual(self._apply("c1").revision, 1)


class FailureDoesNotAdvanceTests(StateStoreTestCase):
    def test_a_failed_run_leaves_the_session_untouched(self) -> None:
        self._reserve("c1", expected_revision=0)
        self._apply("c1")
        self._reserve("c2", expected_revision=1)
        self.store.fail_command("c2")
        session = self.store.read_session("sess_1")
        self.assertEqual(session.revision, 1)
        self.assertEqual(session.active_artifact, ARTIFACT)
        self.assertEqual(session.last_run_id, "run_c1")

    def test_a_failed_command_is_not_retried_under_the_same_id(self) -> None:
        self._reserve("c1", expected_revision=0)
        self.store.fail_command("c1")
        replay = self._reserve("c1")
        self.assertTrue(replay.is_replay)
        self.assertEqual(replay.status, "failed")


class SchemaTests(StateStoreTestCase):
    @contextmanager
    def _inspect(self) -> Iterator[sqlite3.Connection]:
        # `with sqlite3.connect(...)` commits but does not close, and Windows
        # then refuses to delete the temporary directory. Close explicitly.
        connection = sqlite3.connect(self.database)
        connection.row_factory = sqlite3.Row
        try:
            yield connection
        finally:
            connection.close()

    def _columns(self, table: str) -> list[str]:
        with self._inspect() as connection:
            rows = connection.execute(f"PRAGMA table_info({table})").fetchall()
        return [row["name"] for row in rows]

    def test_the_two_domain_tables_match_the_plan(self) -> None:
        self.assertEqual(
            self._columns("sessions"),
            [
                "session_id",
                "revision",
                "active_artifact_json",
                "pending_run_id",
                "last_run_id",
            ],
        )
        self.assertEqual(
            self._columns("domain_commands"),
            [
                "command_id",
                "session_id",
                "run_id",
                "expected_revision",
                "applied_revision",
                "status",
                "event_type",
                "payload_hash",
                "created_at_utc",
            ],
        )

    def test_the_audit_row_keeps_a_hash_rather_than_the_question(self) -> None:
        self._reserve("c1", expected_revision=0, payload_hash="f" * 64)
        with self._inspect() as connection:
            row = connection.execute(
                "SELECT * FROM domain_commands WHERE command_id = 'c1'"
            ).fetchone()
        self.assertEqual(row["payload_hash"], "f" * 64)
        self.assertEqual(row["event_type"], "ask_question")
        self.assertNotIn("question", row.keys())
