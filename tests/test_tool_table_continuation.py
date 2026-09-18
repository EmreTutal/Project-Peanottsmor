"""A table the Lakehouse tool published is a table the next question can continue.

Until now `ArtifactStore.load` read only the record a recipe run writes
(`result.json`), so a version the Lakehouse tool or an operator wrote
(`metadata.json`) failed as `missing_context` and no follow-up could run on it
(`docs/analysis/W3_Q09_ACTIVATION.md`, section 2). These tests pin what closing
that gap means: the version loads with its producer reported honestly -- a tool
name, never an invented script identity -- a recipe continues it through the
public graph entry point as the next version of the same artifact, the parent
link and the hashes are intact, and every refusal the recipe path had is kept.
"""

from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from dataclasses import dataclass
from pathlib import Path

from peanottsmor.analytics.recipes.change_point import SCRIPT_REF as CHANGE_POINT
from peanottsmor.catalog import load_catalog
from peanottsmor.contracts import (
    ActiveArtifactRef,
    ExecuteSelection,
    ExecutionStatus,
    Phase,
    QuestionRequest,
    ScriptRef,
)
from peanottsmor.evidence import ArtifactStore, ArtifactStoreError, project_artifact
from peanottsmor.evidence.artifacts import load_table, publish_table
from peanottsmor.lakehouse import build_series_table, column_name
from peanottsmor.llm import SelectorOutcome
from peanottsmor.orchestration import answer_question
from peanottsmor.orchestration.execution import active_metadata
from peanottsmor.orchestration.materialise import materialise_series
from peanottsmor.scripts.registry import build_registry
from peanottsmor.tools import LakehouseToolRequest

ROOT = Path(__file__).resolve().parents[1]
NPL = "bddk.nonperforming_loans.month_end"
TOTAL_CREDIT = "bddk.total_credit.month_end"
Q02 = ScriptRef(script_id="deflate_housing_credit", version="1.0.0")


@dataclass
class FixedSelector:
    outcomes: list[SelectorOutcome]
    seen: list[dict[str, object] | None]

    def select(self, request, descriptors, active_metadata):
        self.seen.append(active_metadata)
        return self.outcomes.pop(0)


class ToolTableTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="tool_table_"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.store = ArtifactStore(
            ROOT, artifact_root=self.tmp / "artifacts", temp_root=self.tmp / "tmp"
        )
        self.database = self.tmp / "orchestrator.sqlite3"

    def lakehouse_v1(self, run_id: str = "run_lakehouse") -> ActiveArtifactRef:
        call = materialise_series(
            request=LakehouseToolRequest(
                series_ids=(NPL, TOTAL_CREDIT), start_month="2021-01", end_month="2026-06"
            ),
            catalog=load_catalog(ROOT),
            repo_root=ROOT,
            phase=Phase.RECIPE_EXECUTION,
            run_id=run_id,
            artifact_store=self.store,
        )
        self.assertIs(call.result.status, ExecutionStatus.OK, call.result.error_code)
        assert call.artifact is not None
        return call.artifact.active_ref

    def a_small_table(self):
        return build_series_table(
            (NPL,), catalog=load_catalog(ROOT), repo_root=ROOT,
            start_period="2021-01", end_period="2021-06",
        )

    def ask(self, selector, question: str, active: ActiveArtifactRef | None, run_id: str):
        return answer_question(
            QuestionRequest(question_tr=question, active_artifact=active),
            selector=selector,
            registry=build_registry(),
            artifact_store=self.store,
            repo_root=ROOT,
            database_path=self.database,
            run_id=run_id,
        )


class TheLoaderReadsToolRecordsTests(ToolTableTestCase):
    def test_a_lakehouse_table_loads_with_its_tool_named_and_no_script_invented(self) -> None:
        ref = self.lakehouse_v1()
        loaded = self.store.load(ref)
        self.assertIsNone(loaded.producer)
        self.assertEqual(loaded.tool, "lakehouse")
        self.assertEqual(loaded.producer_label, "lakehouse")
        self.assertIsNone(loaded.parent)
        self.assertEqual(
            loaded.columns, ("period", column_name(NPL), column_name(TOTAL_CREDIT))
        )
        self.assertEqual(len(loaded.rows), 66)
        self.assertEqual(loaded.rows[0]["period"], "2021-01")
        # The same bytes `load_table` reads, cell for cell, as strings.
        typed = load_table(self.store, ref)
        for raw, parsed in zip(loaded.rows, typed.rows, strict=True):
            for name in loaded.columns:
                expected = "" if parsed[name] is None else str(parsed[name])
                self.assertEqual(raw[name], expected)

    def test_an_operator_record_parses_back_into_the_script_that_wrote_it(self) -> None:
        meta = publish_table(
            self.store, run_id="run_op", producer_kind="script",
            producer="ratio@1.0.0", table=self.a_small_table(),
        )
        loaded = self.store.load(meta.active_ref)
        self.assertEqual(loaded.producer, ScriptRef(script_id="ratio", version="1.0.0"))
        self.assertIsNone(loaded.tool)
        self.assertEqual(loaded.producer_label, "ratio@1.0.0")

    def test_a_script_record_that_does_not_parse_is_a_broken_record_not_a_tool(self) -> None:
        for producer in ("ratio", "Ratio@1.0.0", "ratio@one"):
            meta = publish_table(
                self.store, run_id="run_op", producer_kind="script",
                producer=producer, table=self.a_small_table(),
            )
            with self.assertRaises(ArtifactStoreError) as caught:
                self.store.load(meta.active_ref)
            self.assertEqual(caught.exception.error_code, "data_precondition_failed")

    def test_bytes_that_moved_since_they_were_cited_are_still_refused(self) -> None:
        ref = self.lakehouse_v1()
        path = self.store.root / ref.artifact_id / "v0001" / "table.csv"
        path.write_text(path.read_text(encoding="utf-8") + "2026-07,1,2\n", encoding="utf-8")
        with self.assertRaises(ArtifactStoreError) as caught:
            self.store.load(ref)
        self.assertEqual(caught.exception.error_code, "data_precondition_failed")

    def test_a_record_copied_under_another_version_is_refused(self) -> None:
        ref = self.lakehouse_v1()
        source = self.store.root / ref.artifact_id / "v0001"
        shutil.copytree(source, self.store.root / ref.artifact_id / "v0002")
        with self.assertRaises(ArtifactStoreError) as caught:
            self.store.load(ActiveArtifactRef(artifact_id=ref.artifact_id, version=2))
        self.assertEqual(caught.exception.error_code, "data_precondition_failed")

    def test_a_version_with_no_record_at_all_is_still_missing_context(self) -> None:
        ref = self.lakehouse_v1()
        (self.store.root / ref.artifact_id / "v0001" / "metadata.json").unlink()
        with self.assertRaises(ArtifactStoreError) as caught:
            self.store.load(ref)
        self.assertEqual(caught.exception.error_code, "missing_context")

    def test_the_model_is_told_it_is_a_tool_table_with_its_period_range(self) -> None:
        described = active_metadata(self.store.load(self.lakehouse_v1()))
        assert described is not None
        self.assertEqual(described["producer"], {"tool": "lakehouse"})
        self.assertEqual(described["version"], 1)
        self.assertEqual(
            (described["start_month"], described["end_month"]), ("2021-01", "2026-06")
        )
        self.assertIn(column_name(NPL), described["columns"])

    def test_the_projection_describes_a_tool_table_without_a_script(self) -> None:
        ref = self.lakehouse_v1()
        projection = project_artifact(self.store, ref)
        self.assertIsNone(projection.producer)
        self.assertEqual(projection.tool, "lakehouse")
        self.assertIsNone(projection.parent_version)
        self.assertEqual(projection.row_count, 66)
        assert projection.month_coverage is not None
        self.assertEqual(projection.month_coverage.column, "period")
        self.assertEqual(
            projection.table_sha256, load_table(self.store, ref).metadata.table.sha256
        )


class TheGraphContinuesAToolTableTests(ToolTableTestCase):
    def test_change_point_runs_on_a_lakehouse_table_as_the_next_version(self) -> None:
        v1 = self.lakehouse_v1()
        column = column_name(NPL)
        selector = FixedSelector(
            [SelectorOutcome(ExecuteSelection(
                decision="execute", script_ref=CHANGE_POINT, arguments={"column": column},
            ))],
            seen=[],
        )
        answer = self.ask(
            selector, "Takipteki alacakların seviyesi ne zaman değişti?", v1, "run_cp"
        )
        self.assertIn(
            answer.status, {ExecutionStatus.OK, ExecutionStatus.INCONCLUSIVE}, answer.error_code
        )
        self.assertIsNone(answer.error_code)
        self.assertEqual(answer.selected_script, CHANGE_POINT)
        self.assertEqual(selector.seen[0]["producer"], {"tool": "lakehouse"})

        table_v2 = next(item for item in answer.artifacts if item.kind == "table")
        self.assertEqual((table_v2.artifact_id, table_v2.version), (v1.artifact_id, 2))
        self.assertEqual(table_v2.parent, v1)

        v1_sha = load_table(self.store, v1).metadata.table.sha256
        version_dir = self.store.root / v1.artifact_id / "v0002"
        evidence = json.loads((version_dir / "evidence.json").read_text(encoding="utf-8"))
        self.assertEqual(evidence["input_table_sha256"], v1_sha)
        self.assertEqual(evidence["series_ids"], [NPL])
        self.assertTrue(evidence["verification"]["safe_to_synthesize"])

        loaded_v2 = self.store.load(ActiveArtifactRef(artifact_id=v1.artifact_id, version=2))
        self.assertEqual(loaded_v2.producer, CHANGE_POINT)
        self.assertEqual(loaded_v2.parent, v1)
        self.assertEqual(loaded_v2.columns[0], "period")
        self.assertEqual(loaded_v2.columns[-1], f"regime_{column}")
        # v1 is untouched and still reads back as the tool wrote it.
        self.assertEqual(load_table(self.store, v1).metadata.table.sha256, v1_sha)
        self.assertEqual(project_artifact(self.store, loaded_v2.ref).parent_version, 1)

    def test_a_recipe_that_needs_a_particular_parent_refuses_a_tool_table(self) -> None:
        v1 = self.lakehouse_v1()
        selector = FixedSelector(
            [SelectorOutcome(ExecuteSelection(
                decision="execute", script_ref=Q02, arguments={"base_month": "2024-06"},
            ))],
            seen=[],
        )
        answer = self.ask(selector, "2024 Haziran fiyatlarıyla reel hale getir", v1, "run_q02")
        self.assertIs(answer.status, ExecutionStatus.INVALID)
        self.assertEqual(answer.error_code, "missing_context")
        self.assertEqual(answer.artifacts, [])
        self.assertFalse((self.store.root / v1.artifact_id / "v0002").exists())


if __name__ == "__main__":
    unittest.main()
