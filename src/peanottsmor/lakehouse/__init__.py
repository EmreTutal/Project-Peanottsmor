"""Catalog-bound reads of the reviewed data files.

`catalog/` decides whether a series id may be used; this package decides where
its numbers live and hands back a table. Nothing else is allowed to open a
handoff CSV by path -- that is what made `housing_loans_total_try_million`
appear hard-coded in three recipes.
"""

from .binding import BoundSeries, bind_series, column_name, load_bindings
from .datasets import LakehouseError, load_datasets, read_dataset
from .tables import (
    PERIOD_COLUMN,
    build_panel_table,
    build_series_table,
    reduce_panel_to_series,
)

__all__ = [
    "PERIOD_COLUMN",
    "BoundSeries",
    "LakehouseError",
    "bind_series",
    "build_panel_table",
    "build_series_table",
    "column_name",
    "load_bindings",
    "load_datasets",
    "read_dataset",
    "reduce_panel_to_series",
]
