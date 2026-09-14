"""Bind a table column to the registered series it carries.

The analytics tools must never let the model decide what a column *means*.
`resolve` answers that question from two facts held in code and data: an
explicit map from the seven numeric dataset columns to their `series_id`, and
the row for that id in `data/handoff/day1/series_registry.csv` (unit,
stock/flow semantics, status, source URL).

Derived columns — the Q02 real-credit column, a Q01 delta column, a `regime_`
or `anomaly_` column written by an analytics tool — resolve to `None`: their
semantics are not registered, so an `auto` transform on them is refused and the
caller must state the transform. `lineage` still names the registered series
such a column was computed from, so evidence can bind it to its sources.
"""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path


#: The only columns whose semantics are taken from the registry. Anything not
#: listed here is derived or unknown, whatever its name suggests.
DATASET_COLUMN_SERIES: dict[str, str] = {
    "consumer_loans_total_try_million": "bddk.consumer_loans.total",
    "housing_loans_total_try_million": "bddk.housing_loans.total",
    "housing_loan_rate_percent": "evds.housing_loan_rate",
    "cpi_2025_100": "evds.cpi",
    "housing_price_index": "evds.housing_price_index",
    "housing_sales_total_count": "evds.housing_sales.total",
    "housing_sales_mortgaged_count": "evds.housing_sales.mortgaged",
}

#: Derived columns and the dataset columns they were computed from. Each entry
#: is a regular expression over the column name.
DERIVED_COLUMN_LINEAGE: tuple[tuple[re.Pattern[str], tuple[str, ...]], ...] = (
    # Q02: nominal housing credit deflated with CPI to a reference month.
    (
        re.compile(r"^housing_loans_real_\d{4}_(0[1-9]|1[0-2])_try_million$"),
        ("housing_loans_total_try_million", "cpi_2025_100"),
    ),
    # Q01: month-on-month credit and rate deltas.
    (
        re.compile(r"^housing_credit_(delta_try_million|change_percent)$"),
        ("housing_loans_total_try_million",),
    ),
    (
        re.compile(r"^housing_rate_delta_percentage_point$"),
        ("housing_loan_rate_percent",),
    ),
)

#: Columns an analytics tool appends carry the lineage of the column analysed.
ANALYTICS_COLUMN_PREFIXES: tuple[str, ...] = ("regime_", "anomaly_score_", "anomaly_")

REGISTRY_RELATIVE_PATH = Path("data") / "handoff" / "day1" / "series_registry.csv"


@dataclass(frozen=True)
class ColumnSemantics:
    """What the registry says about the series behind one column."""

    column: str
    series_id: str
    stock_or_flow: str
    unit: str
    status: str
    source_url: str
    aggregation_rule: str


class ColumnSemanticsError(RuntimeError):
    """The registry file or the column map is inconsistent."""


@lru_cache(maxsize=4)
def _registry_rows(registry_path: Path) -> dict[str, dict[str, str]]:
    if not registry_path.is_file():
        raise ColumnSemanticsError(f"Series registry is missing: {registry_path}")
    with registry_path.open("r", encoding="utf-8-sig", newline="") as handle:
        rows = {row["series_id"]: row for row in csv.DictReader(handle)}
    return rows


def resolve(column: str, *, repo_root: Path) -> ColumnSemantics | None:
    """Return the registered semantics of `column`, or `None` if it has none."""

    series_id = DATASET_COLUMN_SERIES.get(column)
    if series_id is None:
        return None
    row = _registry_rows((repo_root.resolve() / REGISTRY_RELATIVE_PATH)).get(series_id)
    if row is None:
        raise ColumnSemanticsError(
            f"Column {column!r} maps to {series_id!r}, which is not in the registry"
        )
    return ColumnSemantics(
        column=column,
        series_id=series_id,
        stock_or_flow=row["stock_or_flow"],
        unit=row["unit"],
        status=row["status"],
        source_url=row["source_url"],
        aggregation_rule=row["aggregation_rule"],
    )


def lineage(column: str, *, repo_root: Path) -> tuple[ColumnSemantics, ...]:
    """The registered series a column was computed from, in a stable order.

    A registered column is its own lineage. A derived column expands through
    `DERIVED_COLUMN_LINEAGE` and the analytics prefixes; an unknown column has
    an empty lineage, which the evidence-binding verifier will refuse.
    """

    direct = resolve(column, repo_root=repo_root)
    if direct is not None:
        return (direct,)
    for prefix in ANALYTICS_COLUMN_PREFIXES:
        if column.startswith(prefix) and len(column) > len(prefix):
            return lineage(column[len(prefix):], repo_root=repo_root)
    for pattern, sources in DERIVED_COLUMN_LINEAGE:
        if pattern.match(column):
            resolved = tuple(
                item
                for source in sources
                for item in lineage(source, repo_root=repo_root)
            )
            return resolved
    return ()
