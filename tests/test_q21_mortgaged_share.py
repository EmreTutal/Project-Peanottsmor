from __future__ import annotations

from pathlib import Path

from peanottsmor.analytics.recipes import (
    DeflateHousingCreditParams,
    HousingCreditRateParams,
    MortgagedSalesShareParams,
    analyze_housing_credit_rate,
    append_mortgaged_sales_share,
    deflate_housing_credit,
)
from peanottsmor.analytics.recipes.deflate_housing_credit import SCRIPT_REF as Q02_REF
from peanottsmor.analytics.recipes.housing_credit_rate import SCRIPT_REF as Q01_REF
from peanottsmor.analytics.recipes.mortgaged_sales_share import (
    SCRIPT_REF as Q21_REF,
    SHARE_COLUMN,
)
from peanottsmor.contracts import ActiveArtifactRef
from peanottsmor.evidence import add_required_caveats, render_verified_payload
from peanottsmor.scripts.spec import ExecutionContext, ScriptExecutionError
from peanottsmor.verification import verify_recipe_payload


ROOT = Path(__file__).resolve().parents[1]
Q21_VERIFIERS = (
    "mortgage_share.columns_preserved",
    "mortgage_share.row_keys_preserved",
    "mortgage_share.arithmetic",
    "mortgage_share.rate_down_relation",
    "common.evidence_binding",
    "common.series_binding",
)


def _q02_payload():
    q01 = analyze_housing_credit_rate(
        HousingCreditRateParams(start_month="2021-01", end_month="2025-12"),
        ExecutionContext(repo_root=ROOT),
    )
    q02 = deflate_housing_credit(
        DeflateHousingCreditParams(base_month="2024-06"),
        ExecutionContext(
            repo_root=ROOT,
            active_artifact=ActiveArtifactRef(artifact_id="q01", version=1),
            active_rows=tuple(q01.table_rows),
            active_producer=Q01_REF,
        ),
    )
    return q02


def _q21_payload():
    q02 = _q02_payload()
    q21 = append_mortgaged_sales_share(
        MortgagedSalesShareParams(),
        ExecutionContext(
            repo_root=ROOT,
            active_artifact=ActiveArtifactRef(artifact_id="q02", version=2),
            active_rows=tuple(q02.table_rows),
            active_producer=Q02_REF,
        ),
    )
    return q02, q21


def _report(q02, q21):
    return verify_recipe_payload(
        run_id="run_q21",
        script_ref=Q21_REF,
        arguments={},
        payload=add_required_caveats(q21),
        verifier_ids=Q21_VERIFIERS,
        requirement_ids=("R_mortgaged_sales_share_column",),
        parent_rows=tuple(q02.table_rows),
    )


def test_q21_requires_an_active_q02_table() -> None:
    try:
        append_mortgaged_sales_share(
            MortgagedSalesShareParams(),
            ExecutionContext(
                repo_root=ROOT,
                active_artifact=ActiveArtifactRef(artifact_id="q01", version=1),
                active_rows=tuple(),
                active_producer=Q01_REF,
            ),
        )
    except ScriptExecutionError as exc:
        assert exc.error_code == "missing_context"
    else:
        raise AssertionError("Q21 accepted a non-Q02 parent")


def test_q21_preserves_parent_and_matches_golden_direction_counts() -> None:
    q02, q21 = _q21_payload()
    assert q21.result.summary == {
        "month_count": 60,
        "share_column": SHARE_COLUMN,
        "rate_down_month_count": 32,
        "share_increased_month_count": 20,
        "share_decreased_month_count": 12,
        "share_unchanged_month_count": 0,
    }
    assert q21.table_rows[0][SHARE_COLUMN] == 15.2904
    assert q21.table_rows[-1][SHARE_COLUMN] == 11.539
    for parent, produced in zip(q02.table_rows, q21.table_rows, strict=True):
        assert {name: produced[name] for name in parent} == parent
        assert set(produced) == {*parent, SHARE_COLUMN}


def test_q21_independent_verification_and_renderer_pass() -> None:
    q02, q21 = _q21_payload()
    material = add_required_caveats(q21)
    report = _report(q02, q21)
    assert report.safe_to_synthesize
    rendered = render_verified_payload(material, report)
    assert "60 aylik" in rendered.answer_tr
    assert "32 ayin 20 tanesinde" in rendered.answer_tr
    assert any(
        "nedensellik kanıtı değildir" in warning
        for warning in rendered.result.warnings_tr
    )


def test_q21_wrong_ratio_is_blocked() -> None:
    q02, q21 = _q21_payload()
    rows = [dict(row) for row in q21.table_rows]
    rows[7][SHARE_COLUMN] = float(rows[7][SHARE_COLUMN]) + 1
    corrupted = q21.model_copy(update={"table_rows": rows})
    report = _report(q02, corrupted)
    assert not report.safe_to_synthesize
    assert "mortgaged_share_mismatch" in report.blocking_failure_codes


def test_q21_wrong_relation_summary_is_blocked() -> None:
    q02, q21 = _q21_payload()
    summary = {**q21.result.summary, "share_increased_month_count": 21}
    corrupted = q21.model_copy(
        update={"result": q21.result.model_copy(update={"summary": summary})}
    )
    report = _report(q02, corrupted)
    assert not report.safe_to_synthesize
    assert "rate_down_relation_mismatch" in report.blocking_failure_codes
