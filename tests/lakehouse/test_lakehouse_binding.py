"""Binding a registered series to the bytes that hold it, and reading a panel.

`test_series_resolution.py` covers the question "may this series be used?".
These tests cover the one after it: "where does it live, and what comes back".

The cases worth stating outright, because each is a decision someone could
reasonably have made the other way:

* Two BDDK housing-loan series exist and must stay apart. The weekly-bulletin
  one is the last Friday of the month; the monthly-bulletin one is month end.
  They disagree in every one of the 66 months. Merging them under one id would
  make the published number depend on which file was read.
* A panel is not a series. FinTurk is province x quarter and refuses to enter a
  wide time-series table until an entity is named.
* Joins are outer, so `YURT DISI` survives a join with the 81-province
  population panel carrying NULL branch counts rather than vanishing.
* Q01 and Q02 read through `validation/dataset.py`, untouched by any of this.
  The last test pins the two paths to the same numbers, so the day a recipe
  moves onto the lakehouse the move is provably value-preserving.
"""

from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path

from peanottsmor.catalog import load_catalog
from peanottsmor.contracts import DatasetKind, DatasetSnapshot, Frequency, PeriodEncoding
from peanottsmor.lakehouse import (
    LakehouseError,
    bind_series,
    build_panel_table,
    build_series_table,
    column_name,
    dataset_coverage,
    filter_rows,
    load_bindings,
    load_datasets,
    read_dataset,
    reduce_panel_to_series,
)
from peanottsmor.normalization.silver_io import read_table_columns
from peanottsmor.validation import load_housing_dataset
from peanottsmor.validation.dataset import file_sha256

ROOT = Path(__file__).resolve().parents[2]


class TheDatasetRegistryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.datasets = load_datasets(ROOT)

    def test_every_registered_dataset_is_present_and_hashed(self) -> None:
        self.assertGreaterEqual(len(self.datasets), 13)
        for dataset_id, snapshot in self.datasets.items():
            with self.subTest(dataset=dataset_id):
                self.assertTrue((ROOT / snapshot.relative_path).is_file())
                self.assertRegex(snapshot.snapshot_id, r"^[\w.]+@[0-9a-f]{12}$")

    def test_a_panel_declares_its_entity_axis(self) -> None:
        panel = self.datasets["full_v1.finturk_credits"]
        self.assertIs(panel.kind, DatasetKind.PANEL)
        self.assertEqual(panel.entity_column, "sehir")
        self.assertIn("YURT DIŞI", panel.aggregate_entities)

    def test_the_population_panel_has_no_abroad_row(self) -> None:
        # Registered explicitly because a join with the credit panel depends on
        # it: 81 provinces there, 82 here.
        self.assertEqual(
            self.datasets["full_v1.finturk_population_branches"].aggregate_entities, ()
        )

    def test_a_weekly_dataset_keeps_the_day_in_its_period(self) -> None:
        # `load_datasets` no longer scans every row for file-level coverage
        # (dataset_coverage() below is the explicit, opt-in way to ask for
        # that); this pins the same distinction -- weekly keeps the day,
        # monthly does not -- through `dataset_coverage` directly.
        weekly_start, _ = dataset_coverage(ROOT, self.datasets["full_v1.bddk_weekly"])
        monthly_start, _ = dataset_coverage(ROOT, self.datasets["full_v1.bddk_monthly"])
        self.assertRegex(str(weekly_start), r"^\d{4}-\d{2}-\d{2}$")
        self.assertRegex(str(monthly_start), r"^\d{4}-\d{2}$")

    def test_a_panel_with_a_duplicate_period_entity_key_fails_closed(self) -> None:
        temp_root = ROOT / "runtime" / "tmp"
        temp_root.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="duplicate_panel_", dir=temp_root) as name:
            tmp = Path(name)
            path = tmp / "panel.csv"
            path.write_text(
                "yil,ay,sehir,deger\n2021,3,ADANA,1\n2021,3,ADANA,2\n",
                encoding="utf-8",
            )
            snapshot = DatasetSnapshot(
                dataset_id="test.duplicate_panel",
                relative_path="panel.csv",
                kind=DatasetKind.PANEL,
                period_encoding=PeriodEncoding.YEAR_MONTH_PAIR,
                period_columns=("yil", "ay"),
                period_grain=Frequency.QUARTERLY,
                entity_column="sehir",
                sha256=file_sha256(path),
            )
            # `read_dataset` itself no longer enforces panel-key uniqueness --
            # a file shared by several series legitimately repeats
            # (period, entity) once per series until `filter_rows` selects
            # one. The check now runs there, on the rows a series is
            # actually read from; an empty selector ("whole file is one
            # series") still gets it, as this single-series fixture shows.
            with self.assertRaises(LakehouseError) as caught:
                filter_rows(read_dataset(tmp, snapshot), "", "")
            self.assertEqual(caught.exception.error_code, "data_precondition_failed")
            self.assertIn("yinelenen panel anahtari", str(caught.exception))

    def test_a_series_with_duplicate_period_and_no_row_selector_fails_closed(self) -> None:
        temp_root = ROOT / "runtime" / "tmp"
        temp_root.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="duplicate_series_", dir=temp_root) as name:
            tmp = Path(name)
            path = tmp / "series.csv"
            path.write_text(
                "yil,ay,deger\n2021,3,1\n2021,3,2\n",
                encoding="utf-8",
            )
            snapshot = DatasetSnapshot(
                dataset_id="test.duplicate_series",
                relative_path="series.csv",
                kind=DatasetKind.SERIES,
                period_encoding=PeriodEncoding.YEAR_MONTH_PAIR,
                period_columns=("yil", "ay"),
                period_grain=Frequency.MONTHLY,
                sha256=file_sha256(path),
            )
            with self.assertRaises(LakehouseError) as caught:
                filter_rows(read_dataset(tmp, snapshot), "", "")
            self.assertEqual(caught.exception.error_code, "data_precondition_failed")
            self.assertIn("yinelenen dönem", str(caught.exception))

    def test_the_snapshot_id_comes_from_the_bytes_not_the_registry(self) -> None:
        temp_root = ROOT / "runtime" / "tmp"
        temp_root.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="lake_", dir=temp_root) as name:
            tmp = Path(name)
            # Files are pinned on first use, so the registry and the one file
            # this test reads are all a copy needs.
            relatives = [
                "data/catalog/datasets.csv",
                self.datasets["day1.p0_monthly"].relative_path,
            ]
            for relative in relatives:
                (tmp / relative).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy(ROOT / relative, tmp / relative)
            copied = load_datasets(tmp)["day1.p0_monthly"]
            self.assertEqual(
                copied.snapshot_id, self.datasets["day1.p0_monthly"].snapshot_id
            )

    def test_a_missing_file_fails_its_own_dataset_not_the_registry(self) -> None:
        temp_root = ROOT / "runtime" / "tmp"
        temp_root.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="lake_missing_", dir=temp_root) as name:
            tmp = Path(name)
            present = self.datasets["day1.p0_monthly"].relative_path
            for relative in ("data/catalog/datasets.csv", present):
                (tmp / relative).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy(ROOT / relative, tmp / relative)

            registry = load_datasets(tmp)
            absent = next(
                dataset_id
                for dataset_id in registry
                if not (tmp / self.datasets[dataset_id].relative_path).is_file()
            )

            self.assertIn(absent, registry)
            with self.assertRaises(LakehouseError) as caught:
                registry[absent]
            self.assertEqual(caught.exception.error_code, "data_precondition_failed")
            self.assertEqual(
                registry["day1.p0_monthly"].snapshot_id,
                self.datasets["day1.p0_monthly"].snapshot_id,
            )


class TheBindingsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.catalog = load_catalog(ROOT)
        self.bindings = load_bindings(ROOT)
        self.datasets = load_datasets(ROOT)

    def test_every_binding_points_at_a_column_that_exists(self) -> None:
        for series_id, binding in self.bindings.items():
            with self.subTest(series=series_id):
                snapshot = self.datasets[binding.dataset_id]
                columns = read_table_columns(ROOT / snapshot.relative_path)
                self.assertIn(binding.column, columns)

    def test_every_ready_series_is_readable_or_says_why_not(self) -> None:
        # The refusal this layer exists for: registered, ready, and still not
        # stored anywhere. Today the set is empty; the test states the rule so
        # the day it stops being empty is a named failure, not a KeyError.
        unbound = [
            series.series_id
            for series in self.catalog
            if series.status.usable and series.series_id not in self.bindings
        ]
        self.assertEqual(unbound, [])

    def test_a_column_name_is_derived_from_the_series_id(self) -> None:
        # Two datasets use `total_credit_try_million` for different series, so
        # source names would shadow each other inside one table.
        self.assertEqual(
            column_name("bddk.total_credit.month_end"), "bddk_total_credit_month_end"
        )
        self.assertNotEqual(
            column_name("bddk.total_credit.month_end"),
            column_name("bddk.total_credit.weekly"),
        )

    def _refusal(self, series_ids, period=("2024-01", "2024-06")):
        with self.assertRaises(LakehouseError) as caught:
            bind_series(
                tuple(series_ids), catalog=self.catalog, repo_root=ROOT, period=period
            )
        return caught.exception

    def test_an_unregistered_id_is_refused(self) -> None:
        self.assertEqual(
            self._refusal(["bddk.invented_by_a_model"]).error_code,
            "series_not_registered",
        )

    def test_a_reviewed_rejection_outranks_a_storage_problem(self) -> None:
        # Reporting "we do not store it" would hide the reviewer's reason.
        error = self._refusal(["evds.consumer_loans_and_cards.total"])
        self.assertEqual(error.error_code, "series_not_ready")
        self.assertIn("definition_mismatch", str(error))

    def test_a_period_beyond_coverage_is_refused_by_name(self) -> None:
        error = self._refusal(["evds.gram_gold.try"], period=("2026-01", "2026-06"))
        self.assertEqual(error.error_code, "data_out_of_range")
        self.assertIn("2026-05", str(error))

    def test_a_repeated_id_is_refused(self) -> None:
        self.assertEqual(
            self._refusal(["evds.cpi", "evds.cpi"]).error_code, "arguments_invalid"
        )


class TheSeriesTableTests(unittest.TestCase):
    def setUp(self) -> None:
        self.catalog = load_catalog(ROOT)

    def _table(self, series_ids, start="2024-01", end="2024-06"):
        return build_series_table(
            tuple(series_ids),
            catalog=self.catalog,
            repo_root=ROOT,
            start_period=start,
            end_period=end,
        )

    def test_the_table_is_wide_and_the_period_is_unique_and_sorted(self) -> None:
        table = self._table(["evds.cpi", "tcmb.policy_rate.one_week_repo"])
        periods = [row["period"] for row in table.rows]
        self.assertEqual(periods, sorted(periods))
        self.assertEqual(len(periods), len(set(periods)))
        self.assertEqual(
            set(table.rows[0]), {"period", "evds_cpi", "tcmb_policy_rate_one_week_repo"}
        )

    def test_columns_carry_the_unit_and_the_snapshot_they_came_from(self) -> None:
        column = self._table(["bddk.housing_loans.month_end"]).columns[0]
        self.assertEqual(column.unit, "TRY_million")
        self.assertEqual(column.series_id, "bddk.housing_loans.month_end")

    def test_the_two_housing_series_stay_apart_and_disagree(self) -> None:
        table = self._table(["bddk.housing_loans.total", "bddk.housing_loans.month_end"])
        pairs = [
            (row["bddk_housing_loans_total"], row["bddk_housing_loans_month_end"])
            for row in table.rows
        ]
        self.assertTrue(all(weekly != month_end for weekly, month_end in pairs))
        self.assertEqual(len(table.snapshot_ids), 2)

    def test_a_missing_observation_is_null_and_never_zero(self) -> None:
        # Gram gold has no 2026-06 value at source and was not forward-filled,
        # so its registered coverage stops in May and June must be unreachable.
        within = build_series_table(
            ("evds.gram_gold.try",),
            catalog=self.catalog,
            repo_root=ROOT,
            start_period="2026-01",
            end_period="2026-05",
        )
        self.assertTrue(all(row["evds_gram_gold_try"] for row in within.rows))
        with self.assertRaises(LakehouseError) as caught:
            build_series_table(
                ("evds.gram_gold.try",),
                catalog=self.catalog,
                repo_root=ROOT,
                start_period="2026-01",
                end_period="2026-06",
            )
        self.assertEqual(caught.exception.error_code, "data_out_of_range")

    def test_mixed_frequencies_are_refused(self) -> None:
        with self.assertRaises(LakehouseError) as caught:
            self._table(["bddk.housing_loans.month_end", "bddk.total_credit.weekly"])
        self.assertEqual(caught.exception.error_code, "arguments_invalid")

    def test_a_panel_series_may_not_enter_a_time_series_table(self) -> None:
        with self.assertRaises(LakehouseError) as caught:
            build_series_table(
                ("finturk.credits.total_cash",),
                catalog=self.catalog,
                repo_root=ROOT,
                start_period="2026-06",
                end_period="2026-06",
            )
        self.assertEqual(caught.exception.error_code, "panel_requires_entity")


class ThePanelTableTests(unittest.TestCase):
    def setUp(self) -> None:
        self.catalog = load_catalog(ROOT)

    def _panel(self, series_ids, start="2026-06", end="2026-06", entities=None):
        return build_panel_table(
            tuple(series_ids),
            catalog=self.catalog,
            repo_root=ROOT,
            start_period=start,
            end_period=end,
            entities=entities,
        )

    def test_the_province_axis_is_kept_and_aggregates_are_named_apart(self) -> None:
        panel = self._panel(["finturk.credits.total_cash"])
        self.assertEqual(len(panel.entities), 81)
        self.assertEqual(panel.aggregate_entities, ("YURT DIŞI",))
        self.assertNotIn("YURT DIŞI", panel.entities)
        self.assertEqual(panel.entity_column, "sehir")

    def test_the_aggregate_row_survives_a_join_with_nulls(self) -> None:
        # An inner join would drop YURT DISI, and the province rows would stop
        # adding up to the published total with nothing to show why.
        panel = self._panel(
            ["finturk.credits.total_cash", "finturk.branches.domestic_count"]
        )
        abroad = [row for row in panel.rows if row["sehir"] == "YURT DIŞI"]
        self.assertEqual(len(abroad), 1)
        self.assertIsNotNone(abroad[0]["finturk_credits_total_cash"])
        self.assertIsNone(abroad[0]["finturk_branches_domestic_count"])

    def test_the_quarterly_grain_is_preserved(self) -> None:
        panel = self._panel(["finturk.credits.total_cash"], "2021-03", "2021-12")
        self.assertEqual(panel.periods, ("2021-03", "2021-06", "2021-09", "2021-12"))

    def test_naming_an_entity_turns_a_panel_slice_into_a_series(self) -> None:
        panel = self._panel(["finturk.gold.deposits_total"], "2021-03", "2026-06")
        series = reduce_panel_to_series(panel, "ANKARA")
        self.assertEqual(len(series.rows), len(panel.periods))
        self.assertEqual(set(series.rows[0]), {"period", "finturk_gold_deposits_total"})

    def test_an_unknown_entity_is_refused(self) -> None:
        with self.assertRaises(LakehouseError) as caught:
            self._panel(["finturk.credits.total_cash"], entities=("ATLANTIS",))
        self.assertEqual(caught.exception.error_code, "panel_entity_unknown")

    def test_a_time_series_may_not_enter_a_panel_table(self) -> None:
        with self.assertRaises(LakehouseError) as caught:
            self._panel(["evds.cpi"])
        self.assertEqual(caught.exception.error_code, "arguments_invalid")


class TheQ01PathIsUnchangedTests(unittest.TestCase):
    """The lakehouse must not move the numbers Q01 and Q02 already publish."""

    def test_the_lakehouse_and_the_q01_gate_agree_value_for_value(self) -> None:
        dataset = load_housing_dataset(
            ROOT, required_series=("bddk.housing_loans.total", "evds.housing_loan_rate")
        )
        gate = {
            row["month_start"][:7]: (
                float(row["housing_loans_total_try_million"]),
                float(row["housing_loan_rate_percent"]),
            )
            for row in dataset.rows
        }
        table = build_series_table(
            ("bddk.housing_loans.total", "evds.housing_loan_rate"),
            catalog=load_catalog(ROOT),
            repo_root=ROOT,
            start_period=dataset.first_month,
            end_period=dataset.last_month,
        )
        self.assertEqual(len(table.rows), len(gate))
        for row in table.rows:
            with self.subTest(period=row["period"]):
                self.assertEqual(
                    (row["bddk_housing_loans_total"], row["evds_housing_loan_rate"]),
                    gate[str(row["period"])],
                )


if __name__ == "__main__":
    unittest.main()
