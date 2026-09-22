"""A physical file holding several series must never let one series' row set
silently include another's.

Real BDDK weekly and EVDS Gold files pack many series into one Parquet file
(a weekly file holds ~300 series, an EVDS datagroup file dozens), each row
carrying a `series_id` column that says which. Before the row-selector
(`SeriesBinding.row_filter_column`/`row_filter_value`, `datasets.filter_rows`)
was added, binding a series onto such a file with no selector would silently
merge every series' rows -- the last row for each period, from whichever
series happened to sort last, would win. This module pins the fix: every
series reads only its own rows, and a binding without a selector onto a
multi-series file is refused outright rather than producing a plausible but
wrong table.
"""

from __future__ import annotations

import csv
import shutil
import tempfile
import unittest
from pathlib import Path

from peanottsmor.contracts import CatalogStatus, SeriesMeta
from peanottsmor.contracts.common import CumulationType, Frequency, MeasureType, TrustLevel
from peanottsmor.lakehouse import LakehouseError, bind_series, build_series_table, column_name
from peanottsmor.validation.dataset import file_sha256

ROOT = Path(__file__).resolve().parents[2]

# Three series sharing one physical file, exactly as an EVDS datagroup or a
# BDDK weekly file does: one `series_id` column, one shared `value` column.
_ROWS = (
    ("evds.test.alpha", "2021-01", "10"),
    ("evds.test.alpha", "2021-02", "11"),
    ("evds.test.beta", "2021-01", "200"),
    ("evds.test.beta", "2021-02", "210"),
    ("evds.test.gamma", "2021-01", "3000"),
    ("evds.test.gamma", "2021-02", "3100"),
)


def _write_dataset_csv(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(["series_id", "period", "value"])
        writer.writerows(_ROWS)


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
        coverage_end="2021-02",
        status=CatalogStatus.READY,
        aggregation_rule="as_is",
        catalog_revision="test@1",
        trust=TrustLevel.AUTHORITATIVE,
    )


class MultiSeriesFileFixture:
    """A temp repo root with one physical file holding three series."""

    #: When True, the bindings onto the shared file carry no row selector --
    #: the exact bug shape being pinned as a refusal.
    def __init__(self, *, with_selectors: bool) -> None:
        self._with_selectors = with_selectors

    def __enter__(self) -> "MultiSeriesFileFixture":
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        relative = "data/test/shared.csv"
        _write_dataset_csv(self.root / relative)
        (self.root / "data" / "test" / "CHECKSUMS.sha256").write_text(
            f"{file_sha256(self.root / relative)}  {relative}\n", encoding="utf-8"
        )
        _write_datasets_csv(
            self.root,
            [
                {
                    "dataset_id": "test.shared",
                    "relative_path": relative,
                    "kind": "series",
                    "period_encoding": "iso_month",
                    "period_columns": "period",
                    "period_grain": "monthly",
                    "entity_column": "",
                    "aggregate_entities": "",
                }
            ],
        )
        series_ids = ("evds.test.alpha", "evds.test.beta", "evds.test.gamma")
        _write_bindings_csv(
            self.root,
            [
                {
                    "series_id": series_id,
                    "dataset_id": "test.shared",
                    "column": "value",
                    "row_filter_column": "series_id" if self._with_selectors else "",
                    "row_filter_value": series_id if self._with_selectors else "",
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


class EachSeriesReadsOnlyItsOwnRowsTests(unittest.TestCase):
    def test_three_series_in_one_file_each_return_their_own_values(self) -> None:
        with MultiSeriesFileFixture(with_selectors=True) as fixture:
            for series_id, expected in (
                ("evds.test.alpha", (10.0, 11.0)),
                ("evds.test.beta", (200.0, 210.0)),
                ("evds.test.gamma", (3000.0, 3100.0)),
            ):
                with self.subTest(series=series_id):
                    table = build_series_table(
                        (series_id,),
                        catalog=fixture.catalog,
                        repo_root=fixture.root,
                        start_period="2021-01",
                        end_period="2021-02",
                    )
                    column = column_name(series_id)
                    self.assertEqual(table.periods, ("2021-01", "2021-02"))
                    self.assertEqual(
                        (table.rows[0][column], table.rows[1][column]), expected
                    )

    def test_requesting_two_of_the_three_does_not_leak_the_third(self) -> None:
        with MultiSeriesFileFixture(with_selectors=True) as fixture:
            table = build_series_table(
                ("evds.test.alpha", "evds.test.beta"),
                catalog=fixture.catalog,
                repo_root=fixture.root,
                start_period="2021-01",
                end_period="2021-02",
            )
            alpha = column_name("evds.test.alpha")
            beta = column_name("evds.test.beta")
            self.assertEqual(table.rows[0][alpha], 10.0)
            self.assertEqual(table.rows[0][beta], 200.0)
            self.assertNotIn(column_name("evds.test.gamma"), table.rows[0])


class PerSeriesDatasetIdSharingOneFileFixture:
    """Three series, each its own `dataset_id` (the invariant every other
    BDDK/EVDS family uses), all pointing at the one shared physical file --
    the shape Phase 2/4 admission actually registers for weekly/FinTürk/EVDS."""

    def __enter__(self) -> "PerSeriesDatasetIdSharingOneFileFixture":
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        relative = "data/test/shared.csv"
        _write_dataset_csv(self.root / relative)
        (self.root / "data" / "test" / "CHECKSUMS.sha256").write_text(
            f"{file_sha256(self.root / relative)}  {relative}\n", encoding="utf-8"
        )
        series_ids = ("evds.test.alpha", "evds.test.beta", "evds.test.gamma")
        _write_datasets_csv(
            self.root,
            [
                {
                    "dataset_id": series_id,  # one dataset_id per series...
                    "relative_path": relative,  # ...but the same physical file
                    "kind": "series",
                    "period_encoding": "iso_month",
                    "period_columns": "period",
                    "period_grain": "monthly",
                    "entity_column": "",
                    "aggregate_entities": "",
                }
                for series_id in series_ids
            ],
        )
        _write_bindings_csv(
            self.root,
            [
                {
                    "series_id": series_id,
                    "dataset_id": series_id,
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


class PerSeriesDatasetIdStillSharesThePhysicalReadTests(unittest.TestCase):
    def test_each_series_returns_correct_values_despite_distinct_dataset_ids(self) -> None:
        with PerSeriesDatasetIdSharingOneFileFixture() as fixture:
            table = build_series_table(
                ("evds.test.alpha", "evds.test.beta", "evds.test.gamma"),
                catalog=fixture.catalog,
                repo_root=fixture.root,
                start_period="2021-01",
                end_period="2021-02",
            )
            self.assertEqual(table.rows[0][column_name("evds.test.alpha")], 10.0)
            self.assertEqual(table.rows[0][column_name("evds.test.beta")], 200.0)
            self.assertEqual(table.rows[0][column_name("evds.test.gamma")], 3000.0)

    def test_the_shared_file_is_read_from_disk_only_once(self) -> None:
        from unittest import mock

        with PerSeriesDatasetIdSharingOneFileFixture() as fixture:
            import peanottsmor.lakehouse.tables as tables_module

            real_read_dataset = tables_module.read_dataset
            calls = []

            def _counting_read_dataset(repo_root, snapshot):
                calls.append(snapshot.relative_path)
                return real_read_dataset(repo_root, snapshot)

            with mock.patch.object(tables_module, "read_dataset", _counting_read_dataset):
                build_series_table(
                    ("evds.test.alpha", "evds.test.beta", "evds.test.gamma"),
                    catalog=fixture.catalog,
                    repo_root=fixture.root,
                    start_period="2021-01",
                    end_period="2021-02",
                )
            self.assertEqual(len(calls), 1)


class BindingWithoutASelectorIsRefusedTests(unittest.TestCase):
    def test_bind_series_refuses_a_selector_less_binding_onto_a_shared_file(self) -> None:
        with MultiSeriesFileFixture(with_selectors=False) as fixture:
            with self.assertRaises(LakehouseError) as caught:
                bind_series(
                    ("evds.test.alpha",),
                    catalog=fixture.catalog,
                    repo_root=fixture.root,
                )
            self.assertEqual(caught.exception.error_code, "data_precondition_failed")
            self.assertIn("satır seçicisi yok", str(caught.exception))
