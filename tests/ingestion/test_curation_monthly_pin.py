"""`curate_calendar_month_mean` produces the registered `gold.evds_housing_loan_rate`
artifact. `curation/` had zero test coverage before T02 stage 2, so this pins
its current output bytes exactly: if T02's new generic engine
(`curation/frequency.py`) is ever wired to replace this function's internals,
this test is the guard that stops the registered Gold artifact's bytes from
silently changing underneath it. It must stay green with `curation/monthly.py`
untouched.
"""

from __future__ import annotations

import csv
import io
import json
import tempfile
import unittest
from pathlib import Path

from peanottsmor.curation.monthly import curate_calendar_month_mean
from peanottsmor.normalization.materialize import sha256_bytes

_ROWS = (
    {"period_end": "2021-01-08", "value": "10.00", "quality_status": "ok", "source_ref": "r1"},
    {"period_end": "2021-01-15", "value": "10.50", "quality_status": "ok", "source_ref": "r2"},
    {"period_end": "2021-01-22", "value": "11.00", "quality_status": "ok", "source_ref": "r3"},
    {"period_end": "2021-01-29", "value": "11.50", "quality_status": "ok", "source_ref": "r4"},
    {"period_end": "2021-02-05", "value": "12.00", "quality_status": "ok", "source_ref": "r5"},
    {"period_end": "2021-02-12", "value": "12.50", "quality_status": "ok", "source_ref": "r6"},
    {"period_end": "2021-02-19", "value": "13.00", "quality_status": "ok", "source_ref": "r7"},
    {"period_end": "2021-02-26", "value": "13.50", "quality_status": "ok", "source_ref": "r8"},
)

_EXPECTED_OBSERVATIONS_CSV = "month,rate_percent\n2021-01,10.75\n2021-02,12.75\n"
_EXPECTED_OBSERVATIONS_SHA256 = (
    "1c8a2465db810603de858fe3e0b12410ed69ca1da2a675efe7a2c5db2c0e3495"
)
_EXPECTED_GOLD_MANIFEST = {
    "bronze": {"ingest_id": "ingest001", "source": "test_source"},
    "excluded_observations": [],
    "gold": {
        "observations_sha256": _EXPECTED_OBSERVATIONS_SHA256,
        "quality_sha256": "f2f4fadc4bde1f0a17b188c5e0ae9cdc6f00b1f8794bf403557ede2bec982c06",
        "row_count": 2,
    },
    "layer": "gold",
    "month_assignment": "observation date (period_end, week_anchor=end)",
    "rounding": {"arithmetic": "decimal", "mode": "ROUND_HALF_UP", "places": "0.01"},
    "series_id": "test.rate_series",
    "silver": {
        "observations_sha256": "8a0b6a2fcaf2a9c917f75eb9a853ffebfaa7e46ba7baea76d50c30b23842c118",
        "parser": "test_parser@1.0.0",
        "path": "data/normalized/test_source/weekly/ingest001",
        "row_count": 8,
    },
    "transform": "calendar_month_mean@1",
    "unit": "percent",
    "value_column": "rate_percent",
    "window": {"end": "2021-02", "start": "2021-01"},
}
_EXPECTED_QUALITY = {
    "checks": [
        "silver_hash_matches_manifest",
        "window_applied_before_grouping",
        "every_month_has_observations",
        "no_missing_value_in_any_month",
        "decimal_round_half_up",
    ],
    "excluded_outside_window": 0,
    "layer": "gold",
    "observations_per_month": {"max": 4, "min": 4},
    "row_count": 2,
    "status": "pass",
    "window": {"end": "2021-02", "start": "2021-01"},
}


def _build_weekly_silver(root: Path) -> Path:
    silver_dir = root / "data" / "normalized" / "test_source" / "weekly" / "ingest001"
    silver_dir.mkdir(parents=True)
    buffer = io.StringIO()
    writer = csv.DictWriter(
        buffer,
        fieldnames=["period_end", "value", "quality_status", "source_ref"],
        lineterminator="\n",
    )
    writer.writeheader()
    writer.writerows(_ROWS)
    content = buffer.getvalue().encode("utf-8")
    (silver_dir / "observations.csv").write_bytes(content)
    manifest = {
        "native_frequency": "weekly",
        "series_id": "test.rate_series",
        "unit": "percent",
        "parser": "test_parser@1.0.0",
        "bronze": {"ingest_id": "ingest001", "source": "test_source"},
        "outputs": {
            "observations.csv": {"sha256": sha256_bytes(content), "row_count": len(_ROWS)}
        },
    }
    (silver_dir / "normalization_manifest.json").write_text(
        json.dumps(manifest), encoding="utf-8"
    )
    return silver_dir


class CalendarMonthMeanOutputBytesArePinnedTests(unittest.TestCase):
    def test_observations_quality_and_manifest_bytes_are_unchanged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            silver_dir = _build_weekly_silver(root)
            snapshot = curate_calendar_month_mean(
                root,
                silver_dir,
                window_start="2021-01",
                window_end="2021-02",
                places="0.01",
                value_column="rate_percent",
                dataset_path="test/rate_monthly",
            )
            self.assertEqual(snapshot.observations_sha256, _EXPECTED_OBSERVATIONS_SHA256)
            observations_text = (root / snapshot.observations_relative_path).read_text(
                encoding="utf-8"
            )
            self.assertEqual(observations_text, _EXPECTED_OBSERVATIONS_CSV)

            gold_manifest = json.loads(
                (snapshot.directory / "gold_manifest.json").read_text(encoding="utf-8")
            )
            self.assertEqual(gold_manifest, _EXPECTED_GOLD_MANIFEST)

            quality = json.loads(
                (snapshot.directory / "quality.json").read_text(encoding="utf-8")
            )
            self.assertEqual(quality, _EXPECTED_QUALITY)


if __name__ == "__main__":
    unittest.main()
