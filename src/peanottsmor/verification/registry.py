"""Exact verifier registry and the result-verification entry point."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable
from decimal import Decimal
from pathlib import Path

from ..contracts import (
    AssertionStatus, RecipePayload, ScriptRef, VerificationReport, VerifiedValue,
    verification_subject_sha256,
)
from .anomaly import (
    FLAG_COLUMN_ID as ANOMALY_FLAG_ID,
    PARENT_COLUMNS_ID as ANOMALY_PARENT_ID,
    RECOMPUTE_ID as ANOMALY_RECOMPUTE_ID,
    verify_flag_column_wellformed as verify_anomaly_flag_column,
    verify_parent_columns_unchanged as verify_anomaly_parent_columns,
    verify_recompute as verify_anomaly_recompute,
)
from .base import VerificationInput, Verifier
from .banking_ratios import (
    DECOMPOSITION_ID as BANKING_RATIO_DECOMPOSITION_ID,
    SUMMARY_ID as BANKING_RATIO_SUMMARY_ID,
    verify_npl_decomposition,
    verify_summary as verify_banking_ratio_summary,
)
from .change_point import (
    PARENT_COLUMNS_ID as CHANGE_POINT_PARENT_ID,
    RECOMPUTE_ID as CHANGE_POINT_RECOMPUTE_ID,
    REGIME_COLUMN_ID as CHANGE_POINT_REGIME_ID,
    verify_parent_columns_unchanged as verify_change_point_parent_columns,
    verify_recompute as verify_change_point_recompute,
    verify_regime_column_wellformed as verify_change_point_regime_column,
)
from .common import VERIFIER_ID as EVIDENCE_ID, verify_evidence_binding
from .consumer_loan_composition import (
    ARITHMETIC_ID as CONSUMER_LOAN_ARITHMETIC_ID,
    RANKING_ID as CONSUMER_LOAN_RANKING_ID,
    RECONCILIATION_ID as CONSUMER_LOAN_RECONCILIATION_ID,
    SEMANTICS_ID as CONSUMER_LOAN_SEMANTICS_ID,
    SHAPE_ID as CONSUMER_LOAN_SHAPE_ID,
    verify_arithmetic as verify_consumer_loan_arithmetic,
    verify_denominator_reconciliation as verify_consumer_loan_denominator,
    verify_ranking as verify_consumer_loan_ranking,
    verify_semantics as verify_consumer_loan_semantics,
    verify_year_end_shape as verify_consumer_loan_shape,
)
from .deflate import (
    BASE_MONTH_IDENTITY_ID,
    COLUMNS_PRESERVED_ID,
    DIRECTION_ID,
    INDEX_BASE_ID,
    MATCHES_OPERATOR_ID,
    REFERENCE_MONTH_ID,
    ROW_KEYS_ID,
    verify_base_month_identity,
    verify_columns_preserved,
    verify_index_base,
    verify_matches_operator,
    verify_real_vs_nominal_direction,
    verify_reference_month_matches_request,
    verify_row_keys_preserved,
)
from .frequency import (
    VERIFIER_ID as FREQUENCY_RULE_ID,
    verify_frequency_rule_applied,
)
from .flexible_series import (
    EXTERNAL_ID as FLEXIBLE_EXTERNAL_ID,
    REGISTERED_ID as FLEXIBLE_REGISTERED_ID,
    verify_external_table,
    verify_registered_table,
)
from .operators import (
    DEFLATE_ID as OPERATOR_DEFLATE_ID,
    DELTA_ID,
    FILTER_MONTHS_ID,
    LINEAGE_ID,
    PCT_CHANGE_ID,
    RATIO_ID,
    REBASE_INDEX_ID,
    verify_deflate_recomputed,
    verify_delta_recomputed,
    verify_filter_months_applied,
    verify_lineage_intact,
    verify_pct_change_recomputed,
    verify_ratio_recomputed,
    verify_rebase_index_recomputed,
)
from .append_series import (
    CATALOG_VALUES_ID as APPEND_CATALOG_VALUES_ID,
    EXTERNAL_VALUES_ID as APPEND_EXTERNAL_VALUES_ID,
    PARENT_WINDOW_ID as CONTINUATION_WINDOW_ID,
    verify_catalog_values as verify_append_catalog_values,
    verify_external_values as verify_append_external_values,
    verify_parent_window_preserved as verify_continuation_window,
)
from .operator_continuation import (
    INPUTS_MATCH_PARENT_ID as CONTINUATION_INPUTS_ID,
    MATCHES_OPERATOR_ID as CONTINUATION_MATCHES_ID,
    PARENT_PRESERVED_ID as CONTINUATION_PARENT_ID,
    verify_inputs_match_parent as verify_continuation_inputs,
    verify_matches_operator as verify_continuation_matches_operator,
    verify_parent_preserved as verify_continuation_parent_preserved,
)
from .series import VERIFIER_ID as SERIES_ID, verify_series_binding
from .lagged_association import (
    RECOMPUTE_ID as CAUSALITY_RECOMPUTE_ID,
    TABLE_UNCHANGED_ID as CAUSALITY_TABLE_ID,
    VOCABULARY_ID as CAUSALITY_VOCABULARY_ID,
    verify_recompute as verify_causality_recompute,
    verify_table_unchanged as verify_causality_table_unchanged,
    verify_vocabulary as verify_causality_vocabulary,
)
from .housing import (
    MONTH_KEYS_ID,
    NOMINAL_WARNING_ID,
    RATE_COUNTERS_ID,
    ROW_COUNT_ID,
    verify_month_keys,
    verify_nominal_warning,
    verify_rate_counters,
    verify_row_count,
)
from .housing_price_index import (
    COLUMNS_ID as HOUSING_PRICE_INDEX_COLUMNS_ID,
    ROWS_ID as HOUSING_PRICE_INDEX_ROWS_ID,
    SUMMARY_ID as HOUSING_PRICE_INDEX_SUMMARY_ID,
    VALUES_ID as HOUSING_PRICE_INDEX_VALUES_ID,
    verify_columns_preserved as verify_housing_price_index_columns_preserved,
    verify_row_keys_preserved as verify_housing_price_index_row_keys_preserved,
    verify_source_values as verify_housing_price_index_source_values,
    verify_summary as verify_housing_price_index_summary,
)
from .mortgaged_share import (
    ARITHMETIC_ID as MORTGAGE_SHARE_ARITHMETIC_ID,
    COLUMNS_ID as MORTGAGE_SHARE_COLUMNS_ID,
    RELATION_ID as MORTGAGE_SHARE_RELATION_ID,
    ROWS_ID as MORTGAGE_SHARE_ROWS_ID,
    verify_columns_preserved as verify_mortgage_share_columns_preserved,
    verify_rate_down_relation,
    verify_row_keys_preserved as verify_mortgage_share_row_keys_preserved,
    verify_share_arithmetic,
)
from .province_credit_deposit import (
    ARITHMETIC_ID as PROVINCE_ARITHMETIC_ID,
    RANKING_ID as PROVINCE_RANKING_ID,
    SEMANTICS_ID as PROVINCE_SEMANTICS_ID,
    SHAPE_ID as PROVINCE_SHAPE_ID,
    verify_arithmetic_units as verify_province_arithmetic,
    verify_map_claim_semantics as verify_province_semantics,
    verify_panel_shape as verify_province_shape,
    verify_ranking_ties as verify_province_ranking,
)
from .province_real_per_capita_growth import (
    ARITHMETIC_ID as PROVINCE_REAL_GROWTH_ARITHMETIC_ID,
    RANKING_ID as PROVINCE_REAL_GROWTH_RANKING_ID,
    SEMANTICS_ID as PROVINCE_REAL_GROWTH_SEMANTICS_ID,
    SHAPE_ID as PROVINCE_REAL_GROWTH_SHAPE_ID,
    verify_deflation_growth as verify_province_real_growth_arithmetic,
    verify_panel_endpoints as verify_province_real_growth_shape,
    verify_ranking_ties as verify_province_real_growth_ranking,
    verify_robustness_claims as verify_province_real_growth_semantics,
)
from .province_sector_concentration import (
    ARITHMETIC_ID as PROVINCE_SECTOR_ARITHMETIC_ID,
    RANKING_ID as PROVINCE_SECTOR_RANKING_ID,
    SEMANTICS_ID as PROVINCE_SECTOR_SEMANTICS_ID,
    SHAPE_ID as PROVINCE_SECTOR_SHAPE_ID,
    verify_endpoint_rankings as verify_province_sector_ranking,
    verify_panel_coverage as verify_province_sector_shape,
    verify_robustness_claims as verify_province_sector_semantics,
    verify_share_concentration as verify_province_sector_arithmetic,
)
from .web_bddk import (
    DOCUMENT_INTEGRITY_ID as WEB_BDDK_DOCUMENT_ID,
    MEASURE_SEMANTICS_ID as WEB_BDDK_MEASURE_ID,
    PERIOD_CELLS_ID as WEB_BDDK_PERIOD_ID,
    verify_document_integrity as verify_web_bddk_document,
    verify_measure_semantics as verify_web_bddk_measure,
    verify_period_cells as verify_web_bddk_period,
)
from .web_bist import (
    DIRECTION_RECOMPUTED_ID as WEB_BIST_DIRECTION_ID,
    DOCUMENT_PERIOD_ID as WEB_BIST_PERIOD_ID,
    EVDS_ALIGNMENT_ID as WEB_BIST_EVDS_ID,
    EXTRACTION_RECOMPUTED_ID as WEB_BIST_EXTRACTION_ID,
    FIELDS_AND_UNITS_ID as WEB_BIST_UNITS_ID,
    verify_direction_recomputed as verify_web_bist_direction,
    verify_document_period as verify_web_bist_period,
    verify_evds_alignment as verify_web_bist_evds,
    verify_extraction_recomputed as verify_web_bist_extraction,
    verify_fields_and_units as verify_web_bist_units,
)
from .web_ocr import (
    DOCUMENT_INTEGRITY_ID as WEB_OCR_DOCUMENT_ID,
    LABELS_PERIODS_UNITS_ID as WEB_OCR_LABELS_ID,
    LAKEHOUSE_RECONCILIATION_ID as WEB_OCR_LAKEHOUSE_ID,
    PERCENT_CHANGE_ID as WEB_OCR_PERCENT_ID,
    verify_document_integrity as verify_web_ocr_document,
    verify_labels_periods_units as verify_web_ocr_labels,
    verify_lakehouse_reconciliation as verify_web_ocr_lakehouse,
    verify_percent_change_recomputed as verify_web_ocr_percent,
)


class VerifierRegistryError(RuntimeError):
    """A plan named a verifier the runtime cannot execute."""


VERIFIERS: dict[str, Verifier] = {
    FLEXIBLE_REGISTERED_ID: verify_registered_table,
    FLEXIBLE_EXTERNAL_ID: verify_external_table,
    PROVINCE_SECTOR_SHAPE_ID: verify_province_sector_shape,
    PROVINCE_SECTOR_ARITHMETIC_ID: verify_province_sector_arithmetic,
    PROVINCE_SECTOR_RANKING_ID: verify_province_sector_ranking,
    PROVINCE_SECTOR_SEMANTICS_ID: verify_province_sector_semantics,
    PROVINCE_REAL_GROWTH_SHAPE_ID: verify_province_real_growth_shape,
    PROVINCE_REAL_GROWTH_ARITHMETIC_ID: verify_province_real_growth_arithmetic,
    PROVINCE_REAL_GROWTH_RANKING_ID: verify_province_real_growth_ranking,
    PROVINCE_REAL_GROWTH_SEMANTICS_ID: verify_province_real_growth_semantics,
    PROVINCE_SHAPE_ID: verify_province_shape,
    PROVINCE_ARITHMETIC_ID: verify_province_arithmetic,
    PROVINCE_RANKING_ID: verify_province_ranking,
    PROVINCE_SEMANTICS_ID: verify_province_semantics,
    CONSUMER_LOAN_SHAPE_ID: verify_consumer_loan_shape,
    CONSUMER_LOAN_RECONCILIATION_ID: verify_consumer_loan_denominator,
    CONSUMER_LOAN_ARITHMETIC_ID: verify_consumer_loan_arithmetic,
    CONSUMER_LOAN_RANKING_ID: verify_consumer_loan_ranking,
    CONSUMER_LOAN_SEMANTICS_ID: verify_consumer_loan_semantics,
    BANKING_RATIO_SUMMARY_ID: verify_banking_ratio_summary,
    BANKING_RATIO_DECOMPOSITION_ID: verify_npl_decomposition,
    EVIDENCE_ID: verify_evidence_binding,
    SERIES_ID: verify_series_binding,
    FREQUENCY_RULE_ID: verify_frequency_rule_applied,
    ROW_COUNT_ID: verify_row_count,
    MONTH_KEYS_ID: verify_month_keys,
    RATE_COUNTERS_ID: verify_rate_counters,
    NOMINAL_WARNING_ID: verify_nominal_warning,
    COLUMNS_PRESERVED_ID: verify_columns_preserved,
    ROW_KEYS_ID: verify_row_keys_preserved,
    BASE_MONTH_IDENTITY_ID: verify_base_month_identity,
    REFERENCE_MONTH_ID: verify_reference_month_matches_request,
    DIRECTION_ID: verify_real_vs_nominal_direction,
    INDEX_BASE_ID: verify_index_base,
    CHANGE_POINT_RECOMPUTE_ID: verify_change_point_recompute,
    CHANGE_POINT_PARENT_ID: verify_change_point_parent_columns,
    CHANGE_POINT_REGIME_ID: verify_change_point_regime_column,
    ANOMALY_RECOMPUTE_ID: verify_anomaly_recompute,
    ANOMALY_PARENT_ID: verify_anomaly_parent_columns,
    ANOMALY_FLAG_ID: verify_anomaly_flag_column,
    CAUSALITY_RECOMPUTE_ID: verify_causality_recompute,
    CAUSALITY_TABLE_ID: verify_causality_table_unchanged,
    CAUSALITY_VOCABULARY_ID: verify_causality_vocabulary,
    MATCHES_OPERATOR_ID: verify_matches_operator,
    DELTA_ID: verify_delta_recomputed,
    PCT_CHANGE_ID: verify_pct_change_recomputed,
    REBASE_INDEX_ID: verify_rebase_index_recomputed,
    RATIO_ID: verify_ratio_recomputed,
    OPERATOR_DEFLATE_ID: verify_deflate_recomputed,
    FILTER_MONTHS_ID: verify_filter_months_applied,
    LINEAGE_ID: verify_lineage_intact,
    CONTINUATION_PARENT_ID: verify_continuation_parent_preserved,
    CONTINUATION_INPUTS_ID: verify_continuation_inputs,
    CONTINUATION_MATCHES_ID: verify_continuation_matches_operator,
    APPEND_CATALOG_VALUES_ID: verify_append_catalog_values,
    APPEND_EXTERNAL_VALUES_ID: verify_append_external_values,
    CONTINUATION_WINDOW_ID: verify_continuation_window,
    MORTGAGE_SHARE_COLUMNS_ID: verify_mortgage_share_columns_preserved,
    MORTGAGE_SHARE_ROWS_ID: verify_mortgage_share_row_keys_preserved,
    MORTGAGE_SHARE_ARITHMETIC_ID: verify_share_arithmetic,
    MORTGAGE_SHARE_RELATION_ID: verify_rate_down_relation,
    HOUSING_PRICE_INDEX_COLUMNS_ID: verify_housing_price_index_columns_preserved,
    HOUSING_PRICE_INDEX_ROWS_ID: verify_housing_price_index_row_keys_preserved,
    HOUSING_PRICE_INDEX_VALUES_ID: verify_housing_price_index_source_values,
    HOUSING_PRICE_INDEX_SUMMARY_ID: verify_housing_price_index_summary,
    WEB_BDDK_DOCUMENT_ID: verify_web_bddk_document,
    WEB_BDDK_PERIOD_ID: verify_web_bddk_period,
    WEB_BDDK_MEASURE_ID: verify_web_bddk_measure,
    WEB_BIST_PERIOD_ID: verify_web_bist_period,
    WEB_BIST_UNITS_ID: verify_web_bist_units,
    WEB_BIST_EVDS_ID: verify_web_bist_evds,
    WEB_BIST_DIRECTION_ID: verify_web_bist_direction,
    WEB_BIST_EXTRACTION_ID: verify_web_bist_extraction,
    WEB_OCR_DOCUMENT_ID: verify_web_ocr_document,
    WEB_OCR_LABELS_ID: verify_web_ocr_labels,
    WEB_OCR_LAKEHOUSE_ID: verify_web_ocr_lakehouse,
    WEB_OCR_PERCENT_ID: verify_web_ocr_percent,
}

#: The recomputation that establishes each continuation operation's arithmetic.
OPERATOR_RECOMPUTE_IDS: dict[str, str] = {
    "ratio": RATIO_ID,
    "pct_change": PCT_CHANGE_ID,
    "delta": DELTA_ID,
    "rebase_index": REBASE_INDEX_ID,
    "deflate": OPERATOR_DEFLATE_ID,
}


#: The one operator verifier no plan runs yet, and why.
_FILTER_PENDING_REASON = (
    "`housing_credit_share` and `real_housing_credit_index` compose operators "
    "now, so the other five operator checks are bound to a template that runs "
    "them. This one is not, and the reason is its own rule rather than a "
    "missing pipeline: proving that no period was *wrongly dropped* needs the "
    "table as it stood before the filter, which reaches a verifier as "
    "`parent_rows`. A pipeline recipe composes its steps internally and "
    "publishes one table, so nothing hands the pre-filter rows across. Bound "
    "today it would check only that the surviving periods satisfy the "
    "condition -- half of what it claims -- and a verifier that establishes "
    "half its rule makes a plan look more verified than it is. It binds when a "
    "filter runs as a continuation of a published table, which is also when "
    "`filter_matched_no_period` stops being the only way to report 'nowhere'."
)


#: Registered, executable, and not yet named by any plan template -- with the
#: reason, so "unreachable" stays a stated decision instead of an oversight.
#: `tests/test_verification.py` allows exactly these and no others.
PENDING_VERIFIERS: dict[str, str] = {
    FREQUENCY_RULE_ID: (
        "Q01 now reads through the lakehouse, and it still cannot join that "
        "template: its evidence carries evds.housing_loan_rate, whose `mean` "
        "rule has no packaged weekly source, so the check would report "
        "NOT_TESTABLE -- blocking -- on every run. The read path was never the "
        "obstacle; the missing weekly EVDS source is. Q02 carries only as_is "
        "series, where this could never do more than report NOT_APPLICABLE, and "
        "a verifier that cannot fail makes a plan look more verified than it "
        "is. It binds into a template when a plan leans on a series whose rule "
        "is provable -- either a packaged weekly rate source, or a table built "
        "on the two BDDK series that already have one."
    ),
    FILTER_MONTHS_ID: _FILTER_PENDING_REASON,
}


def _integral_number(value: object) -> int | float:
    number = Decimal(str(value))
    if number == number.to_integral_value():
        return int(number)
    return float(number)


def _format_tr_int(value: int) -> str:
    digits = f"{value:d}"
    parts: list[str] = []
    while digits:
        parts.append(digits[-3:])
        digits = digits[:-3]
    return ".".join(reversed(parts))


def _format_tr_percent(value: Decimal) -> str:
    quantized = value.quantize(Decimal("0.01"))
    return f"%{quantized:.2f}".replace(".", ",")


def require_registered_verifiers(verifier_ids: Iterable[str]) -> None:
    missing = sorted(set(verifier_ids) - VERIFIERS.keys())
    if missing:
        raise VerifierRegistryError(
            "Plan kayıtlı olmayan verifier içeriyor: " + ", ".join(missing)
        )


def verify_recipe_payload(
    *,
    run_id: str,
    script_ref: ScriptRef,
    arguments: dict[str, object],
    payload: RecipePayload,
    verifier_ids: tuple[str, ...],
    requirement_ids: tuple[str, ...],
    parent_rows: tuple[dict[str, object], ...] | None = None,
    requested_reference_month: str | None = None,
    repo_root: Path | None = None,
) -> VerificationReport:
    """Run only the verifiers bound by the compiled plan.

    Verifiers receive the material result and its parent, never the recipe's
    helper functions or local intermediate values.
    """

    require_registered_verifiers(verifier_ids)
    data = VerificationInput(
        run_id=run_id,
        script_ref=script_ref,
        arguments=arguments,
        table_rows=tuple(dict(row) for row in payload.table_rows),
        summary=dict(payload.result.summary),
        evidence=dict(payload.evidence),
        warnings_tr=tuple(payload.result.warnings_tr),
        sources=tuple(payload.result.sources),
        parent_rows=parent_rows,
        requested_reference_month=requested_reference_month,
        derived_table=payload.derived_table,
        repo_root=repo_root,
    )
    checks = tuple(VERIFIERS[verifier_id](data) for verifier_id in verifier_ids)
    passed_ids = {
        check.verifier_id for check in checks
        if check.status is AssertionStatus.PASSED
    }
    verified: dict[str, int | float | str | bool] = {}
    #: Units the name-based fallback below cannot infer; filled per script.
    units: dict[str, str] = {}
    if script_ref.script_id == "analyze_housing_credit_rate":
        if ROW_COUNT_ID in passed_ids:
            verified["month_count"] = len(data.table_rows)
        if MONTH_KEYS_ID in passed_ids:
            verified["start_month"] = str(data.table_rows[0]["month_start"])[:7]
            verified["end_month"] = str(data.table_rows[-1]["month_start"])[:7]
        if RATE_COUNTERS_ID in passed_ids:
            for name in (
                "rate_decreased_month_count",
                "rate_down_credit_not_increased_month_count",
            ):
                verified[name] = int(data.summary[name])
    elif script_ref.script_id == "analyze_consumer_loan_composition":
        if CONSUMER_LOAN_SHAPE_ID in passed_ids:
            for name in ("start_year", "end_year", "year_count", "row_count"):
                verified[name] = int(data.summary[name])
        if CONSUMER_LOAN_RECONCILIATION_ID in passed_ids:
            verified["reconciliation_max_abs_diff_try_million"] = float(
                data.summary["reconciliation_max_abs_diff_try_million"]
            )
        if CONSUMER_LOAN_RANKING_ID in passed_ids:
            verified["ranking_change_count"] = int(
                data.summary["ranking_change_count"]
            )
    elif script_ref.script_id == "analyze_province_credit_deposit":
        if PROVINCE_SHAPE_ID in passed_ids:
            for name in (
                "year",
                "quarter",
                "valid_province_count",
                "top_row_count",
                "bottom_row_count",
                "aggregate_context_count",
                "coverage_status",
            ):
                value = data.summary[name]
                verified[name] = int(value) if name not in {"coverage_status"} else str(value)
    elif script_ref.script_id == "analyze_province_real_per_capita_growth":
        if PROVINCE_REAL_GROWTH_SHAPE_ID in passed_ids:
            for name in (
                "start_period",
                "end_period",
                "eligible_province_count",
                "credit_top_count",
                "deposit_top_count",
                "overlap_count",
                "coverage_status",
                "population_robustness_status",
            ):
                value = data.summary[name]
                verified[name] = int(value) if name.endswith("_count") else str(value)
    elif script_ref.script_id == "analyze_province_sector_concentration":
        if PROVINCE_SECTOR_SHAPE_ID in passed_ids:
            for name in (
                "start_period",
                "end_period",
                "period_count",
                "province_count",
                "tourism_start_top_count",
                "tourism_end_top_count",
                "agriculture_start_top_count",
                "agriculture_end_top_count",
                "tourism_tracked_count",
                "agriculture_tracked_count",
            ):
                value = data.summary[name]
                verified[name] = int(value) if name.endswith("_count") else str(value)
        if PROVINCE_SECTOR_ARITHMETIC_ID in passed_ids:
            for name in (
                "start_tourism_hhi",
                "start_agriculture_hhi",
                "end_tourism_hhi",
                "end_agriculture_hhi",
            ):
                verified[name] = float(data.summary[name])
        if PROVINCE_SECTOR_SEMANTICS_ID in passed_ids:
            for name in (
                "start_more_concentrated_sector",
                "end_more_concentrated_sector",
                "broad_exposure_status",
                "map_status",
            ):
                verified[name] = str(data.summary[name])
    elif (
        script_ref.script_id
        in {"analyze_credit_deposit_ratio", "analyze_nonperforming_loan_ratio"}
        and BANKING_RATIO_SUMMARY_ID in passed_ids
    ):
        for name in (
            "month_count",
            "start_month",
            "end_month",
            "ratio_column",
            "ratio_delta_column",
            "opening_ratio_percent",
            "closing_ratio_percent",
            "fastest_increase_periods",
            "fastest_increase_percentage_point",
            "fastest_decrease_periods",
            "fastest_decrease_percentage_point",
        ):
            value = data.summary[name]
            if name == "month_count":
                verified[name] = int(value)
                units[name] = "count"
            elif name.endswith("_percent"):
                verified[name] = float(value)
                units[name] = "percent"
            elif name.endswith("_percentage_point"):
                verified[name] = float(value)
                units[name] = "percentage_point"
            else:
                verified[name] = str(value)
                units[name] = "column_id" if name.endswith("_column") else "YYYY-MM"
        if (
            script_ref.script_id == "analyze_nonperforming_loan_ratio"
            and BANKING_RATIO_DECOMPOSITION_ID in passed_ids
        ):
            for name in (
                "decomposition_period",
                "decomposition_ratio_change_percentage_point",
                "decomposition_numerator_contribution_percentage_point",
                "decomposition_denominator_contribution_percentage_point",
            ):
                value = data.summary[name]
                if name == "decomposition_period":
                    verified[name] = str(value)
                    units[name] = "YYYY-MM"
                else:
                    verified[name] = float(value)
                    units[name] = "percentage_point"
    elif script_ref.script_id == "deflate_housing_credit":
        if ROW_KEYS_ID in passed_ids:
            verified["month_count"] = len(data.table_rows)
        if BASE_MONTH_IDENTITY_ID in passed_ids:
            verified["base_month"] = str(data.summary["base_month"])
            verified["real_column"] = str(data.summary["real_column"])
        if INDEX_BASE_ID in passed_ids:
            verified["cpi_index_base"] = str(data.summary["cpi_index_base"])
    elif script_ref.script_id == "append_mortgaged_sales_share":
        if MORTGAGE_SHARE_ROWS_ID in passed_ids:
            verified["month_count"] = len(data.table_rows)
        if MORTGAGE_SHARE_COLUMNS_ID in passed_ids:
            verified["share_column"] = str(data.summary["share_column"])
        if MORTGAGE_SHARE_RELATION_ID in passed_ids:
            for name in (
                "rate_down_month_count",
                "share_increased_month_count",
                "share_decreased_month_count",
                "share_unchanged_month_count",
            ):
                verified[name] = int(data.summary[name])
    elif script_ref.script_id == "append_housing_price_index":
        if HOUSING_PRICE_INDEX_ROWS_ID in passed_ids:
            verified["month_count"] = len(data.table_rows)
            units["month_count"] = "count"
        if HOUSING_PRICE_INDEX_COLUMNS_ID in passed_ids:
            verified["index_column"] = str(data.summary["index_column"])
            units["index_column"] = "column_id"
        if HOUSING_PRICE_INDEX_SUMMARY_ID in passed_ids:
            for name in ("start_month", "end_month"):
                verified[name] = str(data.summary[name])
                units[name] = "YYYY-MM"
            for name in ("opening_index", "closing_index"):
                verified[name] = float(data.summary[name])
                units[name] = "index"
    elif script_ref.script_id == "change_point" and {
        CHANGE_POINT_RECOMPUTE_ID, CHANGE_POINT_PARENT_ID, CHANGE_POINT_REGIME_ID
    } <= passed_ids:
        summary = data.summary
        column_unit = str(summary.get("unit", ""))
        verified["column"] = str(summary["column"])
        units["column"] = "column_id"
        for name in ("start_month", "end_month"):
            verified[name] = str(summary[name])
        for name in ("n_observations", "n_breakpoints", "n_stable_breakpoints"):
            verified[name] = int(summary[name])
            units[name] = "count"
        for index, breakpoint in enumerate(summary["breakpoints"], start=1):
            verified[f"breakpoint_{index}_month"] = str(breakpoint["month"])
        for index, segment in enumerate(summary["segments"], start=1):
            verified[f"segment_{index}_mean_original"] = float(segment["mean_original"])
            units[f"segment_{index}_mean_original"] = column_unit
    elif script_ref.script_id == "anomaly" and {
        ANOMALY_RECOMPUTE_ID, ANOMALY_PARENT_ID, ANOMALY_FLAG_ID
    } <= passed_ids:
        summary = data.summary
        verified["column"] = str(summary["column"])
        units["column"] = "column_id"
        for name in ("n_observations", "n_anomalies"):
            verified[name] = int(summary[name])
            units[name] = "count"
        for index, anomaly in enumerate(summary["anomalies"], start=1):
            verified[f"anomaly_{index}_month"] = str(anomaly["month"])
            verified[f"anomaly_{index}_score"] = float(anomaly["score"])
            units[f"anomaly_{index}_score"] = "robust_z"
    elif script_ref.script_id == "lagged_association" and {
        CAUSALITY_RECOMPUTE_ID, CAUSALITY_TABLE_ID, CAUSALITY_VOCABULARY_ID
    } <= passed_ids:
        summary = data.summary
        for name in ("cause_column", "effect_column"):
            verified[name] = str(summary[name])
            units[name] = "column_id"
        verified["n"] = int(summary["n"])
        units["n"] = "count"
        verified["grade"] = str(summary["grade"])
        units["grade"] = "evidence_grade"
        verified["failed_guard"] = str(summary.get("failed_guard") or "")
        units["failed_guard"] = "guard"
        if summary.get("failed_guard") is None and summary.get("best_lag") is not None:
            best = summary["lags"][int(summary["best_lag"])]
            verified["best_lag"] = int(summary["best_lag"])
            units["best_lag"] = "months"
            verified["best_lag_ccf"] = float(best["ccf"])
            units["best_lag_ccf"] = "correlation"
            if best.get("granger_p") is not None:
                verified["best_lag_granger_p"] = float(best["granger_p"])
                units["best_lag_granger_p"] = "p_value"
    elif script_ref.script_id == "analyze_bist_gold_web" and {
        WEB_BIST_PERIOD_ID,
        WEB_BIST_UNITS_ID,
        WEB_BIST_EVDS_ID,
        WEB_BIST_DIRECTION_ID,
        WEB_BIST_EXTRACTION_ID,
        EVIDENCE_ID,
        SERIES_ID,
    } <= passed_ids:
        first, last = data.table_rows[0], data.table_rows[-1]
        verified["report_period"] = str(data.summary["report_period"])
        units["report_period"] = "period"
        verified["start_quantity"] = _integral_number(first["quantity"])
        units["start_quantity"] = str(first["quantity_unit"])
        verified["end_quantity"] = _integral_number(last["quantity"])
        units["end_quantity"] = str(last["quantity_unit"])
        verified["quantity_unit"] = str(first["quantity_unit"])
        units["quantity_unit"] = "unit"
        verified["start_evds_price"] = _integral_number(first["evds_price"])
        units["start_evds_price"] = str(first["evds_price_unit"])
        verified["end_evds_price"] = _integral_number(last["evds_price"])
        units["end_evds_price"] = str(last["evds_price_unit"])
        verified["evds_price_unit"] = str(last["evds_price_unit"])
        units["evds_price_unit"] = "unit"
        verified["quantity_direction"] = str(data.summary["quantity_direction"])
        units["quantity_direction"] = "direction"
        verified["price_direction"] = str(data.summary["price_direction"])
        units["price_direction"] = "direction"
        verified["directions_same"] = (
            "aynıdır" if data.summary["directions_same"] else "aynı değildir"
        )
        units["directions_same"] = "relation"
    elif script_ref.script_id == "reconcile_ocr_credit_web" and {
        WEB_OCR_DOCUMENT_ID,
        WEB_OCR_LABELS_ID,
        WEB_OCR_LAKEHOUSE_ID,
        WEB_OCR_PERCENT_ID,
        EVIDENCE_ID,
        SERIES_ID,
    } <= passed_ids:
        by_period = {
            str(row.get("period") or "")[:7]: row for row in data.table_rows
        }
        start = by_period["2025-12"]
        end = by_period["2026-06"]
        verified["start_month"] = "2025-12"
        units["start_month"] = "YYYY-MM"
        verified["end_month"] = "2026-06"
        units["end_month"] = "YYYY-MM"
        verified["start_web_value"] = _format_tr_int(int(start["web_value"]))
        units["start_web_value"] = "TRY_million"
        verified["end_web_value"] = _format_tr_int(int(end["web_value"]))
        units["end_web_value"] = "TRY_million"
        verified["percent_change"] = _format_tr_percent(
            Decimal(str(data.summary["percent_change"]))
        )
        units["percent_change"] = "percent"
    elif script_ref.script_id == "build_registered_series_table" and {
        FLEXIBLE_REGISTERED_ID, EVIDENCE_ID, SERIES_ID
    } <= passed_ids:
        summary = data.summary
        verified["start_month"] = str(summary["start_month"])
        verified["end_month"] = str(summary["end_month"])
        verified["row_count"] = int(summary["row_count"])
        units["row_count"] = "count"
        verified["series_count"] = len(summary["series_ids"])
        units["series_count"] = "count"
    elif script_ref.script_id == "onboard_external_monthly_series" and {
        FLEXIBLE_EXTERNAL_ID, EVIDENCE_ID, SERIES_ID
    } <= passed_ids:
        summary = data.summary
        verified["start_month"] = str(summary["start_month"])
        verified["end_month"] = str(summary["end_month"])
        verified["row_count"] = int(summary["row_count"])
        units["row_count"] = "count"
        verified["column"] = str(summary["column"])
        units["column"] = "column_id"
        verified["unit"] = str(summary["unit"])
        units["unit"] = "unit"
        verified["measure_type"] = str(summary["measure_type"])
        units["measure_type"] = "measure_type"
    elif script_ref.script_id == "apply_operator_to_active_table" and {
        CONTINUATION_PARENT_ID, CONTINUATION_INPUTS_ID, CONTINUATION_MATCHES_ID,
        OPERATOR_RECOMPUTE_IDS.get(str(data.summary.get("operation")), ""),
        EVIDENCE_ID, SERIES_ID,
    } <= passed_ids:
        # Every name here is either counted by `continuation.matches_operator`
        # from the published table or is an argument the recomputation used.
        summary = data.summary
        for name in ("start_month", "end_month"):
            verified[name] = str(summary[name])
        for name in ("row_count", "empty_cell_count"):
            verified[name] = int(summary[name])
            units[name] = "count"
        for name in ("column", "other_column", "new_column"):
            if name in summary:
                verified[name] = str(summary[name])
                units[name] = "column_id"
        verified["operation"] = str(summary["operation"])
        units["operation"] = "operator"
        verified["unit"] = str(summary["unit"])
        units["unit"] = "unit"
        if "base_period" in summary:
            verified["base_period"] = str(summary["base_period"])
    elif script_ref.script_id == "append_catalog_series_to_active_table" and {
        CONTINUATION_PARENT_ID, APPEND_CATALOG_VALUES_ID, EVIDENCE_ID, SERIES_ID,
    } <= passed_ids:
        # `append.catalog_values` recounted each of these from the table.
        summary = data.summary
        verified["start_month"] = str(summary["start_month"])
        verified["end_month"] = str(summary["end_month"])
        for name in ("row_count", "added_count"):
            verified[name] = int(summary[name])
            units[name] = "count"
        verified["added_columns"] = ", ".join(str(item) for item in summary["added_columns"])
        units["added_columns"] = "column_id"
    elif script_ref.script_id == "append_external_series_to_active_table" and {
        CONTINUATION_WINDOW_ID, APPEND_EXTERNAL_VALUES_ID, EVIDENCE_ID, SERIES_ID,
    } <= passed_ids:
        # The window check recounted rows, dropped months and both windows from
        # parent_rows; the value check tied every cell to its observation.
        summary = data.summary
        for name in ("start_month", "end_month", "parent_start_month", "parent_end_month"):
            verified[name] = str(summary[name])
        for name in ("row_count", "dropped_count"):
            verified[name] = int(summary[name])
            units[name] = "count"
        verified["column"] = str(summary["column"])
        units["column"] = "column_id"
        verified["unit"] = str(summary["unit"])
        units["unit"] = "unit"
        verified["measure_type"] = str(summary["measure_type"])
        units["measure_type"] = "measure_type"
        verified["alignment_policy"] = str(summary["alignment_policy"])
        units["alignment_policy"] = "alignment_policy"

    evidence_id = str(data.evidence.get("evidence_id", ""))
    values = tuple(
        VerifiedValue(
            value_id=f"{run_id}:{name}", name=name, value=value,
            unit=units.get(
                name,
                "year" if name in {"start_year", "end_year"}
                else "TRY_million" if name == "reconciliation_max_abs_diff_try_million"
                else "year" if name == "year"
                else "quarter" if name == "quarter"
                else "coverage_status" if name == "coverage_status"
                else "robustness_status" if name == "population_robustness_status"
                else "status" if name in {"broad_exposure_status", "map_status"}
                else "sector" if name.endswith("_more_concentrated_sector")
                else "HHI_0_10000" if name.endswith("_hhi")
                else "quarter" if name in {"start_period", "end_period"}
                else "quarter_transition" if name.endswith("_max_increase_periods")
                else "HHI_point" if name.endswith("_hhi_change")
                else "count" if script_ref.script_id in {
                    "analyze_consumer_loan_composition",
                    "analyze_province_credit_deposit",
                    "analyze_province_real_per_capita_growth",
                    "analyze_province_sector_concentration",
                }
                else "month" if isinstance(value, int)
                else "index_base" if name == "cpi_index_base"
                else "column_id" if name in {"real_column", "share_column"}
                else "YYYY-MM",
            ),
            artifact_ref=evidence_id,
            computed_by=f"{script_ref.script_id}@{script_ref.version}",
        )
        for name, value in sorted(verified.items())
    )
    subject_sha256 = verification_subject_sha256(payload)
    digest_payload = json.dumps(
        {
            "run_id": run_id,
            "script_ref": script_ref.model_dump(mode="json"),
            "checks": [check.model_dump(mode="json") for check in checks],
            "subject_sha256": subject_sha256,
        },
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    digest = hashlib.sha256(digest_payload.encode("utf-8")).hexdigest()
    report = VerificationReport(
        report_id=f"verify_{digest[:24]}",
        run_id=run_id,
        attempt_id=f"attempt_{digest[24:48]}",
        checks=checks,
        covered_requirement_ids=requirement_ids,
        script_ref=script_ref,
        subject_sha256=subject_sha256,
        verified_values=values,
    )
    if not report.safe_to_synthesize:
        return report.model_copy(
            update={"covered_requirement_ids": (), "verified_values": ()}
        )
    return report
