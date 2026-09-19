"""Canonical finance recipe surface.

Historical analytics recipe paths are compatibility shims; composition code
imports the canonical implementations through this domain package.
"""

from .analyze_bist_gold_web import (
    AnalyzeBistGoldWebParams, SCRIPT_REF as Q18_SCRIPT_REF, analyze_bist_gold_web,
)
from .banking_ratios import (
    CreditDepositRatioParams, CREDIT_DEPOSIT_SCRIPT_REF,
    NonperformingLoanRatioParams, NPL_RATIO_SCRIPT_REF,
    analyze_credit_deposit_ratio, analyze_nonperforming_loan_ratio,
)
from .consumer_loan_composition import (
    ConsumerLoanCompositionParams, SCRIPT_REF as Q05_SCRIPT_REF,
    analyze_consumer_loan_composition,
)
from .deflate_housing_credit import (
    DeflateHousingCreditParams, SCRIPT_REF as Q02_SCRIPT_REF, deflate_housing_credit,
)
from .extract_bddk_monthly_web import (
    ExtractBddkMonthlyWebParams, SCRIPT_REF as Q17_SCRIPT_REF, extract_bddk_monthly_web,
)
from .housing_credit_rate import (
    HousingCreditRateParams, SCRIPT_REF as Q01_SCRIPT_REF, analyze_housing_credit_rate,
)
from .housing_credit_share import (
    HousingCreditShareParams, SCRIPT_REF as SHARE_SCRIPT_REF, analyze_housing_credit_share,
)
from .housing_price_index import (
    HousingPriceIndexParams, SCRIPT_REF as Q03_KFE_SCRIPT_REF, append_housing_price_index,
)
from .mortgaged_sales_share import (
    MortgagedSalesShareParams, SCRIPT_REF as Q21_SCRIPT_REF, append_mortgaged_sales_share,
)
from .province_credit_deposit import (
    ProvinceCreditDepositParams, SCRIPT_REF as Q13_SCRIPT_REF,
    analyze_province_credit_deposit,
)
from .province_real_per_capita_growth import (
    ProvinceRealPerCapitaGrowthParams, SCRIPT_REF as Q14_SCRIPT_REF,
    analyze_province_real_per_capita_growth,
)
from .province_sector_concentration import (
    ProvinceSectorConcentrationParams, SCRIPT_REF as Q15_SCRIPT_REF,
    analyze_province_sector_concentration,
)
from .real_housing_credit_index import (
    RealHousingCreditIndexParams, SCRIPT_REF as REAL_INDEX_SCRIPT_REF,
    analyze_real_housing_credit_index,
)
from .reconcile_ocr_credit_web import (
    Params as ReconcileOcrCreditWebParams, SCRIPT_REF as Q19_SCRIPT_REF,
    handler as reconcile_ocr_credit_web,
)
