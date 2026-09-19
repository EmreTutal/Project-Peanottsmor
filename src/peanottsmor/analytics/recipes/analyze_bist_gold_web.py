"""Compatibility alias for the canonical finance recipe module."""

import sys as _sys
from ...domains.finance import analyze_bist_gold_web as _implementation

_sys.modules[__name__] = _implementation
