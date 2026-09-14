"""`inspect_artifact` must describe a table without leaking it.

Two failures matter more than the rest. If the projection hash is not stable for
a fixed artifact version, the context manifest records nothing meaningful and
the loop guard built on it is decoration. And if a row can reach the projection,
the step that reads it can quote a number no verifier ever recomputed, which is
the exact hole the whole verification layer exists to close.

The remaining tests pin the smaller promises: lineage is read from the record,
coverage reports real gaps, and the phase rule is enforced in one place.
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
    Phase,
    QuestionRequest,
    ScriptRef,
)
from peanottsmor.evidence import ArtifactStore, build_projection
from peanottsmor.evidence.artifacts import LoadedArtifact
from peanottsmor.evidence.projection import project_artifact
from peanottsmor.llm import SelectorOutcome
from peanottsmor.orchestration import answer_question
from peanottsmor.orchestration.inspection import inspect_artifact
from peanottsmor.orchestration.phases import PhaseViolation
from peanottsmor.scripts.registry import build_registry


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


class ProjectionTestCase(unittest.TestCase):
    def setUp(self) -> None:
        temp_root = ROOT / "runtime" / "tmp"
        temp_root.mkdir(parents=True, exist_ok=True)
        self._directory = tempfile.TemporaryDirectory(
            prefix="projection_", dir=temp_root
        )
        self.addCleanup(self._directory.cleanup)
        root = Path(self._directory.name)
        self.database = root / "orchestrator.sqlite3"
        self.store = ArtifactStore(
            ROOT, artifact_root=root / "artifacts", temp_root=root / "tmp"
        )

    def _ask(self, outcome: SelectorOutcome, **overrides: object):
        options: dict[str, object] = {
            "run_id": "run_q01",
            "session_id": "sess_projection",
            "command_id": "cmd_q01",
        }
        options.update(overrides)
        question = str(options.pop("question_tr", "konut kredisi ve faizini goster"))
        active = options.pop("active_artifact", None)
        answer = answer_question(
            QuestionRequest(question_tr=question, active_artifact=active),  # type: ignore[arg-type]
            selector=_FixtureSelector([outcome]),
            registry=build_registry(),
            artifact_store=self.store,
            repo_root=ROOT,
            database_path=self.database,
            **options,  # type: ignore[arg-type]
        )
        self.assertIsNone(answer.error_code, answer.answer_tr)
        table = next(ref for ref in answer.artifacts if ref.kind == "table")
        return ActiveArtifactRef(artifact_id=table.artifact_id, version=table.version)

    def _q01(self) -> ActiveArtifactRef:
        return self._ask(
            _execute(Q01, {"start_month": "2021-01", "end_month": "2025-12"})
        )

    def _q02(self, parent: ActiveArtifactRef) -> ActiveArtifactRef:
        return self._ask(
            _execute(Q02, {"base_month": "2024-06"}),
            run_id="run_q02",
            command_id="cmd_q02",
            question_tr="2024 Haziran fiyatlariyla reel hale getir",
            active_artifact=parent,
        )


class TheHashIsStableTests(ProjectionTestCase):
    def test_the_same_version_projects_to_the_same_hash(self) -> None:
        artifact = self._q01()
        first = project_artifact(self.store, artifact)
        second = project_artifact(self.store, artifact)
        self.assertEqual(first.projection_sha256, second.projection_sha256)
        self.assertEqual(first, second)

    def test_a_different_version_projects_to_a_different_hash(self) -> None:
        first = self._q01()
        second = self._q02(first)
        self.assertNotEqual(
            project_artifact(self.store, first).projection_sha256,
            project_artifact(self.store, second).projection_sha256,
        )


class NoRowsEscapeTests(ProjectionTestCase):
    def test_the_serialised_projection_contains_no_table_row(self) -> None:
        artifact = self._q01()
        projection = project_artifact(self.store, artifact)
        serialized = json.dumps(projection.model_dump(mode="json"), ensure_ascii=False)

        loaded = self.store.load(artifact)
        numeric = [
            column.name
            for column in projection.columns
            if column.dtype in ("integer", "decimal")
        ]
        self.assertTrue(numeric, "projeksiyonda sayisal sutun yok")
        for row in loaded.rows:
            for name in numeric:
                value = str(row[name]).strip()
                # A short value can coincide with a count; only a value long
                # enough to be a data point is evidence of a leak.
                if len(value) > 6:
                    self.assertNotIn(value, serialized, f"{name} sizdi")

    def test_the_projection_model_has_no_row_field(self) -> None:
        fields = set(type(project_artifact(self.store, self._q01())).model_fields)
        self.assertFalse(fields & {"rows", "table_rows", "preview", "sample"})


class DescribesTheRecordedTableTests(ProjectionTestCase):
    def test_the_counts_match_the_published_table(self) -> None:
        artifact = self._q01()
        projection = project_artifact(self.store, artifact)
        loaded = self.store.load(artifact)

        self.assertEqual(projection.row_count, len(loaded.rows))
        self.assertEqual(
            [column.name for column in projection.columns], list(loaded.columns)
        )
        self.assertEqual(projection.producer, loaded.producer)

    def test_the_table_hash_is_the_one_the_record_carries(self) -> None:
        artifact = self._q01()
        version_dir = self.store.root / artifact.artifact_id / "v0001"
        result = json.loads((version_dir / "result.json").read_text(encoding="utf-8"))
        recorded = next(item for item in result["artifacts"] if item["kind"] == "table")
        self.assertEqual(
            project_artifact(self.store, artifact).table_sha256, recorded["sha256"]
        )

    def test_lineage_comes_from_the_record(self) -> None:
        first = self._q01()
        second = self._q02(first)
        self.assertIsNone(project_artifact(self.store, first).parent_version)
        self.assertEqual(project_artifact(self.store, second).parent_version, 1)

    def test_the_period_is_the_one_that_was_asked_for(self) -> None:
        coverage = project_artifact(self.store, self._q01()).month_coverage
        assert coverage is not None
        self.assertEqual((coverage.start, coverage.end), ("2021-01", "2025-12"))
        self.assertEqual(coverage.gaps, ())


class ShapeInferenceTests(unittest.TestCase):
    """Pure-function checks, run against a table built by hand."""

    def _projection(self, rows: tuple[dict[str, str], ...]):
        loaded = LoadedArtifact(
            ref=ActiveArtifactRef(artifact_id="artifact_x", version=1),
            producer=Q01,
            rows=rows,
            columns=tuple(rows[0]),
        )
        return build_projection(
            loaded, table_sha256="0" * 64, dataset_sha256=None, parent_version=None
        )

    def test_a_missing_month_is_reported_as_a_gap(self) -> None:
        projection = self._projection(
            (
                {"month_start": "2024-01-01", "value": "1"},
                {"month_start": "2024-03-01", "value": "2"},
            )
        )
        assert projection.month_coverage is not None
        self.assertEqual(projection.month_coverage.gaps, ("2024-02",))

    def test_blank_cells_are_counted_rather_than_typed(self) -> None:
        projection = self._projection(
            (
                {"month_start": "2024-01-01", "value": "1.5"},
                {"month_start": "2024-02-01", "value": ""},
            )
        )
        value = next(c for c in projection.columns if c.name == "value")
        self.assertEqual((value.dtype, value.null_count), ("decimal", 1))

    def test_a_wholly_empty_column_is_not_guessed(self) -> None:
        projection = self._projection(
            (
                {"month_start": "2024-01-01", "note": ""},
                {"month_start": "2024-02-01", "note": ""},
            )
        )
        note = next(c for c in projection.columns if c.name == "note")
        self.assertEqual((note.dtype, note.null_count), ("empty", 2))

    def test_two_date_columns_leave_the_period_unstated(self) -> None:
        # Choosing which one spans the table would be our guess, not a fact.
        projection = self._projection(
            (
                {"month_start": "2024-01-01", "published_at": "2024-02-01"},
                {"month_start": "2024-02-01", "published_at": "2024-03-01"},
            )
        )
        self.assertIsNone(projection.month_coverage)


class ThePhaseRuleIsEnforcedTests(ProjectionTestCase):
    def test_it_is_refused_while_a_recipe_is_running(self) -> None:
        artifact = self._q01()
        with self.assertRaises(PhaseViolation):
            inspect_artifact(
                artifact_store=self.store,
                artifact=artifact,
                phase=Phase.RECIPE_EXECUTION,
            )

    def test_it_is_allowed_in_every_phase_that_reasons_about_the_result(self) -> None:
        artifact = self._q01()
        for phase in (
            Phase.METHOD_GROUNDING,
            Phase.RESULT_VERIFICATION,
            Phase.EVIDENCE_BINDING,
            Phase.SYNTHESIS,
        ):
            with self.subTest(phase=phase.value):
                projection = inspect_artifact(
                    artifact_store=self.store, artifact=artifact, phase=phase
                )
                self.assertEqual(projection.artifact_id, artifact.artifact_id)
