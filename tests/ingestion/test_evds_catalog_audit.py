from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest

from peanottsmor.contracts import Frequency, Observation, QualityStatus
from peanottsmor.ingestion.evds_catalog_audit import build_evds_catalog_audit
from peanottsmor.ingestion.evds_catalog_publish import build_evds_catalog_publish_plan
from peanottsmor.ingestion.evds_semantic_review import build_evds_semantic_review_queue
from peanottsmor.ingestion.evds_semantic_promote import (
    EvdsSemanticPromotionError,
    build_evds_semantic_promotion_plan,
)
from peanottsmor.validation.dataset import file_sha256
from peanottsmor.normalization.materialize import canonical_json, materialize_observations


SERIES = (
    ("TP.A", "A", "percent", 1.0),
    ("TP.B", "B", "", 2.0),
    ("TP.C", "C", "index", None),
    ("TP.D", "D", "", None),
)


def _fixture(root: Path) -> Path:
    inventory = root / "data/catalog/evds_source_inventory.csv"
    inventory.parent.mkdir(parents=True)
    fields = (
        "inventory_id",
        "series_code",
        "series_name",
        "unit",
        "datagroup_code",
        "datagroup_name",
        "native_frequency",
        "catalog_frequency",
        "metadata_link",
    )
    with inventory.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for code, name, unit, _ in SERIES:
            writer.writerow(
                {
                    "inventory_id": f"evds.{code}",
                    "series_code": code,
                    "series_name": name,
                    "unit": unit,
                    "datagroup_code": "bie_fixture",
                    "datagroup_name": "Fixture Group",
                    "native_frequency": "monthly",
                    "catalog_frequency": "monthly",
                    "metadata_link": "https://example.test/metadata",
                }
            )

    directory = root / "data/normalized/evds/backfill/fixture"
    observations = [
        Observation(
            series_id=f"evds.{code}",
            source="evds",
            period_start="2021-01-01",
            period_end="2021-01-31",
            frequency=Frequency.MONTHLY,
            value=value,
            unit=unit,
            snapshot_id="bronze:fixture",
            source_ref=f"fixture:{code}",
            quality_status=QualityStatus.OK if value is not None else QualityStatus.MISSING,
        )
        for code, _name, unit, value in SERIES
    ]
    materialize_observations(
        root,
        directory=directory,
        ingest_id="fixture",
        observations=observations,
        frequency=Frequency.MONTHLY,
        manifest_metadata={
            "source_native_frequency": "monthly",
            "series_ids": [f"evds.{code}" for code, *_ in SERIES],
        },
        extra_quality={
            "series_without_values": ["TP.C", "TP.D"],
            "series_without_unit": ["TP.B", "TP.D"],
        },
    )
    report = root / "data/manifests/evds_backfill/evds_dry_run_fixture/report.json"
    report.parent.mkdir(parents=True)
    report.write_bytes(
        canonical_json(
            {
                "plan_id": "evds_dry_run_fixture",
                "silver_rows": 4,
                "results": [
                    {
                        "request_id": "request_1",
                        "ingest_id": "fixture",
                        "status": "complete",
                        "silver_path": directory.relative_to(root).as_posix(),
                    }
                ],
            }
        )
    )
    return report


def test_audit_classifies_native_candidates_and_metadata_gaps(tmp_path: Path) -> None:
    report = _fixture(tmp_path)

    audit = build_evds_catalog_audit(tmp_path, report_path=report)

    assert audit["status"] == "pass"
    assert audit["counts"] == {
        "requests": 1,
        "series_references": 4,
        "unique_series": 4,
        "silver_rows": 4,
        "native_candidates": 1,
        "unit_missing_with_values": 1,
        "series_without_values": 2,
        "datagroups": 1,
    }
    assert audit["categories"] == {
        "native_candidate": ["evds.TP.A"],
        "unit_missing_with_values": ["evds.TP.B"],
        "no_values_with_unit": ["evds.TP.C"],
        "no_values_and_unit_missing": ["evds.TP.D"],
    }


def test_audit_fails_closed_when_silver_bytes_change(tmp_path: Path) -> None:
    report = _fixture(tmp_path)
    observations = tmp_path / "data/normalized/evds/backfill/fixture/observations.parquet"
    observations.write_bytes(observations.read_bytes() + b"tampered")

    audit = build_evds_catalog_audit(tmp_path, report_path=report)

    assert audit["status"] == "fail"
    assert any("checksum uyuşmuyor" in item for item in audit["issues"]["integrity_errors"])


def test_publish_plan_exposes_only_audited_candidates_as_native_only(
    tmp_path: Path,
) -> None:
    report = _fixture(tmp_path)
    audit = build_evds_catalog_audit(tmp_path, report_path=report)
    audit_path = tmp_path / "audit.json"
    audit_path.write_bytes(canonical_json(audit))

    plan = build_evds_catalog_publish_plan(tmp_path, audit_path=audit_path)

    assert [item.series_id for item in plan.registrations] == ["evds.TP.A"]
    registration = plan.registrations[0]
    assert registration.status.value == "native_only"
    assert registration.measure_type.value == "unknown"
    assert registration.row_filter_column == "series_id"
    assert registration.row_filter_value == "evds.TP.A"
    assert registration.dataset_id == "evds.backfill.fixture"


def test_semantic_review_queue_groups_candidates_without_promoting_them(
    tmp_path: Path,
) -> None:
    report = _fixture(tmp_path)
    audit = build_evds_catalog_audit(tmp_path, report_path=report)
    audit_path = tmp_path / "audit.json"
    audit_path.write_bytes(canonical_json(audit))

    queue = build_evds_semantic_review_queue(tmp_path, audit_path=audit_path)

    assert queue["status"] == "pending_review"
    assert queue["counts"] == {
        "series": 1,
        "cohorts": 1,
        "decided_cohorts": 0,
        "promotable_series": 0,
    }
    cohort = queue["cohorts"][0]
    assert cohort["decision"] == "pending"
    assert cohort["selector"]["datagroup_code"] == "bie_fixture"
    assert cohort["sample_series"][0]["series_id"] == "evds.TP.A"


def test_approved_cohort_decision_expands_to_exact_series_revisions(
    tmp_path: Path,
) -> None:
    report = _fixture(tmp_path)
    audit = build_evds_catalog_audit(tmp_path, report_path=report)
    audit_path = tmp_path / "audit.json"
    audit_path.write_bytes(canonical_json(audit))
    queue = build_evds_semantic_review_queue(tmp_path, audit_path=audit_path)
    queue_path = tmp_path / "queue.json"
    queue_path.write_bytes(canonical_json(queue))
    cohort_id = queue["cohorts"][0]["cohort_id"]
    decisions_path = tmp_path / "decisions.json"
    decisions_path.write_bytes(
        canonical_json(
            {
                "schema_version": "1.0",
                "queue_sha256": file_sha256(queue_path),
                "decisions": [
                    {
                        "cohort_id": cohort_id,
                        "decision": "approved",
                        "measure_type": "rate",
                        "aggregation_rule": "mean",
                        "reviewer": "fixture-reviewer",
                        "evidence_url": "https://example.test/metadata",
                        "rationale": "Fixture rate cohort",
                    }
                ],
            }
        )
    )

    plan = build_evds_semantic_promotion_plan(
        tmp_path, queue_path=queue_path, decisions_path=decisions_path
    )

    assert plan.approved_cohorts == 1
    assert set(plan.revisions) == {"evds.TP.A"}
    assert plan.revisions["evds.TP.A"].measure_type.value == "rate"


def test_mixed_cohort_requires_exact_series_partition_and_keeps_unit(
    tmp_path: Path,
) -> None:
    report = _fixture(tmp_path)
    audit = build_evds_catalog_audit(tmp_path, report_path=report)
    audit_path = tmp_path / "audit.json"
    audit_path.write_bytes(canonical_json(audit))
    queue_path = tmp_path / "queue.json"
    queue_path.write_bytes(
        canonical_json(build_evds_semantic_review_queue(tmp_path, audit_path=audit_path))
    )
    cohort_id = json.loads(queue_path.read_text(encoding="utf-8"))["cohorts"][0]["cohort_id"]
    decisions_path = tmp_path / "decisions.json"
    decision = {
        "schema_version": "1.0",
        "queue_sha256": file_sha256(queue_path),
        "decisions": [{
            "cohort_id": cohort_id,
            "decision": "approved",
            "reviewer": "fixture-reviewer",
            "evidence_url": "https://example.test/metadata",
            "rationale": "Mixed source unit reviewed by series",
            "series_groups": [{
                "series_ids": ["evds.TP.A"],
                "measure_type": "stock",
                "aggregation_rule": "last_observation",
                "unit": "Adet",
                "rationale": "Respondent count",
            }],
        }],
    }
    decisions_path.write_bytes(canonical_json(decision))
    plan = build_evds_semantic_promotion_plan(
        tmp_path, queue_path=queue_path, decisions_path=decisions_path
    )
    assert plan.revisions["evds.TP.A"].unit == "Adet"

    decision["decisions"][0]["series_groups"][0]["series_ids"] = ["evds.TP.MISSING"]
    decisions_path.write_bytes(canonical_json(decision))
    with pytest.raises(EvdsSemanticPromotionError, match="tam ve benzersiz"):
        build_evds_semantic_promotion_plan(
            tmp_path, queue_path=queue_path, decisions_path=decisions_path
        )
