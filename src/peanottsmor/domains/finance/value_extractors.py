"""Finance-domain verified-value extraction for ``RecipeDefinition`` records."""

from __future__ import annotations

from decimal import Decimal
from typing import Any, cast

Extracted = tuple[dict[str, int | float | str | bool], dict[str, str]]


def _summary(data: object) -> dict[str, Any]:
    return cast(Any, data).summary


def _rows(data: object) -> tuple[dict[str, Any], ...]:
    return cast(Any, data).table_rows


def _when(passed: frozenset[str], required: set[str]) -> bool:
    return required <= passed


def housing_credit_rate_values(data: object, passed: frozenset[str]) -> Extracted:
    values: dict[str, int | float | str | bool] = {}
    summary = _summary(data)
    rows = _rows(data)
    if "housing.row_count" in passed:
        values["month_count"] = len(rows)
    if "housing.month_keys" in passed:
        values["start_month"] = str(rows[0]["month_start"])[:7]
        values["end_month"] = str(rows[-1]["month_start"])[:7]
    if "housing.rate_counters" in passed:
        for name in ("rate_decreased_month_count", "rate_down_credit_not_increased_month_count"):
            values[name] = int(summary[name])
    return values, {}


def consumer_loan_values(data: object, passed: frozenset[str]) -> Extracted:
    values: dict[str, int | float | str | bool] = {}
    summary = _summary(data)
    if "consumer_loan.year_end_shape" in passed:
        for name in ("start_year", "end_year", "year_count", "row_count"):
            values[name] = int(summary[name])
    if "consumer_loan.denominator_reconciliation" in passed:
        values["reconciliation_max_abs_diff_try_million"] = float(summary["reconciliation_max_abs_diff_try_million"])
    if "consumer_loan.ranking" in passed:
        values["ranking_change_count"] = int(summary["ranking_change_count"])
    return values, {}


def province_credit_deposit_values(data: object, passed: frozenset[str]) -> Extracted:
    if "province_credit_deposit.panel_shape" not in passed:
        return {}, {}
    summary = _summary(data)
    names = ("year", "quarter", "valid_province_count", "top_row_count", "bottom_row_count", "aggregate_context_count", "coverage_status")
    return {name: str(summary[name]) if name == "coverage_status" else int(summary[name]) for name in names}, {}


def province_real_growth_values(data: object, passed: frozenset[str]) -> Extracted:
    if "province_real_growth.panel_endpoints" not in passed:
        return {}, {}
    summary = _summary(data)
    names = ("start_period", "end_period", "eligible_province_count", "credit_top_count", "deposit_top_count", "overlap_count", "coverage_status", "population_robustness_status")
    return {name: int(summary[name]) if name.endswith("_count") else str(summary[name]) for name in names}, {}


def province_sector_values(data: object, passed: frozenset[str]) -> Extracted:
    summary = _summary(data)
    values: dict[str, int | float | str | bool] = {}
    if "province_sector_concentration.panel_coverage" in passed:
        for name in ("start_period", "end_period", "period_count", "province_count", "tourism_start_top_count", "tourism_end_top_count", "agriculture_start_top_count", "agriculture_end_top_count", "tourism_tracked_count", "agriculture_tracked_count"):
            values[name] = int(summary[name]) if name.endswith("_count") else str(summary[name])
    if "province_sector_concentration.share_concentration" in passed:
        for name in ("start_tourism_hhi", "start_agriculture_hhi", "end_tourism_hhi", "end_agriculture_hhi"):
            values[name] = float(summary[name])
    if "province_sector_concentration.robustness_claims" in passed:
        for name in ("start_more_concentrated_sector", "end_more_concentrated_sector", "broad_exposure_status", "map_status"):
            values[name] = str(summary[name])
    return values, {}


def banking_ratio_values(data: object, passed: frozenset[str]) -> Extracted:
    if "banking_ratio.summary" not in passed:
        return {}, {}
    summary = _summary(data)
    values: dict[str, int | float | str | bool] = {}
    units: dict[str, str] = {}
    for name in ("month_count", "start_month", "end_month", "ratio_column", "ratio_delta_column", "opening_ratio_percent", "closing_ratio_percent", "fastest_increase_periods", "fastest_increase_percentage_point", "fastest_decrease_periods", "fastest_decrease_percentage_point"):
        value = summary[name]
        if name == "month_count": values[name] = int(value); units[name] = "count"
        elif name.endswith("_percent"): values[name] = float(value); units[name] = "percent"
        elif name.endswith("_percentage_point"): values[name] = float(value); units[name] = "percentage_point"
        else: values[name] = str(value); units[name] = "column_id" if name.endswith("_column") else "YYYY-MM"
    if "banking_ratio.npl_decomposition" in passed:
        for name in ("decomposition_period", "decomposition_ratio_change_percentage_point", "decomposition_numerator_contribution_percentage_point", "decomposition_denominator_contribution_percentage_point"):
            values[name] = str(summary[name]) if name == "decomposition_period" else float(summary[name])
            units[name] = "YYYY-MM" if name == "decomposition_period" else "percentage_point"
    return values, units


def deflate_values(data: object, passed: frozenset[str]) -> Extracted:
    values: dict[str, int | float | str | bool] = {}
    summary = _summary(data)
    if "deflate.row_keys_preserved" in passed: values["month_count"] = len(_rows(data))
    if "deflate.base_month_identity" in passed:
        values["base_month"] = str(summary["base_month"]); values["real_column"] = str(summary["real_column"])
    if "deflate.index_base" in passed: values["cpi_index_base"] = str(summary["cpi_index_base"])
    return values, {}


def mortgaged_share_values(data: object, passed: frozenset[str]) -> Extracted:
    values: dict[str, int | float | str | bool] = {}; summary = _summary(data)
    if "mortgage_share.row_keys_preserved" in passed: values["month_count"] = len(_rows(data))
    if "mortgage_share.columns_preserved" in passed: values["share_column"] = str(summary["share_column"])
    if "mortgage_share.rate_down_relation" in passed:
        for name in ("rate_down_month_count", "share_increased_month_count", "share_decreased_month_count", "share_unchanged_month_count"):
            values[name] = int(summary[name])
    return values, {}


def housing_price_index_values(data: object, passed: frozenset[str]) -> Extracted:
    values: dict[str, int | float | str | bool] = {}; units: dict[str, str] = {}; summary = _summary(data)
    if "housing_price_index.row_keys_preserved" in passed: values["month_count"] = len(_rows(data)); units["month_count"] = "count"
    if "housing_price_index.columns_preserved" in passed: values["index_column"] = str(summary["index_column"]); units["index_column"] = "column_id"
    if "housing_price_index.summary" in passed:
        for name in ("start_month", "end_month"): values[name] = str(summary[name]); units[name] = "YYYY-MM"
        for name in ("opening_index", "closing_index"): values[name] = float(summary[name]); units[name] = "index"
    return values, units


def bist_gold_values(data: object, passed: frozenset[str]) -> Extracted:
    required = {"web_bist.document_period", "web_bist.fields_and_units", "web_bist.evds_alignment", "web_bist.direction_recomputed", "web_bist.extraction_recomputed", "common.evidence_binding", "common.series_binding"}
    if not _when(passed, required): return {}, {}
    summary = _summary(data); first, last = _rows(data)[0], _rows(data)[-1]
    integral = lambda value: int(Decimal(str(value))) if Decimal(str(value)) == Decimal(str(value)).to_integral_value() else float(value)
    values = {"report_period": str(summary["report_period"]), "start_quantity": integral(first["quantity"]), "end_quantity": integral(last["quantity"]), "quantity_unit": str(first["quantity_unit"]), "start_evds_price": integral(first["evds_price"]), "end_evds_price": integral(last["evds_price"]), "evds_price_unit": str(last["evds_price_unit"]), "quantity_direction": str(summary["quantity_direction"]), "price_direction": str(summary["price_direction"]), "directions_same": "aynıdır" if summary["directions_same"] else "aynı değildir"}
    return values, {"report_period": "period", "quantity_unit": "unit", "evds_price_unit": "unit", "quantity_direction": "direction", "price_direction": "direction", "directions_same": "relation", "start_quantity": str(first["quantity_unit"]), "end_quantity": str(last["quantity_unit"]), "start_evds_price": str(first["evds_price_unit"]), "end_evds_price": str(last["evds_price_unit"])}


def ocr_credit_values(data: object, passed: frozenset[str]) -> Extracted:
    required = {"web_ocr.document_integrity", "web_ocr.labels_periods_units", "web_ocr.lakehouse_reconciliation", "web_ocr.percent_change_recomputed", "common.evidence_binding", "common.series_binding"}
    if not _when(passed, required): return {}, {}
    rows = {str(row.get("period") or "")[:7]: row for row in _rows(data)}; summary = _summary(data)
    fmt_int = lambda value: f"{int(value):,}".replace(",", ".")
    fmt_pct = lambda value: f"%{Decimal(str(value)).quantize(Decimal('0.01')):.2f}".replace(".", ",")
    return {"start_month": "2025-12", "end_month": "2026-06", "start_web_value": fmt_int(rows["2025-12"]["web_value"]), "end_web_value": fmt_int(rows["2026-06"]["web_value"]), "percent_change": fmt_pct(summary["percent_change"])}, {"start_month": "YYYY-MM", "end_month": "YYYY-MM", "start_web_value": "TRY_million", "end_web_value": "TRY_million", "percent_change": "percent"}


def no_verified_values(data: object, passed: frozenset[str]) -> Extracted:
    return {}, {}
