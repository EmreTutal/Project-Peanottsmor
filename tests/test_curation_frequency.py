"""The generic curation engine: `curation/frequency.py`.

Three groups: the aggregation methods (`calendar_period_end@1`,
`calendar_period_mean@1`, `calendar_period_sum@1`) at both a monthly and a
quarterly target, their refusals (missing value, empty period, misaligned
window, a decumulation method routed here by mistake), and the pure
decumulation function's two T02-mandated refusals -- a difference spanning a
missing publication, and an undeclared negative difference.
"""

from __future__ import annotations

import csv
import io
import json
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

from peanottsmor.contracts.common import Frequency
from peanottsmor.curation.frequency import (
    curate_frequency,
    decumulate_cumulative_series,
)
from peanottsmor.normalization.materialize import MedallionError, sha256_bytes
from peanottsmor.policy.frequency import FrequencyMethod


def _write_silver(
    root: Path,
    *,
    rows: list[dict[str, str]],
    native_frequency: str = "weekly",
    ingest_id: str = "ingest001",
) -> Path:
    silver_dir = root / "data" / "normalized" / "test_source" / native_frequency / ingest_id
    silver_dir.mkdir(parents=True)
    buffer = io.StringIO()
    writer = csv.DictWriter(
        buffer, fieldnames=["period_end", "value", "quality_status", "source_ref"], lineterminator="\n"
    )
    writer.writeheader()
    writer.writerows(rows)
    content = buffer.getvalue().encode("utf-8")
    (silver_dir / "observations.csv").write_bytes(content)
    manifest = {
        "native_frequency": native_frequency,
        "series_id": "test.series",
        "unit": "unit",
        "parser": "test_parser@1.0.0",
        "bronze": {"ingest_id": ingest_id, "source": "test_source"},
        "outputs": {"observations.csv": {"sha256": sha256_bytes(content), "row_count": len(rows)}},
    }
    (silver_dir / "normalization_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return silver_dir


def _row(period_end: str, value: str, *, ref: str, ok: bool = True) -> dict[str, str]:
    return {
        "period_end": period_end,
        "value": value,
        "quality_status": "ok" if ok else "flagged",
        "source_ref": ref,
    }


class CalendarPeriodMeanMonthlyTargetTests(unittest.TestCase):
    def test_weekly_rate_averages_into_two_months(self) -> None:
        rows = [
            _row("2021-01-08", "10.00", ref="r1"),
            _row("2021-01-15", "10.50", ref="r2"),
            _row("2021-01-22", "11.00", ref="r3"),
            _row("2021-01-29", "11.50", ref="r4"),
            _row("2021-02-05", "12.00", ref="r5"),
            _row("2021-02-12", "12.50", ref="r6"),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            silver_dir = _write_silver(root, rows=rows)
            snapshot = curate_frequency(
                root,
                silver_dir,
                method=FrequencyMethod.CALENDAR_PERIOD_MEAN,
                target=Frequency.MONTHLY,
                window_start="2021-01",
                window_end="2021-02",
                places="0.01",
                value_column="rate_percent",
                dataset_path="test/rate_monthly_generic",
            )
            self.assertEqual(snapshot.periods, ("2021-01", "2021-02"))
            text = (root / snapshot.observations_relative_path).read_text(encoding="utf-8")
            self.assertEqual(text, "period,rate_percent\n2021-01,10.75\n2021-02,12.25\n")
            self.assertEqual(snapshot.manifest["transform"], "calendar_period_mean@1")
            self.assertEqual(snapshot.manifest["target_frequency"], "monthly")
            self.assertEqual(snapshot.manifest["native_frequency"], "weekly")


class CalendarPeriodEndAndSumTests(unittest.TestCase):
    def test_stock_takes_the_latest_observation_in_the_period(self) -> None:
        rows = [
            _row("2021-01-08", "100", ref="r1"),
            _row("2021-01-15", "105", ref="r2"),
            _row("2021-01-29", "110", ref="r3"),  # latest in January
        ]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            silver_dir = _write_silver(root, rows=rows)
            snapshot = curate_frequency(
                root,
                silver_dir,
                method=FrequencyMethod.CALENDAR_PERIOD_END,
                target=Frequency.MONTHLY,
                window_start="2021-01",
                window_end="2021-01",
                places="0",
                value_column="stock",
                dataset_path="test/stock_monthly",
            )
            text = (root / snapshot.observations_relative_path).read_text(encoding="utf-8")
            self.assertEqual(text, "period,stock\n2021-01,110\n")

    def test_non_overlapping_flow_sums_within_the_period(self) -> None:
        rows = [
            _row("2021-01-08", "5", ref="r1"),
            _row("2021-01-15", "5", ref="r2"),
            _row("2021-01-22", "5", ref="r3"),
            _row("2021-01-29", "5", ref="r4"),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            silver_dir = _write_silver(root, rows=rows)
            snapshot = curate_frequency(
                root,
                silver_dir,
                method=FrequencyMethod.CALENDAR_PERIOD_SUM,
                target=Frequency.MONTHLY,
                window_start="2021-01",
                window_end="2021-01",
                places="0",
                value_column="flow",
                dataset_path="test/flow_monthly",
            )
            text = (root / snapshot.observations_relative_path).read_text(encoding="utf-8")
            self.assertEqual(text, "period,flow\n2021-01,20\n")


class QuarterlyTargetTests(unittest.TestCase):
    def test_monthly_flow_sums_into_one_quarter(self) -> None:
        rows = [
            _row("2021-01-31", "10", ref="r1", ok=True),
            _row("2021-02-28", "20", ref="r2"),
            _row("2021-03-31", "30", ref="r3"),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            silver_dir = _write_silver(root, rows=rows, native_frequency="monthly")
            snapshot = curate_frequency(
                root,
                silver_dir,
                method=FrequencyMethod.CALENDAR_PERIOD_SUM,
                target=Frequency.QUARTERLY,
                window_start="2021-01",
                window_end="2021-03",
                places="0",
                value_column="flow",
                dataset_path="test/flow_quarterly",
            )
            self.assertEqual(snapshot.periods, ("2021-03",))
            text = (root / snapshot.observations_relative_path).read_text(encoding="utf-8")
            self.assertEqual(text, "period,flow\n2021-03,60\n")

    def test_a_window_not_aligned_to_quarter_boundaries_is_refused(self) -> None:
        rows = [_row("2021-02-28", "20", ref="r1")]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            silver_dir = _write_silver(root, rows=rows, native_frequency="monthly")
            with self.assertRaises(MedallionError) as ctx:
                curate_frequency(
                    root,
                    silver_dir,
                    method=FrequencyMethod.CALENDAR_PERIOD_SUM,
                    target=Frequency.QUARTERLY,
                    window_start="2021-02",  # not the first month of a quarter
                    window_end="2021-03",
                    places="0",
                    value_column="flow",
                    dataset_path="test/flow_quarterly_bad_window",
                )
            self.assertEqual(ctx.exception.error_code, "window_not_period_aligned")


class RefusalTests(unittest.TestCase):
    def test_a_missing_value_in_the_window_refuses_the_whole_build(self) -> None:
        rows = [
            _row("2021-01-08", "10", ref="r1"),
            _row("2021-01-15", "", ref="r2", ok=False),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            silver_dir = _write_silver(root, rows=rows)
            with self.assertRaises(MedallionError) as ctx:
                curate_frequency(
                    root,
                    silver_dir,
                    method=FrequencyMethod.CALENDAR_PERIOD_MEAN,
                    target=Frequency.MONTHLY,
                    window_start="2021-01",
                    window_end="2021-01",
                    places="0.01",
                    value_column="x",
                    dataset_path="test/missing_value",
                )
            self.assertEqual(ctx.exception.error_code, "missing_value_in_period")
            quarantine_path = root / "data" / "quarantine" / "test_source" / "ingest001" / "gold.json"
            self.assertTrue(quarantine_path.is_file())

    def test_a_period_with_no_observation_is_refused(self) -> None:
        rows = [_row("2021-01-08", "10", ref="r1")]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            silver_dir = _write_silver(root, rows=rows)
            with self.assertRaises(MedallionError) as ctx:
                curate_frequency(
                    root,
                    silver_dir,
                    method=FrequencyMethod.CALENDAR_PERIOD_MEAN,
                    target=Frequency.MONTHLY,
                    window_start="2021-01",
                    window_end="2021-02",  # February has no observation
                    places="0.01",
                    value_column="x",
                    dataset_path="test/empty_period",
                )
            self.assertEqual(ctx.exception.error_code, "period_without_observation")

    def test_a_decumulation_method_is_refused_here(self) -> None:
        rows = [_row("2021-01-08", "10", ref="r1")]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            silver_dir = _write_silver(root, rows=rows)
            with self.assertRaises(MedallionError) as ctx:
                curate_frequency(
                    root,
                    silver_dir,
                    method=FrequencyMethod.YTD_SUCCESSIVE_DIFFERENCE,
                    target=Frequency.MONTHLY,
                    window_start="2021-01",
                    window_end="2021-01",
                    places="0.01",
                    value_column="x",
                    dataset_path="test/wrong_method",
                )
            self.assertEqual(ctx.exception.error_code, "unsupported_method")


class DecumulateCumulativeSeriesTests(unittest.TestCase):
    def test_ytd_successive_publications_difference_cleanly(self) -> None:
        observations = (
            ("2021-01", Decimal("10")),
            ("2021-02", Decimal("25")),
            ("2021-03", Decimal("33")),
        )
        results = decumulate_cumulative_series(
            observations, method=FrequencyMethod.YTD_SUCCESSIVE_DIFFERENCE, frequency=Frequency.MONTHLY
        )
        self.assertEqual([r.flow for r in results], [Decimal("10"), Decimal("15"), Decimal("8")])
        self.assertTrue(all(r.problem is None for r in results))

    def test_ytd_resets_at_january_even_with_december_present(self) -> None:
        observations = (
            ("2020-11", Decimal("90")),
            ("2020-12", Decimal("100")),
            ("2021-01", Decimal("12")),  # new year: own value, not a difference from 100
        )
        results = decumulate_cumulative_series(
            observations, method=FrequencyMethod.YTD_SUCCESSIVE_DIFFERENCE, frequency=Frequency.MONTHLY
        )
        january = results[-1]
        self.assertEqual(january.period, "2021-01")
        self.assertEqual(january.flow, Decimal("12"))
        self.assertIsNone(january.problem)

    def test_a_gap_across_a_missing_publication_is_flagged_not_treated_as_one_period(self) -> None:
        observations = (
            ("2021-01", Decimal("10")),
            ("2021-03", Decimal("40")),  # February is missing
        )
        results = decumulate_cumulative_series(
            observations, method=FrequencyMethod.YTD_SUCCESSIVE_DIFFERENCE, frequency=Frequency.MONTHLY
        )
        march = results[-1]
        self.assertEqual(march.period, "2021-03")
        self.assertIsNone(march.flow)
        self.assertEqual(march.problem, "missing_publication_gap")

    def test_an_undeclared_negative_difference_is_held_as_a_problem(self) -> None:
        observations = (
            ("2021-01", Decimal("10")),
            ("2021-02", Decimal("8")),  # fell, no declared reset here
        )
        results = decumulate_cumulative_series(
            observations, method=FrequencyMethod.YTD_SUCCESSIVE_DIFFERENCE, frequency=Frequency.MONTHLY
        )
        february = results[-1]
        self.assertEqual(february.flow, Decimal("-2"))
        self.assertEqual(february.problem, "undeclared_negative_difference")

    def test_since_inception_never_resets_and_a_year_apart_is_a_gap(self) -> None:
        observations = (
            ("2021-01", Decimal("100")),
            ("2022-01", Decimal("140")),  # a later January is not a reset here; 11 months missing
        )
        results = decumulate_cumulative_series(
            observations, method=FrequencyMethod.SINCE_INCEPTION_DIFFERENCE, frequency=Frequency.MONTHLY
        )
        self.assertEqual(results[0].flow, Decimal("100"))
        self.assertIsNone(results[0].problem)
        self.assertIsNone(results[-1].flow)
        self.assertEqual(results[-1].problem, "missing_publication_gap")

    def test_since_inception_differences_consecutive_publications(self) -> None:
        observations = (
            ("2021-01", Decimal("100")),
            ("2021-02", Decimal("140")),
            ("2021-03", Decimal("150")),
        )
        results = decumulate_cumulative_series(
            observations, method=FrequencyMethod.SINCE_INCEPTION_DIFFERENCE, frequency=Frequency.MONTHLY
        )
        self.assertEqual([r.flow for r in results], [Decimal("100"), Decimal("40"), Decimal("10")])
        self.assertTrue(all(r.problem is None for r in results))

    def test_a_non_decumulation_method_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            decumulate_cumulative_series(
                (("2021-01", Decimal("1")),),
                method=FrequencyMethod.CALENDAR_PERIOD_MEAN,
                frequency=Frequency.MONTHLY,
            )


if __name__ == "__main__":
    unittest.main()
