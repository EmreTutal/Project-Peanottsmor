"""Q20: ask before computing, then stop honestly.

The question names BIST 100 while the URL points at XTUMY. Two behaviours have
to hold and they are easy to conflate. First, the contradiction is noticed and
the user is asked — no index is silently chosen. Second, once the user answers,
the run still stops: we hold no series for either index, so the honest end is a
stated data limitation rather than a number.

The resume capability is a one-time token. These tests spend some effort on the
ways it can be misused, because a clarification that accepts any token is not a
capability, and a run that resumes into work the user did not authorise is
exactly the failure the interrupt exists to prevent.

Surviving a process restart is not re-proved here: `test_langgraph_q20_spike`
already drives the same interrupt/resume mechanism across two real OS
processes. This file covers what that spike does not — the product entry points
and their refusals.
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pytest

from peanottsmor.contracts import (
    ClarificationAnswer,
    ExecutionStatus,
    QuestionRequest,
)
from peanottsmor.evidence import ArtifactStore
from peanottsmor.orchestration import answer_clarification, answer_question
from peanottsmor.orchestration.state_store import OrchestratorStateStore
from peanottsmor.scripts.registry import build_registry


pytest.importorskip("langgraph")
pytest.importorskip("langgraph.checkpoint.sqlite")

ROOT = Path(__file__).resolve().parents[1]

Q20_QUESTION = (
    "BIST 100 endeksinin 2025 yılındaki aylık değişimini şu sayfadaki veriden "
    "hesapla: https://www.borsaistanbul.com/endeks/xtumy"
)


class _RefusingSelector:
    """Proves no model call happens: the conflict is visible in the text."""

    def select(self, request, descriptors, active_metadata):
        raise AssertionError("bir endeks çelişkisi için model çağrılmamalı")


class ClarificationTestCase(unittest.TestCase):
    def setUp(self) -> None:
        temp_root = ROOT / "runtime" / "tmp"
        temp_root.mkdir(parents=True, exist_ok=True)
        self._directory = tempfile.TemporaryDirectory(
            prefix="q20_clarify_", dir=temp_root
        )
        self.addCleanup(self._directory.cleanup)
        root = Path(self._directory.name)
        self.database = root / "orchestrator.sqlite3"
        self.store = ArtifactStore(
            ROOT, artifact_root=root / "artifacts", temp_root=root / "tmp"
        )

    def _ask(self, **overrides: object):
        options: dict[str, object] = {
            "run_id": "run_q20",
            "session_id": "sess_q20",
            "command_id": "cmd_ask",
        }
        options.update(overrides)
        return answer_question(
            QuestionRequest(question_tr=Q20_QUESTION),
            selector=_RefusingSelector(),
            registry=build_registry(),
            artifact_store=self.store,
            repo_root=ROOT,
            database_path=self.database,
            **options,  # type: ignore[arg-type]
        )

    def _resume(self, asked, **overrides: object):
        clarification = asked.clarification
        payload: dict[str, object] = {
            "clarification_id": clarification.clarification_id,
            "resume_token": clarification.resume_token,
            "selected_choice_id": clarification.choices[0].choice_id,
        }
        call: dict[str, object] = {
            "run_id": asked.run_id,
            "session_id": "sess_q20",
            "command_id": "cmd_answer",
        }
        for key in tuple(overrides):
            if key in payload:
                payload[key] = overrides.pop(key)
        call.update(overrides)
        return answer_clarification(
            ClarificationAnswer(**payload),  # type: ignore[arg-type]
            repo_root=ROOT,
            database_path=self.database,
            **call,  # type: ignore[arg-type]
        )

    def _session(self):
        return OrchestratorStateStore(self.database).read_session("sess_q20")


class AskingFirstTests(ClarificationTestCase):
    def test_a_contradictory_question_is_asked_about_rather_than_guessed(self) -> None:
        asked = self._ask()
        self.assertEqual(asked.error_code, "clarification_required")
        self.assertEqual(asked.status, ExecutionStatus.INCONCLUSIVE)
        self.assertIsNotNone(asked.clarification)
        self.assertEqual(asked.artifacts, [])

    def test_q20_does_not_fetch_before_clarification(self) -> None:
        with patch(
            "peanottsmor.web.fetch.SafeFetcher.fetch",
            side_effect=AssertionError("Q20 fetch etmeden netleştirmeli"),
        ) as fetch:
            asked = self._ask()
        self.assertEqual(asked.error_code, "clarification_required")
        fetch.assert_not_called()

    def test_the_choices_are_the_two_indices_in_conflict(self) -> None:
        choices = self._ask().clarification.choices
        self.assertEqual(len(choices), 2)
        for choice in choices:
            self.assertTrue(choice.choice_id.strip())
            self.assertTrue(choice.label_tr.strip())

    def test_the_pending_question_is_recorded_against_the_session(self) -> None:
        asked = self._ask()
        session = self._session()
        self.assertEqual(session.pending_run_id, asked.run_id)
        self.assertEqual(asked.session_revision, session.revision)

    def test_the_checkpoint_keeps_the_token_hash_and_not_the_token(self) -> None:
        from langgraph.checkpoint.sqlite import SqliteSaver

        asked = self._ask()
        token = asked.clarification.resume_token
        with SqliteSaver.from_conn_string(str(self.database)) as saver:
            snapshot = saver.get({"configurable": {"thread_id": asked.run_id}})
        stored = str(snapshot["channel_values"])
        # A capability written to disk in the clear is not a capability.
        self.assertNotIn(token, stored)
        self.assertIn("resume_token_sha256", stored)

    def test_resume_token_is_safe_when_random_payload_starts_with_a_dash(self) -> None:
        with patch(
            "peanottsmor.orchestration.langgraph_adapter.secrets.token_urlsafe",
            return_value="-unsafe-leading-dash",
        ):
            asked = self._ask()
        self.assertEqual(
            asked.clarification.resume_token,
            "resume_-unsafe-leading-dash",
        )
        self.assertFalse(asked.clarification.resume_token.startswith("-"))


class AnsweringStopsHonestlyTests(ClarificationTestCase):
    def test_a_valid_answer_records_the_choice_and_still_refuses_to_compute(
        self,
    ) -> None:
        asked = self._ask()
        resumed = self._resume(asked)
        self.assertEqual(resumed.error_code, "data_limitation")
        self.assertEqual(resumed.status, ExecutionStatus.INCONCLUSIVE)
        self.assertEqual(resumed.artifacts, [])
        # The refusal names what was chosen, so the user can see they were heard.
        self.assertIn(asked.clarification.choices[0].label_tr, resumed.answer_tr)

    def test_answering_moves_the_session_forward(self) -> None:
        asked = self._ask()
        resumed = self._resume(asked)
        self.assertGreater(resumed.session_revision, asked.session_revision)

    def test_the_same_answer_sent_twice_is_not_processed_twice(self) -> None:
        asked = self._ask()
        first = self._resume(asked)
        second = self._resume(asked)
        self.assertEqual(second.error_code, first.error_code)
        self.assertEqual(second.answer_tr, first.answer_tr)
        self.assertEqual(self._session().revision, first.session_revision)


class RefusedAnswersTests(ClarificationTestCase):
    def _assert_refused(self, response, error_code: str) -> None:
        self.assertEqual(response.error_code, error_code, response.answer_tr)
        self.assertEqual(response.status, ExecutionStatus.INVALID)
        self.assertEqual(response.artifacts, [])

    def test_a_wrong_token_is_refused(self) -> None:
        asked = self._ask()
        self._assert_refused(
            self._resume(asked, resume_token="x" * 43), "clarification_invalid"
        )

    def test_an_unoffered_choice_is_refused(self) -> None:
        # The choices are server-defined; an answer may only pick from them.
        asked = self._ask()
        self._assert_refused(
            self._resume(asked, selected_choice_id="sp500"), "clarification_invalid"
        )

    def test_an_answer_to_a_different_question_is_refused(self) -> None:
        asked = self._ask()
        self._assert_refused(
            self._resume(asked, clarification_id="clarify_something_else"),
            "clarification_invalid",
        )

    def test_a_refused_answer_leaves_the_question_pending(self) -> None:
        asked = self._ask()
        self._resume(asked, resume_token="x" * 43)
        self.assertEqual(self._session().pending_run_id, asked.run_id)
        # Still answerable: a bad attempt must not consume the capability.
        self.assertEqual(
            self._resume(asked, command_id="cmd_answer_2").error_code,
            "data_limitation",
        )

    def test_answering_when_nothing_is_pending_is_refused(self) -> None:
        asked = self._ask()
        self._resume(asked)
        self._assert_refused(
            self._resume(asked, command_id="cmd_answer_3"),
            "clarification_not_pending",
        )

    def test_a_stale_screen_cannot_answer(self) -> None:
        asked = self._ask()
        response = self._resume(asked, command_id="cmd_stale", expected_revision=0)
        self._assert_refused(response, "revision_conflict")
        self.assertEqual(self._session().pending_run_id, asked.run_id)
