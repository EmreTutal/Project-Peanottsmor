"""`prune_acquired_revisions` deletes superseded acquired bundles, never the
current one -- the disk-growth mitigation for chunked admission at scale
(Phase 1.4: ~45MB per publish x many chunks otherwise accumulates
unbounded).
"""

from __future__ import annotations

import json
from pathlib import Path

from peanottsmor.catalog import (
    AcquiredSeriesRegistration,
    admit_acquired_series_batch,
    prune_acquired_revisions,
)
from peanottsmor.contracts import Frequency, MeasureType, Observation, QualityStatus, Source, TrustLevel
from peanottsmor.normalization.materialize import materialize_observations
from peanottsmor.normalization.silver_io import SILVER_OBSERVATIONS

from .test_catalog_batch_registration import _base_repo


def _admit_one(tmp_path: Path, index: int) -> None:
    """Publish one more series, so the bundle content -- and its revision id
    -- differs from the previous publish, leaving a distinct directory."""

    directory = tmp_path / f"data/normalized/bddk/prune_item_{index}"
    snapshot = materialize_observations(
        tmp_path,
        directory=directory,
        ingest_id=f"prune_ingest_{index}",
        observations=[
            Observation(
                series_id=f"bddk.prune.{index}",
                source=Source.BDDK,
                period_start="2021-01-01",
                period_end="2021-01-31",
                frequency=Frequency.MONTHLY,
                value=float(index),
                reported_value=float(index),
                unit="TRY_million",
                dimensions={},
                snapshot_id=f"prune_snapshot_{index}",
                source_ref=f"prune_fixture:{index}",
                quality_status=QualityStatus.OK,
            )
        ],
        frequency=Frequency.MONTHLY,
        manifest_metadata={"fixture": True},
    )
    admit_acquired_series_batch(
        tmp_path,
        [
            AcquiredSeriesRegistration(
                series_id=f"bddk.prune.{index}",
                dataset_id=f"bddk.prune.dataset_{index}",
                source="bddk",
                official_series_code=str(index),
                series_name=f"BDDK Prune {index}",
                unit="TRY_million",
                measure_type=MeasureType.STOCK,
                coverage_start="2021-01",
                coverage_end="2021-01",
                observations_relative_path=(directory / SILVER_OBSERVATIONS).relative_to(tmp_path).as_posix(),
                source_url="https://www.bddk.org.tr/",
                observations_sha256=snapshot.observations_sha256,
                trust=TrustLevel.AUTHORITATIVE,
                notes="reviewed fixture",
            )
        ],
    )


def _revision_dirs(tmp_path: Path) -> set[str]:
    root = tmp_path / "data" / "catalog" / "acquired"
    return {entry.name for entry in root.iterdir() if entry.is_dir()}


def _current_revision(tmp_path: Path) -> str:
    pointer = json.loads(
        (tmp_path / "data" / "catalog" / "acquired" / "current.json").read_text(encoding="utf-8")
    )
    return pointer["revision"]


def test_prune_keeps_current_and_the_n_most_recent_others(tmp_path: Path) -> None:
    _base_repo(tmp_path)
    for index in range(1, 5):  # four publishes -> four distinct revisions
        _admit_one(tmp_path, index)

    all_revisions = _revision_dirs(tmp_path)
    assert len(all_revisions) == 4
    current = _current_revision(tmp_path)

    deleted = prune_acquired_revisions(tmp_path, keep=1)

    remaining = _revision_dirs(tmp_path)
    assert len(remaining) == 2  # current + 1 kept other
    assert current in remaining
    assert set(deleted) == all_revisions - remaining
    assert current not in deleted


def test_prune_never_deletes_the_current_revision_even_at_keep_zero(tmp_path: Path) -> None:
    _base_repo(tmp_path)
    for index in range(1, 3):
        _admit_one(tmp_path, index)
    current = _current_revision(tmp_path)

    prune_acquired_revisions(tmp_path, keep=0)

    remaining = _revision_dirs(tmp_path)
    assert remaining == {current}


def test_prune_is_a_no_op_when_nothing_exceeds_keep(tmp_path: Path) -> None:
    _base_repo(tmp_path)
    _admit_one(tmp_path, 1)
    before = _revision_dirs(tmp_path)

    deleted = prune_acquired_revisions(tmp_path, keep=5)

    assert deleted == ()
    assert _revision_dirs(tmp_path) == before


def test_prune_rejects_a_negative_keep(tmp_path: Path) -> None:
    _base_repo(tmp_path)
    _admit_one(tmp_path, 1)
    import pytest

    from peanottsmor.catalog import CatalogError

    with pytest.raises(CatalogError):
        prune_acquired_revisions(tmp_path, keep=-1)
