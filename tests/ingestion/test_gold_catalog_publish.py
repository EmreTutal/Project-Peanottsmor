"""`gold_catalog_publish.py` builds registrations directly from the immutable
Gold tree -- verified here against a small synthetic weekly and FinTürk
fixture, independent of what happens to be on disk in the real repo.
"""

from __future__ import annotations

import csv
import json
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from peanottsmor.ingestion.gold_catalog_publish import (
    GoldPublishError,
    build_gold_publish_plan,
)

CLASSIFICATION_HEADER = (
    "inventory_id", "source_family", "table_code", "table_name", "item_code",
    "item_name", "item_role", "native_frequency", "unit", "supported_parties",
    "supported_currencies", "available_value_columns", "measure_type",
    "cumulation", "reset_frequency", "requires_prior_period", "review_status",
    "source_url", "metadata_snapshot_id", "notes", "classification_revision",
    "semantic_rule_id", "classification_confidence", "classification_evidence",
    "probe_status", "probe_evidence",
)


def _write_classification(
    root: Path, rows: list[dict[str, str]], *, name: str = "bddk_source_classification.csv"
) -> None:
    path = root / "data" / "catalog" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(CLASSIFICATION_HEADER))
        writer.writeheader()
        for row in rows:
            writer.writerow({name: row.get(name, "") for name in CLASSIFICATION_HEADER})


def _write_gold_dir(
    gold_dir: Path,
    silver_dir: Path,
    *,
    repo_root: Path,
    table: pa.Table,
    quality: dict[str, object],
    silver_manifest: dict[str, object],
) -> None:
    gold_dir.mkdir(parents=True)
    silver_dir.mkdir(parents=True)
    observations_path = gold_dir / "observations.parquet"
    pq.write_table(table, observations_path)
    quality_path = gold_dir / "quality.json"
    quality_path.write_text(json.dumps(quality), encoding="utf-8")

    import hashlib

    obs_sha = hashlib.sha256(observations_path.read_bytes()).hexdigest()
    gold_manifest = {
        "layer": "gold",
        "series_id": None,
        "series_ids": None,
        "gold": {
            "observations_name": "observations.parquet",
            "observations_sha256": obs_sha,
            "quality_sha256": hashlib.sha256(quality_path.read_bytes()).hexdigest(),
        },
        "silver": {"path": silver_dir.relative_to(repo_root).as_posix()},
    }
    (gold_dir / "gold_manifest.json").write_text(json.dumps(gold_manifest), encoding="utf-8")
    (silver_dir / "normalization_manifest.json").write_text(
        json.dumps(silver_manifest), encoding="utf-8"
    )


def test_weekly_plan_wires_dataset_id_and_row_filter_correctly(tmp_path: Path) -> None:
    _write_classification(
        tmp_path,
        [
            {
                "inventory_id": "bddk.weekly.abc123",
                "item_code": "9999",
                "item_name": "Test Kalemi",
                "table_name": "Test Tablosu",
                "measure_type": "stock",
                "cumulation": "none",
                "reset_frequency": "none",
                "requires_prior_period": "false",
                "unit": "TRY_thousand",
                "review_status": "reviewed",
                "source_url": "https://www.bddk.org.tr/BultenHaftalik/tr/Gelismis",
                "classification_revision": "test-1",
            }
        ],
    )
    table = pa.table(
        {
            "series_id": [
                "bddk.weekly.abc123.sektor.toplam",
                "bddk.weekly.abc123.sektor.toplam",
                "bddk.weekly.abc123.mevduat.tp",
            ],
            "period_end": ["2021-01-08", "2021-01-15", "2021-01-08"],
            "value": [1.0, 2.0, 3.0],
        }
    )
    gold_dir = tmp_path / "data" / "curated" / "native" / "v2" / "bddk" / "weekly_backfill" / "w1"
    silver_dir = tmp_path / "data" / "normalized" / "bddk" / "weekly_backfill" / "w1"
    _write_gold_dir(
        gold_dir,
        silver_dir,
        repo_root=tmp_path,
        table=table,
        quality={"status": "pass", "first_period_end": "2021-01-08", "last_period_end": "2021-01-15"},
        silver_manifest={
            "family": "weekly",
            "parties": [["10001", "Sektör"], ["10002", "Mevduat"]],
            "columns": ["TP", "YP", "Toplam"],
        },
    )

    plan = build_gold_publish_plan(tmp_path, family="bddk_weekly")

    assert plan.family == "bddk_weekly"
    assert len(plan.registrations) == 2
    by_id = {r.series_id: r for r in plan.registrations}

    toplam = by_id["bddk.weekly.abc123.sektor.toplam"]
    assert toplam.dataset_id == toplam.series_id
    assert toplam.row_filter_column == "series_id"
    assert toplam.row_filter_value == "bddk.weekly.abc123.sektor.toplam"
    assert toplam.frequency.value == "weekly"
    assert "Test Tablosu" in toplam.series_name
    assert "Test Kalemi" in toplam.series_name
    assert "Sektör" in toplam.series_name
    assert "Toplam" in toplam.series_name
    assert toplam.coverage_start == "2021-01"
    assert toplam.coverage_end == "2021-01"

    tp = by_id["bddk.weekly.abc123.mevduat.tp"]
    assert tp.row_filter_value == "bddk.weekly.abc123.mevduat.tp"
    assert "Mevduat" in tp.series_name


def test_finturk_plan_registers_a_panel_with_entity_column(tmp_path: Path) -> None:
    _write_classification(
        tmp_path,
        [
            {
                "inventory_id": "bddk.finturk.xyz789",
                "item_code": "NakdiKrediler",
                "item_name": "Nakdi Krediler",
                "table_name": "Krediler (Bin TL)",
                "measure_type": "stock",
                "cumulation": "none",
                "reset_frequency": "none",
                "requires_prior_period": "false",
                "unit": "TRY_thousand",
                "review_status": "reviewed",
                "source_url": "https://www.bddk.org.tr/BultenFinturk/tr",
                "classification_revision": "test-1",
            }
        ],
    )
    table = pa.table(
        {
            "series_id": ["bddk.finturk.xyz789.sektor", "bddk.finturk.xyz789.sektor"],
            "period_end": ["2021-03-31", "2021-03-31"],
            "dim_city": ["ADANA", "YURT DIŞI"],
            "value": [10.0, 20.0],
        }
    )
    gold_dir = tmp_path / "data" / "curated" / "native" / "v2" / "bddk" / "finturk_backfill" / "f1"
    silver_dir = tmp_path / "data" / "normalized" / "bddk" / "finturk_backfill" / "f1"
    _write_gold_dir(
        gold_dir,
        silver_dir,
        repo_root=tmp_path,
        table=table,
        quality={"status": "pass", "first_period_end": "2021-03-31", "last_period_end": "2021-03-31"},
        silver_manifest={
            "family": "finturk",
            "parties": [["10001", "SEKTÖR"]],
            "table": {"code": "1", "name": "Krediler (Bin TL)"},
        },
    )

    plan = build_gold_publish_plan(tmp_path, family="bddk_finturk")

    assert len(plan.registrations) == 1
    registration = plan.registrations[0]
    assert registration.series_id == "bddk.finturk.xyz789.sektor"
    assert registration.dataset_id == registration.series_id
    assert registration.dataset_kind == "panel"
    assert registration.entity_column == "dim_city"
    assert registration.aggregate_entities == "YURT DIŞI"
    assert registration.frequency.value == "quarterly"


def test_a_failed_quality_gate_stops_the_whole_plan(tmp_path: Path) -> None:
    _write_classification(
        tmp_path,
        [
            {
                "inventory_id": "bddk.weekly.bad000",
                "item_code": "1",
                "item_name": "X",
                "table_name": "Y",
                "measure_type": "stock",
                "cumulation": "none",
                "reset_frequency": "none",
                "requires_prior_period": "false",
                "unit": "TRY_thousand",
                "review_status": "reviewed",
                "source_url": "https://www.bddk.org.tr/BultenHaftalik/tr/Gelismis",
                "classification_revision": "test-1",
            }
        ],
    )
    table = pa.table(
        {
            "series_id": ["bddk.weekly.bad000.sektor.toplam"],
            "period_end": ["2021-01-08"],
            "value": [1.0],
        }
    )
    gold_dir = tmp_path / "data" / "curated" / "native" / "v2" / "bddk" / "weekly_backfill" / "w1"
    silver_dir = tmp_path / "data" / "normalized" / "bddk" / "weekly_backfill" / "w1"
    _write_gold_dir(
        gold_dir,
        silver_dir,
        repo_root=tmp_path,
        table=table,
        # A Gold directory should never carry a failing quality status --
        # curation/native.py refuses to promote one -- so this simulates
        # post-hoc corruption, which must stop the whole plan, not skip
        # quietly past it.
        quality={"status": "insufficient_coverage", "first_period_end": "2021-01-08", "last_period_end": "2021-01-08"},
        silver_manifest={"family": "weekly", "parties": [["10001", "Sektör"]], "columns": ["Toplam"]},
    )

    with pytest.raises(GoldPublishError, match="kalite kapısını geçmedi"):
        build_gold_publish_plan(tmp_path, family="bddk_weekly")


def test_offset_and_limit_paginate_gold_directories(tmp_path: Path) -> None:
    _write_classification(
        tmp_path,
        [
            {
                "inventory_id": f"bddk.weekly.dir{i}",
                "item_code": "1",
                "item_name": "X",
                "table_name": "Y",
                "measure_type": "stock",
                "cumulation": "none",
                "reset_frequency": "none",
                "requires_prior_period": "false",
                "unit": "TRY_thousand",
                "review_status": "reviewed",
                "source_url": "https://www.bddk.org.tr/BultenHaftalik/tr/Gelismis",
                "classification_revision": "test-1",
            }
            for i in range(3)
        ],
    )
    for i in range(3):
        table = pa.table(
            {
                "series_id": [f"bddk.weekly.dir{i}.sektor.toplam"],
                "period_end": ["2021-01-08"],
                "value": [1.0],
            }
        )
        gold_dir = (
            tmp_path / "data" / "curated" / "native" / "v2" / "bddk" / "weekly_backfill" / f"w{i}"
        )
        silver_dir = tmp_path / "data" / "normalized" / "bddk" / "weekly_backfill" / f"w{i}"
        _write_gold_dir(
            gold_dir,
            silver_dir,
            repo_root=tmp_path,
            table=table,
            quality={"status": "pass", "first_period_end": "2021-01-08", "last_period_end": "2021-01-08"},
            silver_manifest={"family": "weekly", "parties": [["10001", "Sektör"]], "columns": ["Toplam"]},
        )

    plan = build_gold_publish_plan(tmp_path, family="bddk_weekly", offset=1, limit=1)
    assert len(plan.gold_directories) == 1
    assert plan.registrations[0].series_id == "bddk.weekly.dir1.sektor.toplam"


def test_evds_plan_registers_reviewed_and_blocked_series_with_row_filters(tmp_path: Path) -> None:
    header = (
        "inventory_id", "series_code", "series_name", "datagroup_name", "category_path",
        "catalog_frequency", "unit", "measure_type", "cumulation", "reset_frequency",
        "requires_prior_period", "review_status", "metadata_link", "classification_revision",
        "semantic_rule_id", "aggregation_rule",
    )
    rows = [
        {
            "inventory_id": "evds.TEST.READY", "series_code": "TEST.READY",
            "series_name": "Konut Faizi", "datagroup_name": "Faiz İstatistikleri",
            "category_path": "FİYAT", "catalog_frequency": "monthly", "unit": "Yüzde",
            "measure_type": "rate", "cumulation": "none", "reset_frequency": "none",
            "requires_prior_period": "false", "review_status": "reviewed",
            "metadata_link": "https://example.invalid/meta", "classification_revision": "test-1",
            "semantic_rule_id": "evds.unit_fixed_class", "aggregation_rule": "mean",
        },
        {
            "inventory_id": "evds.TEST.ARCHIVE", "series_code": "TEST.ARCHIVE",
            "series_name": "Eski Faiz", "datagroup_name": "Faiz İstatistikleri",
            "category_path": "ARŞİV", "catalog_frequency": "monthly", "unit": "Yüzde",
            "measure_type": "rate", "cumulation": "none", "reset_frequency": "none",
            "requires_prior_period": "false", "review_status": "needs_review",
            "metadata_link": "https://example.invalid/meta", "classification_revision": "test-1",
            "semantic_rule_id": "evds.unit_fixed_class", "aggregation_rule": "mean",
        },
        {
            "inventory_id": "evds.TEST.UNCLASSIFIED", "series_code": "TEST.UNCLASSIFIED",
            "series_name": "Belirsiz", "datagroup_name": "Faiz İstatistikleri",
            "category_path": "FİYAT", "catalog_frequency": "monthly", "unit": "",
            "measure_type": "unknown", "cumulation": "unknown", "reset_frequency": "unknown",
            "requires_prior_period": "unknown", "review_status": "needs_review",
            "metadata_link": "https://example.invalid/meta", "classification_revision": "test-1",
            "semantic_rule_id": "evds.unit_unpublished", "aggregation_rule": "as_is",
        },
    ]
    path = tmp_path / "data" / "catalog" / "evds_source_classification.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=header)
        writer.writeheader()
        writer.writerows(rows)
    table = pa.table(
        {
            "series_id": ["evds.TEST.READY", "evds.TEST.ARCHIVE", "evds.TEST.UNCLASSIFIED"],
            "period_end": ["2021-01-31", "2021-01-31", "2021-01-31"],
            "value": [1.0, 2.0, 3.0],
        }
    )
    gold_dir = tmp_path / "data" / "curated" / "native" / "v2" / "evds" / "backfill" / "g1"
    silver_dir = tmp_path / "data" / "normalized" / "evds" / "backfill" / "g1"
    _write_gold_dir(
        gold_dir, silver_dir, repo_root=tmp_path, table=table,
        quality={"status": "pass", "first_period_end": "2021-01-31", "last_period_end": "2021-01-31"},
        silver_manifest={"family": "evds"},
    )

    plan = build_gold_publish_plan(tmp_path, family="evds")

    assert [item.series_id for item in plan.registrations] == ["evds.TEST.ARCHIVE", "evds.TEST.READY"]
    archive, ready = plan.registrations
    assert archive.status.value == "needs_definition_check"
    assert ready.status.value == "ready"
    assert ready.trust.value == "verified"
    assert ready.row_filter_column == "series_id"
    assert ready.row_filter_value == ready.series_id
    assert ready.aliases[0] == "konut faizi"
    # The datagroup is context the loader adds as description_tr; in the
    # scored name its words win partial matches ("Fiyat Endeksi - ...").
    assert ready.series_name == "Konut Faizi"
    assert "faiz istatistikleri konut faizi" in ready.aliases


def test_evds_plan_skips_all_null_series_and_uses_per_series_coverage(tmp_path: Path) -> None:
    """A datagroup file passes its gate as a whole; one series in it may still
    hold no value at all, and a short series must not inherit the file's span."""

    header = (
        "inventory_id", "series_code", "series_name", "datagroup_name", "category_path",
        "catalog_frequency", "unit", "measure_type", "cumulation", "reset_frequency",
        "requires_prior_period", "review_status", "metadata_link", "classification_revision",
        "semantic_rule_id", "aggregation_rule",
    )
    base = {
        "datagroup_name": "Dış Ticaret", "category_path": "DIŞ TİCARET",
        "catalog_frequency": "monthly", "unit": "Bin ABD doları", "measure_type": "flow",
        "cumulation": "none", "reset_frequency": "none", "requires_prior_period": "false",
        "review_status": "reviewed", "metadata_link": "https://example.invalid/meta",
        "classification_revision": "test-1", "semantic_rule_id": "evds.unit_by_aggregation",
        "aggregation_rule": "sum",
    }
    rows = [
        {**base, "inventory_id": f"evds.TEST.{code}", "series_code": f"TEST.{code}", "series_name": code}
        for code in ("FULL", "SHORT", "EMPTY")
    ]
    path = tmp_path / "data" / "catalog" / "evds_source_classification.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=header)
        writer.writeheader()
        writer.writerows(rows)
    table = pa.table(
        {
            "series_id": ["evds.TEST.FULL"] * 3 + ["evds.TEST.SHORT"] * 3 + ["evds.TEST.EMPTY"] * 3,
            "period_end": ["2021-01-31", "2023-06-30", "2026-06-30"] * 3,
            "value": [1.0, 2.0, 3.0, None, 5.0, None, None, None, float("nan")],
        }
    )
    gold_dir = tmp_path / "data" / "curated" / "native" / "v2" / "evds" / "backfill" / "g1"
    silver_dir = tmp_path / "data" / "normalized" / "evds" / "backfill" / "g1"
    _write_gold_dir(
        gold_dir, silver_dir, repo_root=tmp_path, table=table,
        quality={"status": "pass", "first_period_end": "2021-01-31", "last_period_end": "2026-06-30"},
        silver_manifest={"family": "evds"},
    )

    plan = build_gold_publish_plan(tmp_path, family="evds")

    by_id = {item.series_id: item for item in plan.registrations}
    assert set(by_id) == {"evds.TEST.FULL", "evds.TEST.SHORT"}
    assert plan.empty_series == ("evds.TEST.EMPTY",)
    assert (by_id["evds.TEST.FULL"].coverage_start, by_id["evds.TEST.FULL"].coverage_end) == ("2021-01", "2026-06")
    assert (by_id["evds.TEST.SHORT"].coverage_start, by_id["evds.TEST.SHORT"].coverage_end) == ("2023-06", "2023-06")


def test_a_gold_file_whose_every_series_is_empty_publishes_nothing(tmp_path: Path) -> None:
    _write_classification(
        tmp_path,
        [{
            "inventory_id": "bddk.monthly.hash1", "item_code": "1", "item_name": "Krediler",
            "table_name": "Aylık Tablo", "measure_type": "stock", "cumulation": "none",
            "reset_frequency": "none", "requires_prior_period": "false", "unit": "TRY_thousand",
            "review_status": "reviewed", "source_url": "https://example.invalid/monthly",
            "classification_revision": "test-1",
        }],
    )
    table = pa.table(
        {"series_id": ["bddk.monthly.hash1.sektor.toplam"], "period_end": ["2021-01-31"],
         "value": pa.array([None], type=pa.float64())}
    )
    gold_dir = tmp_path / "data" / "curated" / "native" / "v2" / "bddk" / "monthly_backfill" / "scope" / "hash1" / "sektor" / "toplam"
    silver_dir = tmp_path / "data" / "normalized" / "bddk" / "monthly_backfill" / "scope" / "hash1" / "sektor" / "toplam"
    _write_gold_dir(
        gold_dir, silver_dir, repo_root=tmp_path, table=table,
        quality={"status": "pass", "first_period_end": "2021-01-31", "last_period_end": "2021-01-31"},
        silver_manifest={"source_series_codes": ["1"], "source_value_column": "Toplam"},
    )

    plan = build_gold_publish_plan(tmp_path, family="bddk_monthly")

    assert plan.registrations == ()
    assert plan.gold_directories == ()
    assert plan.empty_series == ("bddk.monthly.hash1.sektor.toplam",)


def test_monthly_plan_uses_gold_tree_and_needs_no_row_filter(tmp_path: Path) -> None:
    _write_classification(
        tmp_path,
        [{
            "inventory_id": "bddk.monthly.hash1", "item_code": "1", "item_name": "Krediler",
            "table_name": "Aylık Tablo", "measure_type": "stock", "cumulation": "none",
            "reset_frequency": "none", "requires_prior_period": "false", "unit": "TRY_thousand",
            "review_status": "reviewed", "source_url": "https://example.invalid/monthly",
            "classification_revision": "test-1",
        }],
    )
    table = pa.table({"series_id": ["bddk.monthly.hash1.sektor.toplam"], "period_end": ["2021-01-31"], "value": [1.0]})
    gold_dir = tmp_path / "data" / "curated" / "native" / "v2" / "bddk" / "monthly_backfill" / "scope" / "hash1" / "sektor" / "toplam"
    silver_dir = tmp_path / "data" / "normalized" / "bddk" / "monthly_backfill" / "scope" / "hash1" / "sektor" / "toplam"
    _write_gold_dir(
        gold_dir, silver_dir, repo_root=tmp_path, table=table,
        quality={"status": "pass", "first_period_end": "2021-01-31", "last_period_end": "2021-01-31"},
        silver_manifest={"source_series_codes": ["1"], "source_value_column": "Toplam"},
    )

    plan = build_gold_publish_plan(tmp_path, family="bddk_monthly")

    assert len(plan.registrations) == 1
    registration = plan.registrations[0]
    assert registration.dataset_id == registration.series_id
    assert registration.row_filter_column == ""
    assert registration.row_filter_value == ""
