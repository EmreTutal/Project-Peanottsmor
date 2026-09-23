"""Native-frequency Gold promotion preserves reviewed Silver observations."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from peanottsmor.curation.native import NATIVE_FREQUENCY_IDENTITY, promote_native_silver
from peanottsmor.normalization.materialize import MedallionError, checksums_text, sha256_bytes


def _silver(root: Path, *, status: str = "pass") -> Path:
    directory = root / "data" / "normalized" / "bddk" / "monthly" / "snapshot"
    directory.mkdir(parents=True)
    observations = (
        "period_end,value,quality_status,source_ref\n"
        "2021-01-31,10.0,ok,source:1\n"
        "2021-02-28,,ok,source:2\n"
    ).encode()
    quality = json.dumps({"status": status}).encode()
    manifest = {
        "layer": "silver",
        "series_id": "bddk.example",
        "native_frequency": "monthly",
        "unit": "TRY_million",
        "bronze": {"ingest_id": "ingest", "source": "bddk"},
        "outputs": {"observations.csv": {"sha256": sha256_bytes(observations), "row_count": 2}},
    }
    (directory / "observations.csv").write_bytes(observations)
    (directory / "quality.json").write_bytes(quality)
    (directory / "normalization_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    (directory / "CHECKSUMS.sha256").write_bytes(
        checksums_text(directory, {"observations.csv": observations, "quality.json": quality}, root)
    )
    return directory


def test_promote_native_silver_preserves_cadence_and_nulls(tmp_path: Path) -> None:
    silver = _silver(tmp_path)

    gold = promote_native_silver(tmp_path, silver)

    assert gold.observations_relative_path == "data/curated/native/v2/bddk/monthly/snapshot/observations.csv"
    assert (gold.directory / "observations.csv").read_bytes() == (silver / "observations.csv").read_bytes()
    payload = json.loads((gold.directory / "gold_manifest.json").read_text(encoding="utf-8"))
    quality = json.loads((gold.directory / "quality.json").read_text(encoding="utf-8"))
    assert payload["transform"] == NATIVE_FREQUENCY_IDENTITY
    assert payload["silver"]["path"] == "data/normalized/bddk/monthly/snapshot"
    assert quality["missing_value_count"] == 1
    assert quality["observation_status_counts"] == {"ok": 2}
    assert promote_native_silver(tmp_path, silver).observations_sha256 == gold.observations_sha256


def test_promote_native_silver_refuses_unqualified_snapshot(tmp_path: Path) -> None:
    silver = _silver(tmp_path, status="insufficient_coverage")

    with pytest.raises(MedallionError, match="kalite kapısını geçmedi"):
        promote_native_silver(tmp_path, silver)

    assert not (tmp_path / "data" / "curated").exists()
