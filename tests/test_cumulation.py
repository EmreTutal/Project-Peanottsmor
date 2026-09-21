from __future__ import annotations

import csv
import json
import tempfile
from calendar import monthrange
from datetime import datetime, timezone
from pathlib import Path

import pytest
from pydantic import ValidationError

from peanottsmor.contracts import (
    CumulationType,
    Frequency,
    MeasureType,
    Observation,
    QualityStatus,
    ResetFrequency,
    SeriesMeta,
    Source,
    TrustLevel,
)
from peanottsmor.ingestion.common import write_raw_and_manifest
from peanottsmor.catalog.loader import CatalogError, _series_meta
from peanottsmor.normalization.silver_io import SILVER_OBSERVATIONS, read_table_rows
from peanottsmor.normalization import (
    CumulationError,
    materialize_bddk_silver,
    normalize_cumulation,
)


def observation(month: str, value: float | None) -> Observation:
    year, month_number = (int(part) for part in month.split("-"))
    return Observation(
        series_id="bddk.test",
        source=Source.BDDK,
        period_start=f"{month}-01",
        period_end=f"{month}-{monthrange(year, month_number)[1]:02d}",
        frequency=Frequency.MONTHLY,
        value=value,
        reported_value=value,
        unit="TRY_million",
        dimensions={"currency": "TOPLAM", "party": "sektor"},
        snapshot_id="bronze:test",
        source_ref=f"test:{month}",
        quality_status=QualityStatus.OK if value is not None else QualityStatus.MISSING,
    )


def test_stock_is_retained_as_published_and_never_differenced() -> None:
    rows, report = normalize_cumulation(
        [observation("2021-01", 100), observation("2021-02", 230)],
        measure_type=MeasureType.STOCK,
        cumulation=CumulationType.NONE,
        reset_frequency=ResetFrequency.NONE,
        requires_prior_period=False,
    )
    assert [row.value for row in rows] == [100, 230]
    assert [row.reported_value for row in rows] == [100, 230]
    assert all(row.transformation_rule == "as_published" for row in rows)
    assert report.passed


def test_a_stock_cannot_be_declared_cumulative() -> None:
    with pytest.raises(CumulationError):
        normalize_cumulation(
            [observation("2021-01", 100)],
            measure_type=MeasureType.STOCK,
            cumulation=CumulationType.YEAR_TO_DATE,
            reset_frequency=ResetFrequency.YEARLY,
            requires_prior_period=False,
        )


def test_year_to_date_is_differenced_with_an_explicit_year_reset() -> None:
    rows, report = normalize_cumulation(
        [
            observation("2021-01", 100),
            observation("2021-02", 230),
            observation("2022-01", 50),
            observation("2022-02", 90),
        ],
        measure_type=MeasureType.FLOW,
        cumulation=CumulationType.YEAR_TO_DATE,
        reset_frequency=ResetFrequency.YEARLY,
        requires_prior_period=False,
    )
    assert [row.value for row in rows] == [100, 130, 50, 40]
    assert [row.is_reset for row in rows] == [True, False, True, False]
    assert report.reset_count == 2
    assert report.reconstruction_failure_count == 0


def test_weekly_year_to_date_resets_once_not_on_every_january_week() -> None:
    weekly = [
        observation("2021-01", 10).model_copy(
            update={
                "period_start": "2021-01-01",
                "period_end": "2021-01-07",
                "frequency": Frequency.WEEKLY,
            }
        ),
        observation("2021-01", 25).model_copy(
            update={
                "period_start": "2021-01-08",
                "period_end": "2021-01-14",
                "frequency": Frequency.WEEKLY,
            }
        ),
        observation("2021-01", 40).model_copy(
            update={
                "period_start": "2021-01-15",
                "period_end": "2021-01-21",
                "frequency": Frequency.WEEKLY,
            }
        ),
    ]
    rows, report = normalize_cumulation(
        weekly,
        measure_type=MeasureType.FLOW,
        cumulation=CumulationType.YEAR_TO_DATE,
        reset_frequency=ResetFrequency.YEARLY,
        requires_prior_period=False,
    )
    assert [row.value for row in rows] == [10, 15, 15]
    assert [row.is_reset for row in rows] == [True, False, False]
    assert report.reset_count == 1


def test_since_inception_uses_a_pre_window_baseline_then_excludes_it() -> None:
    rows, report = normalize_cumulation(
        [
            observation("2020-12", 900),
            observation("2021-01", 1000),
            observation("2021-02", 1080),
        ],
        measure_type=MeasureType.FLOW,
        cumulation=CumulationType.SINCE_INCEPTION,
        reset_frequency=ResetFrequency.NEVER,
        requires_prior_period=True,
        output_start="2021-01",
    )
    assert [row.period_start[:7] for row in rows] == ["2021-01", "2021-02"]
    assert [row.reported_value for row in rows] == [1000, 1080]
    assert [row.value for row in rows] == [100, 80]
    assert report.output_rows == 2
    assert report.reconstruction_failure_count == 0


def test_missing_baseline_or_period_gap_never_becomes_a_period_value() -> None:
    without_baseline, _ = normalize_cumulation(
        [observation("2021-01", 1000)],
        measure_type=MeasureType.FLOW,
        cumulation=CumulationType.SINCE_INCEPTION,
        reset_frequency=ResetFrequency.NEVER,
        requires_prior_period=True,
    )
    assert without_baseline[0].value is None
    assert without_baseline[0].quality_status is QualityStatus.SUSPECT
    assert "prior_period_baseline_missing" in without_baseline[0].quality_flags

    with_gap, _ = normalize_cumulation(
        [observation("2020-12", 900), observation("2021-02", 1080)],
        measure_type=MeasureType.FLOW,
        cumulation=CumulationType.SINCE_INCEPTION,
        reset_frequency=ResetFrequency.NEVER,
        requires_prior_period=True,
        output_start="2021-01",
    )
    assert with_gap[0].value is None
    assert "non_contiguous_periods" in with_gap[0].quality_flags


def test_negative_difference_is_preserved_but_flagged_for_review() -> None:
    rows, report = normalize_cumulation(
        [observation("2021-01", 100), observation("2021-02", 90)],
        measure_type=MeasureType.FLOW,
        cumulation=CumulationType.YEAR_TO_DATE,
        reset_frequency=ResetFrequency.YEARLY,
        requires_prior_period=False,
    )
    assert rows[1].value == -10
    assert rows[1].quality_status is QualityStatus.SUSPECT
    assert "negative_period_value" in rows[1].quality_flags
    assert report.negative_period_value_count == 1


def test_catalog_contract_rejects_cumulative_non_flow_series() -> None:
    with pytest.raises(ValidationError):
        SeriesMeta(
            series_id="bddk.bad_stock",
            source=Source.BDDK,
            source_series_code="1",
            name_tr="Yanlış stok",
            frequency=Frequency.MONTHLY,
            measure_type=MeasureType.STOCK,
            cumulation=CumulationType.YEAR_TO_DATE,
            reset_frequency=ResetFrequency.YEARLY,
            unit="TRY_million",
            catalog_revision="test@1",
        )


def test_bddk_flow_registry_must_declare_its_cumulation_semantics() -> None:
    row = {
        "series_id": "bddk.test_flow",
        "source": "BDDK",
        "official_series_code": "42",
        "series_name": "Test akımı",
        "target_frequency": "monthly",
        "unit": "TRY_million",
        "stock_or_flow": "flow",
        "aggregation_rule": "as_is",
        "status": "ready",
    }
    with pytest.raises(CatalogError, match="cumulation"):
        _series_meta(
            row,
            revision="test@1",
            aliases={},
            default_trust=TrustLevel.AUTHORITATIVE,
            sources={"BDDK": "bddk"},
        )


def test_bddk_silver_keeps_reported_and_period_values_with_quality_evidence() -> None:
    payload = {
        "success": True,
        "Json": {
            "data": {
                "rows": [
                    {"cell": ["Sektor", "2020", "12", "900"]},
                    {"cell": ["Sektor", "2021", "1", "1000"]},
                    {"cell": ["Sektor", "2021", "2", "1080"]},
                ]
            }
        },
    }
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        (root / "data").mkdir()
        stored = write_raw_and_manifest(
            repo_root=root,
            source="bddk",
            family="monthly",
            dataset_id="test_flow",
            content=json.dumps(payload).encode("utf-8"),
            extension=".json",
            request_record={"method": "POST", "url": "https://example.test"},
            response_record={"http_status": 200, "content_type": "application/json"},
            started_at=datetime(2026, 9, 21, tzinfo=timezone.utc),
            ingest_id="20260921t000000z_abcdef12",
        )
        silver = materialize_bddk_silver(
            root,
            stored.ingest_id,
            series_id="bddk.test_flow",
            measure_type=MeasureType.FLOW,
            cumulation=CumulationType.SINCE_INCEPTION,
            reset_frequency=ResetFrequency.NEVER,
            requires_prior_period=True,
            output_start="2021-01",
        )

        _, rows = read_table_rows(silver.directory / SILVER_OBSERVATIONS)
        assert [(row["reported_value"], row["value"]) for row in rows] == [
            ("1000.0", "100.0"),
            ("1080.0", "80.0"),
        ]
        quality = json.loads((silver.directory / "quality.json").read_text("utf-8"))
        assert quality["status"] == "pass"
        assert quality["cumulation"] == "since_inception"
        assert quality["reconstruction_failure_count"] == 0
