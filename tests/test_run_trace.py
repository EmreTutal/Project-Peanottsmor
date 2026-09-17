"""Historical narrow-MVP acceptance: the screen matches the run record.

The risk this guards against is subtle. A trace panel is easy to build by
re-deriving the story — asking the registry which verifiers *would* run, or
naming the script the selector *was told* to pick. Such a panel looks right and
is worthless, because it agrees with itself rather than with the run.

So these tests read the run's files independently and assert the trace matches
them field by field, then assert the rendered lines carry those same values. A
value that drifts in either direction fails here.
"""

from __future__ import annotations

import json
import tempfile
import unittest
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from peanottsmor.contracts import (
    ActiveArtifactRef,
    ExecuteSelection,
    QuestionRequest,
    ScriptRef,
)
from peanottsmor.evidence import ArtifactStore
from peanottsmor.llm import SelectorOutcome
from peanottsmor.orchestration import answer_question
from peanottsmor.orchestration.trace import (
    TraceUnavailable,
    build_run_trace,
    read_phase_trace,
)
from peanottsmor.scripts.registry import build_registry
from peanottsmor.ui.trace_view import trace_lines


pytest.importorskip("langgraph")
pytest.importorskip("langgraph.checkpoint.sqlite")

ROOT = Path(__file__).resolve().parents[1]

Q01 = ScriptRef(script_id="analyze_housing_credit_rate", version="1.0.0")
Q02 = ScriptRef(script_id="deflate_housing_credit", version="1.0.0")


@dataclass
class _FixtureSelector:
    outcomes: list[SelectorOutcome] = field(default_factory=list)

    def select(self, request, descriptors, active_metadata):
        return self.outcomes.pop(0)


def _execute(script_ref: ScriptRef, arguments: dict) -> SelectorOutcome:
    return SelectorOutcome(
        ExecuteSelection(decision="execute", script_ref=script_ref, arguments=arguments)
    )


class RunTraceTestCase(unittest.TestCase):
    def setUp(self) -> None:
        temp_root = ROOT / "runtime" / "tmp"
        temp_root.mkdir(parents=True, exist_ok=True)
        self._directory = tempfile.TemporaryDirectory(prefix="trace_", dir=temp_root)
        self.addCleanup(self._directory.cleanup)
        root = Path(self._directory.name)
        self.database = root / "orchestrator.sqlite3"
        self.store = ArtifactStore(
            ROOT, artifact_root=root / "artifacts", temp_root=root / "tmp"
        )

    def _ask(self, outcome: SelectorOutcome, **overrides: object):
        options: dict[str, object] = {
            "run_id": "run_q01",
            "session_id": "sess_trace",
            "command_id": "cmd_q01",
        }
        options.update(overrides)
        question = str(options.pop("question_tr", "konut kredisi ve faizini göster"))
        active = options.pop("active_artifact", None)
        return answer_question(
            QuestionRequest(question_tr=question, active_artifact=active),  # type: ignore[arg-type]
            selector=_FixtureSelector([outcome]),
            registry=build_registry(),
            artifact_store=self.store,
            repo_root=ROOT,
            database_path=self.database,
            **options,  # type: ignore[arg-type]
        )

    def _q01(self) -> ActiveArtifactRef:
        answer = self._ask(
            _execute(Q01, {"start_month": "2021-01", "end_month": "2025-12"})
        )
        self.assertIsNone(answer.error_code, answer.answer_tr)
        table = next(ref for ref in answer.artifacts if ref.kind == "table")
        return ActiveArtifactRef(artifact_id=table.artifact_id, version=table.version)

    def _q02(self, parent: ActiveArtifactRef) -> ActiveArtifactRef:
        answer = self._ask(
            _execute(Q02, {"base_month": "2024-06"}),
            run_id="run_q02",
            command_id="cmd_q02",
            question_tr="2024 Haziran fiyatlarıyla reel hale getir",
            active_artifact=parent,
        )
        self.assertIsNone(answer.error_code, answer.answer_tr)
        table = next(ref for ref in answer.artifacts if ref.kind == "table")
        return ActiveArtifactRef(artifact_id=table.artifact_id, version=table.version)

    def _trace(self, artifact: ActiveArtifactRef):
        return build_run_trace(
            artifact_store=self.store, artifact=artifact, database_path=self.database
        )

    def _recorded(self, artifact: ActiveArtifactRef) -> tuple[dict, dict]:
        version_dir = (
            self.store.root / artifact.artifact_id / f"v{artifact.version:04d}"
        )
        return (
            json.loads((version_dir / "result.json").read_text(encoding="utf-8")),
            json.loads((version_dir / "evidence.json").read_text(encoding="utf-8")),
        )


class TraceMatchesTheRecordTests(RunTraceTestCase):
    def test_every_field_comes_from_the_published_files(self) -> None:
        artifact = self._q01()
        trace = self._trace(artifact)
        result, evidence = self._recorded(artifact)

        self.assertEqual(trace.run_id, result["run_id"])
        self.assertEqual(trace.script_id, result["selected_script"]["script_id"])
        self.assertEqual(trace.script_version, result["selected_script"]["version"])
        self.assertEqual(list(trace.sources), result["sources"])
        self.assertEqual(trace.dataset_sha256, evidence["dataset_sha256"])
        self.assertEqual(trace.grade, evidence["grade"])
        self.assertEqual(trace.renderer_version, evidence["renderer_version"])

    def test_the_checks_are_the_ones_the_report_recorded(self) -> None:
        artifact = self._q01()
        trace = self._trace(artifact)
        _, evidence = self._recorded(artifact)

        recorded = [
            (check["verifier_id"], check["status"])
            for check in evidence["verification"]["checks"]
        ]
        self.assertEqual(
            [(check.verifier_id, check.status) for check in trace.checks], recorded
        )
        # Not "how many verifiers exist" — how many this run reports as passed.
        self.assertEqual(
            trace.passed_check_count,
            sum(1 for _, status in recorded if status == "passed"),
        )

    def test_the_phase_trace_comes_from_the_checkpoint(self) -> None:
        trace = self._trace(self._q01())
        self.assertEqual(trace.phases, read_phase_trace(self.database, trace.run_id))
        self.assertEqual(trace.phases[-1], "completed")
        # Phases are not repeated, so the panel shows one line per move.
        self.assertEqual(len(set(trace.phases)), len(trace.phases))

    def test_a_continuation_records_the_version_it_came_from(self) -> None:
        trace = self._trace(self._q02(self._q01()))
        self.assertEqual(trace.artifact_version, 2)
        self.assertEqual(trace.parent_version, 1)
        self.assertEqual(trace.script_id, Q02.script_id)


class ShownEqualsRecordedTests(RunTraceTestCase):
    def test_the_displayed_lines_quote_the_recorded_values(self) -> None:
        artifact = self._q01()
        trace = self._trace(artifact)
        result, evidence = self._recorded(artifact)
        shown = "\n".join(trace_lines(trace))

        self.assertIn(result["run_id"], shown)
        self.assertIn(result["selected_script"]["script_id"], shown)
        self.assertIn(evidence["dataset_sha256"], shown)
        self.assertIn(f"v{artifact.version}", shown)
        for source in result["sources"]:
            self.assertIn(source, shown)
        for check in evidence["verification"]["checks"]:
            self.assertIn(check["verifier_id"], shown)

    def test_the_panel_states_how_many_checks_passed(self) -> None:
        trace = self._trace(self._q01())
        shown = "\n".join(trace_lines(trace))
        self.assertIn(
            f"{trace.passed_check_count}/{len(trace.checks)} kontrol geçti", shown
        )

    def test_a_continuation_shows_the_lineage(self) -> None:
        trace = self._trace(self._q02(self._q01()))
        self.assertIn("v1 sürümünden türetildi", "\n".join(trace_lines(trace)))

    def test_nothing_is_shown_that_the_record_does_not_contain(self) -> None:
        # Guards the direction that matters most: the panel inventing a step,
        # a verifier or a source the run never had.
        artifact = self._q01()
        trace = self._trace(artifact)
        result, evidence = self._recorded(artifact)
        known = {
            trace.run_id,
            f"{trace.script_id}@{trace.script_version}",
            evidence["dataset_sha256"],
            *(check["verifier_id"] for check in evidence["verification"]["checks"]),
            *result["sources"],
            *trace.phases,
        }
        for line in trace_lines(trace):
            if line.startswith(("Kaynak:", "  · ", "Script:", "Koşu:")):
                self.assertTrue(
                    any(value in line for value in known), f"kayıtta yok: {line}"
                )
        self.assertIsNone(trace.last_tool_name)
        self.assertIsNone(trace.search_backend_id)
        self.assertIsNone(trace.document_sha256)
        self.assertIsNone(trace.elapsed_ms)


class DegradesRatherThanLiesTests(RunTraceTestCase):
    def test_an_unreadable_checkpoint_leaves_the_rest_intact(self) -> None:
        artifact = self._q01()
        trace = build_run_trace(
            artifact_store=self.store,
            artifact=artifact,
            database_path=self.database.with_name("not_here.sqlite3"),
        )
        # The artifact still describes the answer completely.
        self.assertEqual(trace.phases, ())
        self.assertIsNone(trace.step_id)
        self.assertTrue(trace.checks)
        self.assertEqual(trace.artifact_version, artifact.version)

    def test_a_missing_record_is_reported_rather_than_guessed(self) -> None:
        with self.assertRaises(TraceUnavailable):
            self._trace(ActiveArtifactRef(artifact_id="artifact_missing", version=1))
