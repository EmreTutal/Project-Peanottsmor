"""Publish audited EVDS long-format Silver as native-only catalog series."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping, Sequence

from ..catalog import AcquiredSeriesRegistration, admit_acquired_series_batch
from ..contracts import (
    CatalogStatus,
    CumulationType,
    Frequency,
    MeasureType,
    ResetFrequency,
    TrustLevel,
)
from ..normalization.silver_io import SILVER_OBSERVATIONS
from ..validation.dataset import file_sha256
from .evds_catalog_audit import EvdsCatalogAuditError, build_evds_catalog_audit
from .evds_inventory import INVENTORY_PATH


AUDIT_PATH = Path("data/manifests/evds_catalog_audit/evds_catalog_admission_v1.json")


class EvdsCatalogPublishError(RuntimeError):
    """Audited EVDS Silver cannot be safely converted to registrations."""


@dataclass(frozen=True)
class EvdsCatalogPublishPlan:
    source_plan_id: str
    registrations: tuple[AcquiredSeriesRegistration, ...]
    digest: str


def _json(path: Path) -> dict[str, object]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise EvdsCatalogPublishError(f"JSON okunamadı: {path.as_posix()}") from exc
    if not isinstance(value, dict):
        raise EvdsCatalogPublishError(f"JSON nesne olmalı: {path.as_posix()}")
    return value


def _text(value: object, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise EvdsCatalogPublishError(f"Eksik metadata: {field}")
    return value.strip()


def _inventory(repo_root: Path) -> dict[str, dict[str, str]]:
    path = repo_root / INVENTORY_PATH
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return {
            row["inventory_id"].strip(): row
            for row in csv.DictReader(handle)
            if row.get("inventory_id", "").strip()
        }


def _frequency(row: Mapping[str, str]) -> Frequency:
    try:
        return Frequency(_text(row.get("catalog_frequency"), "catalog_frequency"))
    except ValueError as exc:
        raise EvdsCatalogPublishError(
            f"{row.get('inventory_id', '?')}: katalog frekansı tanınmıyor"
        ) from exc


def _snapshots(repo_root: Path, report: Mapping[str, object]) -> dict[str, dict[str, str]]:
    raw_results = report.get("results")
    if not isinstance(raw_results, list):
        raise EvdsCatalogPublishError("EVDS raporunda results listesi yok")
    snapshots: dict[str, dict[str, str]] = {}
    for result in raw_results:
        if not isinstance(result, dict) or result.get("status") != "complete":
            continue
        relative = _text(result.get("silver_path"), "silver_path")
        directory = repo_root / relative
        manifest = _json(directory / "normalization_manifest.json")
        quality = _json(directory / "quality.json")
        ids = manifest.get("series_ids")
        outputs = manifest.get("outputs")
        output = outputs.get(SILVER_OBSERVATIONS) if isinstance(outputs, dict) else None
        if not isinstance(ids, list) or not all(isinstance(item, str) for item in ids):
            raise EvdsCatalogPublishError(f"{relative}: series_ids geçersiz")
        if not isinstance(output, dict):
            raise EvdsCatalogPublishError(f"{relative}: Parquet manifest kaydı yok")
        snapshot = {
            "dataset_id": f"evds.backfill.{_text(result.get('ingest_id'), 'ingest_id')}",
            "relative_path": f"{relative}/{SILVER_OBSERVATIONS}",
            "sha256": _text(output.get("sha256"), "observations sha256"),
            "coverage_start": _text(quality.get("first_period_end"), "first_period_end"),
            "coverage_end": _text(quality.get("last_period_end"), "last_period_end"),
        }
        for series_id in ids:
            if series_id in snapshots:
                raise EvdsCatalogPublishError(f"Seri birden fazla snapshot'ta: {series_id}")
            snapshots[series_id] = snapshot
    return snapshots


def _registration(
    row: Mapping[str, str], snapshot: Mapping[str, str]
) -> AcquiredSeriesRegistration:
    series_id = _text(row.get("inventory_id"), "inventory_id")
    series_code = _text(row.get("series_code"), "series_code")
    series_name = _text(row.get("series_name"), "series_name")
    datagroup_name = _text(row.get("datagroup_name"), "datagroup_name")
    source_url = row.get("metadata_link", "").strip() or "https://evds2.tcmb.gov.tr/"
    aliases = tuple(
        dict.fromkeys(
            item for item in (series_name, f"{datagroup_name} {series_name}", series_code) if item
        )
    )
    return AcquiredSeriesRegistration(
        series_id=series_id,
        dataset_id=_text(snapshot.get("dataset_id"), "dataset_id"),
        source="evds",
        official_series_code=series_code,
        series_name=series_name,
        unit=_text(row.get("unit"), "unit"),
        measure_type=MeasureType.UNKNOWN,
        cumulation=CumulationType.NONE,
        reset_frequency=ResetFrequency.NONE,
        requires_prior_period=False,
        frequency=_frequency(row),
        coverage_start=_text(snapshot.get("coverage_start"), "coverage_start"),
        coverage_end=_text(snapshot.get("coverage_end"), "coverage_end"),
        observations_relative_path=_text(snapshot.get("relative_path"), "relative_path"),
        source_url=source_url,
        observations_sha256=_text(snapshot.get("sha256"), "sha256"),
        row_filter_column="series_id",
        row_filter_value=series_id,
        aliases=aliases,
        trust=TrustLevel.AUTHORITATIVE,
        status=CatalogStatus.NATIVE_ONLY,
        aggregation_rule="as_is",
        notes=(
            "EVDS audited native-frequency series; semantic measure type awaits review; "
            f"datagroup={row.get('datagroup_code', '').strip()}"
        ),
    )


def build_evds_catalog_publish_plan(
    repo_root: Path,
    *,
    audit_path: Path | None = None,
    limit: int | None = None,
) -> EvdsCatalogPublishPlan:
    """Rebuild a deterministic publication plan from the frozen audit inputs."""

    repo_root = repo_root.resolve()
    selected_audit = audit_path or AUDIT_PATH
    if not selected_audit.is_absolute():
        selected_audit = repo_root / selected_audit
    frozen = _json(selected_audit)
    source = frozen.get("source")
    if frozen.get("status") != "pass" or not isinstance(source, dict):
        raise EvdsCatalogPublishError("EVDS admission audit geçerli bir pass kaydı değil")
    report_path = repo_root / _text(source.get("report_path"), "report_path")
    if file_sha256(report_path) != source.get("report_sha256"):
        raise EvdsCatalogPublishError("EVDS backfill raporu audit sonrası değişmiş")
    inventory_path = repo_root / _text(source.get("inventory_path"), "inventory_path")
    if file_sha256(inventory_path) != source.get("inventory_sha256"):
        raise EvdsCatalogPublishError("EVDS envanteri audit sonrası değişmiş")
    live = build_evds_catalog_audit(repo_root, report_path=report_path)
    if live != frozen:
        raise EvdsCatalogPublishError("EVDS Silver durumu dondurulmuş audit ile uyuşmuyor")

    categories = frozen.get("categories")
    candidates = categories.get("native_candidate") if isinstance(categories, dict) else None
    if not isinstance(candidates, list) or not all(isinstance(item, str) for item in candidates):
        raise EvdsCatalogPublishError("Audit native_candidate listesi geçersiz")
    selected = sorted(candidates)
    if limit is not None:
        if limit < 1:
            raise EvdsCatalogPublishError("limit en az 1 olmalı")
        selected = selected[:limit]
    inventory = _inventory(repo_root)
    snapshots = _snapshots(repo_root, _json(report_path))
    registrations: list[AcquiredSeriesRegistration] = []
    for series_id in selected:
        row = inventory.get(series_id)
        snapshot = snapshots.get(series_id)
        if row is None or snapshot is None:
            raise EvdsCatalogPublishError(f"{series_id}: inventory veya snapshot bulunamadı")
        registrations.append(_registration(row, snapshot))
    payload = json.dumps(
        [item.model_dump(mode="json") for item in registrations],
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return EvdsCatalogPublishPlan(
        source_plan_id=_text(source.get("plan_id"), "plan_id"),
        registrations=tuple(registrations),
        digest=hashlib.sha256(payload).hexdigest(),
    )


def publish_evds_catalog_plan(repo_root: Path, plan: EvdsCatalogPublishPlan) -> int:
    """Atomically publish every registration in an inspected plan."""

    return len(admit_acquired_series_batch(repo_root, plan.registrations))


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo-root", type=Path, default=Path.cwd())
    parser.add_argument("--audit", type=Path)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--apply-all-native", metavar="EXPECTED_DIGEST")
    args = parser.parse_args(argv)
    try:
        plan = build_evds_catalog_publish_plan(
            args.repo_root, audit_path=args.audit, limit=args.limit
        )
        if args.apply_all_native and args.limit is not None:
            raise EvdsCatalogPublishError("Toplu yayında --limit kullanılamaz")
        if args.apply_all_native and args.apply_all_native != plan.digest:
            raise EvdsCatalogPublishError("Toplu yayın digest'i dry-run planıyla uyuşmuyor")
        registered = (
            publish_evds_catalog_plan(args.repo_root, plan)
            if args.apply_all_native
            else 0
        )
    except (EvdsCatalogAuditError, EvdsCatalogPublishError, ValueError) as exc:
        parser.error(str(exc))
    print(
        json.dumps(
            {
                "mode": "apply" if args.apply_all_native else "dry_run",
                "source_plan_id": plan.source_plan_id,
                "series_count": len(plan.registrations),
                "registered_series_count": registered,
                "digest": plan.digest,
                "sample_series_ids": [item.series_id for item in plan.registrations[:20]],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
