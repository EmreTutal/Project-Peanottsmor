"""Bind a table column to the registered series it carries.

The analytics tools must never let the model decide what a column *means*.
`resolve` answers that question from the catalog's own registry files, the
same two CSVs `catalog.load_catalog` reads (`data/handoff/day1/series_registry.csv`
and `data/catalog/series_registry_full_v1.csv`), through two naming routes:

1. A table the Lakehouse tool produced names each column after its series id,
   via `lakehouse.column_name`; the inverse of that map over every registered
   id is the primary route.
2. The day-1 handoff table stores its columns under their original names; the
   `data/catalog/series_bindings.csv` rows for that dataset link them to ids,
   and the explicit seven-column map below is kept as the documented fallback
   for the same columns.

Derived columns — the Q02 real-credit column, a Q01 delta column, a ratio a
recipe computed, a `regime_` or `anomaly_` column written by an analytics tool —
resolve to `None`: no registered series *is* that column. `lineage` names the
registered series such a column was computed from, so evidence binds it to its
sources, and `derived_semantics` says what kind of quantity the derivation
produced (a ratio, a change, a deflated stock), so an `auto` transform can be
chosen for it the same way it is for a registered series. A derived column
whose lineage or kind is unknown still gets `None`, and `auto` is still refused.
"""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from collections.abc import Mapping

from ..lakehouse import column_name


#: The day-1 dataset's stored column names and their series. Kept explicit as
#: the fallback for the MVP tables; `series_bindings.csv` says the same thing.
DATASET_COLUMN_SERIES: dict[str, str] = {
    "consumer_loans_total_try_million": "bddk.consumer_loans.total",
    "housing_loans_total_try_million": "bddk.housing_loans.total",
    "housing_loan_rate_percent": "evds.housing_loan_rate",
    "cpi_2025_100": "evds.cpi",
    "housing_price_index": "evds.housing_price_index",
    "housing_sales_total_count": "evds.housing_sales.total",
    "housing_sales_mortgaged_count": "evds.housing_sales.mortgaged",
}

#: The dataset whose stored column names may be used directly as table columns.
DAY1_DATASET_ID = "day1.p0_monthly"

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
    # Q21: mortgaged sales as a share of total sales, appended to the Q02 table.
    (
        re.compile(r"^mortgaged_housing_sales_share_percent$"),
        ("housing_sales_mortgaged_count", "housing_sales_total_count"),
    ),
    # Q04/Q09: banking ratios, each a stock divided by another stock.
    # `analytics/recipes/banking_ratios.py` computes the exact column names;
    # hardcoded here rather than imported, matching the other entries above --
    # this module stays a leaf the recipes depend on, not the reverse.
    (
        re.compile(
            r"^bddk_total_credit_month_end_share_of_bddk_total_deposits_month_end$"
        ),
        ("bddk_total_credit_month_end", "bddk_total_deposits_month_end"),
    ),
    (
        re.compile(
            r"^bddk_nonperforming_loans_month_end_share_of_bddk_total_credit_month_end$"
        ),
        ("bddk_nonperforming_loans_month_end", "bddk_total_credit_month_end"),
    ),
    # Q09: the ratio change split into numerator and denominator contributions.
    (
        re.compile(r"^npl_ratio_(numerator|denominator)_contribution_percentage_point$"),
        ("bddk_nonperforming_loans_month_end", "bddk_total_credit_month_end"),
    ),
)

#: What kind of quantity a derived column is, by name. Read only by
#: `derived_semantics`; the kinds are the vocabulary `transforms.auto_transform_for`
#: already speaks (`ratio`, `stock`) plus `change`, a month-on-month difference or
#: growth that is already on a change scale and is analysed in level. Order
#: matters: a `_delta` of a ratio is a change, so change patterns come first.
DERIVED_COLUMN_MEASURE: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"(_delta$|_delta_[a-z_]+$|_change_percent$|_pct_change$|_contribution_percentage_point$)"), "change"),
    (re.compile(r"(_share_of_|_share_percent$)"), "ratio"),
    (re.compile(r"^housing_loans_real_\d{4}_(0[1-9]|1[0-2])_try_million$"), "stock"),
)

#: Units a derived kind carries when its name says so; otherwise the unit is
#: left empty rather than guessed from a source.
_DERIVED_UNITS: tuple[tuple[re.Pattern[str], str], ...] = (
    # A delta of a percentage is in percentage points; checked before the ratio rule.
    (re.compile(r"(_share_of_.*|_share_percent)_delta$"), "percentage_point"),
    (re.compile(r"(_share_of_|_share_percent$|_change_percent$|_pct_change$)"), "percent"),
    (re.compile(r"_percentage_point$"), "percentage_point"),
    (re.compile(r"_try_million$"), "TRY_million"),
)

#: Columns an analytics tool appends carry the lineage of the column analysed.
ANALYTICS_COLUMN_PREFIXES: tuple[str, ...] = ("regime_", "anomaly_score_", "anomaly_")

#: Columns an operator derives from one column carry that column's lineage:
#: `<column>_delta` and `<column>_pct_change` are `operators.base.derived_name`.
OPERATOR_COLUMN_SUFFIXES: tuple[str, ...] = ("_delta", "_pct_change")

REGISTRY_RELATIVE_PATHS: tuple[Path, ...] = (
    Path("data") / "handoff" / "day1" / "series_registry.csv",
    Path("data") / "catalog" / "series_registry_full_v1.csv",
)
BINDINGS_RELATIVE_PATH = Path("data") / "catalog" / "series_bindings.csv"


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


def _read_rows(path: Path) -> list[dict[str, str]]:
    """CSV rows with the generated files' `#` comment lines skipped, BOM-safe."""
    lines = [
        line
        for line in path.read_text(encoding="utf-8-sig").splitlines()
        if line.strip() and not line.startswith("#")
    ]
    return list(csv.DictReader(lines))


@lru_cache(maxsize=4)
def _registry(repo_root: Path) -> dict[str, dict[str, str]]:
    """Every registered series row, keyed by id, from the catalog's registry files."""
    from ..catalog.loader import CatalogError, registry_sources

    try:
        paths = [path for path, _label, _trust in registry_sources(repo_root)]
    except CatalogError as exc:
        raise ColumnSemanticsError(f"Series registry is missing: {exc}") from exc
    rows: dict[str, dict[str, str]] = {}
    for path in paths:
        for row in _read_rows(path):
            series_id = (row.get("series_id") or "").strip()
            if series_id and series_id not in rows:
                rows[series_id] = row
    return rows


@lru_cache(maxsize=4)
def _stored_columns(repo_root: Path) -> dict[str, str]:
    """Day-1 stored column name -> series id, from `series_bindings.csv`."""
    path = repo_root / BINDINGS_RELATIVE_PATH
    mapping = dict(DATASET_COLUMN_SERIES)
    if path.is_file():
        for row in _read_rows(path):
            if (row.get("dataset_id") or "").strip() == DAY1_DATASET_ID:
                column = (row.get("column") or "").strip()
                series_id = (row.get("series_id") or "").strip()
                if column and series_id:
                    mapping.setdefault(column, series_id)
    return mapping


@lru_cache(maxsize=4)
def _produced_columns(repo_root: Path) -> dict[str, str]:
    """Lakehouse-produced column name -> series id, the inverse of `column_name`."""
    return {column_name(series_id): series_id for series_id in _registry(repo_root)}


def series_id_for(column: str, *, repo_root: Path) -> str | None:
    """The registered series behind a column name, or `None`."""
    root = repo_root.resolve()
    produced = _produced_columns(root).get(column)
    if produced is not None:
        return produced
    return _stored_columns(root).get(column)


def _runtime_resolve(
    column: str, runtime: Mapping[str, object] | None
) -> ColumnSemantics | None:
    """Read explicitly confirmed semantics carried by an external artifact."""

    if runtime is None:
        return None
    raw = runtime.get(column)
    if not isinstance(raw, Mapping):
        return None
    required = (
        "series_id",
        "stock_or_flow",
        "unit",
        "status",
        "source_url",
        "aggregation_rule",
    )
    if any(not str(raw.get(key, "")).strip() for key in required):
        raise ColumnSemanticsError(
            f"Runtime semantics for {column!r} is incomplete"
        )
    return ColumnSemantics(
        column=column,
        series_id=str(raw["series_id"]),
        stock_or_flow=str(raw["stock_or_flow"]),
        unit=str(raw["unit"]),
        status=str(raw["status"]),
        source_url=str(raw["source_url"]),
        aggregation_rule=str(raw["aggregation_rule"]),
    )


def _runtime_inputs(
    column: str, runtime: Mapping[str, object] | None
) -> tuple[str, ...]:
    """The columns a runtime-carried derived column was computed from, if any.

    An operator continuation records `inputs` next to the semantics it carries,
    so the next turn can reach the series behind a column that only a previous
    turn produced. A confirmed external series has no `inputs`: it is a source.
    """

    if runtime is None:
        return ()
    raw = runtime.get(column)
    if not isinstance(raw, Mapping):
        return ()
    inputs = raw.get("inputs")
    if not isinstance(inputs, (list, tuple)):
        return ()
    return tuple(str(item) for item in inputs if str(item) and str(item) != column)


def resolve(
    column: str,
    *,
    repo_root: Path,
    runtime: Mapping[str, object] | None = None,
) -> ColumnSemantics | None:
    """Return the registered semantics of `column`, or `None` if it has none."""

    carried = _runtime_resolve(column, runtime)
    if carried is not None:
        return carried
    root = repo_root.resolve()
    series_id = series_id_for(column, repo_root=root)
    if series_id is None:
        return None
    row = _registry(root).get(series_id)
    if row is None:
        raise ColumnSemanticsError(
            f"Column {column!r} maps to {series_id!r}, which is not in the registry"
        )
    return ColumnSemantics(
        column=column,
        series_id=series_id,
        stock_or_flow=(row.get("stock_or_flow") or "").strip(),
        unit=(row.get("unit") or "").strip(),
        status=(row.get("status") or "").strip(),
        source_url=(row.get("source_url") or "").strip(),
        aggregation_rule=(row.get("aggregation_rule") or "").strip(),
    )


def derived_semantics(
    column: str,
    *,
    repo_root: Path,
    runtime: Mapping[str, object] | None = None,
) -> ColumnSemantics | None:
    """Semantics an `auto` transform may use: registered, or derived with a known kind.

    For a registered column this is `resolve`. For a derived column it is a
    record whose `stock_or_flow` is the kind the derivation produced, whose
    `status` is `ready` only if every source series is, and whose `series_id`
    and `source_url` point at the first source as a provenance anchor -- the
    same anchor `lineage` returns first, never a claim that the column *is*
    that series. Evidence still binds through `lineage`, not through this.
    """

    direct = resolve(column, repo_root=repo_root, runtime=runtime)
    if direct is not None:
        return direct
    kind = next((name for pattern, name in DERIVED_COLUMN_MEASURE if pattern.search(column)), None)
    if kind is None:
        return None
    sources = lineage(column, repo_root=repo_root, runtime=runtime)
    if not sources:
        return None
    unit = next((name for pattern, name in _DERIVED_UNITS if pattern.search(column)), "")
    status = "ready" if all(item.status == "ready" for item in sources) else next(
        item.status for item in sources if item.status != "ready"
    )
    return ColumnSemantics(
        column=column,
        series_id=sources[0].series_id,
        stock_or_flow=kind,
        unit=unit,
        status=status,
        source_url=sources[0].source_url,
        aggregation_rule="",
    )


def lineage(
    column: str,
    *,
    repo_root: Path,
    runtime: Mapping[str, object] | None = None,
) -> tuple[ColumnSemantics, ...]:
    """The registered series a column was computed from, in a stable order.

    A registered column is its own lineage. A derived column expands through
    `DERIVED_COLUMN_LINEAGE` and the analytics prefixes; an unknown column has
    an empty lineage, which the evidence-binding verifier will refuse. A column
    an operator continuation produced expands through the `inputs` its runtime
    semantics carry, so a ratio keeps both of its series and not only its anchor.
    """

    inputs = _runtime_inputs(column, runtime)
    if inputs:
        return tuple(
            dict.fromkeys(
                item
                for source in inputs
                for item in lineage(source, repo_root=repo_root, runtime=runtime)
            )
        )

    direct = resolve(column, repo_root=repo_root, runtime=runtime)
    if direct is not None:
        return (direct,)
    for prefix in ANALYTICS_COLUMN_PREFIXES:
        if column.startswith(prefix) and len(column) > len(prefix):
            return lineage(
                column[len(prefix):], repo_root=repo_root, runtime=runtime
            )
    for suffix in OPERATOR_COLUMN_SUFFIXES:
        if column.endswith(suffix) and len(column) > len(suffix):
            return lineage(column[: -len(suffix)], repo_root=repo_root, runtime=runtime)
    for pattern, sources in DERIVED_COLUMN_LINEAGE:
        if pattern.match(column):
            return tuple(
                item
                for source in sources
                for item in lineage(source, repo_root=repo_root, runtime=runtime)
            )
    return ()
