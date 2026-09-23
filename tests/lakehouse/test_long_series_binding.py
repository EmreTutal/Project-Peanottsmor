from __future__ import annotations

import csv
from pathlib import Path

import pytest

from peanottsmor.contracts import (
    CatalogStatus,
    Frequency,
    MeasureType,
    Observation,
    QualityStatus,
    SeriesMeta,
    TrustLevel,
)
from peanottsmor.lakehouse import build_series_table
from peanottsmor.lakehouse.binding import load_bindings
from peanottsmor.lakehouse.datasets import LakehouseError
from peanottsmor.normalization.materialize import materialize_observations
from peanottsmor.normalization.silver_io import SILVER_OBSERVATIONS


def _write_csv(path: Path, fields: tuple[str, ...], rows: list[dict[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def _meta(
    series_id: str,
    *,
    status: CatalogStatus = CatalogStatus.READY,
    measure_type: MeasureType = MeasureType.INDEX,
) -> SeriesMeta:
    return SeriesMeta(
        series_id=series_id,
        source="evds",
        source_series_code=series_id.removeprefix("evds."),
        name_tr=series_id,
        frequency=Frequency.MONTHLY,
        native_frequency=Frequency.MONTHLY,
        measure_type=measure_type,
        unit="index",
        coverage_start="2021-01",
        coverage_end="2021-02",
        status=status,
        catalog_revision="fixture",
        trust=TrustLevel.AUTHORITATIVE,
    )


def _repo(root: Path) -> tuple[SeriesMeta, ...]:
    series_ids = ("evds.TP.ONE", "evds.TP.TWO")
    directory = root / "data/normalized/evds/backfill/shared"
    observations = []
    for month, one, two in (("01", 1.0, 10.0), ("02", 2.0, 20.0)):
        for series_id, value in zip(series_ids, (one, two), strict=True):
            observations.append(
                Observation(
                    series_id=series_id,
                    source="evds",
                    period_start=f"2021-{month}-01",
                    period_end=f"2021-{month}-28",
                    frequency=Frequency.MONTHLY,
                    value=value,
                    unit="index",
                    snapshot_id="bronze:fixture",
                    source_ref=f"fixture:{series_id}:{month}",
                    quality_status=QualityStatus.OK,
                )
            )
    materialize_observations(
        root,
        directory=directory,
        ingest_id="shared",
        observations=observations,
        frequency=Frequency.MONTHLY,
        manifest_metadata={"series_ids": list(series_ids)},
    )
    _write_csv(
        root / "data/catalog/datasets.csv",
        (
            "dataset_id",
            "relative_path",
            "kind",
            "period_encoding",
            "period_columns",
            "period_grain",
            "entity_column",
            "aggregate_entities",
        ),
        [
            {
                "dataset_id": "evds.shared",
                "relative_path": (directory / SILVER_OBSERVATIONS).relative_to(root).as_posix(),
                "kind": "series",
                "period_encoding": "iso_date",
                "period_columns": "period_end",
                "period_grain": "monthly",
                "entity_column": "",
                "aggregate_entities": "",
            }
        ],
    )
    fields = (
        "series_id",
        "dataset_id",
        "column",
        "row_filter_column",
        "row_filter_value",
        "recompute_dataset_id",
        "recompute_column",
        "notes",
    )
    _write_csv(
        root / "data/catalog/series_bindings.csv",
        fields,
        [
            {
                "series_id": series_id,
                "dataset_id": "evds.shared",
                "column": "value",
                "row_filter_column": "series_id",
                "row_filter_value": series_id,
                "recompute_dataset_id": "",
                "recompute_column": "",
                "notes": "long-format fixture",
            }
            for series_id in series_ids
        ],
    )
    return tuple(_meta(series_id) for series_id in series_ids)


def test_two_series_share_one_long_parquet_without_cross_contamination(tmp_path: Path) -> None:
    catalog = _repo(tmp_path)

    table = build_series_table(
        tuple(item.series_id for item in catalog),
        catalog=catalog,
        repo_root=tmp_path,
        start_period="2021-01",
        end_period="2021-02",
    )

    assert table.rows == (
        {"period": "2021-01", "evds_tp_one": 1.0, "evds_tp_two": 10.0},
        {"period": "2021-02", "evds_tp_one": 2.0, "evds_tp_two": 20.0},
    )
    assert len(set(table.snapshot_ids)) == 1


def test_a_filter_value_missing_from_the_shared_file_is_refused(tmp_path: Path) -> None:
    catalog = _repo(tmp_path)
    path = tmp_path / "data/catalog/series_bindings.csv"
    text = path.read_text(encoding="utf-8").replace("evds.TP.ONE,evds.shared", "evds.TP.MISSING,evds.shared")
    text = text.replace("evds.TP.ONE,,,long-format", "evds.TP.MISSING,,,long-format")
    path.write_text(text, encoding="utf-8")
    load_bindings.cache_clear() if hasattr(load_bindings, "cache_clear") else None

    missing = _meta("evds.TP.MISSING")
    with pytest.raises(LakehouseError, match="hiçbir satır seçmedi"):
        build_series_table(
            (missing.series_id,),
            catalog=(missing,),
            repo_root=tmp_path,
            start_period="2021-01",
            end_period="2021-02",
        )


def test_native_only_series_refuses_frequency_conversion(tmp_path: Path) -> None:
    _repo(tmp_path)
    native = _meta(
        "evds.TP.ONE",
        status=CatalogStatus.NATIVE_ONLY,
        measure_type=MeasureType.UNKNOWN,
    )

    with pytest.raises(LakehouseError) as caught:
        build_series_table(
            (native.series_id,),
            catalog=(native,),
            repo_root=tmp_path,
            start_period="2021-01",
            end_period="2021-02",
            target_frequency=Frequency.QUARTERLY,
        )

    assert caught.value.error_code == "native_only_transformation_forbidden"
