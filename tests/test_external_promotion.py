"""Tests for Phase D: External Series Promotion into Lakehouse and Catalog.

Guarantees tested:
1. DecisionKind.CATALOG_WRITE approval discipline: unconfirmed requests raise LakehouseError(approval_required).
2. Deterministic slug naming: web.<host_slug>.<name_slug>.
3. Promotion persists Bronze payload/manifest, Silver observations/quality, baseline schema snapshot.
4. Promotion writes into acquired catalog CSVs with source="web", TrustLevel.INFERRED, and aliases.
5. Promoted series can be immediately resolved via resolve_series and read into tables via build_series_table.
6. Public tool envelope run_promote_external_series returns status=INVALID when unconfirmed, OK when confirmed.
"""

from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from pathlib import Path

from peanottsmor.catalog import resolve_series
from peanottsmor.catalog.loader import (
    ACQUIRED_REGISTRY_RELATIVE,
    ALIASES_ACQUIRED_RELATIVE,
    ALIASES_RELATIVE,
    FULL_V1_REGISTRY_RELATIVE,
    MANIFEST_RELATIVE,
    REGISTRY_RELATIVE,
    SOURCES_RELATIVE,
    load_catalog,
)
from peanottsmor.contracts import (
    ExecutionStatus,
    Frequency,
    MeasureType,
    ScriptRef,
    TrustLevel,
)
from peanottsmor.lakehouse import (
    LakehouseError,
    PromoteExternalSeriesRequest,
    bind_series,
    build_series_table,
    build_web_series_id,
    load_bindings,
    load_datasets,
    promote_external_series,
)
from peanottsmor.lakehouse.binding import BINDINGS_ACQUIRED_RELATIVE, BINDINGS_RELATIVE
from peanottsmor.lakehouse.datasets import DATASETS_ACQUIRED_RELATIVE, DATASETS_RELATIVE
from peanottsmor.tools import PromoteToolRequest, run_promote_external_series

REAL_REPO_ROOT = Path(__file__).resolve().parents[1]
TEST_SCRIPT = ScriptRef(script_id="test_script", version="1.0.0")


class ExternalPromotionTests(unittest.TestCase):
    def setUp(self) -> None:
        load_datasets.cache_clear()
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)

        # Setup minimal catalog layout
        (self.root / "config" / "catalog").mkdir(parents=True)
        shutil.copy(REAL_REPO_ROOT / SOURCES_RELATIVE, self.root / SOURCES_RELATIVE)

        (self.root / "data" / "catalog").mkdir(parents=True)
        shutil.copy(REAL_REPO_ROOT / MANIFEST_RELATIVE, self.root / MANIFEST_RELATIVE)
        shutil.copy(REAL_REPO_ROOT / FULL_V1_REGISTRY_RELATIVE, self.root / FULL_V1_REGISTRY_RELATIVE)
        shutil.copy(REAL_REPO_ROOT / ALIASES_RELATIVE, self.root / ALIASES_RELATIVE)

        (self.root / "data" / "handoff" / "day1").mkdir(parents=True)
        shutil.copy(REAL_REPO_ROOT / REGISTRY_RELATIVE, self.root / REGISTRY_RELATIVE)

        # Base reviewed dataset and bindings
        base_csv = self.root / "data" / "handoff" / "day1" / "base_monthly.csv"
        base_csv.write_text("period_end,dummy_val\n2024-01-31,100\n", encoding="utf-8")

        (self.root / DATASETS_RELATIVE).write_text(
            "dataset_id,relative_path,kind,period_encoding,period_columns,period_grain,entity_column,aggregate_entities\n"
            "reviewed.base_monthly,data/handoff/day1/base_monthly.csv,series,iso_date,period_end,monthly,,\n",
            encoding="utf-8",
        )
        (self.root / BINDINGS_RELATIVE).write_text(
            "series_id,dataset_id,column,recompute_dataset_id,recompute_column,notes\n"
            "evds.housing_loan_rate,reviewed.base_monthly,dummy_val,,,Mock base binding\n",
            encoding="utf-8",
        )

    def tearDown(self) -> None:
        load_datasets.cache_clear()
        self.temp_dir.cleanup()

    def test_deterministic_slug_generation(self) -> None:
        series_id = build_web_series_id(
            "https://data.tuik.gov.tr/Bulten/Index?p=cpi-index",
            "Tüketici Fiyat Endeksi",
        )
        self.assertEqual(series_id, "web.data_tuik_gov_tr.tuketici_fiyat_endeksi")

    def test_unconfirmed_promotion_requires_approval(self) -> None:
        """Item 1: Calling promotion without confirmed=True must raise approval_required."""
        req = PromoteExternalSeriesRequest(
            url="https://example.com/cpi.csv",
            series_name="Enflasyon Serisi",
            confirmed=False,
            raw_content=b"date,val\n2024-01,10.0\n",
            observations=(("2024-01", 10.0, "line:1"),),
        )
        with self.assertRaises(LakehouseError) as ctx:
            promote_external_series(self.root, req)
        self.assertEqual(ctx.exception.error_code, "approval_required")

        # Public tool envelope check
        tool_req = PromoteToolRequest(
            url="https://example.com/cpi.csv",
            series_name="Enflasyon Serisi",
            confirmed=False,
            raw_content=b"date,val\n2024-01,10.0\n",
            observations=(("2024-01", 10.0, "line:1"),),
        )
        call = run_promote_external_series(tool_req, repo_root=self.root)
        self.assertEqual(call.result.status, ExecutionStatus.INVALID)
        self.assertEqual(call.result.error_code, "approval_required")
        self.assertIsNone(call.promotion_result)

    def test_confirmed_promotion_end_to_end(self) -> None:
        """Full promotion lifecycle: Bronze -> Silver -> Schema Drift Baseline -> Catalog Registration."""
        raw_payload = b"period,cpi\n2024-01,150.2\n2024-02,154.6\n2024-03,158.9\n"
        obs = (
            ("2024-01", 150.2, "row:1"),
            ("2024-02", 154.6, "row:2"),
            ("2024-03", 158.9, "row:3"),
        )
        req = PromoteExternalSeriesRequest(
            url="https://stats.oecd.org/cpi.csv",
            series_name="OECD Türkiye CPI",
            unit="index_2015",
            measure_type=MeasureType.INDEX,
            confirmed=True,
            raw_content=raw_payload,
            observations=obs,
        )

        result = promote_external_series(self.root, req)
        expected_series_id = "web.stats_oecd_org.oecd_turkiye_cpi"
        self.assertEqual(result.series_id, expected_series_id)
        self.assertEqual(result.source, "web")
        self.assertEqual(result.trust_level, TrustLevel.INFERRED)

        # 1. Verify Bronze files
        bronze_raw = self.root / result.acquisition_result.bronze_ref.raw_path
        self.assertTrue(bronze_raw.is_file())
        self.assertEqual(bronze_raw.read_bytes(), raw_payload)

        bronze_manifest = self.root / result.acquisition_result.bronze_ref.manifest_path
        self.assertTrue(bronze_manifest.is_file())
        b_manifest_data = json.loads(bronze_manifest.read_text(encoding="utf-8"))
        self.assertEqual(b_manifest_data.get("source"), "web")

        # 2. Verify Silver files
        silver_dir = self.root / result.acquisition_result.silver_ref.directory_relative_path
        self.assertTrue((silver_dir / "observations.csv").is_file())
        self.assertTrue((silver_dir / "quality.json").is_file())

        # 3. Verify Baseline Schema Snapshot
        baseline_schema = (
            self.root
            / "data"
            / "manifests"
            / "schema"
            / f"{result.dataset_id}.json"
        )
        self.assertTrue(baseline_schema.is_file())
        s_data = json.loads(baseline_schema.read_text(encoding="utf-8"))
        self.assertIn("value", s_data.get("columns", []))
        self.assertIn("period_end", s_data.get("columns", []))

        # 4. Verify Catalog CSVs
        acquired_registry = (self.root / ACQUIRED_REGISTRY_RELATIVE).read_text(encoding="utf-8")
        self.assertIn(expected_series_id, acquired_registry)
        self.assertIn("OECD Türkiye CPI", acquired_registry)
        self.assertIn("web", acquired_registry)

        datasets_acquired = (self.root / DATASETS_ACQUIRED_RELATIVE).read_text(encoding="utf-8")
        self.assertIn(result.dataset_id, datasets_acquired)

        bindings_acquired = (self.root / BINDINGS_ACQUIRED_RELATIVE).read_text(encoding="utf-8")
        self.assertIn(expected_series_id, bindings_acquired)

        aliases_acquired = (self.root / ALIASES_ACQUIRED_RELATIVE).read_text(encoding="utf-8")
        self.assertIn("oecd turkiye cpi", aliases_acquired)

        # 5. Verify immediate catalog resolution
        catalog_all = tuple(load_catalog(self.root))
        resolution = resolve_series("OECD Türkiye CPI", catalog=catalog_all)
        self.assertEqual(resolution.verdict, "exact")
        self.assertEqual(len(resolution.candidates), 1)
        self.assertEqual(resolution.candidates[0].series_id, expected_series_id)

        # 6. Verify table building via lakehouse binding
        load_datasets.cache_clear()
        bound = bind_series((expected_series_id,), catalog=catalog_all, repo_root=self.root)[0]
        self.assertEqual(bound.series_id, expected_series_id)
        table = build_series_table(
            (expected_series_id,),
            catalog=catalog_all,
            repo_root=self.root,
            start_period="2024-01",
            end_period="2024-03",
        )
        self.assertEqual(set(table.rows[0].keys()), {"period", bound.name})
        self.assertEqual(len(table.rows), 3)

    def test_tool_boundary_execution(self) -> None:
        """Tool boundary run_promote_external_series returns status=OK and valid summary."""
        tool_req = PromoteToolRequest(
            url="https://worldbank.org/tur_inflation.csv",
            series_name="World Bank Inflation",
            confirmed=True,
            raw_content=b"p,v\n2024-01,12.5\n2024-02,13.0\n",
            observations=(("2024-01", 12.5, "1"), ("2024-02", 13.0, "2")),
        )
        call = run_promote_external_series(tool_req, repo_root=self.root)
        self.assertEqual(call.result.status, ExecutionStatus.OK)
        self.assertIsNotNone(call.promotion_result)
        self.assertEqual(call.result.summary.get("source"), "web")
        self.assertEqual(call.result.summary.get("row_count"), 2)


if __name__ == "__main__":
    unittest.main()
