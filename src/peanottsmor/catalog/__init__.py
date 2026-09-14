"""Series catalog build, deterministic search and the offline domain graph.

The catalog is the only place a `series_id` may come from.
"""

from .loader import CatalogError, load_catalog
from .resolve import fold, resolve_series, usable_series

__all__ = ["CatalogError", "fold", "load_catalog", "resolve_series", "usable_series"]
