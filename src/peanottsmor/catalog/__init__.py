"""Series catalog build, deterministic search and the offline domain graph.

The catalog is the only place a `series_id` may come from.
"""

from .loader import CatalogError, load_catalog
from .registration import (
    AcquiredSeriesRegistration,
    AcquiredSemanticRevision,
    admit_acquired_series,
    admit_acquired_series_batch,
    backfill_aggregation_rule,
    prune_acquired_revisions,
    rebind_acquired_series_to_gold,
    revise_acquired_aggregation_rules,
    promote_acquired_series_semantics,
)
from .resolve import fold, rank_series, resolve_series, usable_series

__all__ = [
    "AcquiredSeriesRegistration",
    "AcquiredSemanticRevision",
    "CatalogError",
    "admit_acquired_series",
    "admit_acquired_series_batch",
    "backfill_aggregation_rule",
    "prune_acquired_revisions",
    "rebind_acquired_series_to_gold",
    "fold",
    "load_catalog",
    "rank_series",
    "resolve_series",
    "revise_acquired_aggregation_rules",
    "promote_acquired_series_semantics",
    "usable_series",
]
