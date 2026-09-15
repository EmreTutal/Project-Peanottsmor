from __future__ import annotations

from copy import deepcopy
from pathlib import Path

from peanottsmor.analytics.recipes import (
    ProvinceCreditDepositParams,
    analyze_province_credit_deposit,
)
from peanottsmor.analytics.recipes.province_credit_deposit import SCRIPT_REF
from peanottsmor.evidence import add_required_caveats, render_verified_payload
from peanottsmor.orchestration.engine import PLAN_TEMPLATES
from peanottsmor.scripts.spec import ExecutionContext
from peanottsmor.verification import verify_recipe_payload


ROOT = Path(__file__).resolve().parents[1]
ARGUMENTS = {"year": 2026, "quarter": 2}


def _payload():
    return analyze_province_credit_deposit(
        ProvinceCreditDepositParams(**ARGUMENTS),
        ExecutionContext(repo_root=ROOT),
    )


def _report(payload):
    template = PLAN_TEMPLATES[SCRIPT_REF.script_id]
    return verify_recipe_payload(
        run_id="run_q13",
        script_ref=SCRIPT_REF,
        arguments=ARGUMENTS,
        payload=payload,
        verifier_ids=template.verifier_ids,
        requirement_ids=template.satisfies_requirement_ids,
    )


def test_q13_golden_values_coverage_units_and_aggregate_context() -> None:
    payload = _payload()
    assert payload.result.summary == {
        "year": 2026,
        "quarter": 2,
        "period": "2026-06",
        "coverage_status": "complete",
        "expected_province_count": 81,
        "valid_province_count": 81,
        "excluded_entity_count": 0,
        "top_row_count": 10,
        "bottom_row_count": 10,
        "aggregate_context_count": 1,
        "optional_decomposition_status": "available",
    }
    assert len(payload.table_rows) == 21
    assert payload.table_rows[0] == {
        "month_start": "2026-06-01",
        "period_label": "2026-Q2",
        "entity": "GAZİANTEP",
        "row_type": "province",
        "ratio_group": "highest",
        "ratio_rank_desc": 1,
        "total_credit_try_million": 845_449.468,
        "total_deposit_try_million": 292_162.321,
        "credit_deposit_ratio_percent": 289.376626,
    }
    aggregate = payload.table_rows[-1]
    assert aggregate["entity"] == "YURT DIŞI"
    assert aggregate["row_type"] == "aggregate_context"
    assert aggregate["ratio_rank_desc"] is None
    assert payload.evidence["units"]["source"]["scale"] == "thousand"
    assert payload.evidence["units"]["display"]["scale"] == "million"
    assert len(payload.evidence["optional_decomposition"]["rows"]) == 82


def test_q13_independent_verification_and_closed_renderer_pass() -> None:
    payload = add_required_caveats(_payload())
    report = _report(payload)
    assert report.safe_to_synthesize, report.blocking_failure_codes
    assert {check.verifier_id for check in report.checks} >= {
        "province_credit_deposit.panel_shape",
        "province_credit_deposit.arithmetic_units",
        "province_credit_deposit.ranking_ties",
        "province_credit_deposit.map_claim_semantics",
    }
    rendered = render_verified_payload(payload, report)
    assert "2026 yılının 2. çeyreğinde 81 il" in rendered.answer_tr
    assert "en yüksek 10 ve en düşük 10" in rendered.answer_tr
    assert "1 yurt dışı/toplam satırı" in rendered.answer_tr
    assert any("güvenilir il-geometri" in warning for warning in rendered.result.warnings_tr)


def test_q13_wrong_ratio_or_scale_is_blocked() -> None:
    payload = add_required_caveats(_payload())
    rows = [dict(row) for row in payload.table_rows]
    rows[0]["credit_deposit_ratio_percent"] += 1
    report = _report(payload.model_copy(update={"table_rows": rows}))
    assert not report.safe_to_synthesize
    assert "province_arithmetic_units_mismatch" in report.blocking_failure_codes

    evidence = deepcopy(payload.evidence)
    evidence["units"]["source"]["scale"] = "million"
    report = _report(payload.model_copy(update={"evidence": evidence}))
    assert not report.safe_to_synthesize
    assert "province_unit_contract_mismatch" in report.blocking_failure_codes


def test_q13_aggregate_in_ranking_or_missing_boundary_member_is_blocked() -> None:
    payload = add_required_caveats(_payload())
    rows = [dict(row) for row in payload.table_rows]
    rows[-1]["row_type"] = "province"
    rows[-1]["ratio_group"] = "lowest"
    rows[-1]["ratio_rank_desc"] = 82
    report = _report(payload.model_copy(update={"table_rows": rows}))
    assert not report.safe_to_synthesize
    assert set(report.blocking_failure_codes) & {
        "province_panel_key_mismatch",
        "province_ranking_ties_mismatch",
    }

    rows = [dict(row) for row in payload.table_rows]
    del rows[9]
    report = _report(payload.model_copy(update={"table_rows": rows}))
    assert not report.safe_to_synthesize
    assert "province_panel_rows_mismatch" in report.blocking_failure_codes


def test_q13_fake_map_causal_hypothesis_or_wrong_coverage_is_blocked() -> None:
    payload = add_required_caveats(_payload())
    evidence = deepcopy(payload.evidence)
    evidence["map"] = {
        "status": "available",
        "code": "generated_from_centroids",
        "reason_tr": "",
        "fallback_used": True,
    }
    report = _report(payload.model_copy(update={"evidence": evidence}))
    assert not report.safe_to_synthesize
    assert "province_map_claim_semantics_mismatch" in report.blocking_failure_codes

    evidence = deepcopy(payload.evidence)
    evidence["research_hypotheses"][0]["hypothesis_tr"] = (
        "Gaziantep'in oranı yüksek çünkü kredi talebi güçlü."
    )
    report = _report(payload.model_copy(update={"evidence": evidence}))
    assert not report.safe_to_synthesize
    assert "province_map_claim_semantics_mismatch" in report.blocking_failure_codes

    summary = {**payload.result.summary, "coverage_status": "partial_result"}
    evidence = deepcopy(payload.evidence)
    evidence["coverage"]["status"] = "partial_result"
    changed = payload.model_copy(
        update={
            "result": payload.result.model_copy(update={"summary": summary}),
            "evidence": evidence,
        }
    )
    report = _report(changed)
    assert not report.safe_to_synthesize
    assert set(report.blocking_failure_codes) & {
        "province_panel_summary_mismatch",
        "province_map_claim_semantics_mismatch",
    }
