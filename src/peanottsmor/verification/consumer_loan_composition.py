"""Compatibility alias for the canonical finance verifier module."""

import sys as _sys
from ..domains.finance.verification import consumer_loan_composition as _implementation

_sys.modules[__name__] = _implementation
