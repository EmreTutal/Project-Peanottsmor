"""Repair EVDS daily history silently cut to the latest 1,000 dates."""

from __future__ import annotations

import argparse
import hashlib
import json
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

from ..catalog.loader import load_catalog
from ..catalog.registration import rebind_acquired_series_snapshots
from ..contracts import CatalogStatus, Observation, QualityStatus
from ..normalization.materialize import canonical_json, materialize_observations
from ..normalization.silver_io import SILVER_OBSERVATIONS, read_table_rows
from .evds_backfill import BACKFILL_ROOT, NATIVE_FREQUENCY, run_backfill
from .evds_inventory import DRY_RUN_ROOT, INVENTORY_PATH, _date_chunks


def _json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _original_report(root: Path) -> tuple[Path, dict]:
    for path in sorted((root / BACKFILL_ROOT).glob("evds_dry_run_*/report.json")):
        report = _json(path)
        if report.get("plan_request_count") == 983 and len(report.get("results", [])) == 983:
            return path, report
    raise RuntimeError("983 istekli özgün EVDS backfill raporu bulunamadı")


def _observations(path: Path, keep: set[str]) -> list[Observation]:
    _, rows = read_table_rows(path)
    return [
        Observation(
            series_id=row["series_id"], source=row["source"],
            period_start=row["period_start"], period_end=row["period_end"],
            frequency=row["frequency"], value=float(row["value"]) if row["value"] else None,
            reported_value=float(row["reported_value"]) if row["reported_value"] else None,
            unit=row["unit"], snapshot_id="silver:history_repair",
            source_ref=row["source_ref"],
            quality_status=QualityStatus(row["quality_status"]),
            transformation_rule=row["transformation_rule"],
            is_reset=row["is_reset"] == "true",
            quality_flags=tuple(flag for flag in row["quality_flags"].split("|") if flag),
        )
        for row in rows if row["series_id"] in keep
    ]


def build_repair_plan(root: Path) -> tuple[Path, dict[str, tuple[dict, list[str]]]]:
    root = root.resolve()
    _, report = _original_report(root)
    original_plan = _json(root / DRY_RUN_ROOT / f"{report['plan_id']}.json")
    requests = {item["request_id"]: item for item in original_plan["requests"]}
    with (root / INVENTORY_PATH).open(encoding="utf-8-sig", newline="") as handle:
        import csv
        inventory = {row["series_code"]: row for row in csv.DictReader(handle)}
    ready = {item.series_id for item in load_catalog(root) if item.source == "evds" and item.status is CatalogStatus.READY}
    targets: dict[str, tuple[dict, list[str]]] = {}
    repair_requests: list[dict] = []
    for result in report["results"]:
        request = requests[result["request_id"]]
        if request["native_frequency"] not in {"daily", "business_daily"} or result["status"] != "complete":
            continue
        directory = root / result["silver_path"]
        quality = _json(directory / "quality.json")
        first = date.fromisoformat(quality["first_period_end"])
        start = datetime.strptime(request["start_date"], "%d-%m-%Y").date()
        if first <= start or quality["row_count"] < 1000:
            continue
        # The current EVDS endpoint caps daily requests at 1,000 dates.
        codes = [code for code in request["series_codes"] if f"evds.{code}" in ready
                 and inventory[code].get("coverage_start")
                 and date.fromisoformat(inventory[code]["coverage_start"]) < first]
        if not codes:
            continue
        targets[result["request_id"]] = (result, codes)
        for chunk_start, chunk_end in _date_chunks(start, first - timedelta(days=1), 12):
            repair_requests.append({
                "request_id": f"history.{result['request_id']}.{chunk_start:%Y%m%d}-{chunk_end:%Y%m%d}",
                "original_request_id": result["request_id"],
                "datagroup_code": request["datagroup_code"],
                "native_frequency": request["native_frequency"],
                "series_codes": codes,
                "start_date": f"{chunk_start:%d-%m-%Y}",
                "end_date": f"{chunk_end:%d-%m-%Y}",
                "expected_cells": 0,
            })
    repair_requests.sort(key=lambda item: item["request_id"])
    digest = hashlib.sha256(canonical_json(repair_requests)).hexdigest()[:16]
    plan_id = f"evds_history_repair_{digest}"
    plan = {
        "schema_version": "1.0", "plan_id": plan_id, "source": "evds",
        "parameters": {"inventory_sha256": hashlib.sha256((root / INVENTORY_PATH).read_bytes()).hexdigest()},
        "request_count": len(repair_requests), "requests": repair_requests,
    }
    path = root / DRY_RUN_ROOT / f"{plan_id}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    content = canonical_json(plan)
    if path.exists() and path.read_bytes() != content:
        raise RuntimeError("Aynı onarım planı kimliğinde farklı içerik var")
    path.write_bytes(content)
    return path, targets


def repair(root: Path, *, api_key: str, workers: int = 4) -> dict[str, object]:
    root = root.resolve()
    plan_path, targets = build_repair_plan(root)
    plan = _json(plan_path)
    if not targets:
        return {"repaired_series": 0, "repaired_snapshots": 0}
    result = run_backfill(root, plan_path=plan_path, api_key=api_key, workers=workers,
                          progress=lambda done, total, item: print(f"{done}/{total} {item.status}", flush=True)
                          if done % 25 == 0 or done == total else None)
    if any(item.status != "complete" for item in result.results):
        raise RuntimeError(f"Onarım parçaları eksik: {result.counts}; katalog değişmedi")
    chunks: dict[str, list[str]] = defaultdict(list)
    for item in result.results:
        # Resolve through the frozen plan, avoiding assumptions about group codes.
        request = next(req for req in plan["requests"] if req["request_id"] == item.request_id)
        chunks[request["original_request_id"]].append(item.silver_path)
    replacements: dict[str, str] = {}
    for request_id, (original, codes) in targets.items():
        keep = {f"evds.{code}" for code in codes}
        paths = [original["silver_path"], *sorted(chunks[request_id])]
        observations = [obs for relative in paths
                        for obs in _observations(root / relative / SILVER_OBSERVATIONS, keep)]
        keys = {(obs.series_id, obs.period_end) for obs in observations}
        if len(keys) != len(observations):
            raise RuntimeError(f"Çakışan onarım tarihleri: {request_id}; katalog değişmedi")
        observations.sort(key=lambda obs: (obs.series_id, obs.period_end))
        digest = hashlib.sha256(canonical_json(paths)).hexdigest()[:24]
        directory = root / "data/normalized/evds/history_repair" / digest
        source_request = next(req for req in plan["requests"] if req["original_request_id"] == request_id)
        materialize_observations(
            root, directory=directory, ingest_id=f"evdsh_{digest}", observations=observations,
            frequency=NATIVE_FREQUENCY[source_request["native_frequency"]],
            manifest_metadata={
                "source": "evds", "repair_of": original["silver_path"],
                "source_snapshots": paths, "series_ids": sorted(keep),
                "source_native_frequency": source_request["native_frequency"],
            },
            checks=["source_snapshot_checksums", "unique_periods_per_series", "history_window_repaired"],
        )
        relative_file = (directory / SILVER_OBSERVATIONS).relative_to(root).as_posix()
        replacements.update({series_id: relative_file for series_id in keep})
    revision = rebind_acquired_series_snapshots(root, replacements)
    return {"repaired_series": len(replacements), "repaired_snapshots": len(targets),
            "requests": len(plan["requests"]), "catalog_revision": revision}


def recheck_historical_no_values(root: Path, *, api_key: str, workers: int = 4) -> dict[str, object]:
    """Re-fetch source dates for audit rows hidden behind the 1,000-date cap."""
    root = root.resolve()
    _, report = _original_report(root)
    original_plan = _json(root / DRY_RUN_ROOT / f"{report['plan_id']}.json")
    by_request = {request["request_id"]: request for request in original_plan["requests"]}
    audit_path = root / "data/manifests/evds_catalog_audit/evds_catalog_admission_v1.json"
    audit = _json(audit_path)
    no_values = set(audit["categories"]["no_values_with_unit"]) | set(
        audit["categories"]["no_values_and_unit_missing"]
    )
    with (root / INVENTORY_PATH).open(encoding="utf-8-sig", newline="") as handle:
        import csv
        inventory = {row["series_code"]: row for row in csv.DictReader(handle)}
    requests: list[dict] = []
    selected: set[str] = set()
    for result in report["results"]:
        original = by_request[result["request_id"]]
        if original["native_frequency"] not in {"daily", "business_daily"}:
            continue
        first = date.fromisoformat(_json(root / result["silver_path"] / "quality.json")["first_period_end"])
        start = datetime.strptime(original["start_date"], "%d-%m-%Y").date()
        members = [inventory[code] for code in original["series_codes"]
                   if f"evds.{code}" in no_values and inventory[code].get("coverage_end")
                   and date.fromisoformat(inventory[code]["coverage_end"]) < first]
        if not members:
            continue
        end = min(first - timedelta(days=1), max(date.fromisoformat(row["coverage_end"]) for row in members))
        for chunk_start, chunk_end in _date_chunks(start, end, 12):
            codes = [row["series_code"] for row in members
                     if date.fromisoformat(row["coverage_start"]) <= chunk_end
                     and date.fromisoformat(row["coverage_end"]) >= chunk_start]
            if not codes:
                continue
            selected.update(f"evds.{code}" for code in codes)
            requests.append({
                "request_id": f"no_values.{result['request_id']}.{chunk_start:%Y%m%d}-{chunk_end:%Y%m%d}",
                "datagroup_code": original["datagroup_code"],
                "native_frequency": original["native_frequency"], "series_codes": codes,
                "start_date": f"{chunk_start:%d-%m-%Y}", "end_date": f"{chunk_end:%d-%m-%Y}",
                "expected_cells": 0,
            })
    requests.sort(key=lambda row: row["request_id"])
    digest = hashlib.sha256(canonical_json(requests)).hexdigest()[:16]
    plan_id = f"evds_no_values_recheck_{digest}"
    plan_path = root / DRY_RUN_ROOT / f"{plan_id}.json"
    plan = {"schema_version": "1.0", "plan_id": plan_id, "source": "evds",
            "parameters": {"inventory_sha256": hashlib.sha256((root / INVENTORY_PATH).read_bytes()).hexdigest()},
            "request_count": len(requests), "requests": requests}
    plan_path.write_bytes(canonical_json(plan))
    print(json.dumps({"historical_no_values": len(selected), "requests": len(requests)}), flush=True)
    if not requests:
        return {"recovered": 0, "still_empty": 0, "requests": 0}
    outcome = run_backfill(root, plan_path=plan_path, api_key=api_key, workers=workers,
                           progress=lambda done, total, item: print(f"{done}/{total} {item.status}", flush=True)
                           if done % 25 == 0 or done == total else None)
    if any(item.status != "complete" for item in outcome.results):
        raise RuntimeError(f"Tarih kontrolü eksik: {outcome.counts}")
    recovered: set[str] = set()
    for item in outcome.results:
        _, rows = read_table_rows(root / item.silver_path / SILVER_OBSERVATIONS)
        recovered.update(row["series_id"] for row in rows if row["value"])
    summary = {
        "schema_version": "1.0", "audit_sha256": hashlib.sha256(audit_path.read_bytes()).hexdigest(),
        "inventory_sha256": plan["parameters"]["inventory_sha256"],
        "plan_id": plan_id, "recovered_ids": sorted(recovered),
        "still_empty_ids": sorted(selected - recovered),
    }
    summary_path = root / BACKFILL_ROOT / plan_id / "no_values_summary.json"
    summary_path.write_bytes(canonical_json(summary))
    return {"recovered": len(recovered), "still_empty": len(selected - recovered),
            "requests": len(requests), "summary": str(summary_path)}


def main() -> None:
    parser = argparse.ArgumentParser(description="EVDS 1.000 tarih kesilmesini onar")
    parser.add_argument("--repo-root", type=Path, default=Path.cwd())
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--plan-only", action="store_true")
    parser.add_argument("--recheck-no-values", action="store_true")
    args = parser.parse_args()
    path, targets = build_repair_plan(args.repo_root)
    print(json.dumps({"plan": str(path), "snapshots": len(targets),
                      "series": len({code for _, codes in targets.values() for code in codes}),
                      "requests": _json(path)["request_count"]}, ensure_ascii=False), flush=True)
    if args.plan_only:
        return
    import os
    key = os.environ.get("EVDS_API_KEY", "")
    if not key:
        env_path = args.repo_root / ".env"
        for line in env_path.read_text(encoding="utf-8").splitlines():
            if line.startswith("EVDS_API_KEY="):
                key = line.split("=", 1)[1].strip().strip('"').strip("'")
                break
    if not key:
        raise RuntimeError("EVDS_API_KEY eksik")
    action = recheck_historical_no_values if args.recheck_no_values else repair
    print(json.dumps(action(args.repo_root, api_key=key, workers=args.workers), ensure_ascii=False))


if __name__ == "__main__":
    main()
