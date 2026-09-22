"""Dataset schema snapshot and tamper-evident capability tokens (C1).

Every dataset used in execution must be pinned to its schema, grain, dtypes,
and file hash at plan validation time. If the underlying data or schema drifts,
execution fails closed.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from ..contracts import (
    DatasetSchemaSnapshotRef,
    Frequency,
    SchemaCapabilityRef,
)
from ..validation.dataset import file_sha256
from .binding import load_bindings
from .datasets import LakehouseError, load_datasets, read_dataset


def canonical_schema_hash(manifest: dict[str, object]) -> str:
    """Compute deterministic SHA-256 for a schema manifest."""
    raw = json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _verified_checksum_paths(repo_root: Path, checksum_file: Path) -> set[Path]:
    """Verify every checksum entry and return the resolved files it covers."""
    covered: set[Path] = set()
    if not checksum_file.is_file():
        raise ValueError("checksum manifest missing")
    # Resolve the root too: the containment check compares against a resolved
    # target, and on macOS a root under /var resolves to /private/var, which
    # would reject every entry as "outside repository".
    repo_root = repo_root.resolve()
    for raw_line in checksum_file.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        parts = line.split(None, 1)
        if len(parts) != 2 or len(parts[0]) != 64:
            raise ValueError("invalid checksum entry")
        expected, listed = parts
        target = (repo_root / listed.strip().lstrip("*")).resolve()
        if not target.is_relative_to(repo_root) or not target.is_file():
            raise ValueError("checksum target missing or outside repository")
        if file_sha256(target) != expected.lower():
            raise ValueError("checksum mismatch")
        covered.add(target)
    if not covered:
        raise ValueError("empty checksum manifest")
    return covered


def build_schema_snapshot(
    repo_root: Path,
    dataset_id: str,
    *,
    catalog_revision: str = "1.0",
) -> DatasetSchemaSnapshotRef:
    """Build a tamper-evident schema snapshot for a registered dataset."""
    repo_root = repo_root.resolve()
    datasets = load_datasets(repo_root)
    snapshot = datasets.get(dataset_id)
    if snapshot is None:
        raise LakehouseError(
            "dataset_not_found",
            f"Kayıtlı veri kümesi bulunamadı: {dataset_id!r}",
        )

    data_rows = read_dataset(repo_root, snapshot)
    columns = tuple(data_rows.columns)

    # Infer or assign dtypes based on contract role
    time_keys = tuple(snapshot.period_columns)
    entity_keys = (snapshot.entity_column,) if snapshot.entity_column else ()

    dtypes: dict[str, str] = {}
    for col in columns:
        if col in time_keys:
            dtypes[col] = "date" if snapshot.period_grain in (Frequency.DAILY, Frequency.WEEKLY) else "month"
        elif col in entity_keys:
            dtypes[col] = "string"
        else:
            dtypes[col] = "float"

    # Gather bindings for this dataset
    all_bindings = load_bindings(repo_root)
    dataset_bindings = sorted(
        (
            f"{b.series_id}:{b.column}:{b.row_filter_column}={b.row_filter_value}"
            if b.row_filter_column
            else f"{b.series_id}:{b.column}"
        )
        for b in all_bindings.values()
        if b.dataset_id == dataset_id
    )

    # Check for medallion quality report or handoff integrity manifest
    dataset_dir = (repo_root / snapshot.relative_path).parent
    quality_file = dataset_dir / "quality.json"
    quality_status = "missing_quality_evidence"
    checksum_file = dataset_dir / "CHECKSUMS.sha256"
    checksum_file_lower = dataset_dir / "checksums.sha256"
    checksum_manifest = checksum_file if checksum_file.is_file() else checksum_file_lower
    verified_paths: set[Path] = set()
    checksum_valid = False
    try:
        verified_paths = _verified_checksum_paths(repo_root, checksum_manifest)
        checksum_valid = (repo_root / snapshot.relative_path).resolve() in verified_paths
    except (OSError, UnicodeError, ValueError):
        checksum_valid = False

    if quality_file.is_file():
        try:
            q_payload = json.loads(quality_file.read_text(encoding="utf-8"))
            if not checksum_valid or quality_file.resolve() not in verified_paths:
                quality_status = "corrupted"
            else:
                quality_status = str(q_payload.get("status", "quarantine"))
        except Exception:
            quality_status = "corrupted"
    else:
        # Check for handoff/catalog verified manifests
        input_manifest = dataset_dir / "input_manifest.json"
        source_manifest = dataset_dir / "source_manifest.json"
        if input_manifest.is_file():
            try:
                im_payload = json.loads(input_manifest.read_text(encoding="utf-8"))
                integrity = im_payload.get("integrity_checks", {})
                if checksum_valid and (
                    integrity.get("status") == "pass"
                    or im_payload.get("quality_status") == "pass"
                ):
                    quality_status = "pass"
                else:
                    quality_status = "quarantine"
            except Exception:
                quality_status = "corrupted"
        elif source_manifest.is_file():
            try:
                sm_payload = json.loads(source_manifest.read_text(encoding="utf-8"))
                if checksum_valid and sm_payload.get("package_id"):
                    quality_status = "pass"
                else:
                    quality_status = "quarantine"
            except Exception:
                quality_status = "corrupted"
        elif checksum_valid:
            quality_status = "pass"

    manifest: dict[str, object] = {
        "catalog_revision": catalog_revision,
        "columns": list(columns),
        "data_sha256": snapshot.sha256,
        "dataset_id": dataset_id,
        "dtypes": dict(sorted(dtypes.items())),
        "entity_keys": list(entity_keys),
        "grain": snapshot.period_grain.value,
        "quality_status": quality_status,
        "series_bindings": dataset_bindings,
        "snapshot_id": snapshot.snapshot_id,
        "time_keys": list(time_keys),
    }
    schema_sha = canonical_schema_hash(manifest)

    return DatasetSchemaSnapshotRef(
        dataset_id=dataset_id,
        snapshot_id=snapshot.snapshot_id,
        columns=columns,
        dtypes=dtypes,
        grain=snapshot.period_grain,
        time_keys=time_keys,
        entity_keys=entity_keys,
        series_bindings=tuple(dataset_bindings),
        catalog_revision=catalog_revision,
        quality_status=quality_status,
        data_sha256=snapshot.sha256,
        schema_sha256=schema_sha,
    )


def verify_schema_snapshot(
    repo_root: Path,
    snapshot_ref: DatasetSchemaSnapshotRef,
) -> bool:
    """Verify that current disk data matches the snapshot reference byte-for-byte."""
    try:
        current = build_schema_snapshot(
            repo_root,
            snapshot_ref.dataset_id,
            catalog_revision=snapshot_ref.catalog_revision,
        )
        return (
            current.schema_sha256 == snapshot_ref.schema_sha256
            and current.data_sha256 == snapshot_ref.data_sha256
        )
    except LakehouseError:
        return False


def issue_schema_capability(
    snapshot_ref: DatasetSchemaSnapshotRef,
    granted_at: str = "validated",
) -> SchemaCapabilityRef:
    """Issue an execution capability token for a validated schema snapshot."""
    if snapshot_ref.quality_status != "pass":
        raise LakehouseError(
            "quality_gate_failed",
            f"{snapshot_ref.dataset_id}: Kalite doğrulaması geçmedi (durum: {snapshot_ref.quality_status}). Yetki belirteci verilemez.",
        )
    token_payload = f"{snapshot_ref.dataset_id}:{snapshot_ref.snapshot_id}:{snapshot_ref.schema_sha256}:{granted_at}"
    token = hashlib.sha256(token_payload.encode("utf-8")).hexdigest()
    return SchemaCapabilityRef(
        dataset_id=snapshot_ref.dataset_id,
        snapshot_id=snapshot_ref.snapshot_id,
        schema_sha256=snapshot_ref.schema_sha256,
        granted_at=granted_at,
        capability_token=token,
    )


def verify_schema_capability(
    repo_root: Path,
    capability: SchemaCapabilityRef,
) -> bool:
    """Verify that a capability token is authentic and the dataset has not drifted."""
    token_payload = f"{capability.dataset_id}:{capability.snapshot_id}:{capability.schema_sha256}:{capability.granted_at}"
    expected_token = hashlib.sha256(token_payload.encode("utf-8")).hexdigest()
    if capability.capability_token != expected_token:
        return False

    try:
        current = build_schema_snapshot(repo_root, capability.dataset_id)
        return (
            current.schema_sha256 == capability.schema_sha256
            and current.quality_status == "pass"
        )
    except LakehouseError:
        return False


def require_schema_capability(
    repo_root: Path,
    capability: SchemaCapabilityRef,
) -> None:
    """Fail closed if capability is invalid or dataset schema has drifted."""
    if not verify_schema_capability(repo_root, capability):
        raise LakehouseError(
            "schema_tampered_or_drifted",
            f"{capability.dataset_id}: Şema yetki belirteci geçersiz veya veri/şema manipüle edilmiş",
        )
