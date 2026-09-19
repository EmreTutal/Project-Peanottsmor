"""Compatibility alias for the canonical finance recipe module."""

import sys as _sys
from ...domains.finance import real_housing_credit_index as _implementation

_sys.modules[__name__] = _implementation
