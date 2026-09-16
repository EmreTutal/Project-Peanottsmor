"""Registered deterministic analysis recipes. The model selects one; it never writes one."""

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
    "ConsumerLoanCompositionParams",
    "DeflateHousingCreditParams",
    "HousingCreditRateParams",
    "HousingCreditShareParams",
    "MortgagedSalesShareParams",
    "ProvinceCreditDepositParams",
    "ProvinceRealPerCapitaGrowthParams",
    "ProvinceSectorConcentrationParams",
    "RealHousingCreditIndexParams",
    "analyze_consumer_loan_composition",
    "analyze_housing_credit_rate",
    "analyze_housing_credit_share",
    "analyze_province_credit_deposit",
    "analyze_province_real_per_capita_growth",
    "analyze_province_sector_concentration",
    "analyze_real_housing_credit_index",
    "append_mortgaged_sales_share",
    "deflate_housing_credit",
]
