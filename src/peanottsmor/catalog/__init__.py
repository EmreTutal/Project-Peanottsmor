"""Series catalog build, deterministic search and the offline domain graph.

The catalog is the only place a `series_id` may come from.
"""

from .loader import CatalogError, load_catalog
from .registration import (
    AcquiredSeriesRegistration,
    admit_acquired_series,
    admit_acquired_series_batch,
)
from .resolve import fold, resolve_series, usable_series

__all__ = [
    "AcquiredSeriesRegistration",
    "CatalogError",
    "admit_acquired_series",
    "admit_acquired_series_batch",
    "fold",
    "load_catalog",
    "resolve_series",
    "usable_series",
]
