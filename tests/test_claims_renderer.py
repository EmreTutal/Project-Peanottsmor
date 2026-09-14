"""The renderer fixes wrong recipe prose and publishes only certified values."""

from __future__ import annotations

import pytest

from peanottsmor.contracts import (
    AssertionStatus, EvidenceGrade, ExecutionStatus, RecipePayload,
    ScriptRef, ScriptResult, VerificationReport,
)
from peanottsmor.evidence import (
    UnsafeSynthesis, add_required_caveats, enforce_grade_language,
    render_verified_payload,
)
from peanottsmor.orchestration.engine import PLAN_TEMPLATES
from peanottsmor.verification import verify_recipe_payload


Q01 = ScriptRef(script_id="analyze_housing_credit_rate", version="1.0.0")
Q02 = ScriptRef(script_id="deflate_housing_credit", version="1.0.0")
ROWS = [
    {"month_start": "2021-01-01", "housing_loans_total_try_million": 100.0,
     "housing_loan_rate_percent": 20.0},
    {"month_start": "2021-02-01", "housing_loans_total_try_million": 110.0,
     "housing_loan_rate_percent": 19.0},
]
EXPECTED_Q01 = (
    "2021-01–2021-02 döneminde 2 ay incelendi. Faiz 1 ayda düştü; "
    "bu ayların 0 tanesinde konut kredisi stoku artmadı."
)


def _payload() -> RecipePayload:
    return RecipePayload(
        result=ScriptResult(
            status=ExecutionStatus.OK, script_ref=Q01,
            summary={
                "start_month": "2021-01", "end_month": "2021-02", "month_count": 2,
                "rate_decreased_month_count": 1,
                "rate_down_credit_not_increased_month_count": 0,
                "rate_down_credit_not_increased_months": [],
            },
            evidence_ids=["evidence_q01"], sources=["https://www.bddk.gov.tr/"],
            warnings_tr=[],
        ),
        answer_tr="999 ay incelendi; faiz artışa neden oldu.",
        table_rows=[dict(row) for row in ROWS],
        evidence={"evidence_id": "evidence_q01", "dataset_sha256": "a" * 64,
                  "series_ids": ["bddk.housing_loans.total", "evds.housing_loan_rate"]},
    )


def _report(payload: RecipePayload, **options) -> VerificationReport:
    template = PLAN_TEMPLATES[payload.result.script_ref.script_id]
    return verify_recipe_payload(
        run_id="run_1", script_ref=payload.result.script_ref,
        arguments=options.pop("arguments", {"start_month": "2021-01", "end_month": "2021-02"}),
        payload=payload, verifier_ids=options.pop("verifier_ids", template.verifier_ids),
        requirement_ids=template.satisfies_requirement_ids, **options,
    )


def test_wrong_numbers_and_causal_recipe_text_are_replaced() -> None:
    payload = add_required_caveats(_payload())
    rendered = render_verified_payload(payload, _report(payload))
    assert rendered.answer_tr == EXPECTED_Q01
    assert "999" not in rendered.answer_tr
    assert "neden oldu" not in rendered.answer_tr
    assert rendered.table_rows == payload.table_rows
    assert rendered.result.summary == payload.result.summary


def test_missing_recipe_caveat_is_added_and_valid_result_survives() -> None:
    original = _payload()
    prepared = add_required_caveats(original)
    report = _report(prepared)
    assert report.safe_to_synthesize
    rendered = render_verified_payload(prepared, report)
    assert any("nominal TL" in warning and "arındırılmamıştır" in warning
               for warning in rendered.result.warnings_tr)
    assert any("nedensellik kanıtı değildir" in warning
               for warning in rendered.result.warnings_tr)
    assert original.result.warnings_tr == []
    assert "verification" not in original.evidence


def test_claim_is_bound_to_values_requirement_and_evidence() -> None:
    payload = add_required_caveats(_payload())
    report = _report(payload)
    rendered = render_verified_payload(payload, report)
    claim = rendered.evidence["claims"][0]
    values = rendered.evidence["verified_values"]
    assert claim["text_tr"] == rendered.answer_tr
    assert claim["requirement_id"] == "R_housing_credit_rate_table"
    assert claim["grade"] == "descriptive"
    assert claim["evidence_id"] == payload.evidence["evidence_id"]
    assert set(claim["verified_value_ids"]) == {value["value_id"] for value in values}
    assert rendered.evidence["verification"]["subject_sha256"] == report.subject_sha256


@pytest.mark.parametrize("status", [AssertionStatus.FAILED, AssertionStatus.NOT_TESTABLE])
def test_failed_or_untestable_result_cannot_render(status) -> None:
    payload = add_required_caveats(_payload())
    report = VerificationReport(
        report_id="bad", run_id="run_1", attempt_id="attempt_1",
        checks=({"check_id": "bad", "verifier_id": "housing.row_count",
                 "status": status, "severity": "blocking",
                 "failure_code": "row_count_mismatch", "expected_rule": "required"},),
    )
    with pytest.raises(UnsafeSynthesis, match="row_count_mismatch"):
        render_verified_payload(payload, report)


@pytest.mark.parametrize("field", ["summary", "table_rows"])
def test_report_cannot_authorise_a_result_changed_after_verification(field) -> None:
    payload = add_required_caveats(_payload())
    report = _report(payload)
    if field == "summary":
        changed = payload.model_copy(update={"result": payload.result.model_copy(
            update={"summary": {**payload.result.summary, "month_count": 999}}
        )})
    else:
        changed = payload.model_copy(update={"table_rows": payload.table_rows[:1]})
    with pytest.raises(UnsafeSynthesis, match="sonra değişti"):
        render_verified_payload(changed, report)


def test_partial_report_or_missing_verified_values_cannot_render() -> None:
    payload = add_required_caveats(_payload())
    partial = _report(payload, verifier_ids=("housing.row_count",))
    with pytest.raises(UnsafeSynthesis, match="zorunlu kontrol"):
        render_verified_payload(payload, partial)
    report = _report(payload).model_copy(update={"verified_values": ()})
    with pytest.raises(UnsafeSynthesis, match="Doğrulanmış"):
        render_verified_payload(payload, report)


def test_non_successful_recipe_result_cannot_become_a_claim() -> None:
    payload = add_required_caveats(_payload())
    payload = payload.model_copy(update={"result": payload.result.model_copy(
        update={"status": ExecutionStatus.INVALID}
    )})
    with pytest.raises(UnsafeSynthesis, match="Başarılı olmayan"):
        render_verified_payload(payload, _report(payload))


def test_preserved_column_values_are_checked_before_q02_claims() -> None:
    from peanottsmor.verification.base import VerificationInput
    from peanottsmor.verification.deflate import verify_columns_preserved

    output = [{**row, "housing_loans_real_2021_02_try_million": 110.0} for row in ROWS]
    output[0]["housing_loans_total_try_million"] = 999.0
    check = verify_columns_preserved(VerificationInput(
        run_id="run_1", script_ref=Q02, table_rows=tuple(output), parent_rows=tuple(ROWS),
    ))
    assert check.status is AssertionStatus.FAILED
    assert check.failure_code == "parent_column_values_changed"


@pytest.mark.parametrize("grade", list(EvidenceGrade))
@pytest.mark.parametrize("text", [
    "Faiz düşüşü kredi artışına neden oldu.", "Faiz düşüşü artışa yol açtı.",
    "Faiz düşüşü artışa sebep oldu.", "The rate change caused growth.",
    "The rate change led to growth.",
])
def test_no_current_grade_authorises_positive_causal_language(grade, text) -> None:
    with pytest.raises(UnsafeSynthesis):
        enforce_grade_language(text, grade)


def test_causal_warning_cannot_bypass_the_grade_policy() -> None:
    payload = _payload()
    payload = payload.model_copy(update={"result": payload.result.model_copy(
        update={"warnings_tr": ["Faiz düşüşü kredi artışına neden oldu."]}
    )})
    payload = add_required_caveats(payload)
    with pytest.raises(UnsafeSynthesis, match="nedensellik"):
        render_verified_payload(payload, _report(payload))


@pytest.mark.parametrize("defaulted", [False, True])
def test_q02_uses_verified_base_month_and_supplies_index_and_default_caveats(defaulted) -> None:
    real_column = "housing_loans_real_2021_02_try_million"
    payload = RecipePayload(
        result=ScriptResult(
            status=ExecutionStatus.OK, script_ref=Q02,
            summary={"month_count": 2, "base_month": "2021-02", "real_column": real_column,
                     "base_month_defaulted": defaulted, "cpi_index_base": "2025=100"},
            sources=["https://evds3.tcmb.gov.tr/"], evidence_ids=["evidence_q02"],
        ),
        answer_tr="2030-01 fiyatlarıyla 999 ay hesaplandı.",
        table_rows=[{**row, real_column: 110.0} for row in ROWS],
        evidence={"evidence_id": "evidence_q02", "dataset_sha256": "a" * 64,
                  "series_ids": ["evds.cpi"], "index_base": "2025=100"},
    )
    payload = add_required_caveats(payload)
    report = _report(
        payload, arguments={"base_month": None if defaulted else "2021-02"},
        parent_rows=tuple(ROWS), requested_reference_month=None if defaulted else "2021-02",
    )
    rendered = render_verified_payload(payload, report)
    assert "2021-02 fiyatlarıyla" in rendered.answer_tr
    assert "2 aylık satır" in rendered.answer_tr
    assert "999" not in rendered.answer_tr and "2030" not in rendered.answer_tr
    assert any("2025=100" in warning for warning in rendered.result.warnings_tr)
    assert any("son ayı" in warning for warning in rendered.result.warnings_tr) == defaulted


def _with_warning(warning_tr: str) -> RecipePayload:
    payload = _payload()
    result = payload.result.model_copy(
        update={"warnings_tr": [*payload.result.warnings_tr, warning_tr]}
    )
    return add_required_caveats(payload.model_copy(update={"result": result}))


def test_an_operational_warning_without_numbers_survives() -> None:
    payload = _with_warning("Kaynak bülten gecikmeli yayımlandı.")
    rendered = render_verified_payload(payload, _report(payload))
    assert "Kaynak bülten gecikmeli yayımlandı." in rendered.result.warnings_tr


def test_a_warning_whose_numbers_are_verified_survives() -> None:
    # 2021-01 is the verified start month, so the reader can trust it.
    payload = _with_warning("2021-01 ayından itibaren seri yeniden bazlandı.")
    rendered = render_verified_payload(payload, _report(payload))
    assert any("yeniden bazlandı" in w for w in rendered.result.warnings_tr)


def test_a_warning_carrying_an_unverified_number_stops_publication() -> None:
    # Dropping this quietly would hide a data gap from the reader; publishing it
    # would put a number nobody checked back into the answer. Neither is allowed.
    payload = _with_warning("3 ay için veri eksik olduğundan seri kısaltıldı.")
    report = _report(payload)
    with pytest.raises(UnsafeSynthesis) as refused:
        render_verified_payload(payload, report)
    assert "3" in str(refused.value)


def test_rendering_twice_is_idempotent() -> None:
    payload = add_required_caveats(_payload())
    report = _report(payload)
    first = render_verified_payload(payload, report)
    second = render_verified_payload(first, report)
    assert second.model_dump(mode="json") == first.model_dump(mode="json")
