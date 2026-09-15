from __future__ import annotations

from copy import deepcopy
from pathlib import Path

from peanottsmor.analytics.recipes import (
    ProvinceRealPerCapitaGrowthParams,
    analyze_province_real_per_capita_growth,
)
from peanottsmor.analytics.recipes.province_real_per_capita_growth import SCRIPT_REF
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
    return analyze_province_real_per_capita_growth(
        ProvinceRealPerCapitaGrowthParams(**ARGUMENTS),
        ExecutionContext(repo_root=ROOT),
    )


def _report(payload):
    template = PLAN_TEMPLATES[SCRIPT_REF.script_id]
    return verify_recipe_payload(
        run_id="run_q14",
        script_ref=SCRIPT_REF,
        arguments=ARGUMENTS,
        payload=payload,
        verifier_ids=template.verifier_ids,
        requirement_ids=template.satisfies_requirement_ids,
    )


def test_q14_golden_rankings_coverage_and_deflator() -> None:
    payload = _payload()
    assert payload.result.summary == {
        "start_period": "2021-Q1",
        "end_period": "2026-Q2",
        "start_cpi_month": "2021-03",
        "end_cpi_month": "2026-06",
        "coverage_status": "complete",
        "expected_province_count": 81,
        "eligible_province_count": 81,
        "excluded_entity_count": 0,
        "credit_top_count": 10,
        "deposit_top_count": 10,
        "overlap_count": 2,
        "population_robustness_status": "not_testable",
    }
    assert len(payload.table_rows) == 20
    assert payload.table_rows[0] == {
        "month_start": "2021-03-01",
        "end_month": "2026-06",
        "entity": "KİLİS",
        "measure": "credit",
        "rank_desc": 1,
        "start_real_try_per_person": 67_709.300912,
        "end_real_try_per_person": 99_999.723825,
        "real_change_try_per_person": 32_290.422913,
        "cumulative_real_growth_percent": 47.689789,
        "annualized_real_growth_percent": 7.710299,
        "in_both_top_groups": False,
    }
    assert payload.table_rows[10]["entity"] == "ARDAHAN"
    assert payload.table_rows[10]["measure"] == "deposit"
    assert payload.table_rows[10]["cumulative_real_growth_percent"] == 37.727211
    assert payload.evidence["cpi"] == {
        "start_month": "2021-03",
        "start_value": "16.45",
        "end_month": "2026-06",
        "end_value": "129.99",
    }
    assert payload.evidence["top_group_overlap"] == ["ARDAHAN", "KARS"]


def test_q14_independent_verification_and_closed_renderer_pass() -> None:
    payload = add_required_caveats(_payload())
    report = _report(payload)
    assert report.safe_to_synthesize, report.blocking_failure_codes
    assert {check.verifier_id for check in report.checks} >= {
        "province_real_growth.panel_endpoints",
        "province_real_growth.deflation_growth",
        "province_real_growth.ranking_ties",
        "province_real_growth.robustness_claims",
    }
    rendered = render_verified_payload(payload, report)
    assert "2021-Q1–2026-Q2" in rendered.answer_tr
    assert "81 ortak il" in rendered.answer_tr
    assert "ortak 2 il" in rendered.answer_tr
    assert "test edilemedi" in rendered.answer_tr
    assert any("yaşam maliyeti" in warning for warning in rendered.result.warnings_tr)


def test_q14_wrong_deflation_or_cpi_evidence_is_blocked() -> None:
    payload = add_required_caveats(_payload())
    rows = [dict(row) for row in payload.table_rows]
    rows[0]["start_real_try_per_person"] += 1
    report = _report(payload.model_copy(update={"table_rows": rows}))
    assert not report.safe_to_synthesize
    assert "province_real_growth_arithmetic_mismatch" in report.blocking_failure_codes

    evidence = deepcopy(payload.evidence)
    evidence["cpi"]["start_value"] = "16.46"
    report = _report(payload.model_copy(update={"evidence": evidence}))
    assert not report.safe_to_synthesize
    assert "province_real_growth_arithmetic_mismatch" in report.blocking_failure_codes


def test_q14_wrong_membership_rank_or_overlap_is_blocked() -> None:
    payload = add_required_caveats(_payload())
    rows = [dict(row) for row in payload.table_rows]
    rows[0]["rank_desc"] = 2
    report = _report(payload.model_copy(update={"table_rows": rows}))
    assert not report.safe_to_synthesize
    assert "province_real_growth_ranking_mismatch" in report.blocking_failure_codes

    evidence = deepcopy(payload.evidence)
    evidence["top_group_overlap"] = ["ARDAHAN"]
    report = _report(payload.model_copy(update={"evidence": evidence}))
    assert not report.safe_to_synthesize
    assert "province_real_growth_ranking_mismatch" in report.blocking_failure_codes

    rows = [dict(row) for row in payload.table_rows[1:]]
    report = _report(payload.model_copy(update={"table_rows": rows}))
    assert not report.safe_to_synthesize
    assert "province_real_growth_endpoint_mismatch" in report.blocking_failure_codes


def test_q14_projected_population_fake_map_or_causal_warning_is_blocked() -> None:
    payload = add_required_caveats(_payload())
    evidence = deepcopy(payload.evidence)
    evidence["population_robustness"]["projection_or_interpolation_used"] = True
    report = _report(payload.model_copy(update={"evidence": evidence}))
    assert not report.safe_to_synthesize
    assert "province_real_growth_semantics_mismatch" in report.blocking_failure_codes

    evidence = deepcopy(payload.evidence)
    evidence["map"]["fallback_used"] = True
    report = _report(payload.model_copy(update={"evidence": evidence}))
    assert not report.safe_to_synthesize
    assert "province_real_growth_semantics_mismatch" in report.blocking_failure_codes

    warnings = [*payload.result.warnings_tr, "Kilis'in artışına sektör yapısı neden oldu."]
    changed = payload.model_copy(
        update={"result": payload.result.model_copy(update={"warnings_tr": warnings})}
    )
    report = _report(changed)
    assert not report.safe_to_synthesize
    assert "province_real_growth_semantics_mismatch" in report.blocking_failure_codes
