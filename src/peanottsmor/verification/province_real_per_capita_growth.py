"""Compatibility alias for the canonical finance verifier module."""

import sys as _sys
from ..domains.finance.verification import province_real_per_capita_growth as _implementation

_sys.modules[__name__] = _implementation
