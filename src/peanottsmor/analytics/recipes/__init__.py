"""Versioned recipe packages. The model selects one; it never writes one."""
"""Registered deterministic analysis recipes."""

from .deflate_housing_credit import (
    DeflateHousingCreditParams,
    deflate_housing_credit,
)
from .housing_credit_rate import (
    HousingCreditRateParams,
    analyze_housing_credit_rate,
)
from .consumer_loan_composition import (
    ConsumerLoanCompositionParams,
    analyze_consumer_loan_composition,
)
from .mortgaged_sales_share import (
    MortgagedSalesShareParams,
    append_mortgaged_sales_share,
)

__all__ = [
    "ConsumerLoanCompositionParams",
    "DeflateHousingCreditParams",
    "HousingCreditRateParams",
    "MortgagedSalesShareParams",
    "analyze_housing_credit_rate",
    "analyze_consumer_loan_composition",
    "append_mortgaged_sales_share",
    "deflate_housing_credit",
]
