"""Registered deterministic analysis recipes. The model selects one; it never writes one."""

from .anomaly import AnomalyParams, detect_anomalies
from .banking_ratios import (
    CreditDepositRatioParams,
    NonperformingLoanRatioParams,
    analyze_credit_deposit_ratio,
    analyze_nonperforming_loan_ratio,
)
from .change_point import ChangePointParams, detect_change_points
from .consumer_loan_composition import (
    ConsumerLoanCompositionParams,
    analyze_consumer_loan_composition,
)
from .deflate_housing_credit import (
    DeflateHousingCreditParams,
    deflate_housing_credit,
)
from .housing_credit_rate import (
    HousingCreditRateParams,
    analyze_housing_credit_rate,
)
from .housing_credit_share import (
    HousingCreditShareParams,
    analyze_housing_credit_share,
)
from .housing_price_index import (
    HousingPriceIndexParams,
    append_housing_price_index,
)
from .lagged_association import LaggedAssociationParams, analyze_lagged_association
from .mortgaged_sales_share import (
    MortgagedSalesShareParams,
    append_mortgaged_sales_share,
)
from .province_credit_deposit import (
    ProvinceCreditDepositParams,
    analyze_province_credit_deposit,
)
from .province_real_per_capita_growth import (
    ProvinceRealPerCapitaGrowthParams,
    analyze_province_real_per_capita_growth,
)
from .province_sector_concentration import (
    ProvinceSectorConcentrationParams,
    analyze_province_sector_concentration,
)
from .real_housing_credit_index import (
    RealHousingCreditIndexParams,
    analyze_real_housing_credit_index,
)
from .analyze_bist_gold_web import (
    AnalyzeBistGoldWebParams,
    analyze_bist_gold_web,
)
from .extract_bddk_monthly_web import (
    ExtractBddkMonthlyWebParams,
    extract_bddk_monthly_web,
)
from .reconcile_ocr_credit_web import (
    Params as ReconcileOcrCreditWebParams,
    handler as reconcile_ocr_credit_web,
)

__all__ = [
    "AnomalyParams",
    "CreditDepositRatioParams",
    "ChangePointParams",
    "ConsumerLoanCompositionParams",
    "DeflateHousingCreditParams",
    "HousingCreditRateParams",
    "HousingCreditShareParams",
    "HousingPriceIndexParams",
    "LaggedAssociationParams",
    "MortgagedSalesShareParams",
    "NonperformingLoanRatioParams",
    "ProvinceCreditDepositParams",
    "ProvinceRealPerCapitaGrowthParams",
    "ProvinceSectorConcentrationParams",
    "RealHousingCreditIndexParams",
    "analyze_consumer_loan_composition",
    "analyze_credit_deposit_ratio",
    "analyze_housing_credit_rate",
    "analyze_housing_credit_share",
    "analyze_lagged_association",
    "analyze_nonperforming_loan_ratio",
    "analyze_province_credit_deposit",
    "analyze_province_real_per_capita_growth",
    "analyze_province_sector_concentration",
    "analyze_real_housing_credit_index",
    "analyze_bist_gold_web",
    "append_mortgaged_sales_share",
    "append_housing_price_index",
    "deflate_housing_credit",
    "detect_anomalies",
    "detect_change_points",
    "extract_bddk_monthly_web",
    "reconcile_ocr_credit_web",
    "AnalyzeBistGoldWebParams",
    "ExtractBddkMonthlyWebParams",
    "ReconcileOcrCreditWebParams",
]
