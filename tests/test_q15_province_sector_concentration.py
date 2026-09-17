from __future__ import annotations

from copy import deepcopy
from pathlib import Path

from peanottsmor.analytics.recipes import (
    ProvinceSectorConcentrationParams,
    analyze_province_sector_concentration,
)
from peanottsmor.analytics.recipes.province_sector_concentration import SCRIPT_REF
from peanottsmor.evidence import add_required_caveats, render_verified_payload
from peanottsmor.orchestration.engine import PLAN_TEMPLATES
from peanottsmor.scripts.spec import ExecutionContext
from peanottsmor.verification import verify_recipe_payload


ROOT = Path(__file__).resolve().parents[1]
ARGUMENTS = {
    "start_year": 2021,
    "start_quarter": 1,
    "end_year": 2026,
    "end_quarter": 2,
}


def _payload():
    return analyze_province_sector_concentration(
        ProvinceSectorConcentrationParams(**ARGUMENTS),
        ExecutionContext(repo_root=ROOT),
    )


def _report(payload):
    template = PLAN_TEMPLATES[SCRIPT_REF.script_id]
    return verify_recipe_payload(
        run_id="run_q15",
        script_ref=SCRIPT_REF,
        arguments=ARGUMENTS,
        payload=payload,
        verifier_ids=template.verifier_ids,
        requirement_ids=template.satisfies_requirement_ids,
    )


def test_q15_golden_panel_rankings_and_concentration() -> None:
    payload = _payload()
    assert payload.result.summary == {
        "start_period": "2021-Q1",
        "end_period": "2026-Q2",
        "period_count": 22,
        "province_count": 81,
        "tourism_start_top_count": 10,
        "tourism_end_top_count": 10,
        "agriculture_start_top_count": 10,
        "agriculture_end_top_count": 10,
        "tourism_tracked_count": 11,
        "agriculture_tracked_count": 12,
        "start_tourism_hhi": 3026.388627,
        "start_agriculture_hhi": 281.256829,
        "end_tourism_hhi": 2806.988274,
        "end_agriculture_hhi": 264.228919,
        "start_more_concentrated_sector": "tourism",
        "end_more_concentrated_sector": "tourism",
        "broad_exposure_status": "not_testable",
        "map_status": "limitation",
    }
    assert len(payload.table_rows) == 23
    assert payload.table_rows[0] == {
        "month_start": "2021-03-01",
        "end_month": "2026-06",
        "entity": "ANTALYA",
        "sector": "tourism",
        "start_rank_desc": 1,
        "end_rank_desc": 1,
        "rank_change": 0,
        "start_share_percent": 42.621829,
        "end_share_percent": 41.992683,
        "share_change_percentage_points": -0.629146,
        "relative_share_change_percent": -1.476113,
        "start_balance_million_try": 57165.359,
        "end_balance_million_try": 334541.91,
        "in_start_top_group": True,
        "in_end_top_group": True,
    }
    assert payload.evidence["endpoint_groups"]["tourism"]["tracked_union"] == [
        "ANKARA",
        "ANTALYA",
        "AYDIN",
        "BALIKESİR",
        "BURSA",
        "ESKİŞEHİR",
        "MUĞLA",
        "NEVŞEHİR",
        "TRABZON",
        "İSTANBUL",
        "İZMİR",
    ]
    assert payload.evidence["broad_exposure_robustness"]["status"] == "not_testable"
    assert payload.evidence["map"]["status"] == "limitation"


def test_q15_independent_verification_and_renderer_pass() -> None:
    payload = add_required_caveats(_payload())
    report = _report(payload)
    assert report.safe_to_synthesize, report.blocking_failure_codes
    assert {check.verifier_id for check in report.checks} >= {
        "province_sector_concentration.panel_coverage",
        "province_sector_concentration.share_concentration",
        "province_sector_concentration.endpoint_rankings",
        "province_sector_concentration.robustness_claims",
    }
    rendered = render_verified_payload(payload, report)
    assert "2021-Q1–2026-Q2" in rendered.answer_tr
    assert "81 il ve 22 çeyrek" in rendered.answer_tr
    assert "turizm" in rendered.answer_tr
    assert "test edilemedi" in " ".join(rendered.result.warnings_tr)
    assert any("nedensellik" in warning for warning in rendered.result.warnings_tr)


def test_q15_wrong_share_hhi_or_denominator_is_blocked() -> None:
    payload = add_required_caveats(_payload())
    rows = [dict(row) for row in payload.table_rows]
    rows[0]["start_share_percent"] += 1
    report = _report(payload.model_copy(update={"table_rows": rows}))
    assert not report.safe_to_synthesize
    assert "province_sector_concentration_arithmetic_mismatch" in report.blocking_failure_codes

    evidence = deepcopy(payload.evidence)
    evidence["concentration_series"][0]["hhi_0_10000"] = "1"
    report = _report(payload.model_copy(update={"evidence": evidence}))
    assert not report.safe_to_synthesize
    assert "province_sector_concentration_arithmetic_mismatch" in report.blocking_failure_codes

    summary = {**payload.result.summary, "start_tourism_hhi": 1.0}
    changed = payload.model_copy(
        update={"result": payload.result.model_copy(update={"summary": summary})}
    )
    report = _report(changed)
    assert not report.safe_to_synthesize
    assert "province_sector_concentration_arithmetic_mismatch" in report.blocking_failure_codes


def test_q15_wrong_membership_rank_or_trajectory_is_blocked() -> None:
    payload = add_required_caveats(_payload())
    rows = [dict(row) for row in payload.table_rows]
    rows[0]["end_rank_desc"] = 2
    report = _report(payload.model_copy(update={"table_rows": rows}))
    assert not report.safe_to_synthesize
    assert "province_sector_concentration_ranking_mismatch" in report.blocking_failure_codes

    evidence = deepcopy(payload.evidence)
    evidence["endpoint_groups"]["tourism"]["end"] = ["ANTALYA"]
    report = _report(payload.model_copy(update={"evidence": evidence}))
    assert not report.safe_to_synthesize
    assert "province_sector_concentration_ranking_mismatch" in report.blocking_failure_codes

    evidence = deepcopy(payload.evidence)
    evidence["province_share_series"][0]["share_percent"] = "0"
    report = _report(payload.model_copy(update={"evidence": evidence}))
    assert not report.safe_to_synthesize
    assert "province_sector_concentration_ranking_mismatch" in report.blocking_failure_codes


def test_q15_broad_sum_fake_map_or_causal_language_is_blocked() -> None:
    payload = add_required_caveats(_payload())
    evidence = deepcopy(payload.evidence)
    evidence["broad_exposure_robustness"]["silent_sum_used"] = True
    report = _report(payload.model_copy(update={"evidence": evidence}))
    assert not report.safe_to_synthesize
    assert "province_sector_concentration_semantics_mismatch" in report.blocking_failure_codes

    evidence = deepcopy(payload.evidence)
    evidence["map"]["fallback_used"] = True
    report = _report(payload.model_copy(update={"evidence": evidence}))
    assert not report.safe_to_synthesize
    assert "province_sector_concentration_semantics_mismatch" in report.blocking_failure_codes

    warnings = [*payload.result.warnings_tr, "Turizm talebi yoğunlaşmaya neden oldu."]
    changed = payload.model_copy(
        update={"result": payload.result.model_copy(update={"warnings_tr": warnings})}
    )
    report = _report(changed)
    assert not report.safe_to_synthesize
    assert "province_sector_concentration_semantics_mismatch" in report.blocking_failure_codes
