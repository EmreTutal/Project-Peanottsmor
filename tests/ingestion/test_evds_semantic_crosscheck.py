"""The TCMB-metadata rule engine cross-checks reviewed EVDS semantics without overriding them."""

from __future__ import annotations

from pathlib import Path

from peanottsmor.contracts import CatalogStatus, Frequency, MeasureType, SeriesMeta
from peanottsmor.ingestion.evds_semantic_crosscheck import crosscheck_evds_semantics
from peanottsmor.policy.frequency import load_frequency_policy

ROOT = Path(__file__).resolve().parents[2]


def _meta(series_id: str, measure_type: MeasureType, rule: str, unit: str, **extra) -> SeriesMeta:
    return SeriesMeta(
        series_id=series_id,
        source="evds",
        source_series_code=series_id.removeprefix("evds."),
        name_tr=series_id,
        frequency=extra.pop("frequency", Frequency.MONTHLY),
        measure_type=measure_type,
        unit=unit,
        aggregation_rule=rule,
        status=extra.pop("status", CatalogStatus.READY),
        datagroup_code="bie_fixture",
        catalog_revision="fixture",
        **extra,
    )


def _row(series_id: str, measure_type: str, rule: str, unit: str, review_status: str = "reviewed") -> dict[str, str]:
    return {
        "inventory_id": series_id,
        "datagroup_code": "bie_fixture",
        "measure_type": measure_type,
        "cumulation": "none",
        "aggregation_rule": rule,
        "unit": unit,
        "review_status": review_status,
        "semantic_rule_id": "evds.unit_by_aggregation",
    }


def test_only_differences_that_change_a_computation_are_conflicts() -> None:
    catalog = [
        _meta("evds.SAME", MeasureType.RATIO, "mean", "Yüzde"),
        _meta("evds.FLOW", MeasureType.FLOW, "sum", "Bin ABD doları"),
        _meta("evds.UNIT", MeasureType.STOCK, "last_observation", "Adet"),
        _meta("evds.YEARLY", MeasureType.RATIO, "as_is", "Yüzde", frequency=Frequency.YEARLY),
        _meta("evds.PENDING", MeasureType.UNKNOWN, "as_is", "Yüzde", status=CatalogStatus.NATIVE_ONLY),
    ]
    rows = [
        _row("evds.SAME", "rate", "mean", "yüzde"),
        _row("evds.FLOW", "stock", "last_observation", "Bin ABD doları"),
        _row("evds.UNIT", "stock", "last_observation", "Yüzde"),
        _row("evds.YEARLY", "rate", "last_observation", "Yüzde"),
        _row("evds.PENDING", "rate", "mean", "Yüzde"),
    ]

    report = crosscheck_evds_semantics(catalog, rows, load_frequency_policy(ROOT))

    assert report["series_checked"] == 4
    conflicts = {
        series_id: cohort["reasons"]
        for cohort in report["cohorts"]
        for series_id in cohort["series_ids"]
    }
    assert conflicts == {
        "evds.FLOW": ["measure_type", "method"],
        "evds.UNIT": ["unit"],
    }
    assert report["conflict_series"] == 2


def test_rows_the_rule_engine_left_unreviewed_are_not_compared() -> None:
    catalog = [_meta("evds.OPEN", MeasureType.FLOW, "sum", "Adet")]
    rows = [_row("evds.OPEN", "stock", "last_observation", "Yüzde", review_status="needs_review")]

    report = crosscheck_evds_semantics(catalog, rows, load_frequency_policy(ROOT))

    assert report["series_checked"] == 0
    assert report["cohorts"] == []


def test_a_recorded_decision_resolves_its_cohort_and_a_new_conflict_stays_open() -> None:
    catalog = [
        _meta("evds.FLOW", MeasureType.FLOW, "sum", "Bin ABD doları"),
        _meta("evds.UNIT", MeasureType.STOCK, "last_observation", "Adet"),
    ]
    rows = [
        _row("evds.FLOW", "stock", "last_observation", "Bin ABD doları"),
        _row("evds.UNIT", "stock", "last_observation", "Yüzde"),
    ]
    policy = load_frequency_policy(ROOT)
    first = crosscheck_evds_semantics(catalog, rows, policy)
    flow = next(c for c in first["cohorts"] if c["series_ids"] == ["evds.FLOW"])
    decisions = {flow["cohort_id"]: {"decision": "keep_reviewed", "rationale_tr": "ihracat akımdır"}}

    report = crosscheck_evds_semantics(catalog, rows, policy, decisions=decisions)

    by_id = {c["series_ids"][0]: c for c in report["cohorts"]}
    assert by_id["evds.FLOW"]["decision"] == "keep_reviewed"
    assert "decision" not in by_id["evds.UNIT"]
    assert report["unresolved_series"] == 1
