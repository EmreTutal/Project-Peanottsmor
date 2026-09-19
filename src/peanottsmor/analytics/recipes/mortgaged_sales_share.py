"""Compatibility alias for the canonical finance recipe module."""

import sys as _sys
from ...domains.finance import mortgaged_sales_share as _implementation

_sys.modules[__name__] = _implementation
