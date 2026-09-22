"""Build a deterministic, non-promoting EVDS semantic review queue."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from collections import defaultdict
from pathlib import Path
from typing import Sequence

from ..normalization.materialize import canonical_json
from ..validation.dataset import file_sha256
from .evds_catalog_audit import EvdsCatalogAuditError, build_evds_catalog_audit
from .evds_catalog_publish import AUDIT_PATH
from .evds_inventory import INVENTORY_PATH


class EvdsSemanticReviewError(RuntimeError):
    """The review queue cannot be tied to the audited EVDS inventory."""


def _json(path: Path) -> dict[str, object]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise EvdsSemanticReviewError(f"JSON okunamadı: {path.as_posix()}") from exc
    if not isinstance(value, dict):
        raise EvdsSemanticReviewError(f"JSON nesne olmalı: {path.as_posix()}")
    return value


def _inventory(repo_root: Path) -> dict[str, dict[str, str]]:
    path = repo_root / INVENTORY_PATH
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return {
            row["inventory_id"].strip(): row
            for row in csv.DictReader(handle)
            if row.get("inventory_id", "").strip()
        }


def _cohort_id(signature: tuple[str, ...]) -> str:
    payload = "\0".join(signature).encode("utf-8")
    return "evds_review_" + hashlib.sha256(payload).hexdigest()[:16]


def build_evds_semantic_review_queue(
    repo_root: Path,
    *,
    audit_path: Path | None = None,
    sample_size: int = 5,
) -> dict[str, object]:
    """Group native-only candidates by source metadata that can be reviewed together."""

    if sample_size < 1 or sample_size > 20:
        raise EvdsSemanticReviewError("sample_size 1..20 aralığında olmalı")
    repo_root = repo_root.resolve()
    selected = audit_path or AUDIT_PATH
    if not selected.is_absolute():
        selected = repo_root / selected
    audit = _json(selected)
    source = audit.get("source")
    categories = audit.get("categories")
    if audit.get("status") != "pass" or not isinstance(source, dict):
        raise EvdsSemanticReviewError("Yalnız geçmiş EVDS audit'i review kuyruğu olabilir")
    if not isinstance(categories, dict):
        raise EvdsSemanticReviewError("EVDS audit kategorileri yok")
    report_path = repo_root / str(source.get("report_path") or "")
    if file_sha256(report_path) != source.get("report_sha256"):
        raise EvdsSemanticReviewError("EVDS raporu audit sonrası değişmiş")
    live = build_evds_catalog_audit(repo_root, report_path=report_path)
    if live != audit:
        raise EvdsSemanticReviewError("EVDS Silver durumu audit ile uyuşmuyor")
    raw_ids = categories.get("native_candidate")
    if not isinstance(raw_ids, list) or not all(isinstance(item, str) for item in raw_ids):
        raise EvdsSemanticReviewError("native_candidate listesi geçersiz")

    inventory = _inventory(repo_root)
    grouped: dict[tuple[str, ...], list[dict[str, str]]] = defaultdict(list)
    for series_id in sorted(raw_ids):
        row = inventory.get(series_id)
        if row is None:
            raise EvdsSemanticReviewError(f"Envanterde review adayı yok: {series_id}")
        signature = (
            row.get("datagroup_code", "").strip(),
            row.get("catalog_frequency", "").strip(),
            row.get("unit", "").strip(),
            row.get("default_aggregation", "").strip(),
        )
        if not all(signature[:3]):
            raise EvdsSemanticReviewError(f"Eksik cohort metadata: {series_id}")
        grouped[signature].append(row)

    cohorts: list[dict[str, object]] = []
    for signature, rows in sorted(grouped.items()):
        datagroup, frequency, unit, source_aggregation = signature
        series_ids = [row["inventory_id"].strip() for row in rows]
        cohorts.append(
            {
                "cohort_id": _cohort_id(signature),
                "decision": "pending",
                "selector": {
                    "datagroup_code": datagroup,
                    "catalog_frequency": frequency,
                    "unit": unit,
                    "source_default_aggregation": source_aggregation,
                },
                "series_count": len(rows),
                "series_ids_sha256": hashlib.sha256(
                    "\n".join(series_ids).encode("utf-8")
                ).hexdigest(),
                "sample_series": [
                    {
                        "series_id": row["inventory_id"].strip(),
                        "series_name": row.get("series_name", "").strip(),
                    }
                    for row in rows[:sample_size]
                ],
                "required_decision": {
                    "measure_type": "stock|flow|rate|price|ratio|index",
                    "cumulation": "none|year_to_date|since_inception",
                    "reset_frequency": "none|yearly|never|source_specific",
                    "requires_prior_period": "boolean",
                    "aggregation_rule": "reviewed frequency rule",
                    "reviewer": "non-empty identity",
                    "evidence_url": "non-empty source metadata URL",
                },
            }
        )
    return {
        "record_kind": "evds_semantic_review_queue",
        "schema_version": "1.0",
        "status": "pending_review",
        "source": {
            "audit_path": selected.relative_to(repo_root).as_posix(),
            "audit_sha256": file_sha256(selected),
            "inventory_path": INVENTORY_PATH.as_posix(),
            "inventory_sha256": file_sha256(repo_root / INVENTORY_PATH),
        },
        "counts": {
            "series": len(raw_ids),
            "cohorts": len(cohorts),
            "decided_cohorts": 0,
            "promotable_series": 0,
        },
        "cohorts": cohorts,
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo-root", type=Path, default=Path.cwd())
    parser.add_argument("--audit", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--sample-size", type=int, default=5)
    args = parser.parse_args(argv)
    try:
        queue = build_evds_semantic_review_queue(
            args.repo_root, audit_path=args.audit, sample_size=args.sample_size
        )
    except (EvdsCatalogAuditError, EvdsSemanticReviewError, OSError) as exc:
        parser.error(str(exc))
    if args.output:
        output = args.output if args.output.is_absolute() else args.repo_root / args.output
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(canonical_json(queue))
    print(
        json.dumps(
            {
                "status": queue["status"],
                "counts": queue["counts"],
                "output": str(args.output) if args.output else None,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
