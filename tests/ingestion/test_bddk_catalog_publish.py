from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from peanottsmor.contracts import Frequency, Observation, QualityStatus
from peanottsmor.ingestion.bddk_catalog_publish import (
    CatalogPublishError,
    build_catalog_publish_plan,
    main,
)
from peanottsmor.normalization.materialize import canonical_json, checksums_text, sha256_bytes
from peanottsmor.normalization.silver_io import SILVER_OBSERVATIONS, silver_parquet_bytes


INVENTORY_ID = "bddk.monthly.0123456789abcdef"
SERIES_ID = f"{INVENTORY_ID}.sektor.toplam"
SCOPE_ID = "bddk_monthly_scope_fixture"
PLAN_ID = "bddk_monthly_fixture"


def _fixture(root: Path) -> Path:
    classification = root / "data" / "catalog" / "bddk_source_classification.csv"
    classification.parent.mkdir(parents=True)
    classification.write_text("inventory_id,review_status\nfixture,reviewed\n", encoding="utf-8")
    classification_sha = hashlib.sha256(classification.read_bytes()).hexdigest()

    run_dir = root / "data" / "manifests" / "bddk_monthly_backfill" / PLAN_ID
    run_dir.mkdir(parents=True)
    item = {
        "inventory_id": INVENTORY_ID,
        "table_name": "Bilanço",
        "item_name": "Toplam Krediler",
        "item_codes": ["123"],
        "unit": "TRY_million",
        "measure_type": "stock",
        "cumulation": "none",
        "reset_frequency": "none",
        "requires_prior_period": False,
        "source_url": "https://www.bddk.org.tr/example",
        "classification_revision": "fixture.1",
        "parties": [["10001", "Sektör"]],
    }
    plan = {
        "plan_id": PLAN_ID,
        "scope_id": SCOPE_ID,
        "classification_sha256": classification_sha,
        "fetch_start": "2020-12",
        "output_start": "2021-01",
        "output_end": "2026-06",
        "items": [item],
    }
    run = {
        "plan_id": PLAN_ID,
        "scope_id": SCOPE_ID,
        "classification_sha256": classification_sha,
        "items": [
            {
                "inventory_id": INVENTORY_ID,
                "status": "ready",
                "silver_series_ids": [SERIES_ID],
            }
        ],
    }
    (run_dir / "plan.json").write_bytes(canonical_json(plan))
    (run_dir / "run.json").write_bytes(canonical_json(run))

    directory = (
        root
        / "data"
        / "normalized"
        / "bddk"
        / "monthly_backfill"
        / SCOPE_ID
        / "0123456789abcdef"
        / "sektor"
        / "toplam"
    )
    directory.mkdir(parents=True)
    observations = [
        Observation(
            series_id=SERIES_ID,
            source="bddk",
            period_start="2021-01-01",
            period_end="2021-01-31",
            frequency=Frequency.MONTHLY,
            value=10.0,
            unit="TRY_million",
            snapshot_id="bronze:fixture",
            source_ref="fixture",
            quality_status=QualityStatus.OK,
        )
    ]
    parquet = silver_parquet_bytes(observations)
    quality = canonical_json(
        {
            "status": "pass",
            "expected_start": "2021-01",
            "expected_end": "2026-06",
        }
    )
    manifest = canonical_json(
        {
            "series_id": SERIES_ID,
            "party": {"code": "10001", "label": "Sektör"},
            "source_value_column": "Toplam",
            "outputs": {
                SILVER_OBSERVATIONS: {"sha256": sha256_bytes(parquet), "row_count": 1},
                "quality.json": {"sha256": sha256_bytes(quality)},
            },
        }
    )
    checked = {SILVER_OBSERVATIONS: parquet, "quality.json": quality}
    (directory / SILVER_OBSERVATIONS).write_bytes(parquet)
    (directory / "quality.json").write_bytes(quality)
    (directory / "normalization_manifest.json").write_bytes(manifest)
    (directory / "CHECKSUMS.sha256").write_bytes(
        checksums_text(directory, checked, root)
    )
    return run_dir / "run.json"


def test_publish_plan_reconstructs_registration_without_fetching(tmp_path: Path) -> None:
    run_path = _fixture(tmp_path)

    plan = build_catalog_publish_plan(
        tmp_path, run_path=run_path, inventory_ids={INVENTORY_ID}
    )

    assert plan.inventory_ids == (INVENTORY_ID,)
    assert len(plan.registrations) == 1
    registration = plan.registrations[0]
    assert registration.series_id == SERIES_ID
    assert registration.series_name == "Bilanço - Toplam Krediler - Sektör - Toplam"
    assert registration.aliases == (
        "Toplam Krediler Sektör Toplam",
        "Bilanço Toplam Krediler Sektör Toplam",
    )
    assert registration.observations_relative_path.endswith("observations.parquet")


def test_publish_plan_rejects_classification_drift(tmp_path: Path) -> None:
    run_path = _fixture(tmp_path)
    classification = tmp_path / "data" / "catalog" / "bddk_source_classification.csv"
    classification.write_text("changed\n", encoding="utf-8")

    with pytest.raises(CatalogPublishError, match="değişmiş"):
        build_catalog_publish_plan(tmp_path, run_path=run_path)


def test_apply_requires_explicit_inventory_id(tmp_path: Path) -> None:
    run_path = _fixture(tmp_path)

    with pytest.raises(SystemExit) as exc:
        main(["--repo-root", str(tmp_path), "--run", str(run_path), "--apply"])

    assert exc.value.code == 2
