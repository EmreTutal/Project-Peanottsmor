"""Versioned recipe packages. The model selects one; it never writes one."""
"""Registered deterministic analysis recipes."""

from .change_point import ChangePointParams, detect_change_points
from .deflate_housing_credit import (
    DeflateHousingCreditParams,
    deflate_housing_credit,
)
from .housing_credit_rate import (
    HousingCreditRateParams,
    analyze_housing_credit_rate,
)

__all__ = [
    "ChangePointParams",
    "DeflateHousingCreditParams",
    "detect_change_points",
    "HousingCreditRateParams",
    "analyze_housing_credit_rate",
    "deflate_housing_credit",
]
