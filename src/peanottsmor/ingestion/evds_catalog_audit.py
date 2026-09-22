"""Audit EVDS Silver for later catalog admission without publishing anything."""

from __future__ import annotations

import argparse
import csv
import json
from collections import Counter
from pathlib import Path
from typing import Mapping, Sequence

from ..normalization.materialize import canonical_json
from ..normalization.silver_io import SILVER_OBSERVATIONS
from ..validation.dataset import file_sha256
from .evds_backfill import BACKFILL_ROOT
from .evds_inventory import INVENTORY_PATH


class EvdsCatalogAuditError(RuntimeError):
    """The audit inputs are missing or structurally unusable."""


def _latest_report(repo_root: Path) -> Path:
    reports = sorted(
        (repo_root / BACKFILL_ROOT).glob("evds_dry_run_*/report.json"),
        key=lambda path: path.stat().st_mtime,
    )
    if not reports:
        raise EvdsCatalogAuditError("EVDS backfill raporu bulunamadı")
    return reports[-1]


def _json(path: Path) -> dict[str, object]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise EvdsCatalogAuditError(f"Okunamayan JSON: {path.as_posix()}") from exc
    if not isinstance(payload, dict):
        raise EvdsCatalogAuditError(f"JSON nesne değil: {path.as_posix()}")
    return payload


def _inventory(repo_root: Path) -> tuple[dict[str, dict[str, str]], dict[str, str]]:
    path = repo_root / INVENTORY_PATH
    if not path.is_file():
        raise EvdsCatalogAuditError(f"EVDS envanteri yok: {INVENTORY_PATH.as_posix()}")
    with path.open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    by_id = {row.get("inventory_id", "").strip(): row for row in rows}
    by_code = {
        row.get("series_code", "").strip(): row.get("inventory_id", "").strip()
        for row in rows
        if row.get("series_code") and row.get("inventory_id")
    }
    return by_id, by_code


def _output_hash(
    directory: Path,
    manifest: Mapping[str, object],
    name: str,
) -> tuple[bool, str]:
    outputs = manifest.get("outputs")
    spec = outputs.get(name) if isinstance(outputs, dict) else None
    expected = spec.get("sha256") if isinstance(spec, dict) else None
    path = directory / name
    if not isinstance(expected, str) or not path.is_file():
        return False, f"{directory.as_posix()}: {name} manifest/hash kaydı eksik"
    actual = file_sha256(path)
    if actual != expected:
        return False, f"{directory.as_posix()}: {name} checksum uyuşmuyor"
    return True, ""


def build_evds_catalog_audit(
    repo_root: Path,
    *,
    report_path: Path | None = None,
) -> dict[str, object]:
    """Return a deterministic, non-mutating admission audit of EVDS Silver."""

    repo_root = repo_root.resolve()
    selected_report = report_path or _latest_report(repo_root)
    if not selected_report.is_absolute():
        selected_report = repo_root / selected_report
    report = _json(selected_report)
    inventory, id_by_code = _inventory(repo_root)
    results = report.get("results")
    if not isinstance(results, list):
        raise EvdsCatalogAuditError("EVDS backfill raporunda results listesi yok")

    series_refs: list[str] = []
    without_values: set[str] = set()
    frequency_counts: Counter[str] = Counter()
    quality_status_counts: Counter[str] = Counter()
    snapshot_status_counts: Counter[str] = Counter()
    integrity_errors: list[str] = []

    for result in results:
        if not isinstance(result, dict):
            integrity_errors.append("Backfill sonucu nesne değil")
            continue
        snapshot_status_counts[str(result.get("status") or "unknown")] += 1
        relative = str(result.get("silver_path") or "")
        if not relative:
            integrity_errors.append(
                f"{result.get('request_id', 'unknown')}: Silver yolu yok"
            )
            continue
        directory = repo_root / relative
        try:
            manifest = _json(directory / "normalization_manifest.json")
            quality = _json(directory / "quality.json")
        except EvdsCatalogAuditError as exc:
            integrity_errors.append(str(exc))
            continue
        for name in (SILVER_OBSERVATIONS, "quality.json"):
            valid, error = _output_hash(directory, manifest, name)
            if not valid:
                integrity_errors.append(error)
        ids = manifest.get("series_ids")
        if not isinstance(ids, list) or not all(isinstance(item, str) for item in ids):
            integrity_errors.append(f"{relative}: series_ids listesi geçersiz")
            continue
        series_refs.extend(ids)
        frequency_counts[str(manifest.get("source_native_frequency") or "unknown")] += len(ids)
        quality_status_counts[str(quality.get("status") or "unknown")] += 1
        empty_codes = quality.get("series_without_values")
        if not isinstance(empty_codes, list):
            integrity_errors.append(f"{relative}: series_without_values listesi yok")
            continue
        for code in empty_codes:
            series_id = id_by_code.get(str(code))
            if series_id is None:
                integrity_errors.append(f"{relative}: envanterde olmayan seri kodu {code}")
            else:
                without_values.add(series_id)

    duplicate_ids = sorted(
        series_id for series_id, count in Counter(series_refs).items() if count > 1
    )
    series_ids = sorted(set(series_refs))
    missing_inventory = sorted(series_id for series_id in series_ids if series_id not in inventory)
    named_missing = sorted(
        series_id
        for series_id in series_ids
        if series_id in inventory and not inventory[series_id].get("series_name", "").strip()
    )
    unit_missing = {
        series_id
        for series_id in series_ids
        if series_id in inventory and not inventory[series_id].get("unit", "").strip()
    }
    with_values = set(series_ids) - without_values
    categories = {
        "native_candidate": sorted(with_values - unit_missing),
        "unit_missing_with_values": sorted(with_values & unit_missing),
        "no_values_with_unit": sorted(without_values - unit_missing),
        "no_values_and_unit_missing": sorted(without_values & unit_missing),
    }
    fatal = bool(integrity_errors or duplicate_ids or missing_inventory or named_missing)
    return {
        "record_kind": "evds_catalog_admission_audit",
        "schema_version": "1.0",
        "status": "fail" if fatal else "pass",
        "source": {
            "plan_id": report.get("plan_id"),
            "report_path": selected_report.relative_to(repo_root).as_posix(),
            "report_sha256": file_sha256(selected_report),
            "inventory_path": INVENTORY_PATH.as_posix(),
            "inventory_sha256": file_sha256(repo_root / INVENTORY_PATH),
        },
        "counts": {
            "requests": len(results),
            "series_references": len(series_refs),
            "unique_series": len(series_ids),
            "silver_rows": int(report.get("silver_rows") or 0),
            "native_candidates": len(categories["native_candidate"]),
            "unit_missing_with_values": len(categories["unit_missing_with_values"]),
            "series_without_values": len(without_values),
            "datagroups": len(
                {
                    inventory[series_id].get("datagroup_code", "")
                    for series_id in series_ids
                    if series_id in inventory
                }
            ),
        },
        "frequency_counts": dict(sorted(frequency_counts.items())),
        "snapshot_status_counts": dict(sorted(snapshot_status_counts.items())),
        "quality_status_counts": dict(sorted(quality_status_counts.items())),
        "categories": categories,
        "issues": {
            "integrity_errors": sorted(integrity_errors),
            "duplicate_series_ids": duplicate_ids,
            "missing_inventory_ids": missing_inventory,
            "missing_series_names": named_missing,
        },
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo-root", type=Path, default=Path.cwd())
    parser.add_argument("--report", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    try:
        audit = build_evds_catalog_audit(args.repo_root, report_path=args.report)
    except EvdsCatalogAuditError as exc:
        parser.error(str(exc))
    if args.output:
        output = args.output if args.output.is_absolute() else args.repo_root / args.output
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(canonical_json(audit))
    print(
        json.dumps(
            {
                "status": audit["status"],
                "source": audit["source"],
                "counts": audit["counts"],
                "frequency_counts": audit["frequency_counts"],
                "issues": {key: len(value) for key, value in audit["issues"].items()},
                "output": str(args.output) if args.output else None,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0 if audit["status"] == "pass" else 2


if __name__ == "__main__":
    raise SystemExit(main())
