"""Compatibility alias for the canonical finance verifier module."""

import sys as _sys
from ..domains.finance.verification import mortgaged_share as _implementation

_sys.modules[__name__] = _implementation
