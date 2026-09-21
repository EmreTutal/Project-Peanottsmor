"""Reviewed, machine-readable policies that bound what a tool may decide on its own.

`frequency` holds the frequency-conversion policy: which method a declared
`aggregation_rule` may mean for a measure_type/cumulation pair, and which
native-to-target frequency transitions exist at all. See `config/policy/`.
"""

from __future__ import annotations

from .frequency import (
    FrequencyMethod,
    FrequencyPolicy,
    FrequencyPolicyError,
    load_frequency_policy,
)

__all__ = [
    "FrequencyMethod",
    "FrequencyPolicy",
    "FrequencyPolicyError",
    "load_frequency_policy",
]
