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
from ..scripts.spec import RecipeDefinition
from .anomaly import (
    FLAG_COLUMN_ID as ANOMALY_FLAG_ID,
    PARENT_COLUMNS_ID as ANOMALY_PARENT_ID,
    RECOMPUTE_ID as ANOMALY_RECOMPUTE_ID,
    verify_flag_column_wellformed as verify_anomaly_flag_column,
    verify_parent_columns_unchanged as verify_anomaly_parent_columns,
    verify_recompute as verify_anomaly_recompute,
)
from .base import VerificationInput, Verifier
from ..domains.finance.verification.banking_ratios import (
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
from ..domains.finance.verification.consumer_loan_composition import (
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
from ..domains.finance.verification.deflate import (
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
    CONDITIONAL_FLAG_ID,
    DEFLATE_ID as OPERATOR_DEFLATE_ID,
    DELTA_ID,
    FILTER_MONTHS_ID,
    LINEAGE_ID,
    PCT_CHANGE_ID,
    RATIO_ID,
    REBASE_INDEX_ID,
    verify_conditional_flag_recomputed,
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
from ..domains.finance.verification.housing import (
    MONTH_KEYS_ID,
    NOMINAL_WARNING_ID,
    RATE_COUNTERS_ID,
    ROW_COUNT_ID,
    verify_month_keys,
    verify_nominal_warning,
    verify_rate_counters,
    verify_row_count,
)
from ..domains.finance.verification.housing_price_index import (
    COLUMNS_ID as HOUSING_PRICE_INDEX_COLUMNS_ID,
    ROWS_ID as HOUSING_PRICE_INDEX_ROWS_ID,
    SUMMARY_ID as HOUSING_PRICE_INDEX_SUMMARY_ID,
    VALUES_ID as HOUSING_PRICE_INDEX_VALUES_ID,
    verify_columns_preserved as verify_housing_price_index_columns_preserved,
    verify_row_keys_preserved as verify_housing_price_index_row_keys_preserved,
    verify_source_values as verify_housing_price_index_source_values,
    verify_summary as verify_housing_price_index_summary,
)
from ..domains.finance.verification.mortgaged_share import (
    ARITHMETIC_ID as MORTGAGE_SHARE_ARITHMETIC_ID,
    COLUMNS_ID as MORTGAGE_SHARE_COLUMNS_ID,
    RELATION_ID as MORTGAGE_SHARE_RELATION_ID,
    ROWS_ID as MORTGAGE_SHARE_ROWS_ID,
    verify_columns_preserved as verify_mortgage_share_columns_preserved,
    verify_rate_down_relation,
    verify_row_keys_preserved as verify_mortgage_share_row_keys_preserved,
    verify_share_arithmetic,
)
from ..domains.finance.verification.province_credit_deposit import (
    ARITHMETIC_ID as PROVINCE_ARITHMETIC_ID,
    RANKING_ID as PROVINCE_RANKING_ID,
    SEMANTICS_ID as PROVINCE_SEMANTICS_ID,
    SHAPE_ID as PROVINCE_SHAPE_ID,
    verify_arithmetic_units as verify_province_arithmetic,
    verify_map_claim_semantics as verify_province_semantics,
    verify_panel_shape as verify_province_shape,
    verify_ranking_ties as verify_province_ranking,
)
from ..domains.finance.verification.province_real_per_capita_growth import (
    ARITHMETIC_ID as PROVINCE_REAL_GROWTH_ARITHMETIC_ID,
    RANKING_ID as PROVINCE_REAL_GROWTH_RANKING_ID,
    SEMANTICS_ID as PROVINCE_REAL_GROWTH_SEMANTICS_ID,
    SHAPE_ID as PROVINCE_REAL_GROWTH_SHAPE_ID,
    verify_deflation_growth as verify_province_real_growth_arithmetic,
    verify_panel_endpoints as verify_province_real_growth_shape,
    verify_ranking_ties as verify_province_real_growth_ranking,
    verify_robustness_claims as verify_province_real_growth_semantics,
)
from ..domains.finance.verification.province_sector_concentration import (
    ARITHMETIC_ID as PROVINCE_SECTOR_ARITHMETIC_ID,
    RANKING_ID as PROVINCE_SECTOR_RANKING_ID,
    SEMANTICS_ID as PROVINCE_SECTOR_SEMANTICS_ID,
    SHAPE_ID as PROVINCE_SECTOR_SHAPE_ID,
    verify_endpoint_rankings as verify_province_sector_ranking,
    verify_panel_coverage as verify_province_sector_shape,
    verify_robustness_claims as verify_province_sector_semantics,
    verify_share_concentration as verify_province_sector_arithmetic,
)
from ..domains.finance.verification.web_bddk import (
    DOCUMENT_INTEGRITY_ID as WEB_BDDK_DOCUMENT_ID,
    MEASURE_SEMANTICS_ID as WEB_BDDK_MEASURE_ID,
    PERIOD_CELLS_ID as WEB_BDDK_PERIOD_ID,
    verify_document_integrity as verify_web_bddk_document,
    verify_measure_semantics as verify_web_bddk_measure,
    verify_period_cells as verify_web_bddk_period,
)
from ..domains.finance.verification.web_bist import (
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
from ..domains.finance.verification.web_ocr import (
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
    CONDITIONAL_FLAG_ID: verify_conditional_flag_recomputed,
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
    "conditional_flag": CONDITIONAL_FLAG_ID,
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
    from ..scripts.registry import build_registry

    registered = build_registry().lookup(script_ref)
    if not isinstance(registered, RecipeDefinition):
        raise VerifierRegistryError(
            "Kayıtlı tarif tam bir RecipeDefinition değil: "
            f"{script_ref.script_id}@{script_ref.version}"
        )
    verified, units = registered.verified_value_extractor(
        data, frozenset(passed_ids)
    )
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
                else "count" if name.endswith("_count")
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
