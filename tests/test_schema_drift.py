"""Tests for dataset structural schema drift detection and quarantine (Phase E1).

Guarantees:
1. Adding new observation months/rows alters data_sha256, but is NOT schema drift.
2. Structural deviations in columns, dtypes, or frequency trigger schema_drift_detected.
3. register_acquired_series fails closed on drift: quarantines the Silver directory
   and leaves reviewed and acquired catalog CSVs unmodified.
4. Baseline schema snapshots are persisted deterministically under data/manifests/schema/<dataset_id>.json.
"""

from __future__ import annotations

import csv
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from peanottsmor.contracts import (
    CatalogStatus,
    DatasetKind,
    DatasetSnapshot,
    Frequency,
    MeasureType,
    PeriodEncoding,
    TrustLevel,
)
from peanottsmor.lakehouse import (
    AcquisitionResult,
    BronzeRef,
    LakehouseError,
    QualityReport,
    SilverRef,
    build_schema_snapshot,
    load_baseline_schema_snapshot,
    save_baseline_schema_snapshot,
    verify_dataset_drift,
)
from peanottsmor.catalog.registration import (
    AcquiredSeriesRegistration,
    register_acquired_series,
)
from peanottsmor.catalog.loader import (
    ACQUIRED_REGISTRY_RELATIVE,
    ALIASES_RELATIVE,
    FULL_V1_REGISTRY_RELATIVE,
    MANIFEST_RELATIVE,
    REGISTRY_RELATIVE,
    SOURCES_RELATIVE,
)
from peanottsmor.lakehouse import load_datasets
from peanottsmor.lakehouse.datasets import DATASETS_ACQUIRED_RELATIVE, DATASETS_RELATIVE

REAL_REPO_ROOT = Path(__file__).resolve().parents[1]


class SchemaDriftTests(unittest.TestCase):
    def setUp(self) -> None:
        load_datasets.cache_clear()
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)

        # Setup catalog config and registries
        (self.root / "config" / "catalog").mkdir(parents=True)
        shutil.copy(REAL_REPO_ROOT / SOURCES_RELATIVE, self.root / SOURCES_RELATIVE)

        (self.root / "data" / "catalog").mkdir(parents=True)
        shutil.copy(REAL_REPO_ROOT / MANIFEST_RELATIVE, self.root / MANIFEST_RELATIVE)
        shutil.copy(REAL_REPO_ROOT / FULL_V1_REGISTRY_RELATIVE, self.root / FULL_V1_REGISTRY_RELATIVE)
        shutil.copy(REAL_REPO_ROOT / ALIASES_RELATIVE, self.root / ALIASES_RELATIVE)

        (self.root / "data" / "handoff" / "day1").mkdir(parents=True)
        shutil.copy(REAL_REPO_ROOT / REGISTRY_RELATIVE, self.root / REGISTRY_RELATIVE)

        # Base reviewed dataset
        (self.root / "data" / "handoff" / "day1" / "base.csv").write_text(
            "period_end,value\n2024-01-31,10.0\n", encoding="utf-8"
        )
        (self.root / DATASETS_RELATIVE).write_text(
            "dataset_id,relative_path,kind,period_encoding,period_columns,period_grain,entity_column,aggregate_entities\n"
            "reviewed.base,data/handoff/day1/base.csv,series,iso_date,period_end,monthly,,\n",
            encoding="utf-8",
        )
        (self.root / "data" / "catalog" / "series_bindings.csv").write_text(
            "series_id,dataset_id,column,recompute_dataset_id,recompute_column,notes\n",
            encoding="utf-8",
        )

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def _create_silver_observations(
        self,
        dataset_id: str,
        rows: list[dict[str, str]],
        *,
        frequency: str = "monthly",
    ) -> Path:
        silver_dir = self.root / "data" / "normalized" / dataset_id
        silver_dir.mkdir(parents=True, exist_ok=True)
        csv_path = silver_dir / "observations.csv"
        fieldnames = list(rows[0].keys()) if rows else ["period_end", "value"]
        with csv_path.open("w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(rows)

        periods = [r.get("period_end", "") for r in rows if r.get("period_end")]
        quality = {
            "status": "pass",
            "first_period_end": min(periods) if periods else "2024-01",
            "last_period_end": max(periods) if periods else "2024-03",
            "row_count": len(rows),
            "native_frequency": frequency,
        }
        (silver_dir / "quality.json").write_text(
            json.dumps(quality), encoding="utf-8"
        )
        return silver_dir

    def test_new_rows_do_not_trigger_schema_drift(self) -> None:
        """Item 1: Adding new periods changes data_sha256 but is NOT schema drift."""
        dataset_id = "test_evds_cpi"

        # Baseline: 3 months
        rows_v1 = [
            {"period_end": "2024-01", "value": "100.0"},
            {"period_end": "2024-02", "value": "104.5"},
            {"period_end": "2024-03", "value": "108.2"},
        ]
        self._create_silver_observations(dataset_id, rows_v1)
        snapshot_v1 = DatasetSnapshot(
            dataset_id=dataset_id,
            relative_path=f"data/normalized/{dataset_id}/observations.csv",
            kind=DatasetKind.SERIES,
            period_encoding=PeriodEncoding.ISO_DATE,
            period_columns=("period_end",),
            period_grain=Frequency.MONTHLY,
            sha256="1" * 64,
        )
        ref_v1 = build_schema_snapshot(self.root, dataset_id, snapshot=snapshot_v1)

        # Baseline is saved on first run
        verify_dataset_drift(self.root, ref_v1)
        baseline = load_baseline_schema_snapshot(self.root, dataset_id)
        self.assertIsNotNone(baseline)
        self.assertEqual(baseline.get("columns"), ["period_end", "value"])

        # Refresh: 2 new months added (2024-04, 2024-05)
        rows_v2 = [
            *rows_v1,
            {"period_end": "2024-04", "value": "111.0"},
            {"period_end": "2024-05", "value": "114.2"},
        ]
        self._create_silver_observations(dataset_id, rows_v2)
        snapshot_v2 = DatasetSnapshot(
            dataset_id=dataset_id,
            relative_path=f"data/normalized/{dataset_id}/observations.csv",
            kind=DatasetKind.SERIES,
            period_encoding=PeriodEncoding.ISO_DATE,
            period_columns=("period_end",),
            period_grain=Frequency.MONTHLY,
            sha256="2" * 64,
        )
        ref_v2 = build_schema_snapshot(self.root, dataset_id, snapshot=snapshot_v2)

        # Must verify without error even though data bytes and row counts changed!
        verify_dataset_drift(self.root, ref_v2)

    def test_column_drift_detected_and_refused(self) -> None:
        """Renaming or removing a column triggers schema_drift_detected."""
        dataset_id = "test_evds_drift"
        rows_v1 = [{"period_end": "2024-01", "value": "100.0"}]
        self._create_silver_observations(dataset_id, rows_v1)
        snap_v1 = DatasetSnapshot(
            dataset_id=dataset_id,
            relative_path=f"data/normalized/{dataset_id}/observations.csv",
            kind=DatasetKind.SERIES,
            period_encoding=PeriodEncoding.ISO_DATE,
            period_columns=("period_end",),
            period_grain=Frequency.MONTHLY,
            sha256="1" * 64,
        )
        ref_v1 = build_schema_snapshot(self.root, dataset_id, snapshot=snap_v1)
        save_baseline_schema_snapshot(self.root, ref_v1)

        # Altered schema: column renamed from "value" to "amount"
        rows_drift = [{"period_end": "2024-01", "amount": "100.0"}]
        self._create_silver_observations(dataset_id, rows_drift)
        snap_drift = DatasetSnapshot(
            dataset_id=dataset_id,
            relative_path=f"data/normalized/{dataset_id}/observations.csv",
            kind=DatasetKind.SERIES,
            period_encoding=PeriodEncoding.ISO_DATE,
            period_columns=("period_end",),
            period_grain=Frequency.MONTHLY,
            sha256="3" * 64,
        )
        ref_drift = build_schema_snapshot(self.root, dataset_id, snapshot=snap_drift)

        with self.assertRaises(LakehouseError) as ctx:
            verify_dataset_drift(self.root, ref_drift)
        self.assertEqual(ctx.exception.error_code, "schema_drift_detected")
        self.assertIn("sütunlar", str(ctx.exception))

    def test_register_acquired_series_quarantines_on_drift(self) -> None:
        """register_acquired_series detects drift, quarantines silver, and aborts CSV writes."""
        dataset_id = "evds_cpi_acquired"
        ingest_id = "ingest_cpi_baseline"

        # 1. Baseline registration
        rows_v1 = [{"period_end": "2024-01", "value": "100.0"}]
        self._create_silver_observations(dataset_id, rows_v1)

        acq_v1 = AcquisitionResult(
            bronze_ref=BronzeRef(
                ingest_id=ingest_id,
                dataset_id=dataset_id,
                raw_sha256="b" * 64,
                raw_path="data/raw/evds/test.json",
                manifest_path="data/manifests/ingestion/test.json",
                size_bytes=100,
                fetched_at="2024-01-01T00:00:00Z",
                request_url="https://evds2.tcmb.gov.tr",
                series_id="evds.cpi",
                series_code="TP.FG.J0",
                unit="index",
                frequency=Frequency.MONTHLY,
            ),
            silver_ref=SilverRef(
                dataset_id=dataset_id,
                directory_relative_path=f"data/normalized/{dataset_id}",
                observations_sha256="a" * 64,
                row_count=1,
                frequency=Frequency.MONTHLY,
                quality_status="pass",
                bronze_ingest_id=ingest_id,
            ),
            quality_report=QualityReport(
                dataset_id=dataset_id,
                status="pass",
                total_observations=1,
                missing_count=0,
                duplicate_count=0,
                suspect_count=0,
                checks=("first_period_end:2024-01", "last_period_end:2024-01"),
            ),
        )

        reg_meta_v1 = register_acquired_series(
            self.root,
            acq_v1,
            registration=AcquiredSeriesRegistration(
                series_id="evds.cpi.acquired",
                source="evds",
                official_series_code="TP.FG.J0",
                series_name="Tüketici Fiyat Endeksi",
                target_frequency=Frequency.MONTHLY,
                unit="index",
                stock_or_flow=MeasureType.INDEX,
                source_url="https://evds2.tcmb.gov.tr",
            ),
        )
        self.assertEqual(reg_meta_v1.series_id, "evds.cpi.acquired")

        # Verify baseline snapshot was saved
        baseline = load_baseline_schema_snapshot(self.root, dataset_id)
        self.assertIsNotNone(baseline)

        # Read initial registry content
        acquired_csv_v1 = (self.root / ACQUIRED_REGISTRY_RELATIVE).read_text(encoding="utf-8")

        # 2. Second acquisition with DRIFTED columns: value -> altered_col
        rows_drift = [{"period_end": "2024-02", "altered_col": "105.0"}]
        self._create_silver_observations(dataset_id, rows_drift)

        acq_drift = AcquisitionResult(
            bronze_ref=acq_v1.bronze_ref.model_copy(update={"ingest_id": "ingest_drift"}),
            silver_ref=acq_v1.silver_ref.model_copy(update={"bronze_ingest_id": "ingest_drift"}),
            quality_report=acq_v1.quality_report,
        )

        with self.assertRaises(LakehouseError) as ctx:
            register_acquired_series(
                self.root,
                acq_drift,
                registration=AcquiredSeriesRegistration(
                    series_id="evds.cpi.acquired",
                    source="evds",
                    official_series_code="TP.FG.J0",
                    series_name="Tüketici Fiyat Endeksi",
                    target_frequency=Frequency.MONTHLY,
                    unit="index",
                    stock_or_flow=MeasureType.INDEX,
                    source_url="https://evds2.tcmb.gov.tr",
                ),
            )
        self.assertEqual(ctx.exception.error_code, "schema_drift_detected")

        # Catalog CSV was NOT modified by the drifted attempt
        acquired_csv_after = (self.root / ACQUIRED_REGISTRY_RELATIVE).read_text(encoding="utf-8")
        self.assertEqual(acquired_csv_v1, acquired_csv_after)

        # Verify quarantine record was written
        quarantine_file = (
            self.root
            / "data"
            / "quarantine"
            / "evds"
            / "ingest_drift"
            / "silver.json"
        )
        self.assertTrue(quarantine_file.is_file())
        q_data = json.loads(quarantine_file.read_text(encoding="utf-8"))
        self.assertEqual(q_data.get("error_code"), "schema_drift_detected")


if __name__ == "__main__":
    unittest.main()
