"""Finance publication contracts promoted into complete recipe definitions.

The legacy recipe implementations still live behind compatibility imports while
Faz 4.3 moves the package.  This module already makes the runtime contract a
single ``RecipeDefinition`` without changing selector descriptions or schemas.
"""

from __future__ import annotations

from dataclasses import dataclass

from ...scripts.spec import RecipeDefinition, RegisteredScript
from ...scripts.caveats import descriptive_caveats, finding_caveats, nominal_housing_caveats
from .claims import (
    banking_ratio_claim, bist_gold_claim, consumer_loan_claim, deflate_claim,
    housing_credit_rate_claim, housing_price_index_claim, mortgaged_share_claim,
    ocr_credit_claim, province_credit_deposit_claim, province_real_growth_claim,
    province_sector_claim, unavailable_claim,
)
from .value_extractors import (
    banking_ratio_values, bist_gold_values, consumer_loan_values, deflate_values,
    housing_credit_rate_values, housing_price_index_values, mortgaged_share_values,
    no_verified_values, ocr_credit_values, province_credit_deposit_values,
    province_real_growth_values, province_sector_values,
)


@dataclass(frozen=True)
class PublicationContract:
    requirement_ids: tuple[str, ...]
    verifier_ids: tuple[str, ...]
    extractor: object
    renderer: object
    claim_verifier_ids: tuple[str, ...] | None = None
    caveat_provider: object = descriptive_caveats
    capability_categories: tuple[str, ...] = ("finans analizleri",)


COMMON = ("common.evidence_binding", "common.series_binding")
CONTRACTS: dict[str, PublicationContract] = {
    "analyze_housing_credit_rate": PublicationContract(("R_housing_credit_rate_table",), ("housing.row_count", "housing.month_keys", "housing.rate_counters", "housing.nominal_warning", *COMMON), housing_credit_rate_values, housing_credit_rate_claim, caveat_provider=nominal_housing_caveats),
    "analyze_consumer_loan_composition": PublicationContract(("R_consumer_loan_composition_table",), ("consumer_loan.year_end_shape", "consumer_loan.denominator_reconciliation", "consumer_loan.arithmetic", "consumer_loan.ranking", "consumer_loan.semantics", *COMMON), consumer_loan_values, consumer_loan_claim),
    "analyze_province_credit_deposit": PublicationContract(("R_province_credit_deposit_ranking",), ("province_credit_deposit.panel_shape", "province_credit_deposit.arithmetic_units", "province_credit_deposit.ranking_ties", "province_credit_deposit.map_claim_semantics", *COMMON), province_credit_deposit_values, province_credit_deposit_claim),
    "analyze_province_real_per_capita_growth": PublicationContract(("R_province_real_per_capita_growth_ranking",), ("province_real_growth.panel_endpoints", "province_real_growth.deflation_growth", "province_real_growth.ranking_ties", "province_real_growth.robustness_claims", *COMMON), province_real_growth_values, province_real_growth_claim),
    "analyze_province_sector_concentration": PublicationContract(("R_province_sector_concentration",), ("province_sector_concentration.panel_coverage", "province_sector_concentration.share_concentration", "province_sector_concentration.endpoint_rankings", "province_sector_concentration.robustness_claims", *COMMON), province_sector_values, province_sector_claim),
    "deflate_housing_credit": PublicationContract(
        ("R_real_housing_credit_column",),
        ("deflate.columns_preserved", "deflate.row_keys_preserved", "deflate.base_month_identity", "deflate.reference_month_matches_request", "deflate.real_vs_nominal_direction", "deflate.index_base", "operator.deflate_recomputed", "deflate.matches_operator", *COMMON),
        deflate_values,
        deflate_claim,
        ("deflate.columns_preserved", "deflate.row_keys_preserved", "deflate.base_month_identity", "deflate.reference_month_matches_request", "deflate.index_base", *COMMON),
    ),
    "append_mortgaged_sales_share": PublicationContract(("R_mortgaged_sales_share_column",), ("mortgage_share.columns_preserved", "mortgage_share.row_keys_preserved", "mortgage_share.arithmetic", "mortgage_share.rate_down_relation", *COMMON), mortgaged_share_values, mortgaged_share_claim),
    "append_housing_price_index": PublicationContract(("R_housing_price_index_column",), ("housing_price_index.columns_preserved", "housing_price_index.row_keys_preserved", "housing_price_index.source_values", "housing_price_index.summary", *COMMON), housing_price_index_values, housing_price_index_claim),
    "analyze_credit_deposit_ratio": PublicationContract(("R_credit_deposit_ratio_table",), ("operator.lineage_intact", "operator.ratio_recomputed", "operator.delta_recomputed", "banking_ratio.summary", *COMMON), banking_ratio_values, banking_ratio_claim),
    "analyze_nonperforming_loan_ratio": PublicationContract(("R_nonperforming_loan_ratio_table",), ("operator.lineage_intact", "operator.ratio_recomputed", "operator.delta_recomputed", "banking_ratio.summary", "banking_ratio.npl_decomposition", *COMMON), banking_ratio_values, banking_ratio_claim),
    "housing_credit_share": PublicationContract(("R_housing_credit_share_table",), ("operator.lineage_intact", "operator.ratio_recomputed", "operator.delta_recomputed", *COMMON), no_verified_values, unavailable_claim),
    "real_housing_credit_index": PublicationContract(("R_real_housing_credit_index_table",), ("operator.lineage_intact", "operator.deflate_recomputed", "operator.rebase_index_recomputed", "operator.pct_change_recomputed", *COMMON), no_verified_values, unavailable_claim),
    "extract_bddk_monthly_web": PublicationContract(("R_web_bddk_stock_flow_limitation",), ("web_bddk.document_integrity", "web_bddk.period_cells", "web_bddk.measure_semantics", "common.evidence_binding"), no_verified_values, unavailable_claim, caveat_provider=finding_caveats),
    "analyze_bist_gold_web": PublicationContract(("R_web_bist_gold_table",), ("web_bist.document_period", "web_bist.fields_and_units", "web_bist.evds_alignment", "web_bist.direction_recomputed", "web_bist.extraction_recomputed", *COMMON), bist_gold_values, bist_gold_claim, caveat_provider=finding_caveats),
    "reconcile_ocr_credit_web": PublicationContract(("R_web_ocr_credit_reconciliation",), ("web_ocr.document_integrity", "web_ocr.labels_periods_units", "web_ocr.lakehouse_reconciliation", "web_ocr.percent_change_recomputed", *COMMON), ocr_credit_values, ocr_credit_claim, caveat_provider=finding_caveats),
}


class _FixedClaimVerifierSelector:
    def __init__(self, ids: frozenset[str]) -> None:
        self.ids = ids

    def __call__(self, _payload: object) -> frozenset[str]:
        return self.ids


def promote_finance_recipes(entries: tuple[object, ...]) -> tuple[object, ...]:
    """Return finance entries as complete definitions, preserving exact specs."""

    promoted: list[object] = []
    for entry in entries:
        if not isinstance(entry, RegisteredScript) or isinstance(entry, RecipeDefinition):
            promoted.append(entry)
            continue
        contract = CONTRACTS.get(entry.spec.script_ref.script_id)
        if contract is None:
            promoted.append(entry)
            continue
        promoted.append(
            RecipeDefinition(
                spec=entry.spec.model_copy(
                    update={"capability_categories": contract.capability_categories}
                ),
                params_model=entry.params_model,
                handler=entry.handler,
                requirement_ids=contract.requirement_ids,
                verifier_ids=contract.verifier_ids,
                verified_value_extractor=contract.extractor,  # type: ignore[arg-type]
                claim_renderer=contract.renderer,  # type: ignore[arg-type]
                caveat_provider=contract.caveat_provider,  # type: ignore[arg-type]
                capability_categories=contract.capability_categories,
                claim_verifier_selector=(
                    _FixedClaimVerifierSelector(frozenset(contract.claim_verifier_ids))
                    if contract.claim_verifier_ids is not None
                    else None
                ),
            )
        )
    return tuple(promoted)
