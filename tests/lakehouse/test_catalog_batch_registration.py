from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path

from peanottsmor.catalog import (
    AcquiredSeriesRegistration,
    admit_acquired_series_batch,
    load_catalog,
)
from peanottsmor.catalog.registration import (
    ALIASES_HEADER,
    BINDINGS_HEADER,
    DATASETS_HEADER,
    SERIES_HEADER,
)
from peanottsmor.contracts import (
    Frequency,
    MeasureType,
    Observation,
    QualityStatus,
    Source,
    TrustLevel,
)
from peanottsmor.lakehouse.binding import load_bindings
from peanottsmor.normalization.materialize import materialize_observations
from peanottsmor.normalization.silver_io import SILVER_OBSERVATIONS


def _write_csv(path: Path, fields: tuple[str, ...], rows: list[dict[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def _base_repo(root: Path) -> None:
    (root / "config/catalog").mkdir(parents=True)
    (root / "config/catalog/sources.json").write_text(
        json.dumps(
            {
                "sources": [
                    {"source_id": "web", "labels": []},
                    {"source_id": "bddk", "labels": ["BDDK"]},
                ]
            }
        ),
        encoding="utf-8",
    )
    (root / "data/catalog").mkdir(parents=True)
    (root / "data/catalog/registries.json").write_text(
        json.dumps(
            {
                "registries": [
                    {
                        "label": "base",
                        "path": "data/catalog/base_registry.csv",
                        "default_trust": "inferred",
                        "required": True,
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    _write_csv(
        root / "data/catalog/base_registry.csv",
        SERIES_HEADER,
        [
            {
                "series_id": "web.base",
                "source": "web",
                "official_series_code": "base",
                "series_name": "Base",
                "target_frequency": "monthly",
                "unit": "unit",
                "stock_or_flow": "stock",
                "cumulation": "none",
                "reset_frequency": "none",
                "requires_prior_period": "false",
                "aggregation_rule": "as_is_monthly",
                "status": "ready",
                "start_date": "2021-01",
                "end_date": "2021-01",
                "trust": "inferred",
                "source_url": "https://example.invalid",
                "notes": "fixture",
            }
        ],
    )
    _write_csv(root / "data/catalog/series_aliases.csv", ALIASES_HEADER, [])
    base_data = root / "data/base.csv"
    _write_csv(base_data, ("period_end", "value"), [{"period_end": "2021-01-31", "value": "1"}])
    _write_csv(
        root / "data/catalog/datasets.csv",
        DATASETS_HEADER,
        [
            {
                "dataset_id": "base",
                "relative_path": "data/base.csv",
                "kind": "series",
                "period_encoding": "iso_date",
                "period_columns": "period_end",
                "period_grain": "monthly",
                "entity_column": "",
                "aggregate_entities": "",
            }
        ],
    )
    _write_csv(
        root / "data/catalog/series_bindings.csv",
        BINDINGS_HEADER,
        [
            {
                "series_id": "web.base",
                "dataset_id": "base",
                "column": "value",
                "recompute_dataset_id": "",
                "recompute_column": "",
                "notes": "fixture",
            }
        ],
    )


def test_batch_registration_publishes_all_series_with_one_catalog_revision(tmp_path: Path) -> None:
    _base_repo(tmp_path)
    registrations = []
    for index in (1, 2):
        directory = tmp_path / f"data/normalized/bddk/item_{index}"
        snapshot = materialize_observations(
            tmp_path,
            directory=directory,
            ingest_id=f"ingest_{index}",
            observations=[
                Observation(
                    series_id=f"bddk.batch.{index}",
                    source=Source.BDDK,
                    period_start="2021-01-01",
                    period_end="2021-01-31",
                    frequency=Frequency.MONTHLY,
                    value=float(index),
                    reported_value=float(index),
                    unit="TRY_million",
                    dimensions={},
                    snapshot_id=f"snapshot_{index}",
                    source_ref=f"fixture:{index}",
                    quality_status=QualityStatus.OK,
                )
            ],
            frequency=Frequency.MONTHLY,
            manifest_metadata={"fixture": True},
        )
        registrations.append(
            AcquiredSeriesRegistration(
                series_id=f"bddk.batch.{index}",
                dataset_id=f"bddk.batch.dataset_{index}",
                source="bddk",
                official_series_code=str(index),
                series_name=f"BDDK Batch {index}",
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
        )

    registered = admit_acquired_series_batch(tmp_path, registrations)
    assert [item.series_id for item in registered] == ["bddk.batch.1", "bddk.batch.2"]
    assert all(item.source == "bddk" for item in registered)
    assert all(item.trust is TrustLevel.AUTHORITATIVE for item in registered)
    assert {item.series_id for item in load_catalog(tmp_path)} >= {"bddk.batch.1", "bddk.batch.2"}
    assert {"bddk.batch.1", "bddk.batch.2"} <= set(load_bindings(tmp_path))

    pointer = json.loads((tmp_path / "data/catalog/acquired/current.json").read_text(encoding="utf-8"))
    assert len(pointer["revision"]) == 64
    assert hashlib.sha256(
        (tmp_path / "data/catalog/acquired" / pointer["revision"] / "manifest.json").read_bytes()
    ).hexdigest() == pointer["manifest_sha256"]


def test_batch_registration_reuses_one_long_snapshot_with_distinct_row_filters(
    tmp_path: Path,
) -> None:
    _base_repo(tmp_path)
    directory = tmp_path / "data/normalized/bddk/shared"
    series_ids = ("bddk.shared.1", "bddk.shared.2")
    snapshot = materialize_observations(
        tmp_path,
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
        manifest_metadata={"fixture": True, "series_ids": list(series_ids)},
    )
    registrations = [
        AcquiredSeriesRegistration(
            series_id=series_id,
            dataset_id="bddk.shared.dataset",
            source="bddk",
            official_series_code=str(index),
            series_name=f"Shared {index}",
            unit="TRY_million",
            measure_type=MeasureType.STOCK,
            coverage_start="2021-01",
            coverage_end="2021-01",
            observations_relative_path=(directory / SILVER_OBSERVATIONS)
            .relative_to(tmp_path)
            .as_posix(),
            observations_sha256=snapshot.observations_sha256,
            row_filter_column="series_id",
            row_filter_value=series_id,
            source_url="https://www.bddk.org.tr/",
            trust=TrustLevel.AUTHORITATIVE,
        )
        for index, series_id in enumerate(series_ids, start=1)
    ]

    admit_acquired_series_batch(tmp_path, registrations)

    bindings = load_bindings(tmp_path)
    assert {bindings[series_id].dataset_id for series_id in series_ids} == {
        "bddk.shared.dataset"
    }
    assert {
        bindings[series_id].row_filter_value for series_id in series_ids
    } == set(series_ids)
