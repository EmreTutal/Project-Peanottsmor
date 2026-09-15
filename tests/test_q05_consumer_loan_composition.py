from __future__ import annotations

from pathlib import Path

from peanottsmor.analytics.recipes import (
    ConsumerLoanCompositionParams,
    analyze_consumer_loan_composition,
)
from peanottsmor.analytics.recipes.consumer_loan_composition import SCRIPT_REF
from peanottsmor.evidence import add_required_caveats, render_verified_payload
from peanottsmor.orchestration.engine import PLAN_TEMPLATES
from peanottsmor.scripts.spec import ExecutionContext, ScriptExecutionError
from peanottsmor.verification import verify_recipe_payload


ROOT = Path(__file__).resolve().parents[1]
ARGUMENTS = {"start_year": 2021, "end_year": 2025}


def _payload():
    return analyze_consumer_loan_composition(
        ConsumerLoanCompositionParams(**ARGUMENTS),
        ExecutionContext(repo_root=ROOT),
    )


def _report(payload):
    template = PLAN_TEMPLATES[SCRIPT_REF.script_id]
    return verify_recipe_payload(
        run_id="run_q05",
        script_ref=SCRIPT_REF,
        arguments=ARGUMENTS,
        payload=payload,
        verifier_ids=template.verifier_ids,
        requirement_ids=template.satisfies_requirement_ids,
    )


def _row(payload, year: int, component: str):
    return next(
        row
        for row in payload.table_rows
        if row["year"] == year and row["component_id"] == component
    )


def test_q05_matches_year_end_golden_values_and_keeps_first_yoy_missing() -> None:
    payload = _payload()
    assert payload.result.summary["year_count"] == 5
    assert payload.result.summary["row_count"] == 15
    assert payload.result.summary["ranking_change_count"] == 0
    assert payload.result.summary["reconciliation_month_count"] == 49
    assert payload.result.summary["reconciliation_max_abs_diff_try_million"] <= 1.0

    first = _row(payload, 2021, "housing")
    assert first["consumer_loans_total_try_million"] == 776_748.0
    assert first["share_percent"] == 38.4804
    assert first["nominal_yoy_percent"] is None
    assert first["real_yoy_percent"] is None
    assert first["share_rank"] == 2
    assert first["rank_change"] is None

    last = _row(payload, 2025, "personal")
    assert last["consumer_loans_total_try_million"] == 2_939_960.0
    assert last["share_percent"] == 75.1352
    assert last["nominal_yoy_percent"] == 53.9769
    assert last["real_yoy_percent"] == 17.6272
    assert last["share_rank"] == 1
    assert last["rank_change"] == 0


def test_q05_independent_verification_and_closed_renderer_pass() -> None:
    payload = add_required_caveats(_payload())
    report = _report(payload)
    assert report.safe_to_synthesize, report.blocking_failure_codes
    rendered = render_verified_payload(payload, report)
    assert "2021–2025" in rendered.answer_tr
    assert "15 bileşen satırı" in rendered.answer_tr
    assert "0 kez değişti" in rendered.answer_tr
    assert "en fazla 1 milyon TL" in rendered.answer_tr
    assert any("ay sonu stokudur" in warning for warning in rendered.result.warnings_tr)
    assert any("2025=100" in warning for warning in rendered.result.warnings_tr)


def test_q05_wrong_share_or_real_change_is_blocked() -> None:
    payload = add_required_caveats(_payload())
    rows = [dict(row) for row in payload.table_rows]
    rows[4]["share_percent"] = float(rows[4]["share_percent"]) + 1
    corrupted = payload.model_copy(update={"table_rows": rows})
    report = _report(corrupted)
    assert not report.safe_to_synthesize
    assert "consumer_loan_arithmetic_mismatch" in report.blocking_failure_codes

    rows = [dict(row) for row in payload.table_rows]
    rows[-1]["real_yoy_percent"] = float(rows[-1]["real_yoy_percent"]) + 1
    corrupted = payload.model_copy(update={"table_rows": rows})
    report = _report(corrupted)
    assert not report.safe_to_synthesize
    assert "consumer_loan_arithmetic_mismatch" in report.blocking_failure_codes


def test_q05_wrong_denominator_or_card_scope_is_blocked() -> None:
    payload = add_required_caveats(_payload())
    rows = [dict(row) for row in payload.table_rows]
    rows[0]["direct_total_try_million"] = float(rows[0]["direct_total_try_million"]) + 10
    report = _report(payload.model_copy(update={"table_rows": rows}))
    assert not report.safe_to_synthesize
    assert "consumer_loan_reconciliation_unreadable" in report.blocking_failure_codes

    semantics = {**payload.evidence["semantics"], "individual_credit_cards_included": True}
    evidence = {**payload.evidence, "semantics": semantics}
    report = _report(payload.model_copy(update={"evidence": evidence}))
    assert not report.safe_to_synthesize
    assert "consumer_loan_semantics_mismatch" in report.blocking_failure_codes


def test_q05_refuses_a_reversed_year_range() -> None:
    try:
        analyze_consumer_loan_composition(
            ConsumerLoanCompositionParams(start_year=2025, end_year=2021),
            ExecutionContext(repo_root=ROOT),
        )
    except ScriptExecutionError as exc:
        assert exc.error_code == "arguments_invalid"
    else:
        raise AssertionError("Q05 ters yıl aralığını kabul etti")
