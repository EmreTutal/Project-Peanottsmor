"""Registered deterministic analysis recipes. The model selects one; it never writes one."""

from .anomaly import AnomalyParams, detect_anomalies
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

__all__ = [
    "AnomalyParams",
    "ChangePointParams",
    "ConsumerLoanCompositionParams",
    "DeflateHousingCreditParams",
    "HousingCreditRateParams",
    "HousingCreditShareParams",
    "LaggedAssociationParams",
    "MortgagedSalesShareParams",
    "ProvinceCreditDepositParams",
    "ProvinceRealPerCapitaGrowthParams",
    "ProvinceSectorConcentrationParams",
    "RealHousingCreditIndexParams",
    "analyze_consumer_loan_composition",
    "analyze_housing_credit_rate",
    "analyze_housing_credit_share",
    "analyze_lagged_association",
    "analyze_province_credit_deposit",
    "analyze_province_real_per_capita_growth",
    "analyze_province_sector_concentration",
    "analyze_real_housing_credit_index",
    "append_mortgaged_sales_share",
    "deflate_housing_credit",
    "detect_anomalies",
    "detect_change_points",
]
