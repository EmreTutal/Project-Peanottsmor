"""Tests for Lakehouse Schema Snapshot and Capability Token (C1)."""

from __future__ import annotations

import unittest
import hashlib
import tempfile
from pathlib import Path

from peanottsmor.contracts import (
    DatasetSchemaSnapshotRef,
    Frequency,
    SchemaCapabilityRef,
)
from peanottsmor.lakehouse import (
    LakehouseError,
    build_schema_snapshot,
    canonical_schema_hash,
    issue_schema_capability,
    require_schema_capability,
    verify_schema_capability,
    verify_schema_snapshot,
)

ROOT = Path(__file__).resolve().parents[1]


class SchemaSnapshotTests(unittest.TestCase):
    def test_checksum_manifest_is_verified_not_merely_present(self) -> None:
        from peanottsmor.lakehouse.schema_snapshot import _verified_checksum_paths

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            payload = root / "quality.json"
            payload.write_text('{"status":"pass"}\n', encoding="utf-8")
            digest = hashlib.sha256(payload.read_bytes()).hexdigest()
            manifest = root / "CHECKSUMS.sha256"
            manifest.write_text(f"{digest}  quality.json\n", encoding="utf-8")
            # The helper returns resolved paths, and on macOS a /var tmpdir
            # resolves to /private/var, so compare against the resolved file.
            self.assertEqual(
                _verified_checksum_paths(root, manifest), {payload.resolve()}
            )

            payload.write_text('{"status":"pass","tampered":true}\n', encoding="utf-8")
            with self.assertRaises(ValueError):
                _verified_checksum_paths(root, manifest)

    def test_build_schema_snapshot_for_registered_dataset(self) -> None:
        dataset_id = "full_v1.bddk_monthly"
        snapshot_ref = build_schema_snapshot(ROOT, dataset_id)

        self.assertEqual(snapshot_ref.dataset_id, dataset_id)
        self.assertTrue(snapshot_ref.snapshot_id.startswith(f"{dataset_id}@"))
        self.assertIn("month_start", snapshot_ref.columns)
        self.assertIn("housing_loans_try_million", snapshot_ref.columns)
        self.assertEqual(snapshot_ref.grain, Frequency.MONTHLY)
        self.assertEqual(snapshot_ref.time_keys, ("month_start",))
        self.assertEqual(snapshot_ref.dtypes.get("month_start"), "month")
        self.assertEqual(snapshot_ref.dtypes.get("housing_loans_try_million"), "float")
        self.assertEqual(len(snapshot_ref.schema_sha256), 64)

    def test_verify_schema_snapshot_authentic(self) -> None:
        dataset_id = "full_v1.bddk_monthly"
        snapshot_ref = build_schema_snapshot(ROOT, dataset_id)
        self.assertTrue(verify_schema_snapshot(ROOT, snapshot_ref))

    def test_verify_schema_snapshot_tampered_fails(self) -> None:
        dataset_id = "full_v1.bddk_monthly"
        snapshot_ref = build_schema_snapshot(ROOT, dataset_id)

        # Altering data_sha256
        tampered_data = snapshot_ref.model_copy(update={"data_sha256": "0" * 64})
        self.assertFalse(verify_schema_snapshot(ROOT, tampered_data))

        # Altering schema_sha256
        tampered_schema = snapshot_ref.model_copy(update={"schema_sha256": "f" * 64})
        self.assertFalse(verify_schema_snapshot(ROOT, tampered_schema))

    def test_capability_token_lifecycle(self) -> None:
        dataset_id = "full_v1.bddk_monthly"
        snapshot_ref = build_schema_snapshot(ROOT, dataset_id)

        capability = issue_schema_capability(snapshot_ref)
        self.assertEqual(capability.dataset_id, dataset_id)
        self.assertEqual(capability.schema_sha256, snapshot_ref.schema_sha256)
        self.assertEqual(len(capability.capability_token), 64)

        # Valid capability passes verification and require
        self.assertTrue(verify_schema_capability(ROOT, capability))
        require_schema_capability(ROOT, capability)  # Does not raise

        # Tampered capability token fails closed
        tampered_token = capability.model_copy(update={"capability_token": "a" * 64})
        self.assertFalse(verify_schema_capability(ROOT, tampered_token))
        with self.assertRaises(LakehouseError) as ctx:
            require_schema_capability(ROOT, tampered_token)
        self.assertEqual(ctx.exception.error_code, "schema_tampered_or_drifted")

        # Tampered schema_sha256 fails closed
        tampered_schema = capability.model_copy(update={"schema_sha256": "b" * 64})
        self.assertFalse(verify_schema_capability(ROOT, tampered_schema))
        with self.assertRaises(LakehouseError):
            require_schema_capability(ROOT, tampered_schema)

    def test_unknown_dataset_fails_closed(self) -> None:
        with self.assertRaises(LakehouseError) as ctx:
            build_schema_snapshot(ROOT, "non_existent_dataset")
        self.assertEqual(ctx.exception.error_code, "dataset_not_found")

    def test_fail_closed_quality_gate(self) -> None:
        dataset_id = "full_v1.bddk_monthly"
        snapshot_ref = build_schema_snapshot(ROOT, dataset_id)

        # Verified PASS issues capability successfully
        self.assertEqual(snapshot_ref.quality_status, "pass")
        cap = issue_schema_capability(snapshot_ref)
        self.assertEqual(cap.dataset_id, dataset_id)

        # Quarantine / fail quality status blocks capability token issuance
        quarantined_snapshot = snapshot_ref.model_copy(update={"quality_status": "quarantine"})
        with self.assertRaises(LakehouseError) as ctx:
            issue_schema_capability(quarantined_snapshot)
        self.assertEqual(ctx.exception.error_code, "quality_gate_failed")

        # Corrupted / missing quality status blocks capability token issuance
        corrupted_snapshot = snapshot_ref.model_copy(update={"quality_status": "corrupted"})
        with self.assertRaises(LakehouseError) as ctx:
            issue_schema_capability(corrupted_snapshot)
        self.assertEqual(ctx.exception.error_code, "quality_gate_failed")


if __name__ == "__main__":
    unittest.main()
