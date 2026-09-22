"""Parser tests over labelled synthetic fixtures.

The fixtures are NOT real BDDK/EVDS data. They pin the response *shape* so the
parsers can be written before the first real fetch (D01/D02) lands. When a real
response arrives, replace the fixture files; these tests must still pass.
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from peanottsmor.contracts import Frequency, QualityStatus, Source
from peanottsmor.normalization.parsers import (
    ParseError,
    parse_monthly_report,
    parse_series_response,
)

FIXTURES = Path(__file__).parents[1] / "fixtures"
INGEST_ID = "20260913T120000Z_abcd1234"
SNAPSHOT_ID = "snap_0001"


def fixture_bytes(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


class BddkMonthlyParserTests(unittest.TestCase):
    def parse(self, content: bytes | None = None):
        return parse_monthly_report(
            content=(
                content
                if content is not None
                else fixture_bytes("bddk_monthly_sample.json")
            ),
            ingest_id=INGEST_ID,
            snapshot_id=SNAPSHOT_ID,
            series_id="housing_credit_balance",
            unit="milyon TL",
        )

    def test_each_month_yields_one_observation_per_currency(self) -> None:
        observations = self.parse()
        self.assertEqual(len(observations), 9)  # 3 months x TP/YP/TOPLAM
        first = observations[0]
        self.assertEqual(first.source, Source.BDDK)
        self.assertEqual(first.frequency, Frequency.MONTHLY)
        self.assertEqual(first.period_start, "2021-08-01")
        self.assertEqual(first.period_end, "2021-08-31")
        self.assertEqual(first.dimensions, {"currency": "TP", "party": "sektor"})
        self.assertAlmostEqual(first.value or 0.0, 281000.11)
        self.assertEqual(first.unit, "milyon TL")

    def test_period_end_follows_the_calendar_not_a_fixed_length(self) -> None:
        september = [o for o in self.parse() if o.period_start == "2021-09-01"]
        self.assertTrue(september)
        self.assertEqual(september[0].period_end, "2021-09-30")

    def test_blank_cell_stays_missing_and_is_never_zero_filled(self) -> None:
        october_yp = [
            o
            for o in self.parse()
            if o.period_start == "2021-10-01" and o.dimensions["currency"] == "YP"
        ]
        self.assertEqual(len(october_yp), 1)
        self.assertIsNone(october_yp[0].value)
        self.assertEqual(october_yp[0].quality_status, QualityStatus.MISSING)

    def test_source_ref_points_at_the_exact_cell(self) -> None:
        observations = self.parse()
        self.assertEqual(
            observations[0].source_ref, f"{INGEST_ID}:Json.data.rows[0].cell[3]"
        )

    def test_named_total_column_does_not_silently_read_tp(self) -> None:
        payload = {
            "success": True,
            "Json": {
                "colNames": ["Banka", "Yıl", "Ay", "TP", "YP", "Toplam", "Sira"],
                "data": {"rows": [{"cell": ["Sektör", 2026, 1, 100, 20, 120, 1]}]},
            },
        }
        observations = parse_monthly_report(
            content=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            ingest_id=INGEST_ID,
            snapshot_id=SNAPSHOT_ID,
            series_id="housing_credit_balance",
            unit="milyon TL",
            value_columns=("TOPLAM",),
        )
        self.assertEqual(len(observations), 1)
        self.assertEqual(observations[0].value, 120)
        self.assertTrue(observations[0].source_ref.endswith("cell[5]"))

    def test_duplicate_month_is_refused(self) -> None:
        payload = {
            "success": True,
            "Json": {
                "data": {
                    "rows": [
                        {"cell": ["Sektor", "2021", "8", "1", "2", "3"]},
                        {"cell": ["Sektor", "2021", "8", "4", "5", "6"]},
                    ]
                }
            },
        }
        with self.assertRaises(ParseError):
            self.parse(json.dumps(payload).encode("utf-8"))

    def test_changed_layout_fails_loudly_instead_of_shifting_columns(self) -> None:
        payload = {
            "success": True,
            "Json": {"data": {"rows": [{"donem": "2021-08", "toplam": "1"}]}},
        }
        with self.assertRaises(ParseError) as caught:
            self.parse(json.dumps(payload).encode("utf-8"))
        self.assertIn("cell", str(caught.exception))

    def test_failed_report_is_not_parsed(self) -> None:
        payload = {"success": False, "error": "rapor uretilemedi"}
        with self.assertRaises(ParseError):
            self.parse(json.dumps(payload).encode("utf-8"))


class EvdsSeriesParserTests(unittest.TestCase):
    def parse(self, content: bytes | None = None, **overrides):
        arguments = {
            "content": (
                content
                if content is not None
                else fixture_bytes("evds_weekly_sample.json")
            ),
            "ingest_id": INGEST_ID,
            "snapshot_id": SNAPSHOT_ID,
            "series_id": "housing_loan_rate",
            "series_code": "TP.KTF12",
            "frequency": Frequency.WEEKLY,
            "unit": "percent",
        }
        arguments.update(overrides)
        return parse_series_response(**arguments)

    def test_weekly_series_stays_weekly(self) -> None:
        observations = self.parse()
        self.assertEqual(len(observations), 4)
        self.assertTrue(all(o.frequency is Frequency.WEEKLY for o in observations))
        self.assertEqual(observations[0].source, Source.EVDS)

    def test_week_bounds_use_the_declared_anchor(self) -> None:
        ending = self.parse()[0]
        self.assertEqual(
            (ending.period_start, ending.period_end), ("2021-07-31", "2021-08-06")
        )
        starting = self.parse(week_anchor="start")[0]
        self.assertEqual(
            (starting.period_start, starting.period_end), ("2021-08-06", "2021-08-12")
        )

    def test_null_observation_stays_missing(self) -> None:
        missing = [o for o in self.parse() if o.value is None]
        self.assertEqual(len(missing), 1)
        self.assertEqual(missing[0].quality_status, QualityStatus.MISSING)
        self.assertEqual(missing[0].period_end, "2021-08-20")

    def test_source_ref_points_at_the_exact_item_field(self) -> None:
        self.assertEqual(self.parse()[0].source_ref, f"{INGEST_ID}:items[0].TP_KTF12")

    def test_monthly_frequency_is_refused_for_dated_weekly_items(self) -> None:
        with self.assertRaises(ParseError):
            self.parse(frequency=Frequency.MONTHLY)

    def test_missing_series_column_is_refused(self) -> None:
        payload = {"items": [{"Tarih": "06-08-2021", "TP_KTF17": "1.0"}]}
        with self.assertRaises(ParseError) as caught:
            self.parse(json.dumps(payload).encode("utf-8"))
        self.assertIn("TP_KTF12", str(caught.exception))

    def test_monthly_series_gets_calendar_month_bounds(self) -> None:
        payload = {"items": [{"Tarih": "2021-08", "TP_KFE_TR": "142.5"}]}
        observations = self.parse(
            json.dumps(payload).encode("utf-8"),
            series_id="house_price_index",
            series_code="TP.KFE.TR",
            frequency=Frequency.MONTHLY,
            unit="index",
        )
        self.assertEqual(observations[0].period_start, "2021-08-01")
        self.assertEqual(observations[0].period_end, "2021-08-31")


if __name__ == "__main__":
    unittest.main()
