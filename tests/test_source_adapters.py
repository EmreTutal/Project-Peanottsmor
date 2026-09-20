"""Tests for Lakehouse SourceAdapters and Adapter Registry (C1)."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from peanottsmor.contracts import Frequency
from peanottsmor.lakehouse import (
    BddkSourceAdapter,
    EvdsSourceAdapter,
    LakehouseError,
    SourceAdapterRegistry,
    SourceFetchRequest,
    build_default_adapter_registry,
    get_source_adapter,
)
from peanottsmor.lakehouse.adapters.protocol import BronzeRef, SilverRef


class SourceAdapterTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        (self.root / "data" / "raw").mkdir(parents=True)
        (self.root / "data" / "manifests" / "ingestion").mkdir(parents=True)
        (self.root / "data" / "normalized").mkdir(parents=True)

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_default_registry_has_evds_and_bddk(self) -> None:
        registry = build_default_adapter_registry()
        sources = registry.list_sources()
        self.assertIn("evds", sources)
        self.assertIn("bddk", sources)

        evds = registry.get("evds")
        self.assertIsInstance(evds, EvdsSourceAdapter)
        self.assertEqual(evds.descriptor.source_id, "evds")

        bddk = registry.get("bddk")
        self.assertIsInstance(bddk, BddkSourceAdapter)
        self.assertEqual(bddk.descriptor.source_id, "bddk")

    def test_unknown_source_fails_closed(self) -> None:
        registry = build_default_adapter_registry()
        with self.assertRaises(LakehouseError) as ctx:
            registry.get("unknown_external_source")
        self.assertEqual(ctx.exception.error_code, "unknown_source_adapter")

    def test_duplicate_registration_refused(self) -> None:
        registry = build_default_adapter_registry()
        with self.assertRaises(LakehouseError) as ctx:
            registry.register("evds", EvdsSourceAdapter())
        self.assertEqual(ctx.exception.error_code, "adapter_already_registered")

    def test_evds_policy_rejects_disallowed_host(self) -> None:
        evds = EvdsSourceAdapter()
        req = SourceFetchRequest(
            source_id="evds",
            dataset_id="test_rate",
            series_codes=("TP.KTF12",),
            start_date="01-01-2022",
            end_date="01-06-2022",
            extra_params={"base_url": "https://malicious-host.com/api"},
        )
        with self.assertRaises(LakehouseError) as ctx:
            evds.fetch_raw(self.root, req)
        self.assertEqual(ctx.exception.error_code, "source_policy_violation")

    def test_bddk_policy_rejects_disallowed_host(self) -> None:
        bddk = BddkSourceAdapter()
        req = SourceFetchRequest(
            source_id="bddk",
            dataset_id="test_bddk",
            series_codes=("1534",),
            start_date="2022-01",
            end_date="2022-06",
            extra_params={"report_url": "https://attacker.org/steal"},
        )
        with self.assertRaises(LakehouseError) as ctx:
            bddk.fetch_raw(self.root, req)
        self.assertEqual(ctx.exception.error_code, "source_policy_violation")

    def test_adapter_policy_requires_confirmation_and_enforces_window(self) -> None:
        evds = EvdsSourceAdapter()
        unconfirmed = SourceFetchRequest(
            source_id="evds",
            dataset_id="test_rate",
            series_id="evds.test_rate",
            series_codes=("TP.KTF12",),
            start_date="01-01-2022",
            end_date="01-06-2022",
        )
        with self.assertRaises(LakehouseError) as ctx:
            evds.fetch_raw(self.root, unconfirmed)
        self.assertEqual(ctx.exception.error_code, "approval_required")

        too_wide = unconfirmed.model_copy(
            update={"start_date": "01-01-2010", "end_date": "01-06-2022", "confirmed": True}
        )
        with self.assertRaises(LakehouseError) as ctx:
            evds.fetch_raw(self.root, too_wide)
        self.assertEqual(ctx.exception.error_code, "source_policy_violation")

    def test_bddk_normalization_produces_silver_and_quality(self) -> None:
        bddk = BddkSourceAdapter()
        ingest_id = "20260920T000000Z_testbddk"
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

        import hashlib
        raw_sha = hashlib.sha256(content).hexdigest()

        manifest = {
            "ingest_id": ingest_id,
            "source": "bddk",
            "family": "monthly",
            "status": "complete",
            "files": [
                {
                    "path": raw_path.relative_to(self.root).as_posix(),
                    "role": "raw_response",
                    "sha256": raw_sha,
                    "size_bytes": len(content),
                }
            ],
            "response": {
                "sha256": raw_sha,
                "validated_row_count": 2,
            },
        }
        manifest_path = self.root / "data" / "manifests" / "ingestion" / f"{ingest_id}.json"
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

        bronze_ref = BronzeRef(
            ingest_id=ingest_id,
            dataset_id="bddk_credit_test",
            raw_sha256=raw_sha,
            raw_path=raw_path.relative_to(self.root).as_posix(),
            manifest_path=manifest_path.relative_to(self.root).as_posix(),
            size_bytes=len(content),
            fetched_at="2026-09-20T00:00:00Z",
            request_url="https://www.bddk.org.tr/BultenAylik/tr/Home/GelismisRaporGetir",
        )

        silver_ref = bddk.normalize(self.root, bronze_ref)
        self.assertEqual(silver_ref.dataset_id, "bddk_credit_test")
        self.assertEqual(silver_ref.row_count, 2)  # 2 months * 1 selected dimension (TOPLAM)
        self.assertEqual(silver_ref.frequency, Frequency.MONTHLY)
        self.assertEqual(silver_ref.quality_status, "pass")

        # Check quality report
        report = bddk.quality_report(self.root, silver_ref)
        self.assertEqual(report.status, "pass")
        self.assertEqual(report.total_observations, 2)
        self.assertEqual(report.missing_count, 0)
        self.assertEqual(report.duplicate_count, 0)

    def test_evds_normalization_uses_bronze_semantics_and_quality_contract(self) -> None:
        import hashlib

        adapter = EvdsSourceAdapter()
        ingest_id = "20260920T000000Z_testevds"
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
        bronze = BronzeRef(
            ingest_id=ingest_id,
            dataset_id="evds_rate_test",
            series_id="evds.test_rate",
            series_code="TP.KTF12",
            unit="percent",
            frequency=Frequency.WEEKLY,
            raw_sha256=digest,
            raw_path=raw_path.relative_to(self.root).as_posix(),
            manifest_path=manifest_path.relative_to(self.root).as_posix(),
            size_bytes=len(content),
            fetched_at="2026-09-20T00:00:00Z",
            request_url="https://evds3.tcmb.gov.tr/igmevdsms-dis",
        )
        silver = adapter.normalize(self.root, bronze)
        self.assertEqual(silver.frequency, Frequency.WEEKLY)
        self.assertEqual(silver.row_count, 2)
        report = adapter.quality_report(self.root, silver)
        self.assertEqual(report.status, "pass")
        self.assertEqual(report.total_observations, 2)

    def test_shared_adapter_conformance(self) -> None:
        """Both EVDS and BDDK conform to the SourceAdapter protocol and quality gate."""
        registry = build_default_adapter_registry()
        for source_id in ("evds", "bddk"):
            adapter = registry.get(source_id)
            desc = adapter.descriptor
            self.assertEqual(desc.source_id, source_id)
            self.assertTrue(desc.display_name)
            self.assertTrue(desc.description)
            self.assertTrue(desc.supported_frequencies)

            pol = adapter.policy
            self.assertTrue(pol.allowed_hosts)
            self.assertGreater(pol.max_range_months, 0)

            # Quality report on non-existent silver ref fails closed
            fake_silver = SilverRef(
                dataset_id="non_existent",
                directory_relative_path="data/silver/fake",
                observations_sha256="0" * 64,
                row_count=0,
                frequency=Frequency.MONTHLY,
                quality_status="pass",
                bronze_ingest_id="fake_bronze",
            )
            with self.assertRaises(LakehouseError) as ctx:
                adapter.quality_report(self.root, fake_silver)
            self.assertEqual(ctx.exception.error_code, "silver_quality_missing")


if __name__ == "__main__":
    unittest.main()
