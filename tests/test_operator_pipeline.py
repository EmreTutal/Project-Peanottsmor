"""A pipeline end to end: lakehouse, then two operators, one version each.

This is the first test where the composition section 5d described actually
runs -- `[ lakehouse(series_ids, period) -> delta -> pct_change ]` -- so it
holds the claims that only become checkable once the steps are chained:

* three versions under **one** artifact id, each naming the previous as parent,
  so the pipeline is readable backwards without a separate lineage index;
* the snapshot ids identical in all three, because an operator reads no bytes
  from disk and a table two steps deep must still name its sources;
* the phase guard, which is the only thing standing between "derive a number"
  and "derive a number during grounding, where nobody planned it".
"""

from __future__ import annotations

import csv
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from peanottsmor.catalog import load_catalog
from peanottsmor.contracts import Phase, ScriptRef, lift_series_table
from peanottsmor.evidence.artifacts import ArtifactStore, load_table, publish_table
from peanottsmor.lakehouse import build_series_table, column_name
from peanottsmor.orchestration.execution import RunFailure
from peanottsmor.orchestration.operators import apply_operator
from peanottsmor.orchestration.phases import PhaseViolation
from peanottsmor.scripts.registry import build_registry

ROOT = Path(__file__).resolve().parents[1]
CREDIT = "bddk.housing_loans.total"
RATE = "evds.housing_loan_rate"
CREDIT_COLUMN = column_name(CREDIT)

DELTA = ScriptRef(script_id="delta", version="1.0.0")
PCT_CHANGE = ScriptRef(script_id="pct_change", version="1.0.0")
REBASE = ScriptRef(script_id="rebase_index", version="1.0.0")


class PipelineTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="operator_pipeline_"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.store = ArtifactStore(
            ROOT, artifact_root=self.tmp / "artifacts", temp_root=self.tmp / "tmp"
        )
        self.registry = build_registry()
        self.table = lift_series_table(
            build_series_table(
                (CREDIT, RATE),
                catalog=load_catalog(ROOT),
                repo_root=ROOT,
                start_period="2021-02",
                end_period="2021-06",
            )
        )

    def step(self, script_ref, arguments, table, parent, **kwargs):
        return apply_operator(
            script_ref=script_ref,
            arguments=arguments,
            table=table,
            phase=kwargs.pop("phase", Phase.RECIPE_EXECUTION),
            run_id="run_1",
            registry=self.registry,
            artifact_store=kwargs.pop("artifact_store", self.store),
            parent=parent,
            **kwargs,
        )

    def version_dir(self, artifact_id: str, version: int) -> Path:
        return self.store.root / artifact_id / f"v{version:04d}"


class ThreeVersionsOneArtifactTests(PipelineTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.v1 = publish_table(
            self.store,
            run_id="run_1",
            producer_kind="tool",
            producer="lakehouse",
            table=self.table,
        )
        self.after_delta = self.step(
            DELTA, {"column": CREDIT_COLUMN}, self.table, self.v1.active_ref
        )
        self.after_pct = self.step(
            PCT_CHANGE,
            {"column": CREDIT_COLUMN},
            self.after_delta.table,
            self.after_delta.artifact.active_ref,
        )

    def test_each_step_writes_the_next_version_of_the_same_artifact(self) -> None:
        versions = [
            self.v1.version,
            self.after_delta.artifact.version,
            self.after_pct.artifact.version,
        ]
        ids = {
            self.v1.artifact_id,
            self.after_delta.artifact.artifact_id,
            self.after_pct.artifact.artifact_id,
        }

        self.assertEqual(versions, [1, 2, 3])
        self.assertEqual(len(ids), 1)

    def test_every_version_names_the_one_before_it(self) -> None:
        self.assertIsNone(self.v1.parent)
        self.assertEqual(self.after_delta.artifact.parent, self.v1.active_ref)
        self.assertEqual(
            self.after_pct.artifact.parent, self.after_delta.artifact.active_ref
        )

    def test_three_version_directories_exist_on_disk(self) -> None:
        artifact_dir = self.store.root / self.v1.artifact_id

        self.assertEqual(
            sorted(path.name for path in artifact_dir.iterdir()),
            ["v0001", "v0002", "v0003"],
        )

    def test_the_producer_is_the_operator_not_a_tool(self) -> None:
        # Bending an operator into a tool name would write a producer that
        # never ran, and every reader downstream would believe it.
        self.assertEqual(self.after_delta.artifact.producer_kind, "script")
        self.assertEqual(self.after_delta.artifact.producer, "delta@1.0.0")

    def test_the_snapshots_are_identical_in_all_three_versions(self) -> None:
        # An operator adds no bytes from disk. If these ever grew or emptied,
        # a published number would have lost its traceable source.
        self.assertEqual(self.after_delta.artifact.snapshot_ids, self.v1.snapshot_ids)
        self.assertEqual(self.after_pct.artifact.snapshot_ids, self.v1.snapshot_ids)
        self.assertTrue(self.v1.snapshot_ids)

    def test_the_last_version_holds_the_source_and_both_derived_columns(self) -> None:
        table_csv = self.version_dir(self.after_pct.artifact.artifact_id, 3) / "table.csv"
        with table_csv.open(encoding="utf-8") as handle:
            header = next(csv.reader(handle))

        self.assertEqual(
            header,
            [
                "period",
                CREDIT_COLUMN,
                column_name(RATE),
                f"{CREDIT_COLUMN}_delta",
                f"{CREDIT_COLUMN}_pct_change",
            ],
        )

    def test_the_metadata_records_which_operator_made_each_column(self) -> None:
        metadata = json.loads(
            (
                self.version_dir(self.after_pct.artifact.artifact_id, 3)
                / "metadata.json"
            ).read_text(encoding="utf-8")
        )

        producers = [
            column["producer"]["script_id"] for column in metadata["derived_columns"]
        ]
        self.assertEqual(producers, ["delta", "pct_change"])
        self.assertEqual(
            [step["produced_column"] for step in metadata["lineage"]],
            [f"{CREDIT_COLUMN}_delta", f"{CREDIT_COLUMN}_pct_change"],
        )

    def test_the_published_table_reads_back_value_for_value(self) -> None:
        loaded = load_table(self.store, self.after_pct.artifact.active_ref)

        self.assertEqual(len(loaded.rows), len(self.after_pct.table.rows))
        for published, produced in zip(
            loaded.rows, self.after_pct.table.rows, strict=True
        ):
            self.assertEqual(published, dict(produced))

    def test_the_first_version_still_describes_a_plain_lakehouse_table(self) -> None:
        # The fields are defaulted, so a table nobody derived from says so
        # rather than carrying an empty pipeline it never had.
        self.assertEqual(self.v1.derived_columns, ())
        self.assertEqual(self.v1.lineage, ())


class RunningWithoutPublishingTests(PipelineTestCase):
    def test_an_operator_without_a_store_still_returns_its_table(self) -> None:
        # The orchestrator sometimes needs the table before it is willing to
        # publish anything, exactly as `run_lakehouse` allows.
        call = self.step(
            DELTA, {"column": CREDIT_COLUMN}, self.table, None, artifact_store=None
        )

        self.assertIsNone(call.artifact)
        self.assertEqual(len(call.table.derived_columns), 1)

    def test_warnings_survive_the_action_boundary(self) -> None:
        rows = [dict(row) for row in self.table.rows]
        rows[0][CREDIT_COLUMN] = 0.0
        zeroed = self.table.model_copy(update={"rows": tuple(rows)})

        call = self.step(
            PCT_CHANGE, {"column": CREDIT_COLUMN}, zeroed, None, artifact_store=None
        )

        self.assertEqual(len(call.warnings_tr), 1)
        self.assertIn("sıfır", call.warnings_tr[0])


class TheGuardTests(PipelineTestCase):
    def test_deriving_during_grounding_is_refused(self) -> None:
        # `lakehouse` is allowed in grounding because asking whether a series
        # exists is exploration. Deriving is not: the column would be a
        # computation nobody planned, citable by a later step.
        with self.assertRaises(PhaseViolation):
            self.step(
                DELTA,
                {"column": CREDIT_COLUMN},
                self.table,
                None,
                phase=Phase.SERIES_GROUNDING,
                artifact_store=None,
            )

    def test_deriving_during_synthesis_is_refused(self) -> None:
        with self.assertRaises(PhaseViolation):
            self.step(
                DELTA,
                {"column": CREDIT_COLUMN},
                self.table,
                None,
                phase=Phase.SYNTHESIS,
                artifact_store=None,
            )

    def test_a_phase_violation_is_not_dressed_up_as_a_run_failure(self) -> None:
        # It is our protocol error, not something a planner can repair, and the
        # ordinary failure path would make it look routine.
        with self.assertRaises(PhaseViolation):
            self.step(
                DELTA,
                {"column": CREDIT_COLUMN},
                self.table,
                None,
                phase=Phase.METHOD_GROUNDING,
                artifact_store=None,
            )


class RefusalsThroughTheActionTests(PipelineTestCase):
    def test_an_unregistered_operator_fails_with_a_stated_code(self) -> None:
        with self.assertRaises(RunFailure) as caught:
            self.step(
                ScriptRef(script_id="winsorize", version="1.0.0"),
                {"column": CREDIT_COLUMN},
                self.table,
                None,
                artifact_store=None,
            )

        self.assertEqual(caught.exception.error_code, "script_not_registered")

    def test_a_recipe_asked_for_as_an_operator_is_refused(self) -> None:
        with self.assertRaises(RunFailure) as caught:
            self.step(
                ScriptRef(script_id="deflate_housing_credit", version="1.0.0"),
                {},
                self.table,
                None,
                artifact_store=None,
            )

        self.assertEqual(caught.exception.error_code, "script_not_registered")

    def test_bad_arguments_fail_before_the_operator_runs(self) -> None:
        with self.assertRaises(RunFailure) as caught:
            self.step(
                DELTA,
                {"kolon": CREDIT_COLUMN},
                self.table,
                None,
                artifact_store=None,
            )

        self.assertEqual(caught.exception.error_code, "arguments_invalid")

    def test_an_operator_refusal_keeps_the_code_the_operator_gave(self) -> None:
        with self.assertRaises(RunFailure) as caught:
            self.step(
                DELTA,
                {"column": "housing_loans"},
                self.table,
                None,
                artifact_store=None,
            )

        self.assertEqual(caught.exception.error_code, "column_not_found")

    def test_a_base_period_outside_the_window_is_invalid_not_an_error(self) -> None:
        # The planner can narrow or move the base; that makes it repairable.
        with self.assertRaises(RunFailure) as caught:
            self.step(
                REBASE,
                {"column": CREDIT_COLUMN, "base_period": "2019-01"},
                self.table,
                None,
                artifact_store=None,
            )

        self.assertEqual(caught.exception.error_code, "base_period_out_of_range")
        self.assertEqual(caught.exception.status.value, "invalid")


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
