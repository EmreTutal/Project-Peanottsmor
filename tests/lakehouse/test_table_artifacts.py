"""Publishing a table for a producer that is not a recipe.

Section 4 of the tool contract called `save_table` "the first thing to
implement; every tool depends on it", and section 5b recorded what was built
instead: `ArtifactStore.publish_analysis`, which wants an `AnalysisPayload` and an
`ToolInvocation`. A tool has neither. The choice was between bending a tool
call into that record -- writing a `ScriptRef` for a recipe that never ran --
and giving a published table its own description. The second, because the first
would put a false producer into the artifact record and every reader downstream
would believe it.

What is held to the recipe path's behaviour, deliberately: the same artifact id
on a continuation, the next free version under that id, the parent recorded, an
existing version directory stepped over rather than overwritten, the write
atomic through `runtime/tmp`, and the table's own sha256 checked on the way back
in. Both paths take that version from `_next_version`, so the rule is one rule.
"""

from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from pathlib import Path

from peanottsmor.catalog import load_catalog
from peanottsmor.contracts import ActiveArtifactRef
from peanottsmor.evidence.artifacts import (
    ArtifactStore,
    ArtifactStoreError,
    _next_version,
    load_table,
    publish_table,
)
from peanottsmor.lakehouse import build_series_table
from peanottsmor.tools import LakehouseToolRequest, run_lakehouse

ROOT = Path(__file__).resolve().parents[2]
CREDIT = "bddk.housing_loans.total"
RATE = "evds.housing_loan_rate"


def a_table(start: str = "2021-02", end: str = "2021-06"):
    return build_series_table(
        (CREDIT, RATE),
        catalog=load_catalog(ROOT),
        repo_root=ROOT,
        start_period=start,
        end_period=end,
    )


class ArtifactStoreTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="artifacts_"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.store = ArtifactStore(
            ROOT, artifact_root=self.tmp / "artifacts", temp_root=self.tmp / "tmp"
        )

    def publish(self, table, **kwargs):
        defaults = {
            "run_id": "run_1",
            "producer_kind": "tool",
            "producer": "lakehouse",
        }
        return publish_table(self.store, table=table, **{**defaults, **kwargs})


class TheTableStoreTests(ArtifactStoreTestCase):
    def test_a_published_table_reads_back_value_for_value(self) -> None:
        table = a_table()
        meta = self.publish(table)
        loaded = load_table(self.store, meta.active_ref)

        self.assertEqual(loaded.metadata.producer, "lakehouse")
        self.assertEqual(loaded.metadata.producer_kind, "tool")
        self.assertEqual(len(loaded.rows), len(table.rows))
        for published, original in zip(loaded.rows, table.rows, strict=True):
            self.assertEqual(published, dict(original))

    def test_a_null_survives_the_round_trip_as_a_null(self) -> None:
        """Section 3: never `0`, never interpolated, and never the text None."""

        table = a_table()
        holed = table.model_copy(
            update={
                "rows": (
                    {**table.rows[0], "bddk_housing_loans_total": None},
                    *table.rows[1:],
                )
            }
        )
        meta = self.publish(holed)
        written = (
            self.store.root / meta.artifact_id / "v0001" / "table.csv"
        ).read_text(encoding="utf-8")
        self.assertNotIn("None", written)
        loaded = load_table(self.store, meta.active_ref)
        self.assertIsNone(loaded.rows[0]["bddk_housing_loans_total"])

    def test_a_continuation_keeps_the_id_and_records_its_parent(self) -> None:
        first = self.publish(a_table())
        second = self.publish(
            a_table("2021-02", "2021-08"), run_id="run_2", parent=first.active_ref
        )
        self.assertEqual(second.artifact_id, first.artifact_id)
        self.assertEqual(second.version, 2)
        self.assertEqual(second.parent, first.active_ref)
        # v1 still reads back as it was cited.
        self.assertEqual(len(load_table(self.store, first.active_ref).rows), 5)

    def test_two_continuations_of_one_parent_both_publish(self) -> None:
        """DQ18 asks to go back to a table and derive something else from it.

        Both children name v1 as their parent and neither overwrites the other,
        so "keep the old version and give me a new one" is a thing the store can
        now do rather than an `execution_failed` blamed on the machine.
        """

        first = self.publish(a_table())
        left = self.publish(
            a_table("2021-02", "2021-08"), run_id="run_2", parent=first.active_ref
        )
        right = self.publish(
            a_table("2021-03", "2021-09"), run_id="run_3", parent=first.active_ref
        )

        self.assertEqual((left.version, right.version), (2, 3))
        self.assertEqual(left.parent, first.active_ref)
        self.assertEqual(right.parent, first.active_ref)
        self.assertEqual(len(load_table(self.store, first.active_ref).rows), 5)

    def test_an_occupied_version_is_stepped_over_never_overwritten(self) -> None:
        first = self.publish(a_table())
        occupied = self.store.root / first.artifact_id / "v0002"
        occupied.mkdir()

        second = self.publish(a_table(), run_id="run_2", parent=first.active_ref)

        self.assertEqual(second.version, 3)
        self.assertEqual(sorted(path.name for path in occupied.iterdir()), [])

    def test_bytes_that_moved_since_they_were_cited_are_refused(self) -> None:
        meta = self.publish(a_table())
        path = self.store.root / meta.artifact_id / "v0001" / "table.csv"
        path.write_text(
            path.read_text(encoding="utf-8") + "2021-07,1,2\n", encoding="utf-8"
        )
        with self.assertRaises(ArtifactStoreError) as caught:
            load_table(self.store, meta.active_ref)
        self.assertEqual(caught.exception.error_code, "data_precondition_failed")

    def test_a_missing_version_is_missing_context_not_a_crash(self) -> None:
        with self.assertRaises(ArtifactStoreError) as caught:
            load_table(self.store, ActiveArtifactRef(artifact_id="nope", version=1))
        self.assertEqual(caught.exception.error_code, "missing_context")

    def test_the_preview_is_a_shape_check_and_not_the_table(self) -> None:
        table = a_table("2021-02", "2026-06")
        meta = self.publish(table)
        self.assertEqual(len(table.rows), 65)
        self.assertEqual(len(meta.preview), 5)
        self.assertEqual(meta.row_count, 65)

    def test_the_metadata_describes_the_columns_the_catalog_resolved(self) -> None:
        meta = self.publish(a_table())
        self.assertEqual(meta.series_ids, (CREDIT, RATE))
        # Credit from day 1, the rate from the medallion Gold slice.
        self.assertEqual(
            meta.snapshot_ids,
            ("day1.p0_monthly@27af3b282d65", "gold.evds_housing_loan_rate@05e4832c8032"),
        )
        self.assertEqual(meta.start_period, "2021-02")
        self.assertEqual(meta.end_period, "2021-06")
        rules = {column.series_id: column.aggregation_rule for column in meta.columns}
        self.assertEqual(rules[CREDIT], "last_observation")
        self.assertEqual(rules[RATE], "mean")

    def test_the_sidecar_is_written_beside_the_table(self) -> None:
        meta = self.publish(a_table())
        version_dir = self.store.root / meta.artifact_id / "v0001"
        self.assertEqual(
            sorted(path.name for path in version_dir.iterdir()),
            ["metadata.json", "table.csv"],
        )
        written = json.loads((version_dir / "metadata.json").read_text(encoding="utf-8"))
        self.assertEqual(written["producer_kind"], "tool")
        self.assertEqual(written["table"]["sha256"], meta.table.sha256)

    def test_an_empty_table_is_refused(self) -> None:
        empty = a_table().model_copy(update={"rows": ()})
        with self.assertRaises(ArtifactStoreError):
            self.publish(empty)


class TheToolPublishesTests(ArtifactStoreTestCase):
    def test_the_tool_reports_the_id_it_actually_wrote(self) -> None:
        call = run_lakehouse(
            LakehouseToolRequest(
                series_ids=(CREDIT, RATE), start_month="2021-02", end_month="2021-06"
            ),
            catalog=load_catalog(ROOT),
            repo_root=ROOT,
            store=self.store,
            run_id="run_7",
        )
        self.assertEqual(call.result.artifact_ids, [call.artifact.artifact_id])
        self.assertEqual(call.result.summary["artifact_version"], 1)
        self.assertEqual(call.result.summary["table_sha256"], call.artifact.table.sha256)
        loaded = load_table(self.store, call.artifact.active_ref)
        self.assertEqual(len(loaded.rows), 5)
        active = self.store.load(call.artifact.active_ref)
        self.assertEqual(
            active.evidence["runtime_column_semantics"]["bddk_housing_loans_total"]["status"],
            "ready",
        )

    def test_without_a_store_it_claims_no_artifact(self) -> None:
        call = run_lakehouse(
            LakehouseToolRequest(
                series_ids=(CREDIT,), start_month="2021-02", end_month="2021-06"
            ),
            catalog=load_catalog(ROOT),
            repo_root=ROOT,
        )
        self.assertEqual(call.result.artifact_ids, [])
        self.assertIsNone(call.artifact)
        self.assertIsNotNone(call.table)


if __name__ == "__main__":
    unittest.main()


class TheSharedVersionRuleTests(ArtifactStoreTestCase):
    """`_next_version` is what both publish paths call, so it is pinned alone.

    The recipe path and the tool path each ask it for the number; testing the
    rule once here keeps them from drifting into two rules that happen to agree.
    """

    def test_a_first_continuation_follows_its_parent(self) -> None:
        directory = self.store.root / "artifact_x"
        directory.mkdir(parents=True)
        (directory / "v0001").mkdir()

        parent = ActiveArtifactRef(artifact_id="artifact_x", version=1)

        self.assertEqual(_next_version(directory, parent), 2)

    def test_a_second_branch_of_one_parent_takes_the_next_free_number(self) -> None:
        directory = self.store.root / "artifact_x"
        directory.mkdir(parents=True)
        for name in ("v0001", "v0002", "v0003"):
            (directory / name).mkdir()

        parent = ActiveArtifactRef(artifact_id="artifact_x", version=1)

        # Branching from v1 while v2 and v3 exist continues the numbering
        # rather than colliding with a sibling that already published.
        self.assertEqual(_next_version(directory, parent), 4)

    def test_a_parent_beyond_what_is_on_disk_still_moves_forward(self) -> None:
        directory = self.store.root / "artifact_x"
        directory.mkdir(parents=True)

        parent = ActiveArtifactRef(artifact_id="artifact_x", version=7)

        # Nothing on disk, but a version is never handed out below its parent.
        self.assertEqual(_next_version(directory, parent), 8)
