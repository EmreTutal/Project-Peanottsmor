"""Q01 recipe: monthly housing-credit stock and loan-rate changes."""

from __future__ import annotations

from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from ...contracts import ExecutionStatus, RecipePayload, ScriptRef, ScriptResult
from ...scripts.spec import ExecutionContext
from ...validation import load_housing_dataset, select_period


SCRIPT_REF = ScriptRef(script_id="analyze_housing_credit_rate", version="1.0.0")
NOMINAL_WARNING_TR = (
    "Konut kredisi değerleri nominal TL'dir; enflasyondan arındırılmamıştır."
)


class HousingCreditRateParams(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    start_month: str = Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")
    end_month: str = Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")


def _rounded(value: Decimal, places: str) -> float:
    return float(value.quantize(Decimal(places)))


def analyze_housing_credit_rate(
    params: BaseModel, context: ExecutionContext
) -> RecipePayload:
    if not isinstance(params, HousingCreditRateParams):
        raise TypeError("HousingCreditRateParams is required")
    dataset = load_housing_dataset(
        context.repo_root,
        required_series=("bddk.housing_loans.total", "evds.housing_loan_rate"),
    )
    selected = select_period(dataset, params.start_month, params.end_month)

    output: list[dict[str, str | float | bool | None]] = []
    previous_credit: Decimal | None = None
    previous_rate: Decimal | None = None
    rate_down_count = 0
    exceptions: list[str] = []

    for source_row in selected:
        month = source_row["month_start"][:7]
        credit = Decimal(source_row["housing_loans_total_try_million"])
        rate = Decimal(source_row["housing_loan_rate_percent"])
        if previous_credit is None or previous_rate is None:
            credit_delta = None
            credit_change = None
            rate_delta = None
            rate_decreased = False
            exception = False
        else:
            raw_credit_delta = credit - previous_credit
            raw_rate_delta = rate - previous_rate
            credit_delta = _rounded(raw_credit_delta, "0.01")
            credit_change = _rounded(raw_credit_delta / previous_credit * 100, "0.0001")
            rate_delta = _rounded(raw_rate_delta, "0.01")
            rate_decreased = raw_rate_delta < 0
            exception = rate_decreased and raw_credit_delta <= 0
            if rate_decreased:
                rate_down_count += 1
            if exception:
                exceptions.append(month)

        output.append(
            {
                "month_start": source_row["month_start"],
                "housing_loans_total_try_million": float(credit),
                "housing_loan_rate_percent": float(rate),
                "housing_credit_delta_try_million": credit_delta,
                "housing_credit_change_percent": credit_change,
                "housing_rate_delta_percentage_point": rate_delta,
                "rate_decreased": rate_decreased,
                "rate_down_credit_not_increased": exception,
            }
        )
        previous_credit, previous_rate = credit, rate

    summary: dict[str, object] = {
        "start_month": params.start_month,
        "end_month": params.end_month,
        "month_count": len(output),
        "rate_decreased_month_count": rate_down_count,
        "rate_down_credit_not_increased_month_count": len(exceptions),
        "rate_down_credit_not_increased_months": exceptions,
    }
    answer = (
        f"{params.start_month}–{params.end_month} döneminde {len(output)} ay incelendi. "
        f"Faiz {rate_down_count} ayda düştü; bu ayların {len(exceptions)} tanesinde "
        "konut kredisi stoku artmadı."
    )
    evidence_id = "q01-housing-credit-rate-v1"
    sources = [
        "https://www.bddk.gov.tr/BultenHaftalik/tr/Gelismis",
        "https://evds3.tcmb.gov.tr/tumSeriler/450501/bie_kt100h",
    ]
    return RecipePayload(
        result=ScriptResult(
            status=ExecutionStatus.OK,
            script_ref=SCRIPT_REF,
            summary=summary,
            evidence_ids=[evidence_id],
            sources=sources,
            warnings_tr=[NOMINAL_WARNING_TR],
        ),
        answer_tr=answer,
        table_rows=output,
        evidence={
            "evidence_id": evidence_id,
            "dataset_sha256": dataset.dataset_sha256,
            "series_ids": ["bddk.housing_loans.total", "evds.housing_loan_rate"],
            "period": {"start": params.start_month, "end": params.end_month},
            "semantics": {
                "housing_loans": "monthly end-of-period stock, TRY million, nominal",
                "housing_loan_rate": "monthly mean of weekly flow rates, percent",
            },
            "rules": {
                "rate_decreased": "monthly rate delta < 0",
                "credit_not_increased": "monthly nominal credit-stock delta <= 0",
            },
        },
    )

