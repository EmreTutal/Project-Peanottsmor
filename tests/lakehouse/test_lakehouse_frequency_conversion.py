"""G16: daily/weekly -> monthly under an explicit, reviewed policy; a wrong
stock/flow conversion is refused (Goal_Uygulama_Plani.md bölüm 7).

`LakehouseToolRequest.target_frequency` is consent to convert, never a choice
of method -- `lakehouse.frequency_rule_applied` (`lakehouse/frequency_rule.py`)
always resolves the method from the series' own reviewed
`measure_type`/`cumulation`/`aggregation_rule` through the frequency policy
(`policy/frequency.py`), the same declaration `curation/frequency.py` reads.

No series in the real catalog is bound directly to a weekly dataset today --
every primary binding already points at an already-monthly file, and the
weekly source only appears as `SeriesBinding.recompute_dataset_id`, an
unconsumed cross-reference. So this builds a small synthetic catalog (one
weekly stock series, one weekly rate series) the same way
`test_lakehouse_binding.py` builds synthetic snapshots, and drives it through
the real `run_lakehouse` tool -- not a stub -- so the refusal codes seen here
are exactly what an agent run would receive.
"""

from __future__ import annotations

import csv
import shutil
import tempfile
import unittest
from pathlib import Path

from peanottsmor.contracts import CatalogStatus, ExecutionStatus, SeriesMeta
from peanottsmor.contracts.common import CumulationType, Frequency, MeasureType, TrustLevel
from peanottsmor.lakehouse import LakehouseError, build_series_table, column_name
from peanottsmor.tools import LakehouseToolRequest, run_lakehouse
from peanottsmor.validation.dataset import file_sha256

ROOT = Path(__file__).resolve().parents[2]

_WEEKLY_STOCK_ROWS = (
    ("2021-01-08", "100"),
    ("2021-01-15", "105"),
    ("2021-01-22", "108"),
    ("2021-01-29", "110"),
    ("2021-02-05", "112"),
    ("2021-02-12", "115"),
    ("2021-02-19", "118"),
    ("2021-02-26", "120"),
)

_WEEKLY_RATE_ROWS = (
    ("2021-01-08", "10.0"),
    ("2021-01-15", "10.5"),
    ("2021-01-22", "11.0"),
    ("2021-01-29", "11.5"),
    ("2021-02-05", "12.0"),
    ("2021-02-12", "12.5"),
    ("2021-02-19", "13.0"),
    ("2021-02-26", "13.5"),
)


def _write_dataset_csv(root: Path, relative: str, *, header: str, rows: tuple) -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(header.split(","))
        for row in rows:
            writer.writerow(row)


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


def _write_checksums(root: Path, directory: str, relative_paths: list[str]) -> None:
    """`CHECKSUMS.sha256` for `_verified_checksum_paths`, so `issue_schema_capability`
    sees `quality_status="pass"` rather than `missing_quality_evidence` --
    a real dataset always ships one; a synthetic test dataset needs one too."""

    lines = [f"{file_sha256(root / relative)}  {relative}" for relative in relative_paths]
    (root / directory / "CHECKSUMS.sha256").write_text("\n".join(lines) + "\n", encoding="utf-8")


def _write_bindings_csv(root: Path, rows: list[dict[str, str]]) -> None:
    path = root / "data" / "catalog" / "series_bindings.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "series_id", "dataset_id", "column",
        "recompute_dataset_id", "recompute_column", "notes",
    ]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def _meta(
    series_id: str,
    *,
    measure_type: MeasureType,
    aggregation_rule: str,
    frequency: Frequency = Frequency.MONTHLY,
) -> SeriesMeta:
    return SeriesMeta(
        series_id=series_id,
        source="bddk",
        source_series_code="TEST",
        name_tr=series_id,
        frequency=frequency,
        native_frequency=Frequency.WEEKLY,
        measure_type=measure_type,
        cumulation=CumulationType.NONE,
        unit="unit",
        coverage_start="2021-01",
        coverage_end="2021-02",
        status=CatalogStatus.READY,
        aggregation_rule=aggregation_rule,
        catalog_revision="test@1",
        trust=TrustLevel.AUTHORITATIVE,
    )


class SyntheticWeeklyCatalog:
    """A temp repo root with one weekly stock series and one weekly rate series."""

    def __enter__(self) -> "SyntheticWeeklyCatalog":
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        (self.root / "config" / "policy").mkdir(parents=True)
        shutil.copy(
            ROOT / "config" / "policy" / "frequency.v1.json",
            self.root / "config" / "policy" / "frequency.v1.json",
        )
        _write_dataset_csv(
            self.root,
            "data/test/weekly_stock.csv",
            header="observation_date,stock_try_million",
            rows=_WEEKLY_STOCK_ROWS,
        )
        _write_dataset_csv(
            self.root,
            "data/test/weekly_rate.csv",
            header="observation_date,rate_percent",
            rows=_WEEKLY_RATE_ROWS,
        )
        _write_dataset_csv(
            self.root,
            "data/test/monthly_stock.csv",
            header="month,stock_try_million",
            rows=(("2021-01", "110"), ("2021-02", "120")),
        )
        _write_checksums(
            self.root,
            "data/test",
            [
                "data/test/weekly_stock.csv",
                "data/test/weekly_rate.csv",
                "data/test/monthly_stock.csv",
            ],
        )
        _write_datasets_csv(
            self.root,
            [
                {
                    "dataset_id": "test.weekly_stock",
                    "relative_path": "data/test/weekly_stock.csv",
                    "kind": "series",
                    "period_encoding": "iso_date",
                    "period_columns": "observation_date",
                    "period_grain": "weekly",
                    "entity_column": "",
                    "aggregate_entities": "",
                },
                {
                    "dataset_id": "test.weekly_rate",
                    "relative_path": "data/test/weekly_rate.csv",
                    "kind": "series",
                    "period_encoding": "iso_date",
                    "period_columns": "observation_date",
                    "period_grain": "weekly",
                    "entity_column": "",
                    "aggregate_entities": "",
                },
                {
                    "dataset_id": "test.monthly_stock",
                    "relative_path": "data/test/monthly_stock.csv",
                    "kind": "series",
                    "period_encoding": "iso_month",
                    "period_columns": "month",
                    "period_grain": "monthly",
                    "entity_column": "",
                    "aggregate_entities": "",
                },
            ],
        )
        _write_bindings_csv(
            self.root,
            [
                {
                    "series_id": "test.stock_series",
                    "dataset_id": "test.weekly_stock",
                    "column": "stock_try_million",
                    "recompute_dataset_id": "",
                    "recompute_column": "",
                    "notes": "",
                },
                {
                    "series_id": "test.stock_series_wrong_rule",
                    "dataset_id": "test.weekly_stock",
                    "column": "stock_try_million",
                    "recompute_dataset_id": "",
                    "recompute_column": "",
                    "notes": "",
                },
                {
                    "series_id": "test.rate_series",
                    "dataset_id": "test.weekly_rate",
                    "column": "rate_percent",
                    "recompute_dataset_id": "",
                    "recompute_column": "",
                    "notes": "",
                },
                {
                    "series_id": "test.monthly_only",
                    "dataset_id": "test.monthly_stock",
                    "column": "stock_try_million",
                    "recompute_dataset_id": "",
                    "recompute_column": "",
                    "notes": "",
                },
            ],
        )
        self.stock_series = _meta(
            "test.stock_series", measure_type=MeasureType.STOCK, aggregation_rule="last_observation"
        )
        self.stock_series_wrong_rule = _meta(
            "test.stock_series_wrong_rule", measure_type=MeasureType.STOCK, aggregation_rule="mean"
        )
        self.rate_series = _meta(
            "test.rate_series", measure_type=MeasureType.RATE, aggregation_rule="mean"
        )
        self.monthly_only = _meta(
            "test.monthly_only", measure_type=MeasureType.STOCK, aggregation_rule="as_is"
        )
        self.catalog = (
            self.stock_series,
            self.stock_series_wrong_rule,
            self.rate_series,
            self.monthly_only,
        )
        return self

    def __exit__(self, *exc_info: object) -> None:
        self._tmp.cleanup()


class WeeklyToMonthlyConversionSucceedsTests(unittest.TestCase):
    def test_a_stock_takes_the_last_weekly_observation_of_each_month(self) -> None:
        with SyntheticWeeklyCatalog() as fixture:
            table = build_series_table(
                ("test.stock_series",),
                catalog=fixture.catalog,
                repo_root=fixture.root,
                start_period="2021-01",
                end_period="2021-02",
                target_frequency=Frequency.MONTHLY,
            )
            self.assertEqual(table.periods, ("2021-01", "2021-02"))
            column = column_name("test.stock_series")
            self.assertEqual(table.rows[0][column], 110.0)
            self.assertEqual(table.rows[1][column], 120.0)
            self.assertIs(table.columns[0].frequency, Frequency.MONTHLY)

    def test_a_rate_averages_its_weekly_observations_within_each_month(self) -> None:
        with SyntheticWeeklyCatalog() as fixture:
            table = build_series_table(
                ("test.rate_series",),
                catalog=fixture.catalog,
                repo_root=fixture.root,
                start_period="2021-01",
                end_period="2021-02",
                target_frequency=Frequency.MONTHLY,
            )
            column = column_name("test.rate_series")
            self.assertEqual(table.rows[0][column], 10.75)
            self.assertEqual(table.rows[1][column], 12.75)

    def test_the_real_tool_carries_conversion_provenance_in_its_summary(self) -> None:
        with SyntheticWeeklyCatalog() as fixture:
            result = run_lakehouse(
                LakehouseToolRequest(
                    series_ids=("test.stock_series",),
                    start_month="2021-01",
                    end_month="2021-02",
                    target_frequency=Frequency.MONTHLY,
                ),
                catalog=fixture.catalog,
                repo_root=fixture.root,
            )
            self.assertEqual(result.result.status, ExecutionStatus.OK)
            self.assertEqual(
                result.result.summary["frequency_conversion"]["target_frequency"], "monthly"
            )
            self.assertEqual(result.result.summary["grain"], "monthly")


class WrongStockFlowConversionIsRefusedTests(unittest.TestCase):
    def test_a_stock_declared_mean_conflicts_with_the_policy_and_is_refused(self) -> None:
        with SyntheticWeeklyCatalog() as fixture:
            with self.assertRaises(LakehouseError) as ctx:
                build_series_table(
                    ("test.stock_series_wrong_rule",),
                    catalog=fixture.catalog,
                    repo_root=fixture.root,
                    start_period="2021-01",
                    end_period="2021-02",
                    target_frequency=Frequency.MONTHLY,
                )
            self.assertEqual(ctx.exception.error_code, "frequency_policy_conflict")

    def test_the_tool_reports_the_conflict_as_an_error_through_the_envelope(self) -> None:
        with SyntheticWeeklyCatalog() as fixture:
            result = run_lakehouse(
                LakehouseToolRequest(
                    series_ids=("test.stock_series_wrong_rule",),
                    start_month="2021-01",
                    end_month="2021-02",
                    target_frequency=Frequency.MONTHLY,
                ),
                catalog=fixture.catalog,
                repo_root=fixture.root,
            )
            self.assertEqual(result.result.status, ExecutionStatus.ERROR)
            self.assertEqual(result.result.error_code, "frequency_policy_conflict")

    def test_upsampling_monthly_to_weekly_is_refused(self) -> None:
        with SyntheticWeeklyCatalog() as fixture:
            with self.assertRaises(LakehouseError) as ctx:
                build_series_table(
                    ("test.monthly_only",),
                    catalog=fixture.catalog,
                    repo_root=fixture.root,
                    start_period="2021-01",
                    end_period="2021-02",
                    target_frequency=Frequency.WEEKLY,
                )
            self.assertEqual(ctx.exception.error_code, "frequency_conversion_refused")

    def test_no_target_frequency_keeps_the_old_mixed_grain_refusal(self) -> None:
        """Absent `target_frequency`, behaviour is unchanged: a weekly and a
        monthly series in one table are still refused by `_require_single_grain`,
        never silently converted."""

        with SyntheticWeeklyCatalog() as fixture:
            with self.assertRaises(LakehouseError) as ctx:
                build_series_table(
                    ("test.rate_series", "test.monthly_only"),
                    catalog=fixture.catalog,
                    repo_root=fixture.root,
                    start_period="2021-01",
                    end_period="2021-02",
                )
            self.assertEqual(ctx.exception.error_code, "arguments_invalid")
            self.assertIn("frekans", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
