"""Series catalog build, deterministic search and the offline domain graph.

The catalog is the only place a `series_id` may come from.
"""

from .loader import CatalogError, compute_catalog_revision, load_catalog
from .registration import AcquiredSeriesRegistration, register_acquired_series
from .resolve import fold, resolve_series, usable_series
from .routing import (
    ScoredRoute,
    SourceRoute,
    best_source_routes,
    find_source_routes,
    load_source_routes,
    score_source_routes,
    unverified_matches,
)

__all__ = [
    "AcquiredSeriesRegistration",
    "CatalogError",
    "ScoredRoute",
    "SourceRoute",
    "best_source_routes",
    "compute_catalog_revision",
    "find_source_routes",
    "fold",
    "load_catalog",
    "load_source_routes",
    "register_acquired_series",
    "score_source_routes",
    "resolve_series",
    "unverified_matches",
    "usable_series",
]
