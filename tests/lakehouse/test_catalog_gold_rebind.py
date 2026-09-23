"""Rebinding admitted series onto their native Gold snapshot moves paths only."""

from __future__ import annotations

from pathlib import Path

import pytest

from peanottsmor.catalog import (
    AcquiredSeriesRegistration,
    CatalogError,
    admit_acquired_series_batch,
    load_catalog,
    rebind_acquired_series_to_gold,
)
from peanottsmor.catalog.acquired import ACQUIRED_POINTER_RELATIVE
from peanottsmor.contracts import (
    Frequency,
    MeasureType,
    Observation,
    QualityStatus,
    Source,
    TrustLevel,
)
from peanottsmor.curation import promote_native_silver
from peanottsmor.lakehouse.binding import load_bindings
from peanottsmor.lakehouse.datasets import load_datasets
from peanottsmor.normalization.materialize import materialize_observations
from peanottsmor.normalization.silver_io import SILVER_OBSERVATIONS
from tests.lakehouse.test_catalog_batch_registration import _base_repo

SHARED = ("bddk.shared.1", "bddk.shared.2")


def _shared_silver(root: Path, series_ids: tuple[str, ...], *, listed: tuple[str, ...]) -> Path:
    directory = root / "data/normalized/bddk/shared"
    materialize_observations(
        root,
        directory=directory,
        ingest_id="shared",
        observations=[
            Observation(
                series_id=series_id,
                source=Source.BDDK,
                period_start="2021-01-01",
                period_end="2021-01-31",
                frequency=Frequency.MONTHLY,
                value=float(index),
                reported_value=float(index),
                unit="TRY_million",
                dimensions={},
                snapshot_id="snapshot_shared",
                source_ref=f"fixture:{index}",
                quality_status=QualityStatus.OK,
            )
            for index, series_id in enumerate(series_ids, start=1)
        ],
        frequency=Frequency.MONTHLY,
        manifest_metadata={"fixture": True, "series_ids": list(listed)},
    )
    return directory


def _admit(root: Path, directory: Path, series_ids: tuple[str, ...], *, row_filter: bool = True) -> None:
    silver = directory / SILVER_OBSERVATIONS
    from peanottsmor.validation.dataset import file_sha256

    admit_acquired_series_batch(
        root,
        [
            AcquiredSeriesRegistration(
                series_id=series_id,
                dataset_id=f"{series_id}.dataset",
                source="bddk",
                official_series_code=str(index),
                series_name=f"Shared {index}",
                unit="TRY_million",
                measure_type=MeasureType.STOCK,
                coverage_start="2021-01",
                coverage_end="2021-01",
                observations_relative_path=silver.relative_to(root).as_posix(),
                observations_sha256=file_sha256(silver),
                row_filter_column="series_id" if row_filter else "",
                row_filter_value=series_id if row_filter else "",
                source_url="https://www.bddk.org.tr/",
                trust=TrustLevel.AUTHORITATIVE,
            )
            for index, series_id in enumerate(series_ids, start=1)
        ],
    )


def test_series_sharing_a_multi_series_gold_file_are_rebound(tmp_path: Path) -> None:
    _base_repo(tmp_path)
    directory = _shared_silver(tmp_path, SHARED, listed=SHARED)
    _admit(tmp_path, directory, SHARED)
    gold = promote_native_silver(tmp_path, directory)
    registry_before = {item.series_id: item for item in load_catalog(tmp_path)}

    rebound = rebind_acquired_series_to_gold(
        tmp_path, {series_id: gold.observations_relative_path for series_id in SHARED}
    )

    assert [item.series_id for item in rebound] == list(SHARED)
    datasets = load_datasets(tmp_path)
    bindings = load_bindings(tmp_path)
    for series_id in SHARED:
        assert datasets[bindings[series_id].dataset_id].relative_path == gold.observations_relative_path
        assert bindings[series_id].row_filter_value == series_id
    after = {item.series_id: item for item in load_catalog(tmp_path)}
    assert {sid: after[sid].model_dump(exclude={"catalog_revision"}) for sid in SHARED} == {
        sid: registry_before[sid].model_dump(exclude={"catalog_revision"}) for sid in SHARED
    }


def test_a_series_the_gold_manifest_does_not_list_is_refused(tmp_path: Path) -> None:
    _base_repo(tmp_path)
    directory = _shared_silver(tmp_path, SHARED, listed=SHARED[:1])
    _admit(tmp_path, directory, SHARED)
    gold = promote_native_silver(tmp_path, directory)
    pointer = (tmp_path / ACQUIRED_POINTER_RELATIVE).read_bytes()

    with pytest.raises(CatalogError, match="Gold manifesti seriyle uyuşmuyor"):
        rebind_acquired_series_to_gold(tmp_path, {SHARED[1]: gold.observations_relative_path})

    assert (tmp_path / ACQUIRED_POINTER_RELATIVE).read_bytes() == pointer


def test_a_shared_gold_file_without_a_row_filter_is_refused(tmp_path: Path) -> None:
    _base_repo(tmp_path)
    single = SHARED[:1]
    directory = _shared_silver(tmp_path, single, listed=SHARED)
    _admit(tmp_path, directory, single, row_filter=False)
    gold = promote_native_silver(tmp_path, directory)

    with pytest.raises(CatalogError, match="satır filtresi"):
        rebind_acquired_series_to_gold(tmp_path, {single[0]: gold.observations_relative_path})
