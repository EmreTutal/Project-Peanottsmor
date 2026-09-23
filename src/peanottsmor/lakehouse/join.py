"""Deterministic Join Candidates and Join Validator Gate (C2).

Enforces strict key verification, grain alignment, cardinality checks (no cartesian
blowups), and explicit coverage policies before any table join is permitted.
"""

from __future__ import annotations

import hashlib
import json
from enum import StrEnum
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from ..contracts import DatasetSchemaSnapshotRef, SchemaCapabilityRef, SeriesTable
from .binding import load_bindings
from .datasets import DatasetRows, LakehouseError, filter_rows, load_datasets, read_dataset
from .schema_snapshot import require_schema_capability, verify_schema_snapshot


def _series_rows(repo_root: Path, dataset_rows: DatasetRows, series_id: str) -> DatasetRows:
    """This series' own rows from `dataset_rows`, whether its file is shared or not.

    A cross-dataset join reads each side's file directly rather than through
    `tables.py`'s per-series binding path, so it must apply the same row
    selector itself -- otherwise a join between two series that each live in
    a multi-series file (an EVDS datagroup parquet, a BDDK weekly file) would
    compute cardinality and produce output over every series in the file, not
    just the two requested. An empty selector (single-series file) is a
    documented no-op in `filter_rows`.
    """

    binding = load_bindings(repo_root).get(series_id)
    column = binding.row_filter_column if binding is not None else ""
    value = binding.row_filter_value if binding is not None else ""
    return filter_rows(dataset_rows, column, value)


class AlignmentPolicy(StrEnum):
    """How temporal boundaries are aligned when joining series."""

    REQUIRE_FULL_COVERAGE = "require_full_coverage"
    INTERSECTION = "intersection"
    LEFT_JOIN = "left_join"


class JoinCandidate(BaseModel):
    """A proposed join between two registered datasets or series.

    NOT executable by itself. Requires passing `validate_join` to obtain a `JoinCapabilityRef`.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    left_series_id: str
    right_series_id: str
    left_snapshot: DatasetSchemaSnapshotRef
    right_snapshot: DatasetSchemaSnapshotRef
    time_keys: tuple[str, ...] = ("period",)
    entity_keys: tuple[str, ...] = ()
    expected_cardinality: Literal["1:1"] = "1:1"
    alignment_policy: AlignmentPolicy = AlignmentPolicy.REQUIRE_FULL_COVERAGE
    unit_compatibility_required: bool = False
    start_period: str | None = None
    end_period: str | None = None
    confidence: float = 1.0
    reason: str = ""


class JoinCapabilityRef(BaseModel):
    """Tamper-evident capability token permitting physical execution of a join."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    left_dataset_id: str
    right_dataset_id: str
    left_snapshot_id: str
    right_snapshot_id: str
    left_series_id: str
    right_series_id: str
    time_keys: tuple[str, ...] = ("period",)
    entity_keys: tuple[str, ...] = ()
    expected_cardinality: Literal["1:1"] = "1:1"
    unit_compatibility_required: bool = False
    start_period: str | None = None
    end_period: str | None = None
    left_schema_sha256: str
    right_schema_sha256: str
    validation_sha256: str
    alignment_policy: AlignmentPolicy
    aligned_keys: tuple[tuple[str, ...], ...]
    dropped_keys: tuple[tuple[str, ...], ...]
    aligned_periods: tuple[str, ...]
    dropped_periods: tuple[str, ...]
    granted_at: str
    capability_token: str


class JoinValidationResult(BaseModel):
    """Result of deterministic join validation."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    passed: bool
    refusal_code: str | None = None
    refusal_reason: str | None = None
    capability_ref: JoinCapabilityRef | None = None
    aligned_periods: tuple[str, ...] = ()
    dropped_periods: tuple[str, ...] = ()
    resulting_row_count: int = 0
    diagnostics: tuple[str, ...] = ()


def _row_key(table, row: dict[str, str], index: int, time_keys, entity_keys) -> tuple[str, ...]:
    """Return the canonical physical join key for one row."""
    values: list[str] = []
    period_columns = set(table.snapshot.period_columns)
    for key in time_keys:
        if key == "period" or key in period_columns:
            values.append(table.periods[index])
        else:
            values.append(str(row.get(key, "")).strip())
    values.extend(str(row.get(key, "")).strip() for key in entity_keys)
    return tuple(values)


def _capability_payload(capability: JoinCapabilityRef) -> dict[str, object]:
    """All execution-authorising fields, excluding their hashes."""
    return {
        "left_dataset_id": capability.left_dataset_id,
        "right_dataset_id": capability.right_dataset_id,
        "left_snapshot_id": capability.left_snapshot_id,
        "right_snapshot_id": capability.right_snapshot_id,
        "left_schema_sha256": capability.left_schema_sha256,
        "right_schema_sha256": capability.right_schema_sha256,
        "left_series_id": capability.left_series_id,
        "right_series_id": capability.right_series_id,
        "time_keys": list(capability.time_keys),
        "entity_keys": list(capability.entity_keys),
        "expected_cardinality": capability.expected_cardinality,
        "unit_compatibility_required": capability.unit_compatibility_required,
        "start_period": capability.start_period,
        "end_period": capability.end_period,
        "alignment_policy": capability.alignment_policy.value,
        "aligned_keys": [list(key) for key in capability.aligned_keys],
        "dropped_keys": [list(key) for key in capability.dropped_keys],
        "aligned_periods": list(capability.aligned_periods),
        "dropped_periods": list(capability.dropped_periods),
        "granted_at": capability.granted_at,
    }


def _payload_sha256(payload: dict[str, object]) -> str:
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def validate_join(
    candidate: JoinCandidate,
    repo_root: Path,
) -> JoinValidationResult:
    """Validate a JoinCandidate deterministically.

    Checks:
    1. Keys exist in both schema snapshots.
    2. Grains / frequencies match.
    3. Cardinality: no duplicate period keys in either dataset (prevents cartesian blowup).
    4. Coverage: enforces REQUIRE_FULL_COVERAGE or computes dropped periods under INTERSECTION.
    5. Returns JoinCapabilityRef only upon PASS.
    """
    repo_root = repo_root.resolve()

    if not verify_schema_snapshot(repo_root, candidate.left_snapshot) or not verify_schema_snapshot(
        repo_root, candidate.right_snapshot
    ):
        return JoinValidationResult(
            passed=False,
            refusal_code="schema_tampered_or_drifted",
            refusal_reason="Join adayındaki şema snapshot'ı güncel veriyle uyuşmuyor",
        )

    # 1. Grain alignment
    if candidate.left_snapshot.grain != candidate.right_snapshot.grain:
        return JoinValidationResult(
            passed=False,
            refusal_code="mixed_grain_unsupported",
            refusal_reason=(
                f"Farklı frekanstaki seriler ({candidate.left_snapshot.grain.value} ve "
                f"{candidate.right_snapshot.grain.value}) doğrudan birleştirilemez"
            ),
        )

    # 2. Series binding check
    left_b = {b.split(":")[0] for b in candidate.left_snapshot.series_bindings}
    if candidate.left_series_id not in left_b and candidate.left_series_id not in candidate.left_snapshot.columns:
        return JoinValidationResult(
            passed=False,
            refusal_code="series_binding_mismatch",
            refusal_reason=f"Sol seri {candidate.left_series_id!r} sol veri kümesi bağlamalarında kayıtlı değil",
        )
    right_b = {b.split(":")[0] for b in candidate.right_snapshot.series_bindings}
    if candidate.right_series_id not in right_b and candidate.right_series_id not in candidate.right_snapshot.columns:
        return JoinValidationResult(
            passed=False,
            refusal_code="series_binding_mismatch",
            refusal_reason=f"Sağ seri {candidate.right_series_id!r} sağ veri kümesi bağlamalarında kayıtlı değil",
        )

    if candidate.unit_compatibility_required:
        from ..catalog.loader import load_catalog

        catalog = {item.series_id: item for item in load_catalog(repo_root)}
        left_meta = catalog.get(candidate.left_series_id)
        right_meta = catalog.get(candidate.right_series_id)
        if left_meta is None or right_meta is None or (
            left_meta.unit != right_meta.unit
            or left_meta.measure_type != right_meta.measure_type
        ):
            return JoinValidationResult(
                passed=False,
                refusal_code="join_semantics_incompatible",
                refusal_reason="Join serilerinin birim veya ölçü türleri uyumlu değil",
            )

    # 3. Key existence in schemas
    left_columns = set(candidate.left_snapshot.columns) | {"period"}
    right_columns = set(candidate.right_snapshot.columns) | {"period"}
    for k in candidate.time_keys:
        if k not in left_columns or k not in right_columns:
            return JoinValidationResult(
                passed=False,
                refusal_code="join_key_missing",
                refusal_reason=f"Zaman anahtarı {k!r} her iki şemada mevcut değil",
            )
    for k in candidate.entity_keys:
        if k not in left_columns or k not in right_columns:
            return JoinValidationResult(
                passed=False,
                refusal_code="join_key_missing",
                refusal_reason=f"Varlık anahtarı {k!r} her iki şemada mevcut değil",
            )

    # 4. Read data to inspect cardinality and periods
    datasets = load_datasets(repo_root)
    left_ds = datasets.get(candidate.left_snapshot.dataset_id)
    right_ds = datasets.get(candidate.right_snapshot.dataset_id)
    if left_ds is None or right_ds is None:
        return JoinValidationResult(
            passed=False,
            refusal_code="dataset_not_found",
            refusal_reason="Join edilecek veri kümelerinden biri katalogda bulunamadı",
        )

    left_rows = _series_rows(repo_root, read_dataset(repo_root, left_ds), candidate.left_series_id)
    right_rows = _series_rows(repo_root, read_dataset(repo_root, right_ds), candidate.right_series_id)

    left_c_keys = [
        _row_key(left_rows, row, index, candidate.time_keys, candidate.entity_keys)
        for index, row in enumerate(left_rows.rows)
    ]
    right_c_keys = [
        _row_key(right_rows, row, index, candidate.time_keys, candidate.entity_keys)
        for index, row in enumerate(right_rows.rows)
    ]
    if candidate.start_period is not None:
        left_c_keys = [key for key in left_c_keys if key[0] >= candidate.start_period]
        right_c_keys = [key for key in right_c_keys if key[0] >= candidate.start_period]
    if candidate.end_period is not None:
        left_c_keys = [key for key in left_c_keys if key[0] <= candidate.end_period]
        right_c_keys = [key for key in right_c_keys if key[0] <= candidate.end_period]

    if candidate.expected_cardinality == "1:1":
        if len(left_c_keys) != len(set(left_c_keys)):
            return JoinValidationResult(
                passed=False,
                refusal_code="join_cardinality_violation",
                refusal_reason="Sol tabloda mükerrer birleştirme anahtarları bulundu; 1:1 join kardinalite ihlali",
            )
        if len(right_c_keys) != len(set(right_c_keys)):
            return JoinValidationResult(
                passed=False,
                refusal_code="join_cardinality_violation",
                refusal_reason="Sağ tabloda mükerrer birleştirme anahtarları bulundu; 1:1 join kardinalite ihlali",
            )

    left_set = set(left_c_keys)
    right_set = set(right_c_keys)
    intersection = left_set & right_set

    if not intersection:
        return JoinValidationResult(
            passed=False,
            refusal_code="zero_overlap_refused",
            refusal_reason="İki serinin ortak dönemi yok; join işlemi sıfır satır üretir",
        )

    # 5. Coverage policy enforcement
    if candidate.alignment_policy == AlignmentPolicy.REQUIRE_FULL_COVERAGE:
        if left_set != right_set:
            diff = tuple(sorted(left_set ^ right_set))
            diff_periods = tuple(dict.fromkeys(key[0] for key in diff))
            return JoinValidationResult(
                passed=False,
                refusal_code="coverage_incomplete",
                refusal_reason=(
                    f"Tam kapsam politikası (require_full_coverage) seçildi ancak serilerin dönemleri örtüşmüyor "
                    f"({len(diff)} dönem uyuşmazlığı: {diff[:3]}...)"
                ),
                dropped_periods=diff_periods,
            )
        aligned_keys = tuple(sorted(intersection))
        dropped_keys: tuple[tuple[str, ...], ...] = ()
    elif candidate.alignment_policy == AlignmentPolicy.INTERSECTION:
        aligned_keys = tuple(sorted(intersection))
        dropped_keys = tuple(sorted((left_set - intersection) | (right_set - intersection)))
    else:  # LEFT_JOIN
        aligned_keys = tuple(sorted(left_set))
        dropped_keys = tuple(sorted(right_set - intersection))

    aligned = tuple(dict.fromkeys(key[0] for key in aligned_keys))
    dropped = tuple(dict.fromkeys(key[0] for key in dropped_keys))

    # 6. Issue JoinCapabilityRef
    capability_without_hashes = JoinCapabilityRef(
        left_dataset_id=candidate.left_snapshot.dataset_id,
        right_dataset_id=candidate.right_snapshot.dataset_id,
        left_snapshot_id=candidate.left_snapshot.snapshot_id,
        right_snapshot_id=candidate.right_snapshot.snapshot_id,
        left_series_id=candidate.left_series_id,
        right_series_id=candidate.right_series_id,
        time_keys=candidate.time_keys,
        entity_keys=candidate.entity_keys,
        expected_cardinality=candidate.expected_cardinality,
        unit_compatibility_required=candidate.unit_compatibility_required,
        start_period=candidate.start_period,
        end_period=candidate.end_period,
        left_schema_sha256=candidate.left_snapshot.schema_sha256,
        right_schema_sha256=candidate.right_snapshot.schema_sha256,
        validation_sha256="0" * 64,
        alignment_policy=candidate.alignment_policy,
        aligned_keys=aligned_keys,
        dropped_keys=dropped_keys,
        aligned_periods=aligned,
        dropped_periods=dropped,
        granted_at="validated",
        capability_token="0" * 64,
    )
    val_sha = _payload_sha256(_capability_payload(capability_without_hashes))
    capability_ref = capability_without_hashes.model_copy(
        update={
            "validation_sha256": val_sha,
            "capability_token": hashlib.sha256(
                f"join_capability:{val_sha}".encode("utf-8")
            ).hexdigest(),
        }
    )

    diagnostics = (
        f"Grain: {candidate.left_snapshot.grain.value}",
        f"Aligned periods: {len(aligned)}",
        f"Dropped periods: {len(dropped)}",
        f"Cardinality: {candidate.expected_cardinality} verified",
    )

    return JoinValidationResult(
        passed=True,
        capability_ref=capability_ref,
        aligned_periods=aligned,
        dropped_periods=dropped,
        resulting_row_count=len(aligned_keys),
        diagnostics=diagnostics,
    )


def verify_join_capability(capability: JoinCapabilityRef) -> bool:
    """Verify cryptographic authenticity of a JoinCapabilityRef."""
    validation_sha = _payload_sha256(_capability_payload(capability))
    if validation_sha != capability.validation_sha256:
        return False
    expected_token = hashlib.sha256(f"join_capability:{capability.validation_sha256}".encode("utf-8")).hexdigest()
    return capability.capability_token == expected_token


def execute_validated_join(
    repo_root: Path,
    capability: JoinCapabilityRef,
    left_snapshot: DatasetSchemaSnapshotRef,
    right_snapshot: DatasetSchemaSnapshotRef,
    left_capability: SchemaCapabilityRef,
    right_capability: SchemaCapabilityRef,
) -> dict[str, object]:
    """Execute a join strictly governed by a validated JoinCapabilityRef."""
    repo_root = repo_root.resolve()
    require_schema_capability(repo_root, left_capability)
    require_schema_capability(repo_root, right_capability)

    if not verify_join_capability(capability):
        raise LakehouseError(
            "schema_tampered_or_drifted",
            "Join yetki belirteci geçersiz veya manipüle edilmiş",
        )

    if (
        capability.left_dataset_id != left_snapshot.dataset_id
        or capability.right_dataset_id != right_snapshot.dataset_id
        or capability.left_snapshot_id != left_snapshot.snapshot_id
        or capability.right_snapshot_id != right_snapshot.snapshot_id
        or capability.left_schema_sha256 != left_snapshot.schema_sha256
        or capability.right_schema_sha256 != right_snapshot.schema_sha256
        or left_capability.dataset_id != left_snapshot.dataset_id
        or right_capability.dataset_id != right_snapshot.dataset_id
        or left_capability.schema_sha256 != left_snapshot.schema_sha256
        or right_capability.schema_sha256 != right_snapshot.schema_sha256
    ):
        raise LakehouseError(
            "schema_tampered_or_drifted",
            "Join yetkisi ile sağlanan snapshot/şema yetkileri uyuşmuyor",
        )

    current = validate_join(
        JoinCandidate(
            left_series_id=capability.left_series_id,
            right_series_id=capability.right_series_id,
            left_snapshot=left_snapshot,
            right_snapshot=right_snapshot,
            time_keys=capability.time_keys,
            entity_keys=capability.entity_keys,
            expected_cardinality=capability.expected_cardinality,
            alignment_policy=capability.alignment_policy,
            unit_compatibility_required=capability.unit_compatibility_required,
            start_period=capability.start_period,
            end_period=capability.end_period,
        ),
        repo_root,
    )
    if not current.passed or current.capability_ref != capability:
        raise LakehouseError(
            "schema_tampered_or_drifted",
            "Join yetkisi güncel veri üzerinde yeniden doğrulanamadı",
        )

    datasets = load_datasets(repo_root)
    left_ds = datasets.get(capability.left_dataset_id)
    right_ds = datasets.get(capability.right_dataset_id)
    if left_ds is None or right_ds is None:
        raise LakehouseError("dataset_not_found", "Join edilecek veri kümesi bulunamadı")

    left_data = _series_rows(repo_root, read_dataset(repo_root, left_ds), capability.left_series_id)
    right_data = _series_rows(repo_root, read_dataset(repo_root, right_ds), capability.right_series_id)

    left_col = next((b.split(":")[1] for b in left_snapshot.series_bindings if b.startswith(f"{capability.left_series_id}:")), None) or capability.left_series_id
    right_col = next((b.split(":")[1] for b in right_snapshot.series_bindings if b.startswith(f"{capability.right_series_id}:")), None) or capability.right_series_id

    left_by_key = {
        _row_key(left_data, row, index, capability.time_keys, capability.entity_keys): row
        for index, row in enumerate(left_data.rows)
    }
    right_by_key = {
        _row_key(right_data, row, index, capability.time_keys, capability.entity_keys): row
        for index, row in enumerate(right_data.rows)
    }

    joined_rows = []
    key_columns = ("month_start", *capability.entity_keys)
    for key in capability.aligned_keys:
        left_row = left_by_key.get(key, {})
        right_row = right_by_key.get(key, {})
        joined_rows.append(
            {
                **dict(zip(key_columns, key, strict=True)),
                capability.left_series_id: left_row.get(left_col),
                capability.right_series_id: right_row.get(right_col),
                left_col: left_row.get(left_col),
                right_col: right_row.get(right_col),
            }
        )

    return {
        "rows": joined_rows,
        "row_count": len(joined_rows),
        "columns": [
            *key_columns,
            capability.left_series_id,
            capability.right_series_id,
            left_col,
            right_col,
        ],
        "aligned_periods": capability.aligned_periods,
        "dropped_periods": capability.dropped_periods,
        "capability_token": capability.capability_token,
    }


def series_table_from_validated_join(
    base_table: SeriesTable, join_output: dict[str, object]
) -> SeriesTable:
    """Project authoritative join output into the public SeriesTable contract."""
    raw_rows = join_output.get("rows")
    if not isinstance(raw_rows, list):
        raise LakehouseError("data_precondition_failed", "Join çıktısı satır listesi taşımıyor")
    rows: list[dict[str, str | float | None]] = []
    periods: list[str] = []
    for raw in raw_rows:
        if not isinstance(raw, dict):
            raise LakehouseError("data_precondition_failed", "Join çıktısında geçersiz satır var")
        period = str(raw.get("month_start") or "")
        if not period:
            raise LakehouseError("data_precondition_failed", "Join çıktısında dönem eksik")
        periods.append(period)
        def value_for(series_id: str):
            value = raw.get(series_id)
            if isinstance(value, str):
                try:
                    return float(value)
                except ValueError:
                    return value
            return value

        rows.append(
            {
                "period": period,
                **{
                    column.name: value_for(column.series_id)
                    for column in base_table.columns
                },
            }
        )
    return base_table.model_copy(
        update={"periods": tuple(periods), "rows": tuple(rows)}
    )
