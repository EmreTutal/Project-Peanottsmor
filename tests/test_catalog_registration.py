"""Tests for catalog registration and lakehouse binding of acquired series (Phase B)."""

from __future__ import annotations

import csv
import hashlib
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from peanottsmor.catalog import (
    AcquiredSeriesRegistration,
    CatalogError,
    compute_catalog_revision,
    load_catalog,
    register_acquired_series,
    resolve_series,
)
from peanottsmor.catalog.loader import (
    ACQUIRED_REGISTRY_RELATIVE,
    ALIASES_ACQUIRED_RELATIVE,
    ALIASES_RELATIVE,
    FULL_V1_REGISTRY_RELATIVE,
    MANIFEST_RELATIVE,
    REGISTRY_RELATIVE,
    SOURCES_RELATIVE,
)
from peanottsmor.contracts import (
    CatalogStatus,
    DatasetKind,
    Frequency,
    MeasureType,
    PeriodEncoding,
    ScriptRef,
    TrustLevel,
)
from peanottsmor.lakehouse import (
    AcquisitionResult,
    BronzeRef,
    LakehouseError,
    QualityReport,
    SilverRef,
    bind_series,
    build_series_table,
    load_bindings,
    load_datasets,
)
from peanottsmor.lakehouse.binding import BINDINGS_ACQUIRED_RELATIVE, BINDINGS_RELATIVE
from peanottsmor.lakehouse.datasets import DATASETS_ACQUIRED_RELATIVE, DATASETS_RELATIVE

REAL_REPO_ROOT = Path(__file__).resolve().parents[1]
TEST_SCRIPT = ScriptRef(script_id="test_script", version="1.0.0")


def _file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class CatalogRegistrationTests(unittest.TestCase):
    def setUp(self) -> None:
        load_datasets.cache_clear()
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)

        # Copy real catalog config and handoff data needed for catalog loader
        (self.root / "config" / "catalog").mkdir(parents=True)
        shutil.copy(
            REAL_REPO_ROOT / SOURCES_RELATIVE,
            self.root / SOURCES_RELATIVE,
        )

        (self.root / "data" / "catalog").mkdir(parents=True)
        shutil.copy(
            REAL_REPO_ROOT / MANIFEST_RELATIVE,
            self.root / MANIFEST_RELATIVE,
        )
        shutil.copy(
            REAL_REPO_ROOT / FULL_V1_REGISTRY_RELATIVE,
            self.root / FULL_V1_REGISTRY_RELATIVE,
        )
        shutil.copy(
            REAL_REPO_ROOT / ALIASES_RELATIVE,
            self.root / ALIASES_RELATIVE,
        )

        (self.root / "data" / "handoff" / "day1").mkdir(parents=True)
        shutil.copy(
            REAL_REPO_ROOT / REGISTRY_RELATIVE,
            self.root / REGISTRY_RELATIVE,
        )

        # Create base reviewed dataset file and valid reviewed datasets.csv / series_bindings.csv
        base_csv = self.root / "data" / "handoff" / "day1" / "base_monthly.csv"
        base_csv.write_text("period_end,dummy_val\n2024-01-31,100\n", encoding="utf-8")

        datasets_csv = (
            "dataset_id,relative_path,kind,period_encoding,period_columns,period_grain,entity_column,aggregate_entities\n"
            "reviewed.base_monthly,data/handoff/day1/base_monthly.csv,series,iso_date,period_end,monthly,,\n"
        )
        (self.root / DATASETS_RELATIVE).write_text(datasets_csv, encoding="utf-8")

        bindings_csv = (
            "series_id,dataset_id,column,recompute_dataset_id,recompute_column,notes\n"
            "evds.housing_loan_rate,reviewed.base_monthly,dummy_val,,,Mock base binding\n"
        )
        (self.root / BINDINGS_RELATIVE).write_text(bindings_csv, encoding="utf-8")

    def tearDown(self) -> None:
        load_datasets.cache_clear()
        self.temp_dir.cleanup()

    def _create_mock_silver(
        self,
        dataset_id: str,
        rows: list[dict[str, str]],
        quality_status: str = "pass",
    ) -> AcquisitionResult:
        silver_rel = Path("data") / "lakehouse" / "silver" / dataset_id
        silver_dir = self.root / silver_rel
        silver_dir.mkdir(parents=True, exist_ok=True)

        obs_path = silver_dir / "observations.csv"
        with obs_path.open("w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=["period_end", "value"])
            writer.writeheader()
            for r in rows:
                writer.writerow(r)

        first_date = rows[0]["period_end"] if rows else "2024-01-31"
        last_date = rows[-1]["period_end"] if rows else "2024-03-31"
        q_report = QualityReport(
            dataset_id=dataset_id,
            status=quality_status,
            total_observations=len(rows),
            missing_count=0,
            duplicate_count=0,
            suspect_count=0,
            checks=("format", "frequency"),
        )
        quality_disk_data = {
            "dataset_id": dataset_id,
            "status": quality_status,
            "row_count": len(rows),
            "first_period_end": first_date,
            "last_period_end": last_date,
            "checks": ["format", "frequency"],
        }
        (silver_dir / "quality.json").write_text(json.dumps(quality_disk_data, indent=2), encoding="utf-8")

        bronze = BronzeRef(
            ingest_id=f"ingest_{dataset_id}",
            dataset_id=dataset_id,
            raw_sha256="0" * 64,
            raw_path=f"data/raw/evds/{dataset_id}.json",
            manifest_path=f"data/manifests/ingestion/{dataset_id}.json",
            size_bytes=100,
            fetched_at="2024-03-31T00:00:00Z",
            request_url="https://evds2.tcmb.gov.tr/service/mock",
            series_id="evds.test_acquired.total",
            series_code="TP.TEST.01",
            unit="TL",
            frequency=Frequency.MONTHLY,
            dimensions={},
        )
        silver = SilverRef(
            dataset_id=dataset_id,
            directory_relative_path=silver_rel.as_posix(),
            observations_sha256=_file_sha256(obs_path),
            row_count=len(rows),
            frequency=Frequency.MONTHLY,
            quality_status=quality_status,
            bronze_ingest_id=f"ingest_{dataset_id}",
        )
        return AcquisitionResult(
            bronze_ref=bronze,
            silver_ref=silver,
            quality_report=q_report,
        )

    def test_write_isolation_and_file_creation(self) -> None:
        """Reviewed files must never be modified by register_acquired_series."""
        reviewed_files = [
            self.root / REGISTRY_RELATIVE,
            self.root / FULL_V1_REGISTRY_RELATIVE,
            self.root / ALIASES_RELATIVE,
            self.root / DATASETS_RELATIVE,
            self.root / BINDINGS_RELATIVE,
        ]
        hashes_before = {p: _file_sha256(p) for p in reviewed_files}

        acq = self._create_mock_silver(
            "evds_test_acquired",
            [
                {"period_end": "2024-01-31", "value": "100.5"},
                {"period_end": "2024-02-29", "value": "105.2"},
                {"period_end": "2024-03-31", "value": "110.1"},
            ],
        )

        reg = AcquiredSeriesRegistration(
            series_id="evds.test_acquired.total",
            source="evds",
            official_series_code="TP.TEST.01",
            series_name="Edinilmiş Test Serisi",
            target_frequency=Frequency.MONTHLY,
            unit="Milyon TL",
            stock_or_flow=MeasureType.FLOW,
            status=CatalogStatus.READY,
            aliases=("edinilmis_test_alias", "test_serisi_takma_ad"),
        )

        registered_meta = register_acquired_series(self.root, acq, registration=reg)
        self.assertEqual(registered_meta.series_id, "evds.test_acquired.total")
        self.assertEqual(registered_meta.trust, TrustLevel.INFERRED)
        self.assertEqual(registered_meta.status, CatalogStatus.READY)

        # Verify dedicated acquired files exist
        self.assertTrue((self.root / ACQUIRED_REGISTRY_RELATIVE).is_file())
        self.assertTrue((self.root / DATASETS_ACQUIRED_RELATIVE).is_file())
        self.assertTrue((self.root / BINDINGS_ACQUIRED_RELATIVE).is_file())
        self.assertTrue((self.root / ALIASES_ACQUIRED_RELATIVE).is_file())

        # Verify reviewed files are completely untouched
        for p in reviewed_files:
            self.assertEqual(
                _file_sha256(p),
                hashes_before[p],
                f"{p.name} was modified by registration!",
            )

    def test_catalog_load_and_resolution_by_alias(self) -> None:
        """Acquired series must load in catalog and resolve by name and alias."""
        acq = self._create_mock_silver(
            "evds_test_resolve",
            [
                {"period_end": "2024-01-31", "value": "50.0"},
                {"period_end": "2024-02-29", "value": "55.0"},
            ],
        )
        reg = AcquiredSeriesRegistration(
            series_id="evds.test_resolve.flow",
            source="evds",
            official_series_code="TP.RESOLVE.01",
            series_name="Çözümleme Test Serisi",
            target_frequency=Frequency.MONTHLY,
            unit="Milyon TL",
            stock_or_flow=MeasureType.FLOW,
            aliases=("ozel_cozumleme_etiketi",),
        )
        register_acquired_series(self.root, acq, registration=reg)

        catalog = load_catalog(self.root)
        matching = [m for m in catalog if m.series_id == "evds.test_resolve.flow"]
        self.assertEqual(len(matching), 1)
        meta = matching[0]
        self.assertEqual(meta.trust, TrustLevel.INFERRED)
        self.assertIn("ozel_cozumleme_etiketi", meta.aliases)

        # Resolve by exact name
        res1 = resolve_series("Çözümleme Test Serisi", catalog=catalog)
        self.assertEqual(res1.verdict, "exact")
        self.assertEqual(res1.series_id, "evds.test_resolve.flow")

        # Resolve by alias
        res2 = resolve_series("ozel_cozumleme_etiketi", catalog=catalog)
        self.assertEqual(res2.verdict, "exact")
        self.assertEqual(res2.series_id, "evds.test_resolve.flow")

    def test_binding_and_table_read(self) -> None:
        """Bound acquired series must read data correctly from Silver observations.csv."""
        rows = [
            {"period_end": "2024-01-31", "value": "12.34"},
            {"period_end": "2024-02-29", "value": "56.78"},
        ]
        acq = self._create_mock_silver("evds_test_table", rows)
        reg = AcquiredSeriesRegistration(
            series_id="evds.test_table.metric",
            source="evds",
            official_series_code="TP.TABLE.01",
            series_name="Tablo Test Metriği",
            target_frequency=Frequency.MONTHLY,
            unit="TL",
            stock_or_flow=MeasureType.FLOW,
        )
        register_acquired_series(self.root, acq, registration=reg)

        catalog = load_catalog(self.root)
        bound = bind_series(("evds.test_table.metric",), catalog=catalog, repo_root=self.root)
        self.assertEqual(len(bound), 1)
        self.assertEqual(bound[0].series_id, "evds.test_table.metric")
        self.assertEqual(bound[0].source_column, "value")

        # Read into table
        table = build_series_table(
            ("evds.test_table.metric",),
            catalog=catalog,
            repo_root=self.root,
            start_period="2024-01",
            end_period="2024-02",
        )
        self.assertEqual(len(table.rows), 2)
        col_name = bound[0].name
        self.assertEqual(table.rows[0][col_name], 12.34)
        self.assertEqual(table.rows[1][col_name], 56.78)

    def test_quality_gate_forces_not_ready_and_blocks_resolution(self) -> None:
        """Sourced and wrong rule: suspect quality prevents status='ready'."""
        rows = [
            {"period_end": "2024-01-31", "value": "100.0"},
        ]
        # Quality report is 'fail'
        acq = self._create_mock_silver("evds_test_failing", rows, quality_status="fail")
        reg = AcquiredSeriesRegistration(
            series_id="evds.test_failing.bad_data",
            source="evds",
            official_series_code="TP.BAD.01",
            series_name="Hatalı Veri Test Serisi",
            target_frequency=Frequency.MONTHLY,
            unit="TL",
            stock_or_flow=MeasureType.FLOW,
            status=CatalogStatus.READY,  # registration attempts READY
        )
        registered_meta = register_acquired_series(self.root, acq, registration=reg)
        # Must be overridden to NEEDS_DEFINITION_CHECK
        self.assertEqual(registered_meta.status, CatalogStatus.NEEDS_DEFINITION_CHECK)

        catalog = load_catalog(self.root)
        res = resolve_series("Hatalı Veri Test Serisi", catalog=catalog)
        self.assertEqual(res.verdict, "blocked")

        with self.assertRaises(LakehouseError) as ctx:
            bind_series(("evds.test_failing.bad_data",), catalog=catalog, repo_root=self.root)
        self.assertEqual(ctx.exception.error_code, "series_not_ready")

    def test_forbid_overwrite_reviewed_series(self) -> None:
        """Registering an existing authoritative/reviewed series must raise CatalogError."""
        # 'evds.housing_loan_rate' is in day1 authoritative registry
        acq = self._create_mock_silver("evds_conflict", [{"period_end": "2024-01-31", "value": "1"}])
        reg = AcquiredSeriesRegistration(
            series_id="evds.housing_loan_rate",
            source="evds",
            official_series_code="TP.KTF12",
            series_name="Cakisan Seri",
            target_frequency=Frequency.MONTHLY,
            unit="Milyon TL",
            stock_or_flow=MeasureType.FLOW,
        )
        with self.assertRaises(CatalogError) as ctx:
            register_acquired_series(self.root, acq, registration=reg)
        self.assertIn("zaten mevcut", str(ctx.exception))

    def test_compute_catalog_revision_deterministic_change(self) -> None:
        """Revision string must update deterministically when acquired series is registered."""
        rev_before = compute_catalog_revision(self.root)
        self.assertNotIn("acquired_v1@", rev_before)

        acq = self._create_mock_silver("evds_rev_test", [{"period_end": "2024-01-31", "value": "42"}])
        reg = AcquiredSeriesRegistration(
            series_id="evds.rev_test.metric",
            source="evds",
            official_series_code="TP.REV.01",
            series_name="Revizyon Testi",
            target_frequency=Frequency.MONTHLY,
            unit="TL",
            stock_or_flow=MeasureType.FLOW,
        )
        register_acquired_series(self.root, acq, registration=reg)

        rev_after = compute_catalog_revision(self.root)
        self.assertIn("acquired_v1@", rev_after)
        self.assertNotEqual(rev_before, rev_after)

        # Calling it again on the unchanged state gives exact same hash
        rev_after_again = compute_catalog_revision(self.root)
        self.assertEqual(rev_after, rev_after_again)


if __name__ == "__main__":
    unittest.main()
