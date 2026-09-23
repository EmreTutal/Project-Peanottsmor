"""A cross-dataset join must not mix in other series sharing either file.

`tools/lakehouse.py::run_lakehouse` routes any two-series request spanning
two different `dataset_id`s through `join.py::validate_join` /
`execute_validated_join`, which read each side's dataset file directly --
not through `tables.py`'s per-series binding path. Once a dataset file can
hold more than one series (an EVDS datagroup Parquet, a BDDK weekly file),
reading it unfiltered for a join computes cardinality and produces output
over every series in the file, not just the two requested: exactly the same
"last row wins" failure `test_multi_series_dataset_binding.py` pins for the
single-dataset path, reachable here for any ordinary two-source comparison
question (an EVDS rate against a BDDK stock, say) once both live in
multi-series files. This module pins the join-path fix.
"""

from __future__ import annotations

import csv
import tempfile
import unittest
from pathlib import Path

from peanottsmor.contracts import CatalogStatus, SeriesMeta
from peanottsmor.contracts.common import CumulationType, Frequency, MeasureType, TrustLevel
from peanottsmor.lakehouse import (
    AlignmentPolicy,
    JoinCandidate,
    build_schema_snapshot,
    execute_validated_join,
    issue_schema_capability,
    validate_join,
)
from peanottsmor.validation.dataset import file_sha256

ROOT = Path(__file__).resolve().parents[2]


def _write_shared_file(path: Path, rows: list[tuple[str, str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(["series_id", "period", "value"])
        writer.writerows(rows)


def _write_datasets_csv(root: Path, rows: list[dict[str, str]]) -> None:
    path = root / "data" / "catalog" / "datasets.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "dataset_id", "relative_path", "kind", "period_encoding",
        "period_columns", "period_grain", "entity_column", "aggregate_entities",
    ]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def _write_bindings_csv(root: Path, rows: list[dict[str, str]]) -> None:
    path = root / "data" / "catalog" / "series_bindings.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "series_id", "dataset_id", "column", "row_filter_column", "row_filter_value",
        "recompute_dataset_id", "recompute_column", "notes",
    ]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def _meta(series_id: str) -> SeriesMeta:
    return SeriesMeta(
        series_id=series_id,
        source="evds",
        source_series_code="TEST",
        name_tr=series_id,
        frequency=Frequency.MONTHLY,
        native_frequency=Frequency.MONTHLY,
        measure_type=MeasureType.STOCK,
        cumulation=CumulationType.NONE,
        unit="unit",
        coverage_start="2021-01",
        coverage_end="2021-03",
        status=CatalogStatus.READY,
        aggregation_rule="as_is",
        catalog_revision="test@1",
        trust=TrustLevel.AUTHORITATIVE,
    )


class TwoMultiSeriesFilesFixture:
    """Two physical files, each sharing two series, joined across files."""

    def __enter__(self) -> "TwoMultiSeriesFilesFixture":
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

        left_relative = "data/test/left/left_shared.csv"
        right_relative = "data/test/right/right_shared.csv"
        _write_shared_file(
            self.root / left_relative,
            [
                ("test.left.wanted", "2021-01", "10"),
                ("test.left.wanted", "2021-02", "11"),
                ("test.left.wanted", "2021-03", "12"),
                # A decoy series in the same file, at values that would be
                # obviously wrong if it leaked into the join output.
                ("test.left.decoy", "2021-01", "9999"),
                ("test.left.decoy", "2021-02", "9999"),
                ("test.left.decoy", "2021-03", "9999"),
            ],
        )
        _write_shared_file(
            self.root / right_relative,
            [
                ("test.right.wanted", "2021-01", "500"),
                ("test.right.wanted", "2021-02", "510"),
                ("test.right.wanted", "2021-03", "520"),
                ("test.right.decoy", "2021-01", "-1"),
                ("test.right.decoy", "2021-02", "-1"),
                ("test.right.decoy", "2021-03", "-1"),
            ],
        )
        for relative in (left_relative, right_relative):
            checksums = self.root / Path(relative).parent / "CHECKSUMS.sha256"
            checksums.write_text(
                f"{file_sha256(self.root / relative)}  {relative}\n", encoding="utf-8"
            )
        _write_datasets_csv(
            self.root,
            [
                {
                    "dataset_id": "test.left_shared",
                    "relative_path": left_relative,
                    "kind": "series",
                    "period_encoding": "iso_month",
                    "period_columns": "period",
                    "period_grain": "monthly",
                    "entity_column": "",
                    "aggregate_entities": "",
                },
                {
                    "dataset_id": "test.right_shared",
                    "relative_path": right_relative,
                    "kind": "series",
                    "period_encoding": "iso_month",
                    "period_columns": "period",
                    "period_grain": "monthly",
                    "entity_column": "",
                    "aggregate_entities": "",
                },
            ],
        )
        series_ids = (
            "test.left.wanted", "test.left.decoy",
            "test.right.wanted", "test.right.decoy",
        )
        _write_bindings_csv(
            self.root,
            [
                {
                    "series_id": series_id,
                    "dataset_id": "test.left_shared" if series_id.startswith("test.left") else "test.right_shared",
                    "column": "value",
                    "row_filter_column": "series_id",
                    "row_filter_value": series_id,
                    "recompute_dataset_id": "",
                    "recompute_column": "",
                    "notes": "",
                }
                for series_id in series_ids
            ],
        )
        self.catalog = tuple(_meta(series_id) for series_id in series_ids)
        return self

    def __exit__(self, *exc_info: object) -> None:
        self._tmp.cleanup()


class CrossDatasetJoinDoesNotLeakOtherSeriesTests(unittest.TestCase):
    def test_validate_join_cardinality_is_computed_on_the_filtered_series_only(self) -> None:
        with TwoMultiSeriesFilesFixture() as fixture:
            left_snapshot = build_schema_snapshot(fixture.root, "test.left_shared")
            right_snapshot = build_schema_snapshot(fixture.root, "test.right_shared")
            candidate = JoinCandidate(
                left_series_id="test.left.wanted",
                right_series_id="test.right.wanted",
                left_snapshot=left_snapshot,
                right_snapshot=right_snapshot,
                alignment_policy=AlignmentPolicy.INTERSECTION,
            )
            result = validate_join(candidate, fixture.root)
            self.assertTrue(result.passed, result.refusal_reason)
            # 3 aligned months -- not 6, which is what computing cardinality
            # over both series in each file (unfiltered) would have counted,
            # and not a `join_cardinality_violation` refusal either (each
            # file's two series together *do* repeat "2021-01" etc, which a
            # naive unfiltered read would see as a duplicate key).
            self.assertEqual(result.resulting_row_count, 3)

    def test_execute_validated_join_returns_only_the_requested_series_values(self) -> None:
        with TwoMultiSeriesFilesFixture() as fixture:
            left_snapshot = build_schema_snapshot(fixture.root, "test.left_shared")
            right_snapshot = build_schema_snapshot(fixture.root, "test.right_shared")
            left_cap = issue_schema_capability(left_snapshot)
            right_cap = issue_schema_capability(right_snapshot)
            candidate = JoinCandidate(
                left_series_id="test.left.wanted",
                right_series_id="test.right.wanted",
                left_snapshot=left_snapshot,
                right_snapshot=right_snapshot,
                alignment_policy=AlignmentPolicy.INTERSECTION,
            )
            validation = validate_join(candidate, fixture.root)
            self.assertTrue(validation.passed, validation.refusal_reason)

            joined = execute_validated_join(
                fixture.root,
                validation.capability_ref,
                left_snapshot,
                right_snapshot,
                left_cap,
                right_cap,
            )
            values_left = {row["month_start"]: row["test.left.wanted"] for row in joined["rows"]}
            values_right = {row["month_start"]: row["test.right.wanted"] for row in joined["rows"]}
            self.assertEqual(values_left, {"2021-01": "10", "2021-02": "11", "2021-03": "12"})
            self.assertEqual(values_right, {"2021-01": "500", "2021-02": "510", "2021-03": "520"})
            # The decoy series' values (9999 / -1) must appear nowhere.
            self.assertNotIn("9999", str(joined["rows"]))
            self.assertNotIn("'-1'", str(joined["rows"]))
