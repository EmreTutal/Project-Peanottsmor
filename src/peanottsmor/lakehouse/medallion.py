"""Read back the medallion chain behind a snapshot an answer cited.

An answer's evidence names the dataset snapshots it read (`dataset@sha12`). When
one of them is a Gold produced by the medallion pipeline, the Gold directory
holds a manifest that names its Silver and Bronze. This module follows that
record and nothing else: every value returned is quoted from a manifest or a
quality file, nothing is recomputed, and a manifest whose Gold hash does not
match the snapshot's bytes is not reported at all -- a chain that describes other
bytes than the ones the answer read would be the screen telling a different
story from the record.
"""

from __future__ import annotations

import json
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from .datasets import load_datasets


class MedallionLineage(BaseModel):
    """Bronze → Silver → Gold for one Gold snapshot, as its manifests state it."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    dataset_id: str
    snapshot_id: str
    series_id: str | None = None
    bronze_ingest_id: str | None = None
    bronze_raw_sha256: str | None = None
    bronze_request_url: str | None = None
    parser: str | None = None
    silver_observations_sha256: str | None = None
    silver_row_count: int | None = None
    silver_frequency: str | None = None
    silver_quality: str | None = None
    transform: str | None = None
    window: str | None = None
    rounding: str | None = None
    gold_observations_sha256: str | None = None
    gold_row_count: int | None = None
    gold_quality: str | None = None
    excluded_periods: tuple[str, ...] = ()


def _json(path: Path) -> dict[str, object]:
    if not path.is_file():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def _dict(value: object) -> dict[str, object]:
    return value if isinstance(value, dict) else {}


def _str(value: object) -> str | None:
    return value if isinstance(value, str) and value else None


def _int(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _lineage(repo_root: Path, dataset_id: str, snapshot_id: str, gold_dir: Path, short_sha: str):
    manifest = _json(gold_dir / "gold_manifest.json")
    gold = _dict(manifest.get("gold"))
    gold_sha = _str(gold.get("observations_sha256"))
    if gold_sha is None or not gold_sha.startswith(short_sha):
        return None
    bronze = _dict(manifest.get("bronze"))
    silver = _dict(manifest.get("silver"))
    silver_path = _str(silver.get("path"))
    silver_dir = repo_root / silver_path if silver_path else None
    silver_manifest = _json(silver_dir / "normalization_manifest.json") if silver_dir else {}
    silver_quality = _json(silver_dir / "quality.json") if silver_dir else {}
    window = _dict(manifest.get("window"))
    rounding = _dict(manifest.get("rounding"))
    excluded = manifest.get("excluded_observations")
    return MedallionLineage(
        dataset_id=dataset_id,
        snapshot_id=snapshot_id,
        series_id=_str(manifest.get("series_id")),
        bronze_ingest_id=_str(bronze.get("ingest_id")),
        bronze_raw_sha256=_str(bronze.get("raw_sha256")),
        bronze_request_url=_str(bronze.get("request_url")),
        parser=_str(silver.get("parser")),
        silver_observations_sha256=_str(silver.get("observations_sha256")),
        silver_row_count=_int(silver.get("row_count")),
        silver_frequency=_str(silver_manifest.get("native_frequency")),
        silver_quality=_str(silver_quality.get("status")),
        transform=_str(manifest.get("transform")),
        window=(
            f"{window['start']}..{window['end']}"
            if window.get("start") and window.get("end")
            else None
        ),
        rounding=(
            f"{rounding['places']} {rounding['mode']}"
            if rounding.get("places") and rounding.get("mode")
            else None
        ),
        gold_observations_sha256=gold_sha,
        gold_row_count=_int(gold.get("row_count")),
        gold_quality=_str(_json(gold_dir / "quality.json").get("status")),
        excluded_periods=tuple(
            str(item["period_end"])
            for item in (excluded if isinstance(excluded, list) else [])
            if isinstance(item, dict) and item.get("period_end")
        ),
    )


def medallion_lineage(repo_root: Path, snapshot_ids: object) -> tuple[MedallionLineage, ...]:
    """The medallion chain of every cited snapshot that has one, in citation order."""

    if not isinstance(snapshot_ids, (list, tuple)):
        return ()
    repo_root = repo_root.resolve()
    datasets = load_datasets(repo_root)
    found: list[MedallionLineage] = []
    for raw in snapshot_ids:
        dataset_id, _, short_sha = str(raw).partition("@")
        snapshot = datasets.get(dataset_id)
        if snapshot is None or not short_sha:
            continue
        gold_dir = (repo_root / snapshot.relative_path).parent
        lineage = _lineage(repo_root, dataset_id, str(raw), gold_dir, short_sha)
        if lineage is not None:
            found.append(lineage)
    return tuple(found)
