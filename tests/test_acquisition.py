"""Tests for Lakehouse acquisition pipeline and acquire_source_series tool (Phase A)."""

from __future__ import annotations

import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from peanottsmor.contracts import ExecutionStatus, Frequency
from peanottsmor.lakehouse import (
    AcquisitionResult,
    LakehouseError,
    SourceFetchRequest,
    acquire_series,
)
from peanottsmor.lakehouse.adapters.evds_adapter import EvdsSourceAdapter
from peanottsmor.lakehouse.adapters.registry import get_source_adapter
from peanottsmor.lakehouse.source_config import load_source_config, policy_overrides
from peanottsmor.lakehouse.adapters.protocol import BronzeRef
from peanottsmor.orchestration.langgraph_adapter import (
    CONFIRMATION_SCRIPT_IDS,
    _acquisition_confirmation_question,
)
from peanottsmor.tools.acquire import (
    TOOL_NAME,
    AcquireToolRequest,
    run_acquire_source_series,
)


class AcquisitionPipelineTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        (self.root / "data" / "raw").mkdir(parents=True)
        (self.root / "data" / "manifests" / "ingestion").mkdir(parents=True)
        (self.root / "data" / "normalized").mkdir(parents=True)
        (self.root / "config" / "sources").mkdir(parents=True)

        # Write test source configurations
        evds_config = {
            "schema_version": "1.0",
            "adapter_id": "evds",
            "source_id": "evds",
            "allowed_datasets": ["evds_rate_test", "evds_monthly"],
            "series_code_pattern": r"^[A-Za-z0-9._]+$",
            "fetch_date_format": "%d-%m-%Y",
        }
        (self.root / "config" / "sources" / "evds.json").write_text(
            json.dumps(evds_config), encoding="utf-8"
        )

        bddk_config = {
            "schema_version": "1.0",
            "adapter_id": "bddk",
            "source_id": "bddk_monthly",
            "allowed_datasets": ["bddk_credit_test", "bddk_monthly"],
            "series_code_pattern": r"^\d+$",
            "fetch_date_format": "%Y-%m",
        }
        (self.root / "config" / "sources" / "bddk_monthly.json").write_text(
            json.dumps(bddk_config), encoding="utf-8"
        )

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def _setup_mock_evds(self, ingest_id: str, quality_status: str = "pass") -> None:
        content = json.dumps(
            {
                "totalCount": 2,
                "items": [
                    {"Tarih": "06-08-2021", "TP_KTF12": "18.55"},
                    {"Tarih": "13-08-2021", "TP_KTF12": "18.62"},
                ],
            }
        ).encode("utf-8")
        raw_path = self.root / "data" / "raw" / "evds" / f"{ingest_id}.json"
        raw_path.parent.mkdir(parents=True, exist_ok=True)
        raw_path.write_bytes(content)
        digest = hashlib.sha256(content).hexdigest()
        manifest_path = self.root / "data" / "manifests" / "ingestion" / f"{ingest_id}.json"
        manifest_path.write_text(
            json.dumps(
                {
                    "ingest_id": ingest_id,
                    "source": "evds",
                    "family": "series",
                    "status": "complete",
                    "files": [
                        {
                            "path": raw_path.relative_to(self.root).as_posix(),
                            "role": "raw_response",
                            "sha256": digest,
                            "size_bytes": len(content),
                        }
                    ],
                    "response": {"sha256": digest, "validated_row_count": 2},
                }
            ),
            encoding="utf-8",
        )

    def _setup_mock_bddk(self, ingest_id: str) -> None:
        raw_payload = {
            "success": True,
            "Json": {
                "data": {
                    "rows": [
                        {"cell": ["Sektör", 2026, 1, 100, 20, 120]},
                        {"cell": ["Sektör", 2026, 2, 110, 25, 135]},
                    ]
                }
            },
        }
        content = json.dumps(raw_payload).encode("utf-8")
        raw_path = self.root / "data" / "raw" / "bddk" / f"{ingest_id}.json"
        raw_path.parent.mkdir(parents=True, exist_ok=True)
        raw_path.write_bytes(content)
        digest = hashlib.sha256(content).hexdigest()
        manifest_path = self.root / "data" / "manifests" / "ingestion" / f"{ingest_id}.json"
        manifest_path.write_text(
            json.dumps(
                {
                    "ingest_id": ingest_id,
                    "source": "bddk",
                    "family": "monthly",
                    "status": "complete",
                    "files": [
                        {
                            "path": raw_path.relative_to(self.root).as_posix(),
                            "role": "raw_response",
                            "sha256": digest,
                            "size_bytes": len(content),
                        }
                    ],
                    "response": {"sha256": digest, "validated_row_count": 2},
                }
            ),
            encoding="utf-8",
        )

    def test_load_source_config(self) -> None:
        evds_cfg = load_source_config(self.root, "evds")
        self.assertEqual(evds_cfg["source_id"], "evds")
        self.assertIn("evds_rate_test", evds_cfg["allowed_datasets"])

        bddk_cfg = load_source_config(self.root, "bddk")
        self.assertEqual(bddk_cfg["source_id"], "bddk_monthly")
        self.assertIn("bddk_credit_test", bddk_cfg["allowed_datasets"])

        with self.assertRaises(LakehouseError) as ctx:
            load_source_config(self.root, "non_existent_source")
        self.assertEqual(ctx.exception.error_code, "source_config_missing")

    def test_acquire_evds_success(self) -> None:
        ingest_id = "20260920T120000Z_testevds"
        self._setup_mock_evds(ingest_id)

        req = SourceFetchRequest(
            source_id="evds",
            dataset_id="evds_rate_test",
            series_id="evds.test_rate",
            series_codes=("TP.KTF12",),
            start_date="01-08-2021",
            end_date="31-08-2021",
            unit="percent",
            frequency=Frequency.WEEKLY,
            confirmed=True,
        )

        with patch("peanottsmor.lakehouse.adapters.evds_adapter.fetch_series_raw") as mock_fetch:
            raw_path = self.root / "data" / "raw" / "evds" / f"{ingest_id}.json"
            manifest_path = self.root / "data" / "manifests" / "ingestion" / f"{ingest_id}.json"
            mock_fetch.return_value = type(
                "Stored", (), {"ingest_id": ingest_id, "raw_path": raw_path, "manifest_path": manifest_path}
            )()

            result = acquire_series(self.root, req)

        self.assertIsInstance(result, AcquisitionResult)
        self.assertEqual(result.silver_ref.dataset_id, "evds_rate_test")
        self.assertEqual(result.silver_ref.row_count, 2)
        self.assertEqual(result.quality_report.status, "pass")
        self.assertEqual(result.bronze_ref.ingest_id, ingest_id)

    def test_acquire_bddk_success(self) -> None:
        ingest_id = "20260920T120000Z_testbddk"
        self._setup_mock_bddk(ingest_id)

        req = SourceFetchRequest(
            source_id="bddk",
            dataset_id="bddk_credit_test",
            series_id="bddk.test_credit",
            series_codes=("1534",),
            start_date="2026-01",
            end_date="2026-02",
            unit="try_million",
            frequency=Frequency.MONTHLY,
            confirmed=True,
        )

        with patch("peanottsmor.lakehouse.adapters.bddk_adapter.fetch_monthly_raw") as mock_fetch:
            raw_path = self.root / "data" / "raw" / "bddk" / f"{ingest_id}.json"
            manifest_path = self.root / "data" / "manifests" / "ingestion" / f"{ingest_id}.json"
            mock_fetch.return_value = type(
                "Stored", (), {"ingest_id": ingest_id, "raw_path": raw_path, "manifest_path": manifest_path}
            )()

            result = acquire_series(self.root, req)

        self.assertIsInstance(result, AcquisitionResult)
        self.assertEqual(result.silver_ref.dataset_id, "bddk_credit_test")
        self.assertEqual(result.silver_ref.row_count, 2)
        self.assertEqual(result.quality_report.status, "pass")
        self.assertEqual(result.bronze_ref.ingest_id, ingest_id)

    def test_acquire_unconfirmed_fails_closed(self) -> None:
        req = SourceFetchRequest(
            source_id="evds",
            dataset_id="evds_rate_test",
            series_codes=("TP.KTF12",),
            start_date="01-08-2021",
            end_date="31-08-2021",
            confirmed=False,
        )
        with self.assertRaises(LakehouseError) as ctx:
            acquire_series(self.root, req)
        self.assertEqual(ctx.exception.error_code, "approval_required")

    def test_acquire_disallowed_dataset_rejected(self) -> None:
        req = SourceFetchRequest(
            source_id="evds",
            dataset_id="unauthorized_secret_dataset",
            series_codes=("TP.KTF12",),
            start_date="01-08-2021",
            end_date="31-08-2021",
            confirmed=True,
        )
        with self.assertRaises(LakehouseError) as ctx:
            acquire_series(self.root, req)
        self.assertEqual(ctx.exception.error_code, "source_policy_violation")
        self.assertIn("izin verilenler listesinde yok", str(ctx.exception))

    def test_acquire_invalid_series_code_pattern_rejected(self) -> None:
        # BDDK requires digits only (\d+)
        req = SourceFetchRequest(
            source_id="bddk",
            dataset_id="bddk_credit_test",
            series_codes=("INVALID_LETTER_CODE",),
            start_date="2026-01",
            end_date="2026-02",
            confirmed=True,
        )
        with self.assertRaises(LakehouseError) as ctx:
            acquire_series(self.root, req)
        self.assertEqual(ctx.exception.error_code, "source_policy_violation")
        self.assertIn("izin verilen desene", str(ctx.exception))

    def test_acquire_quality_failed_fails_closed(self) -> None:
        ingest_id = "20260920T120000Z_testevds_fail"
        self._setup_mock_evds(ingest_id)

        req = SourceFetchRequest(
            source_id="evds",
            dataset_id="evds_rate_test",
            series_id="evds.test_rate",
            series_codes=("TP.KTF12",),
            start_date="01-08-2021",
            end_date="31-08-2021",
            frequency=Frequency.WEEKLY,
            confirmed=True,
        )

        with patch("peanottsmor.lakehouse.adapters.evds_adapter.fetch_series_raw") as mock_fetch:
            raw_path = self.root / "data" / "raw" / "evds" / f"{ingest_id}.json"
            manifest_path = self.root / "data" / "manifests" / "ingestion" / f"{ingest_id}.json"
            mock_fetch.return_value = type(
                "Stored", (), {"ingest_id": ingest_id, "raw_path": raw_path, "manifest_path": manifest_path}
            )()

            # Mock quality report to return suspect
            with patch.object(
                EvdsSourceAdapter,
                "quality_report",
                return_value=type("QR", (), {"status": "suspect"})(),
            ):
                with self.assertRaises(LakehouseError) as ctx:
                    acquire_series(self.root, req)
                self.assertEqual(ctx.exception.error_code, "acquisition_quality_failed")

    def test_run_acquire_source_series_tool_success(self) -> None:
        ingest_id = "20260920T120000Z_testtool"
        self._setup_mock_evds(ingest_id)

        tool_req = AcquireToolRequest(
            source_id="evds",
            dataset_id="evds_rate_test",
            series_id="evds.test_rate",
            series_codes=("TP.KTF12",),
            start_date="01-08-2021",
            end_date="31-08-2021",
            frequency=Frequency.WEEKLY,
            confirmed=True,
        )

        with patch("peanottsmor.lakehouse.adapters.evds_adapter.fetch_series_raw") as mock_fetch:
            raw_path = self.root / "data" / "raw" / "evds" / f"{ingest_id}.json"
            manifest_path = self.root / "data" / "manifests" / "ingestion" / f"{ingest_id}.json"
            mock_fetch.return_value = type(
                "Stored", (), {"ingest_id": ingest_id, "raw_path": raw_path, "manifest_path": manifest_path}
            )()

            call = run_acquire_source_series(tool_req, repo_root=self.root)

        self.assertEqual(call.result.status, ExecutionStatus.OK)
        self.assertEqual(call.result.tool_name, TOOL_NAME)
        self.assertIsNotNone(call.acquisition_result)
        self.assertEqual(call.result.summary["quality_status"], "pass")
        self.assertEqual(call.result.summary["row_count"], 2)

    def test_run_acquire_tool_approval_required(self) -> None:
        tool_req = AcquireToolRequest(
            source_id="evds",
            dataset_id="evds_rate_test",
            series_codes=("TP.KTF12",),
            start_date="01-08-2021",
            end_date="31-08-2021",
            confirmed=False,
        )
        call = run_acquire_source_series(tool_req, repo_root=self.root)
        self.assertEqual(call.result.status, ExecutionStatus.INVALID)
        self.assertEqual(call.result.error_code, "approval_required")
        self.assertIsNone(call.acquisition_result)

    def test_run_acquire_tool_quality_failed(self) -> None:
        ingest_id = "20260920T120000Z_testtool_qfail"
        self._setup_mock_evds(ingest_id)

        tool_req = AcquireToolRequest(
            source_id="evds",
            dataset_id="evds_rate_test",
            series_codes=("TP.KTF12",),
            start_date="01-08-2021",
            end_date="31-08-2021",
            frequency=Frequency.WEEKLY,
            confirmed=True,
        )

        with patch("peanottsmor.lakehouse.adapters.evds_adapter.fetch_series_raw") as mock_fetch:
            raw_path = self.root / "data" / "raw" / "evds" / f"{ingest_id}.json"
            manifest_path = self.root / "data" / "manifests" / "ingestion" / f"{ingest_id}.json"
            mock_fetch.return_value = type(
                "Stored", (), {"ingest_id": ingest_id, "raw_path": raw_path, "manifest_path": manifest_path}
            )()

            with patch.object(
                EvdsSourceAdapter,
                "quality_report",
                return_value=type("QR", (), {"status": "quarantined"})(),
            ):
                call = run_acquire_source_series(tool_req, repo_root=self.root)

        # The source answered and its answer was not usable. That is the outside
        # world failing to establish a claim, not our storage failing.
        self.assertEqual(call.result.status, ExecutionStatus.INCONCLUSIVE)
        self.assertEqual(call.result.error_code, "acquisition_quality_failed")

    def test_confirmation_integration(self) -> None:
        # An acquisition is not a registered recipe, so it is not in the recipe
        # confirmation set; it has a gate of its own.
        self.assertNotIn("acquire_source_series", CONFIRMATION_SCRIPT_IDS)

        proposal = {
            "source_id": "evds",
            "dataset_id": "evds_monthly",
            "series_codes": ("TP.DK.USD.A.YTL",),
            "start_date": "01-01-2022",
            "end_date": "01-12-2022",
            "unit": "try",
        }
        question_text = _acquisition_confirmation_question(proposal)
        self.assertIn("Bu dış kaynaktan veri çekme işlemini onaylıyor musunuz?", question_text)
        self.assertIn("Kaynak: evds", question_text)
        self.assertIn("Veri kümesi: evds_monthly", question_text)
        self.assertIn("Seri kodları: TP.DK.USD.A.YTL", question_text)



class SourceConfigFailsClosedTests(unittest.TestCase):
    """A policy nobody can read is not permission to fetch without one."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        self.sources = self.root / "config" / "sources"
        self.sources.mkdir(parents=True)
        self._write_evds(
            {
                "schema_version": "1.0",
                "adapter_id": "evds",
                "allowed_datasets": ["evds_rate_test"],
                "series_code_pattern": "^[A-Za-z0-9._]+$",
                "fetch_date_format": "%d-%m-%Y",
            }
        )

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def _write_evds(self, payload: dict) -> None:
        (self.sources / "evds.json").write_text(json.dumps(payload), encoding="utf-8")

    def _request(self, dataset_id: str = "evds_rate_test") -> SourceFetchRequest:
        return SourceFetchRequest(
            source_id="evds",
            dataset_id=dataset_id,
            series_codes=("TP.KTF12",),
            start_date="01-08-2021",
            end_date="31-08-2021",
            confirmed=True,
        )

    def _assert_refuses(self, error_code: str) -> None:
        with self.assertRaises(LakehouseError) as ctx:
            acquire_series(self.root, self._request())
        self.assertEqual(ctx.exception.error_code, error_code)

    def test_malformed_config_refuses_instead_of_fetching(self) -> None:
        (self.sources / "evds.json").write_text("{ not json", encoding="utf-8")
        self._assert_refuses("source_config_unreadable")

    def test_non_object_config_refuses(self) -> None:
        (self.sources / "evds.json").write_text("[1, 2, 3]", encoding="utf-8")
        self._assert_refuses("source_config_unreadable")

    def test_missing_config_directory_refuses(self) -> None:
        for path in self.sources.iterdir():
            path.unlink()
        self.sources.rmdir()
        (self.root / "config").rmdir()
        self._assert_refuses("source_config_missing")

    def test_config_without_allowed_datasets_refuses(self) -> None:
        self._write_evds(
            {
                "adapter_id": "evds",
                "series_code_pattern": "^[A-Za-z0-9._]+$",
                "fetch_date_format": "%d-%m-%Y",
            }
        )
        self._assert_refuses("source_config_invalid")

    def test_config_with_empty_allowed_datasets_refuses(self) -> None:
        self._write_evds(
            {
                "adapter_id": "evds",
                "allowed_datasets": [],
                "series_code_pattern": "^[A-Za-z0-9._]+$",
                "fetch_date_format": "%d-%m-%Y",
            }
        )
        self._assert_refuses("source_config_invalid")

    def test_config_without_series_code_pattern_refuses(self) -> None:
        self._write_evds({"adapter_id": "evds", "allowed_datasets": ["evds_rate_test"]})
        self._assert_refuses("source_config_invalid")

    def test_config_with_uncompilable_pattern_refuses(self) -> None:
        self._write_evds(
            {
                "adapter_id": "evds",
                "allowed_datasets": ["evds_rate_test"],
                "series_code_pattern": "[",
            }
        )
        self._assert_refuses("source_config_invalid")

    def test_config_may_not_switch_off_user_confirmation(self) -> None:
        """A data file may make a source stricter, never looser."""
        self._write_evds(
            {
                "adapter_id": "evds",
                "allowed_datasets": ["evds_rate_test"],
                "series_code_pattern": "^[A-Za-z0-9._]+$",
                "require_confirmation": False,
            }
        )
        self._assert_refuses("source_config_invalid")

    def test_config_may_restate_that_confirmation_is_required(self) -> None:
        self._write_evds(
            {
                "adapter_id": "evds",
                "allowed_datasets": ["evds_rate_test"],
                "series_code_pattern": "^[A-Za-z0-9._]+$",
                "fetch_date_format": "%d-%m-%Y",
                "require_confirmation": True,
            }
        )
        adapter = get_source_adapter("evds", repo_root=self.root)
        self.assertTrue(adapter.policy.require_confirmation)

    def test_two_configs_claiming_one_adapter_refuse(self) -> None:
        (self.sources / "evds_legacy.json").write_text(
            json.dumps(
                {
                    "adapter_id": "evds",
                    "allowed_datasets": ["evds_monthly"],
                    "series_code_pattern": "^[A-Za-z0-9._]+$",
                }
            ),
            encoding="utf-8",
        )
        self._assert_refuses("source_config_ambiguous")

    def test_unknown_source_still_refuses_before_config(self) -> None:
        req = self._request().model_copy(update={"source_id": "imf"})
        with self.assertRaises(LakehouseError) as ctx:
            acquire_series(self.root, req)
        self.assertEqual(ctx.exception.error_code, "unknown_source_adapter")

    def test_adapter_built_from_config_enforces_whitelist(self) -> None:
        """The gate is the adapter's own policy, fed by the config on disk."""
        adapter = get_source_adapter("evds", repo_root=self.root)
        self.assertEqual(adapter.policy.allowed_datasets, ("evds_rate_test",))
        self.assertEqual(adapter.policy.series_code_pattern, "^[A-Za-z0-9._]+$")

        with self.assertRaises(LakehouseError) as ctx:
            adapter.fetch_raw(self.root, self._request(dataset_id="evds_monthly"))
        self.assertEqual(ctx.exception.error_code, "source_policy_violation")


class ProductionSourceConfigTests(unittest.TestCase):
    """The shipped configs are the whitelist, so they are read as data here."""

    repo_root = Path(__file__).resolve().parents[1]

    def test_shipped_configs_declare_a_usable_policy(self) -> None:
        for adapter_id in ("evds", "bddk"):
            with self.subTest(adapter_id=adapter_id):
                config = load_source_config(self.repo_root, adapter_id)
                overrides = policy_overrides(config, adapter_id)
                self.assertTrue(overrides["allowed_datasets"])
                self.assertTrue(overrides["series_code_pattern"])

    def test_shipped_configs_do_not_whitelist_test_datasets(self) -> None:
        for adapter_id in ("evds", "bddk"):
            with self.subTest(adapter_id=adapter_id):
                datasets = policy_overrides(
                    load_source_config(self.repo_root, adapter_id), adapter_id
                )["allowed_datasets"]
                offenders = [name for name in datasets if "test" in name.lower()]
                self.assertEqual(offenders, [])


if __name__ == "__main__":
    unittest.main()
