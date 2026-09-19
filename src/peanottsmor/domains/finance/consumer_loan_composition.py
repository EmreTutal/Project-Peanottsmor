"""Q05 recipe: year-end consumer-loan composition and real annual changes."""

from __future__ import annotations

import hashlib
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from ...catalog import load_catalog
from ...contracts import ExecutionStatus, RecipePayload, ScriptRef, ScriptResult
from ...lakehouse import build_series_table, column_name
from ...scripts.spec import ExecutionContext, ScriptExecutionError


SCRIPT_REF = ScriptRef(script_id="analyze_consumer_loan_composition", version="1.0.0")
RECONCILIATION_TOLERANCE = Decimal("1")
DIRECT_TOTAL = "bddk.consumer_loans.month_end"
CPI = "evds.cpi"
COMPONENTS = (
    ("housing", "Konut", "bddk.housing_loans.month_end"),
    ("vehicle", "Taşıt", "bddk.vehicle_loans.month_end"),
    ("personal", "İhtiyaç", "bddk.personal_loans.month_end"),
)
SERIES_IDS = (DIRECT_TOTAL, *(item[2] for item in COMPONENTS), CPI)


class ConsumerLoanCompositionParams(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    start_year: int = Field(ge=1900, le=2100)
    end_year: int = Field(ge=1900, le=2100)


def _decimal(row: dict[str, object], series_id: str, *, period: str) -> Decimal:
    value = row.get(column_name(series_id))
    if value is None:
        raise ScriptExecutionError(
            "data_precondition_failed", f"{series_id} {period} döneminde eksik"
        )
    return Decimal(str(value))


def _rounded(value: Decimal) -> float:
    return float(value.quantize(Decimal("0.0001")))


def _snapshot_digest(snapshot_ids: tuple[str, ...]) -> str:
    material = "|".join(sorted(snapshot_ids)).encode("utf-8")
    return hashlib.sha256(material).hexdigest()


def analyze_consumer_loan_composition(
    params: BaseModel, context: ExecutionContext
) -> RecipePayload:
    if not isinstance(params, ConsumerLoanCompositionParams):
        raise TypeError("ConsumerLoanCompositionParams is required")
    if params.start_year > params.end_year:
        raise ScriptExecutionError(
            "arguments_invalid", "start_year end_year'dan sonra olamaz"
        )

    table = build_series_table(
        SERIES_IDS,
        catalog=load_catalog(context.repo_root),
        repo_root=context.repo_root,
        start_period=f"{params.start_year:04d}-12",
        end_period=f"{params.end_year:04d}-12",
    )
    year_ends = {
        int(str(row["period"])[:4]): row
        for row in table.rows
        if str(row["period"])[5:7] == "12"
    }
    expected_years = list(range(params.start_year, params.end_year + 1))
    if sorted(year_ends) != expected_years:
        raise ScriptExecutionError(
            "data_precondition_failed", "İstenen yıl sonlarından en az biri eksik"
        )

    exact_matches = 0
    maximum_difference = Decimal("0")
    for source in table.rows:
        period = str(source["period"])
        direct = _decimal(source, DIRECT_TOTAL, period=period)
        derived = sum(
            (
                _decimal(source, series_id, period=period)
                for _component_id, _label, series_id in COMPONENTS
            ),
            Decimal("0"),
        )
        difference = derived - direct
        maximum_difference = max(maximum_difference, abs(difference))
        if difference == 0:
            exact_matches += 1
        if abs(difference) > RECONCILIATION_TOLERANCE:
            raise ScriptExecutionError(
                "data_precondition_failed",
                f"{period} bileşen toplamı doğrudan BDDK toplamıyla uzlaşmıyor",
            )

    output: list[dict[str, str | float | int | None]] = []
    previous_values: dict[str, Decimal] = {}
    previous_ranks: dict[str, int] = {}
    previous_cpi: Decimal | None = None
    ranking_change_count = 0

    for year in expected_years:
        source = year_ends[year]
        period = f"{year:04d}-12"
        direct = _decimal(source, DIRECT_TOTAL, period=period)
        cpi = _decimal(source, CPI, period=period)
        if direct <= 0 or cpi <= 0:
            raise ScriptExecutionError(
                "data_precondition_failed", f"{period} toplamı veya TÜFE değeri pozitif değil"
            )
        values = {
            component_id: _decimal(source, series_id, period=period)
            for component_id, _label, series_id in COMPONENTS
        }
        if any(value < 0 for value in values.values()):
            raise ScriptExecutionError(
                "data_precondition_failed", f"{period} bileşen stoklarından biri negatif"
            )
        derived = sum(values.values(), Decimal("0"))
        difference = derived - direct

        ranks = {
            component_id: 1 + len({other for other in values.values() if other > value})
            for component_id, value in values.items()
        }
        if previous_ranks:
            ranking_change_count += sum(
                ranks[component_id] != previous_ranks[component_id]
                for component_id in ranks
            )

        for component_id, label, _series_id in COMPONENTS:
            value = values[component_id]
            nominal_change = real_change = None
            rank_change = None
            if component_id in previous_values and previous_cpi is not None:
                nominal_change = _rounded(
                    (value / previous_values[component_id] - Decimal("1"))
                    * Decimal("100")
                )
                real_change = _rounded(
                    (
                        (value / cpi)
                        / (previous_values[component_id] / previous_cpi)
                        - Decimal("1")
                    )
                    * Decimal("100")
                )
                rank_change = previous_ranks[component_id] - ranks[component_id]
            output.append(
                {
                    "month_start": f"{period}-01",
                    "year": year,
                    "component_id": component_id,
                    "component_tr": label,
                    "stock_try_million": float(value),
                    "consumer_loans_total_try_million": float(derived),
                    "direct_total_try_million": float(direct),
                    "direct_total_difference_try_million": float(difference),
                    "share_percent": _rounded(value / derived * Decimal("100")),
                    "cpi_2025_100": float(cpi),
                    "nominal_yoy_percent": nominal_change,
                    "real_yoy_percent": real_change,
                    "share_rank": ranks[component_id],
                    "rank_change": rank_change,
                }
            )
        previous_values = values
        previous_ranks = ranks
        previous_cpi = cpi

    evidence_id = "q05-consumer-loan-composition-v1"
    return RecipePayload(
        result=ScriptResult(
            status=ExecutionStatus.OK,
            script_ref=SCRIPT_REF,
            summary={
                "start_year": params.start_year,
                "end_year": params.end_year,
                "year_count": len(expected_years),
                "row_count": len(output),
                "ranking_change_count": ranking_change_count,
                "reconciliation_month_count": len(table.rows),
                "reconciliation_exact_match_month_count": exact_matches,
                "reconciliation_max_abs_diff_try_million": float(maximum_difference),
                "cpi_index_base": "2025=100",
            },
            evidence_ids=[evidence_id],
            sources=[
                "https://www.bddk.org.tr/BultenAylik/tr/Home/GelismisRaporGetir",
                "https://evds3.tcmb.gov.tr/",
            ],
            warnings_tr=[
                "İlk yıl için önceki yıl sonu paket dışında olduğundan yıllık değişim kullanılamaz.",
                "Değerler ay sonu stokudur; dönem içi kredi kullandırımını göstermez.",
                "Bireysel kredi kartları tüketici kredileri toplamına dahil edilmemiştir.",
            ],
        ),
        answer_tr="Q05 sonucu bağımsız doğrulamayı bekliyor.",
        table_rows=output,
        evidence={
            "evidence_id": evidence_id,
            "dataset_sha256": _snapshot_digest(table.snapshot_ids),
            "snapshot_ids": list(table.snapshot_ids),
            "series_ids": list(SERIES_IDS),
            "period": {"start": params.start_year, "end": params.end_year},
            "semantics": {
                "loan_values": "BDDK monthly end-of-period stocks, TRY million",
                "cpi": "monthly CPI index, 2025=100",
                "individual_credit_cards_included": False,
            },
            "rules": {
                "operational_denominator": "housing + vehicle + personal",
                "direct_total_control": DIRECT_TOTAL,
                "reconciliation_tolerance_try_million": float(
                    RECONCILIATION_TOLERANCE
                ),
                "nominal_yoy": "stock_t / stock_t_minus_1 - 1",
                "real_yoy": "(stock_t / CPI_t) / (stock_t_minus_1 / CPI_t_minus_1) - 1",
                "missing_first_year": "null when prior December is outside the package",
                "rank_change": "prior_rank - current_rank; positive means moved up",
            },
        },
    )

