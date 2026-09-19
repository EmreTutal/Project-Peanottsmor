"""Q13 recipe: provincial credit/deposit balance for one FinTurk quarter."""

from __future__ import annotations

import hashlib
import unicodedata
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from ...catalog import load_catalog
from ...contracts import ExecutionStatus, RecipePayload, ScriptRef, ScriptResult
from ...lakehouse import LakehouseError, build_panel_table, column_name
from ...scripts.spec import ExecutionContext, ScriptExecutionError


SCRIPT_REF = ScriptRef(script_id="analyze_province_credit_deposit", version="1.0.0")
TOTAL_CREDIT = "finturk.credits.total_cash"
TOTAL_DEPOSIT = "finturk.deposits.total"
OPTIONAL_CASH = "finturk.credits.cash"
OPTIONAL_NPL = "finturk.credits.npl"
BASE_SERIES = (TOTAL_CREDIT, TOTAL_DEPOSIT)
OPTIONAL_SERIES = (OPTIONAL_CASH, OPTIONAL_NPL)
EXPECTED_PROVINCES = 81
TOP_BOTTOM_SIZE = 10


class ProvinceCreditDepositParams(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    year: int = Field(ge=1900, le=2100)
    quarter: int = Field(ge=1, le=4)


def _normalise(value: str) -> str:
    folded = unicodedata.normalize("NFKD", value.casefold())
    return "".join(ch for ch in folded if not unicodedata.combining(ch)).replace("ı", "i")


def _is_reserved(entity: str, aggregate_entities: set[str]) -> bool:
    return entity in aggregate_entities or _normalise(entity) in {"yurt disi", "toplam"}


def _decimal(row: dict[str, object], series_id: str) -> Decimal | None:
    value = row.get(column_name(series_id))
    return None if value is None else Decimal(str(value))


def _digest(snapshot_ids: tuple[str, ...]) -> str:
    return hashlib.sha256("|".join(sorted(snapshot_ids)).encode("utf-8")).hexdigest()


def _rank_desc(value: Decimal, values: list[Decimal]) -> int:
    return 1 + sum(other > value for other in values)


def analyze_province_credit_deposit(
    params: BaseModel, context: ExecutionContext
) -> RecipePayload:
    if not isinstance(params, ProvinceCreditDepositParams):
        raise TypeError("ProvinceCreditDepositParams is required")

    month = params.quarter * 3
    period = f"{params.year:04d}-{month:02d}"
    catalog = load_catalog(context.repo_root)
    base = build_panel_table(
        BASE_SERIES,
        catalog=catalog,
        repo_root=context.repo_root,
        start_period=period,
        end_period=period,
    )

    optional = None
    optional_status = "unavailable"
    optional_reason = "optional_series_unavailable"
    try:
        optional = build_panel_table(
            OPTIONAL_SERIES,
            catalog=catalog,
            repo_root=context.repo_root,
            start_period=period,
            end_period=period,
        )
        optional_status = "available"
        optional_reason = ""
    except LakehouseError as exc:
        optional_reason = exc.error_code

    aggregate_entities = set(base.aggregate_entities)
    base_rows = {
        str(row[base.entity_column]): row
        for row in base.rows
        if str(row[base.period_column]) == period
    }
    optional_rows = (
        {
            str(row[optional.entity_column]): row
            for row in optional.rows
            if str(row[optional.period_column]) == period
        }
        if optional is not None
        else {}
    )

    valid: list[tuple[str, Decimal, Decimal, Decimal]] = []
    excluded: list[dict[str, str]] = []
    aggregate_context: list[tuple[str, Decimal, Decimal, Decimal]] = []
    decomposition: list[dict[str, object]] = []
    decomposition_mismatches = 0

    for entity, row in sorted(base_rows.items()):
        credit = _decimal(row, TOTAL_CREDIT)
        deposit = _decimal(row, TOTAL_DEPOSIT)
        reserved = _is_reserved(entity, aggregate_entities)
        if credit is None or deposit is None:
            excluded.append({"entity": entity, "reason": "missing_credit_or_deposit"})
            continue
        if deposit <= 0:
            excluded.append({"entity": entity, "reason": "nonpositive_deposit"})
            continue
        ratio = credit / deposit * Decimal("100")
        if reserved:
            aggregate_context.append((entity, credit, deposit, ratio))
        else:
            valid.append((entity, credit, deposit, ratio))

        detail = optional_rows.get(entity)
        if detail is not None:
            cash = _decimal(detail, OPTIONAL_CASH)
            npl = _decimal(detail, OPTIONAL_NPL)
            if cash is not None and npl is not None and cash + npl == credit:
                decomposition.append(
                    {
                        "entity": entity,
                        "cash_credit_try_thousand": str(cash),
                        "npl_try_thousand": str(npl),
                        "total_cash_credit_try_thousand": str(credit),
                        "status": "reconciled",
                    }
                )
            else:
                decomposition_mismatches += 1

    if optional is not None and decomposition_mismatches:
        optional_status = "suppressed_mismatch"
        optional_reason = "cash_plus_npl_not_equal_total_cash"
        decomposition = []

    valid_values = [item[3] for item in valid]
    if not valid_values:
        raise ScriptExecutionError(
            "data_precondition_failed", "Pozitif mevduatı olan geçerli il satırı bulunamadı"
        )

    descending = sorted(valid_values, reverse=True)
    ascending = sorted(valid_values)
    top_threshold = descending[min(TOP_BOTTOM_SIZE, len(descending)) - 1]
    bottom_threshold = ascending[min(TOP_BOTTOM_SIZE, len(ascending)) - 1]

    selected: list[dict[str, object]] = []
    raw_selected: list[dict[str, str]] = []
    for entity, credit, deposit, ratio in sorted(valid, key=lambda item: (-item[3], item[0])):
        in_top = ratio >= top_threshold
        in_bottom = ratio <= bottom_threshold
        if not (in_top or in_bottom):
            continue
        group = "highest_and_lowest" if in_top and in_bottom else "highest" if in_top else "lowest"
        selected.append(
            {
                "month_start": f"{period}-01",
                "period_label": f"{params.year:04d}-Q{params.quarter}",
                "entity": entity,
                "row_type": "province",
                "ratio_group": group,
                "ratio_rank_desc": _rank_desc(ratio, valid_values),
                "total_credit_try_million": float(credit / Decimal("1000")),
                "total_deposit_try_million": float(deposit / Decimal("1000")),
                "credit_deposit_ratio_percent": float(
                    ratio.quantize(Decimal("0.000001"))
                ),
            }
        )
        raw_selected.append(
            {
                "entity": entity,
                "total_credit_try_thousand": str(credit),
                "total_deposit_try_thousand": str(deposit),
                "ratio_percent_unrounded": str(ratio),
            }
        )

    for entity, credit, deposit, ratio in sorted(aggregate_context):
        selected.append(
            {
                "month_start": f"{period}-01",
                "period_label": f"{params.year:04d}-Q{params.quarter}",
                "entity": entity,
                "row_type": "aggregate_context",
                "ratio_group": "aggregate_context",
                "ratio_rank_desc": None,
                "total_credit_try_million": float(credit / Decimal("1000")),
                "total_deposit_try_million": float(deposit / Decimal("1000")),
                "credit_deposit_ratio_percent": float(
                    ratio.quantize(Decimal("0.000001"))
                ),
            }
        )
        raw_selected.append(
            {
                "entity": entity,
                "total_credit_try_thousand": str(credit),
                "total_deposit_try_thousand": str(deposit),
                "ratio_percent_unrounded": str(ratio),
            }
        )

    coverage_status = (
        "complete"
        if len(valid) == EXPECTED_PROVINCES and not excluded
        else "partial_result"
    )
    used_snapshots = tuple(
        sorted(set(base.snapshot_ids) | (set(optional.snapshot_ids) if optional else set()))
    )
    used_series = [*BASE_SERIES, *(OPTIONAL_SERIES if optional_status == "available" else ())]
    evidence_id = "q13-province-credit-deposit-v1"
    return RecipePayload(
        result=ScriptResult(
            status=ExecutionStatus.OK,
            script_ref=SCRIPT_REF,
            summary={
                "year": params.year,
                "quarter": params.quarter,
                "period": period,
                "coverage_status": coverage_status,
                "expected_province_count": EXPECTED_PROVINCES,
                "valid_province_count": len(valid),
                "excluded_entity_count": len(excluded),
                "top_row_count": sum(row["ratio_group"] in {"highest", "highest_and_lowest"} for row in selected),
                "bottom_row_count": sum(row["ratio_group"] in {"lowest", "highest_and_lowest"} for row in selected),
                "aggregate_context_count": len(aggregate_context),
                "optional_decomposition_status": optional_status,
            },
            evidence_ids=[evidence_id],
            sources=["https://www.bddk.org.tr/BultenFinturk/tr/Home/VeriGetir"],
            warnings_tr=[
                "Harita, güvenilir il-geometri eşlemesi bulunmadığı için yayımlanmadı.",
                "Eksik veya pozitif olmayan mevduat değerleri sıfırla doldurulmaz.",
            ],
        ),
        answer_tr="Q13 sonucu bağımsız doğrulamayı bekliyor.",
        table_rows=selected,
        evidence={
            "evidence_id": evidence_id,
            "dataset_sha256": _digest(used_snapshots),
            "snapshot_ids": list(used_snapshots),
            "series_ids": used_series,
            "period": {"year": params.year, "quarter": params.quarter, "month": period},
            "coverage": {
                "status": coverage_status,
                "expected_province_count": EXPECTED_PROVINCES,
                "valid_province_count": len(valid),
                "excluded_entities": excluded,
                "aggregate_entities": sorted(entity for entity, *_ in aggregate_context),
            },
            "units": {
                "source": {"currency": "TRY", "scale": "thousand"},
                "display": {"currency": "TRY", "scale": "million"},
                "ratio": "percent",
                "fx_conversion": False,
            },
            "rules": {
                "numerator": TOTAL_CREDIT,
                "denominator": TOTAL_DEPOSIT,
                "ratio": "total_credit / total_deposit * 100",
                "ranking_precision": "unrounded_decimal",
                "boundary_ties": "include_all_exact_ties",
                "aggregate_policy": "exclude_from_province_ranking_keep_as_context",
                "missing_denominator": "exclude_no_imputation",
            },
            "source_scale_rows": raw_selected,
            "optional_decomposition": {
                "status": optional_status,
                "reason": optional_reason,
                "rows": decomposition,
            },
            "map": {
                "status": "limitation",
                "code": "map_limitation",
                "reason_tr": "Depoda doğrulanmış il-geometri kimlik eşlemesi bulunmuyor.",
                "fallback_used": False,
            },
            "research_hypotheses": [
                {
                    "status": "untested",
                    "hypothesis_tr": "Kredi-mevduat oranı, bölgesel fonlama ve kredi talebi yapısıyla birlikte değişebilir.",
                    "required_data": ["banka fonlama akımları", "sektörel kredi talebi", "gelir ve nüfus"],
                    "test": "Önceden belirlenmiş panel modelinde zaman ve il etkilerini kontrol et.",
                },
                {
                    "status": "untested",
                    "hypothesis_tr": "Mevduat tabanı ve ekonomik faaliyet bileşimi oran farklılıklarıyla ilişkili olabilir.",
                    "required_data": ["mevduat sahipliği", "sektörel üretim", "şube ağı"],
                    "test": "Alternatif payda ve gecikmelerle sağlamlık analizi yap.",
                },
            ],
        },
    )

