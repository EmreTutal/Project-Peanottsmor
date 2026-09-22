"""T02 stage 4: analytics tools read the active table's own frequency instead
of always assuming monthly.

`analytics/_series.py::table_frequency` reads `runtime_frequency` from the
active artifact's evidence -- never guessed from period spelling, since a
quarterly period (`2021-03`) and a monthly one are the same `YYYY-MM` shape.
`anomaly.py` scales its minimum-observation floor and seasonal period from
the frequency policy (`policy/frequency.py::FrequencyPolicy.seasonal_period`):
12 for monthly (unchanged), 4 for quarterly -- the user's own choice for the
quarterly floor, `2 * seasonal_period = 8` observations.

These tests build a table directly (bypassing the lakehouse tool, which is
covered in `test_lakehouse_frequency_conversion.py`) so the frequency
plumbing itself -- `table_frequency`, `resolve_window`'s quarterly
contiguity step, `detect_anomalies`'s scaled floor -- is exercised in
isolation.
"""

from __future__ import annotations

import unittest
from pathlib import Path

from peanottsmor.analytics._series import table_frequency
from peanottsmor.analytics.anomaly import AnomalyParams, detect_anomalies
from peanottsmor.analytics.runtime import AnalysisContext, AnalysisError
from peanottsmor.contracts import ActiveArtifactRef, ExecutionStatus, ScriptRef
from peanottsmor.contracts.common import Frequency

ROOT = Path(__file__).resolve().parents[1]
PRODUCER = ScriptRef(script_id="build_registered_series_table", version="1.0.0")


def _context(rows, *, evidence: dict[str, object] | None = None) -> AnalysisContext:
    return AnalysisContext(
        repo_root=ROOT,
        active_artifact=ActiveArtifactRef(artifact_id="artifact_test", version=1),
        active_rows=rows,
        active_producer=PRODUCER,
        active_evidence=evidence,
    )


def _quarterly_rows(values: list[float]) -> tuple[dict[str, str], ...]:
    """One row per calendar quarter, spelled `YYYY-MM-DD` at the quarter-end month."""

    rows: list[dict[str, str]] = []
    year, month = 2021, 3
    for value in values:
        rows.append({"month_start": f"{year:04d}-{month:02d}-01", "level": str(value)})
        month += 3
        if month > 12:
            year, month = year + 1, month - 12
    return tuple(rows)


def _weekly_rows(values: list[float]) -> tuple[dict[str, str], ...]:
    from datetime import date, timedelta

    first = date(2024, 7, 5)
    return tuple(
        {"period": (first + timedelta(days=7 * index)).isoformat(), "level": str(value)}
        for index, value in enumerate(values)
    )


class TableFrequencyReadsEvidenceNeverPeriodSpellingTests(unittest.TestCase):
    def test_absent_evidence_defaults_to_monthly(self) -> None:
        context = _context(_quarterly_rows([1.0] * 4), evidence=None)
        self.assertIs(table_frequency(context), Frequency.MONTHLY)

    def test_runtime_frequency_is_read_verbatim(self) -> None:
        context = _context(
            _quarterly_rows([1.0] * 4), evidence={"runtime_frequency": "quarterly"}
        )
        self.assertIs(table_frequency(context), Frequency.QUARTERLY)

    def test_an_unrecognised_value_is_a_refusal_not_a_guess(self) -> None:
        context = _context(_quarterly_rows([1.0] * 4), evidence={"runtime_frequency": "fortnightly"})
        with self.assertRaises(AnalysisError) as ctx:
            table_frequency(context)
        self.assertEqual(ctx.exception.error_code, "data_precondition_failed")


class QuarterlyAnomalyWorksWithTheScaledFloorTests(unittest.TestCase):
    def test_eight_quarters_is_enough_when_the_table_says_quarterly(self) -> None:
        # MIN_OBSERVATIONS = 2 * seasonal_period(quarterly) = 2 * 4 = 8.
        values = [100.0, 101.0, 99.0, 102.0, 98.0, 150.0, 101.0, 99.0]
        context = _context(_quarterly_rows(values), evidence={"runtime_frequency": "quarterly"})
        payload = detect_anomalies(
            AnomalyParams(column="level", transform="none", deseasonalize="no"), context
        )
        self.assertIn(payload.result.status, (ExecutionStatus.OK, ExecutionStatus.INCONCLUSIVE))
        self.assertEqual(payload.result.summary["frequency"], "quarterly")
        self.assertEqual(payload.result.summary["n_observations"], 8)

    def test_seven_quarters_is_refused_as_insufficient(self) -> None:
        values = [100.0, 101.0, 99.0, 102.0, 98.0, 150.0, 101.0]
        context = _context(_quarterly_rows(values), evidence={"runtime_frequency": "quarterly"})
        with self.assertRaises(AnalysisError) as ctx:
            detect_anomalies(
                AnomalyParams(column="level", transform="none", deseasonalize="no"), context
            )
        self.assertEqual(ctx.exception.error_code, "insufficient_data")

    def test_the_same_quarterly_table_without_the_frequency_claim_is_refused_as_monthly(
        self,
    ) -> None:
        """The T02 bug this stage fixes: a quarterly table with no frequency
        claim used to be silently checked as if it were monthly, and its
        2021-03 -> 2021-06 step reads as three missing months."""

        values = [100.0, 101.0, 99.0, 102.0, 98.0, 150.0, 101.0, 99.0]
        context = _context(_quarterly_rows(values), evidence=None)
        with self.assertRaises(AnalysisError) as ctx:
            detect_anomalies(
                AnomalyParams(column="level", transform="none", deseasonalize="no"), context
            )
        self.assertEqual(ctx.exception.error_code, "missing_observation")

    def test_native_weekly_dates_are_scored_without_collapsing_to_months(self) -> None:
        values = [100.0 + index for index in range(30)]
        values[20] = 250.0
        rows = _weekly_rows(values)
        context = _context(rows, evidence={"runtime_frequency": "weekly"})
        payload = detect_anomalies(
            AnomalyParams(
                column="level",
                transform="none",
                deseasonalize="no",
                start_month="2024-07",
                end_month="2025-01",
            ),
            context,
        )
        self.assertEqual(payload.result.summary["frequency"], "weekly")
        self.assertEqual(payload.result.summary["n_observations"], 30)
        self.assertEqual(payload.result.summary["start_month"], "2024-07-05")
        self.assertEqual(payload.result.summary["end_month"], "2025-01-24")
        self.assertEqual(payload.result.summary["anomalies"][0]["month"], "2024-11-22")

    def test_weekly_publication_day_shift_does_not_create_a_missing_week(self) -> None:
        values = [100.0 + index for index in range(30)]
        rows = list(_weekly_rows(values))
        rows[8]["period"] = "2024-08-29"  # Thursday in the expected ISO week.
        context = _context(tuple(rows), evidence={"runtime_frequency": "weekly"})

        payload = detect_anomalies(
            AnomalyParams(column="level", transform="none", deseasonalize="no"),
            context,
        )

        self.assertEqual(payload.result.summary["n_observations"], 30)


if __name__ == "__main__":
    unittest.main()
