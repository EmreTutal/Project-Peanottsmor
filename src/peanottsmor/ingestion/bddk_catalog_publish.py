"""Publish already-materialized monthly BDDK Silver without fetching again.

Dry-run is the default. Applying a publication requires explicit inventory ids,
which keeps the first catalogue admissions small and reviewable.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Mapping, Sequence

from ..catalog import (
    AcquiredSeriesRegistration,
    admit_acquired_series_batch,
    backfill_aggregation_rule,
)
from ..contracts import CumulationType, Frequency, MeasureType, ResetFrequency, TrustLevel
from ..normalization.materialize import file_sha256
from ..normalization.silver_io import SILVER_OBSERVATIONS
from .bddk import DEFAULT_REPORT_URL
from .bddk_monthly_backfill import BACKFILL_ROOT, CLASSIFICATION_PATH, SILVER_ROOT, BackfillError
from .common import default_repo_root, repo_root_type


class CatalogPublishError(RuntimeError):
    """Existing Silver cannot be safely turned into catalogue registrations."""


@dataclass(frozen=True)
class CatalogPublishPlan:
    source_plan_id: str
    scope_id: str
    inventory_ids: tuple[str, ...]
    registrations: tuple[AcquiredSeriesRegistration, ...]
    digest: str


def _load_json(path: Path) -> dict[str, object]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise CatalogPublishError(f"JSON okunamadı: {path}") from exc
    if not isinstance(value, dict):
        raise CatalogPublishError(f"JSON nesne olmalı: {path}")
    return value


def _latest_run(repo_root: Path) -> Path:
    runs = sorted(
        (repo_root / BACKFILL_ROOT).glob("*/run.json"),
        key=lambda path: path.stat().st_mtime,
    )
    if not runs:
        raise CatalogPublishError("Aylık BDDK backfill raporu bulunamadı")
    return runs[-1]


def _text(value: object, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise CatalogPublishError(f"Eksik metadata: {field}")
    if "\ufffd" in value or "\x00" in value:
        raise CatalogPublishError(f"Bozuk metadata karakteri: {field}")
    return value


def _plan_items(plan: Mapping[str, object]) -> dict[str, dict[str, object]]:
    raw_items = plan.get("items")
    if not isinstance(raw_items, list):
        raise CatalogPublishError("Backfill planında items listesi yok")
    items: dict[str, dict[str, object]] = {}
    for raw in raw_items:
        if not isinstance(raw, dict):
            raise CatalogPublishError("Backfill planında geçersiz item var")
        inventory_id = _text(raw.get("inventory_id"), "inventory_id")
        items[inventory_id] = raw
    return items


def _registration(
    repo_root: Path,
    *,
    scope_id: str,
    item: Mapping[str, object],
    series_id: str,
) -> AcquiredSeriesRegistration:
    parts = series_id.split(".")
    if len(parts) != 5 or parts[:2] != ["bddk", "monthly"]:
        raise CatalogPublishError(f"Beklenmeyen aylık BDDK series_id: {series_id}")
    item_hash, party_slug, column_slug = parts[2], parts[3], parts[4]
    expected_hash = _text(item.get("inventory_id"), "inventory_id").rsplit(".", 1)[-1]
    if item_hash != expected_hash:
        raise CatalogPublishError(f"{series_id}: inventory hash uyuşmuyor")

    directory = repo_root / SILVER_ROOT / scope_id / item_hash / party_slug / column_slug
    observations = directory / SILVER_OBSERVATIONS
    manifest = _load_json(directory / "normalization_manifest.json")
    quality = _load_json(directory / "quality.json")
    if manifest.get("series_id") != series_id:
        raise CatalogPublishError(f"{series_id}: Silver manifest series_id uyuşmuyor")
    if quality.get("status") not in {"pass", "ok"}:
        raise CatalogPublishError(f"{series_id}: Silver kalite kapısını geçmedi")

    outputs = manifest.get("outputs")
    parquet_output = outputs.get(SILVER_OBSERVATIONS) if isinstance(outputs, dict) else None
    if not isinstance(parquet_output, dict):
        raise CatalogPublishError(f"{series_id}: Parquet manifest kaydı yok")
    expected_sha = _text(parquet_output.get("sha256"), "observations sha256")
    if not observations.is_file() or file_sha256(observations) != expected_sha:
        raise CatalogPublishError(f"{series_id}: Parquet hash uyuşmuyor")

    party = manifest.get("party")
    if not isinstance(party, dict):
        raise CatalogPublishError(f"{series_id}: party metadata yok")
    party_code = _text(party.get("code"), "party.code")
    party_label = _text(party.get("label"), "party.label")
    column = _text(manifest.get("source_value_column"), "source_value_column")
    item_codes = item.get("item_codes")
    if not isinstance(item_codes, list) or not item_codes or not all(isinstance(code, str) for code in item_codes):
        raise CatalogPublishError(f"{series_id}: item_codes geçersiz")

    inventory_id = _text(item.get("inventory_id"), "inventory_id")
    table_name = _text(item.get("table_name"), "table_name")
    item_name = _text(item.get("item_name"), "item_name")
    classification_revision = _text(item.get("classification_revision"), "classification_revision")
    coverage_start = _text(quality.get("expected_start"), "expected_start")
    coverage_end = _text(quality.get("expected_end"), "expected_end")
    requires_prior_period = item.get("requires_prior_period")
    if not isinstance(requires_prior_period, bool):
        raise CatalogPublishError(f"{series_id}: requires_prior_period boolean olmalı")
    relative_path = observations.relative_to(repo_root).as_posix()
    dataset_id = series_id
    measure_type = MeasureType(_text(item.get("measure_type"), "measure_type"))
    return AcquiredSeriesRegistration(
        series_id=series_id,
        dataset_id=dataset_id,
        source="bddk",
        official_series_code=f"{','.join(item_codes)}?{column}@taraf={party_code}",
        series_name=f"{table_name} - {item_name} - {party_label} - {column}",
        unit=_text(item.get("unit"), "unit"),
        measure_type=measure_type,
        cumulation=CumulationType(_text(item.get("cumulation"), "cumulation")),
        reset_frequency=ResetFrequency(_text(item.get("reset_frequency"), "reset_frequency")),
        requires_prior_period=requires_prior_period,
        frequency=Frequency.MONTHLY,
        coverage_start=coverage_start,
        coverage_end=coverage_end,
        observations_relative_path=relative_path,
        source_url=str(item.get("source_url") or DEFAULT_REPORT_URL),
        observations_sha256=expected_sha,
        aliases=(
            f"{item_name} {party_label} {column}",
            f"{table_name} {item_name} {party_label} {column}",
        ),
        trust=TrustLevel.AUTHORITATIVE,
        aggregation_rule=backfill_aggregation_rule(measure_type),
        notes=f"BDDK reviewed inventory {inventory_id}; classification {classification_revision}",
    )


def build_catalog_publish_plan(
    repo_root: Path,
    *,
    run_path: Path | None = None,
    inventory_ids: set[str] | None = None,
    limit: int | None = None,
) -> CatalogPublishPlan:
    """Reconstruct registrations from a completed run and immutable Silver."""

    repo_root = repo_root.resolve()
    selected_run = run_path or _latest_run(repo_root)
    if not selected_run.is_absolute():
        selected_run = repo_root / selected_run
    run = _load_json(selected_run)
    plan_path = selected_run.with_name("plan.json")
    plan = _load_json(plan_path)
    if run.get("plan_id") != plan.get("plan_id") or run.get("scope_id") != plan.get("scope_id"):
        raise CatalogPublishError("Backfill planı ve run raporu uyuşmuyor")

    classification = repo_root / CLASSIFICATION_PATH
    current_hash = hashlib.sha256(classification.read_bytes()).hexdigest()
    frozen_hash = _text(plan.get("classification_sha256"), "classification_sha256")
    if current_hash != frozen_hash or run.get("classification_sha256") != frozen_hash:
        raise CatalogPublishError("Sınıflandırma backfill sonrası değişmiş; yeniden planlayın")

    items = _plan_items(plan)
    raw_results = run.get("items")
    if not isinstance(raw_results, list):
        raise CatalogPublishError("Run raporunda items listesi yok")
    ready = [result for result in raw_results if isinstance(result, dict) and result.get("status") == "ready"]
    ready.sort(key=lambda result: str(result.get("inventory_id", "")))
    if inventory_ids is not None:
        found = {str(result.get("inventory_id")) for result in ready}
        missing = sorted(inventory_ids - found)
        if missing:
            raise CatalogPublishError("Hazır olmayan veya bulunamayan inventory id: " + ", ".join(missing))
        ready = [result for result in ready if result.get("inventory_id") in inventory_ids]
    if limit is not None:
        if limit < 1:
            raise CatalogPublishError("limit en az 1 olmalı")
        ready = ready[:limit]
    if not ready:
        raise CatalogPublishError("Yayınlanacak hazır aylık BDDK kalemi yok")

    registrations: list[AcquiredSeriesRegistration] = []
    selected_ids: list[str] = []
    scope_id = _text(plan.get("scope_id"), "scope_id")
    for result in ready:
        inventory_id = _text(result.get("inventory_id"), "inventory_id")
        item = items.get(inventory_id)
        if item is None:
            raise CatalogPublishError(f"{inventory_id}: plan metadata bulunamadı")
        series_ids = result.get("silver_series_ids")
        if not isinstance(series_ids, list) or not series_ids:
            raise CatalogPublishError(f"{inventory_id}: Silver seri listesi yok")
        selected_ids.append(inventory_id)
        for series_id in series_ids:
            registrations.append(
                _registration(repo_root, scope_id=scope_id, item=item, series_id=_text(series_id, "series_id"))
            )
    registrations.sort(key=lambda registration: registration.series_id)
    digest_payload = json.dumps(
        [registration.model_dump(mode="json") for registration in registrations],
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return CatalogPublishPlan(
        source_plan_id=_text(plan.get("plan_id"), "plan_id"),
        scope_id=scope_id,
        inventory_ids=tuple(selected_ids),
        registrations=tuple(registrations),
        digest=hashlib.sha256(digest_payload).hexdigest(),
    )


def publish_catalog_plan(repo_root: Path, plan: CatalogPublishPlan) -> int:
    """Atomically publish a previously inspected plan."""

    return len(admit_acquired_series_batch(repo_root, plan.registrations))


def _summary(plan: CatalogPublishPlan, *, applied: bool, registered: int = 0) -> dict[str, object]:
    return {
        "mode": "apply" if applied else "dry_run",
        "source_plan_id": plan.source_plan_id,
        "scope_id": plan.scope_id,
        "inventory_count": len(plan.inventory_ids),
        "series_count": len(plan.registrations),
        "registered_series_count": registered,
        "digest": plan.digest,
        "inventory_ids": list(plan.inventory_ids),
        "sample_series_ids": [item.series_id for item in plan.registrations[:20]],
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Mevcut aylık BDDK Silver'ı kontrollü olarak kataloğa yayınla")
    parser.add_argument(
        "--repo-root", type=repo_root_type, default=default_repo_root(__file__)
    )
    parser.add_argument("--run", type=Path)
    parser.add_argument("--inventory-id", action="append")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument(
        "--apply-all-ready",
        metavar="EXPECTED_DIGEST",
        help=(
            "dry-run çıktısındaki digest ile bütün hazır kalemleri tek "
            "atomik katalog revizyonunda yayınla"
        ),
    )
    args = parser.parse_args(argv)
    if args.apply and args.apply_all_ready:
        parser.error("--apply ve --apply-all-ready birlikte kullanılamaz")
    if args.apply and not args.inventory_id:
        parser.error("--apply için en az bir --inventory-id zorunludur")
    if args.apply_all_ready and args.inventory_id:
        parser.error("--apply-all-ready ile --inventory-id kullanılamaz")
    if args.apply_all_ready and args.limit is not None:
        parser.error("--apply-all-ready ile --limit kullanılamaz")
    try:
        plan = build_catalog_publish_plan(
            args.repo_root,
            run_path=args.run,
            inventory_ids=set(args.inventory_id) if args.inventory_id else None,
            limit=args.limit,
        )
        if args.apply_all_ready and plan.digest != args.apply_all_ready:
            raise CatalogPublishError(
                "Toplu yayın digest'i dry-run planıyla uyuşmuyor; planı yeniden inceleyin"
            )
        apply_plan = args.apply or bool(args.apply_all_ready)
        registered = publish_catalog_plan(args.repo_root, plan) if apply_plan else 0
    except (BackfillError, CatalogPublishError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps(_summary(plan, applied=apply_plan, registered=registered), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
