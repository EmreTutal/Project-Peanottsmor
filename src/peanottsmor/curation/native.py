"""Quality-gated native-frequency Silver → Gold promotion.

Not every analytical dataset needs resampling.  A BDDK monthly stock, a
FinTürk quarterly panel, or an EVDS daily series is already at its useful
native cadence once Bronze parsing, semantic normalisation and Silver quality
checks have completed.  This module makes that final promotion explicit:
Gold records the verified Silver bytes unchanged, its cadence, its null count,
and the exact lineage used to publish it.

Keeping the native cadence is intentional.  Aggregating it merely to make a
monthly file would lose information and would be a different, named Gold rule.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

from ..normalization.materialize import (
    MedallionError,
    canonical_json,
    checksums_text,
    quarantine,
    sha256_bytes,
    write_immutable,
)
from ..normalization.silver_io import (
    TableReadError,
    silver_observation_file,
    silver_observation_rows,
)
from .monthly import GOLD_ROOT

NATIVE_FREQUENCY_IDENTITY = "native_frequency_identity@2"


@dataclass(frozen=True)
class NativeGoldSnapshot:
    """One immutable Gold publication retaining a Silver snapshot's cadence."""

    directory: Path
    observations_relative_path: str
    observations_sha256: str
    row_count: int
    manifest: dict[str, object]


def native_dataset_path(repo_root: Path, silver_dir: Path) -> str:
    """Return the deterministic Gold location for one immutable Silver directory."""

    normalized = (repo_root / "data" / "normalized").resolve()
    try:
        relative = silver_dir.resolve().relative_to(normalized)
    except ValueError as exc:
        raise MedallionError("gold", "silver_outside_root", "Silver yolu data/normalized altında değil") from exc
    return (Path("native") / "v2" / relative).as_posix()


def _read_quality(silver_dir: Path) -> dict[str, object]:
    quality_path = silver_dir / "quality.json"
    if not quality_path.is_file():
        raise MedallionError("gold", "silver_quality_missing", "Silver kalite raporu yok")
    try:
        quality = json.loads(quality_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise MedallionError("gold", "silver_quality_invalid", "Silver kalite raporu okunamıyor") from exc
    if quality.get("status") not in {"pass", "ok"}:
        raise MedallionError(
            "gold",
            "silver_quality_failed",
            f"Silver kalite kapısını geçmedi: {quality.get('status', 'unknown')}",
        )
    return quality


def promote_native_silver(repo_root: Path, silver_dir: Path) -> NativeGoldSnapshot:
    """Publish one quality-passed Silver snapshot as native-frequency Gold.

    The source observations are not recomputed: prior normalisation is the
    governing transformation.  The immutable Gold manifest makes that choice
    auditable and keeps a separate quality gate from the Silver one.
    """

    repo_root = repo_root.resolve()
    silver_dir = silver_dir.resolve()
    manifest: dict[str, object] = {}
    content = b""
    source = "unknown"
    ingest_id = hashlib.sha256(silver_dir.as_posix().encode("utf-8")).hexdigest()[:16]
    try:
        manifest_path = silver_dir / "normalization_manifest.json"
        observations_name = silver_observation_file(silver_dir)
        if not manifest_path.is_file() or observations_name is None:
            raise MedallionError("gold", "silver_missing", "Tam Silver snapshot bulunamadı")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        bronze = manifest.get("bronze")
        if isinstance(bronze, dict):
            source = str(bronze.get("source") or source)
            ingest_id = str(bronze.get("ingest_id") or ingest_id)
        elif isinstance(bronze, list) and bronze and isinstance(bronze[0], dict):
            ingest_id = str(bronze[0].get("ingest_id") or ingest_id)
        if source == "unknown":
            try:
                source = silver_dir.relative_to(repo_root / "data" / "normalized").parts[0]
            except ValueError:
                pass
        content = (silver_dir / observations_name).read_bytes()
        recorded = (manifest.get("outputs") or {}).get(observations_name) or {}
        if sha256_bytes(content) != recorded.get("sha256"):
            raise MedallionError("gold", "silver_hash_mismatch", "Silver gözlemleri manifestle uyuşmuyor")
        rows = silver_observation_rows(observations_name, content)
        if len(rows) != recorded.get("row_count"):
            raise MedallionError("gold", "silver_row_count", "Silver satır sayısı manifestle uyuşmuyor")
        if not rows:
            raise MedallionError("gold", "silver_empty", "Gold için gözlem bulunamadı")
        quality = _read_quality(silver_dir)
    except (MedallionError, TableReadError, OSError, UnicodeError, json.JSONDecodeError) as exc:
        failure = exc if isinstance(exc, MedallionError) else MedallionError("gold", "silver_unreadable", str(exc))
        quarantine(
            repo_root,
            source=source,
            ingest_id=ingest_id,
            stage="gold",
            error=failure,
            evidence={"silver_observations_sha256": sha256_bytes(content) if content else None},
        )
        raise failure

    output_sha256 = sha256_bytes(content)
    output_name = observations_name
    quality_payload = {
        "layer": "gold",
        "status": "pass",
        "row_count": len(rows),
        "native_frequency": manifest.get("native_frequency"),
        "first_period_end": min(row["period_end"] for row in rows),
        "last_period_end": max(row["period_end"] for row in rows),
        "missing_value_count": sum(row.get("value") == "" for row in rows),
        "observation_status_counts": {
            status: sum(row.get("quality_status") == status for row in rows)
            for status in sorted({row.get("quality_status", "unknown") for row in rows})
        },
        "source_silver_quality_sha256": sha256_bytes(
            (silver_dir / "quality.json").read_bytes()
        ),
        "checks": [
            "silver_hash_matches_manifest",
            "silver_quality_passed",
            "observation_quality_statuses_preserved",
            "native_frequency_preserved",
            "missing_values_kept_not_zero_filled",
        ],
    }
    quality_bytes = canonical_json(quality_payload)
    dataset_path = native_dataset_path(repo_root, silver_dir)
    directory = repo_root / GOLD_ROOT / dataset_path
    gold_manifest = {
        "layer": "gold",
        "transform": NATIVE_FREQUENCY_IDENTITY,
        "native_frequency": manifest.get("native_frequency"),
        "series_id": manifest.get("series_id"),
        "series_ids": manifest.get("series_ids"),
        "unit": manifest.get("unit"),
        "bronze": manifest.get("bronze"),
        "silver": {
            "path": silver_dir.relative_to(repo_root).as_posix(),
            "observations_name": observations_name,
            "observations_sha256": output_sha256,
            "row_count": len(rows),
        },
        "gold": {
            "observations_name": output_name,
            "observations_sha256": output_sha256,
            "row_count": len(rows),
            "quality_sha256": sha256_bytes(quality_bytes),
        },
    }
    checked = {output_name: content, "quality.json": quality_bytes}
    write_immutable(
        directory,
        {
            **checked,
            "gold_manifest.json": canonical_json(gold_manifest),
            "CHECKSUMS.sha256": checksums_text(directory, checked, repo_root),
        },
        stage="gold",
    )
    return NativeGoldSnapshot(
        directory=directory,
        observations_relative_path=(directory / output_name).relative_to(repo_root).as_posix(),
        observations_sha256=output_sha256,
        row_count=len(rows),
        manifest=gold_manifest,
    )
