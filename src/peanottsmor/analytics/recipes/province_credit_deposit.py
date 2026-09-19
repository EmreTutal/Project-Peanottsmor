"""Compatibility alias for the canonical finance recipe module."""

import sys as _sys
from ...domains.finance import province_credit_deposit as _implementation

_sys.modules[__name__] = _implementation
