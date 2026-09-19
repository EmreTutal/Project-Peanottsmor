"""Independent check for catalog series appended to the active table.

The recipe's own reading is not trusted: the phrases are resolved again from the
arguments, over the parent table's months, and the lakehouse is read again --
the same method `flexible_series.registered_table` uses for a fresh table. What
this adds for an append is the join: every appended cell must be the lakehouse
value *for the month of the row it sits on*, which a correct read mapped onto
shifted rows would fail.

Parent preservation is `continuation.parent_preserved`, bound beside this.
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from pathlib import Path

from ..catalog import load_catalog, resolve_series
from ..lakehouse import LakehouseError, build_series_table
from .base import VerificationInput, failed, not_testable, passed

CATALOG_VALUES_ID = "append.catalog_values"
FAILURE_CODE = "appended_series_mismatch"

_REPO_ROOT = Path(__file__).resolve().parents[3]


def _period(row: dict[str, object]) -> str:
    for name in ("month_start", "period"):
        raw = row.get(name)
        if isinstance(raw, str) and len(raw) >= 7:
            return raw[:7]
    raise ValueError("ay sütunu (month_start/period) okunamadı")


def verify_catalog_values(data: VerificationInput):
    rule = (
        "Eklenen her hücre, sorgu ifadelerinin katalogdaki tekil serisinin lakehouse'taki "
        "o ay değeri olmalı; eklenen sütunlar ve özet sayaçları bununla aynı olmalı"
    )
    queries = data.arguments.get("series_queries")
    if not isinstance(queries, (list, tuple)) or not queries or not data.parent_rows:
        return not_testable(
            CATALOG_VALUES_ID, rule, failure_code=FAILURE_CODE,
            observed="sorgu ifadeleri veya aktif tablo okunamadı",
        )
    try:
        months = [_period(row) for row in data.parent_rows]
    except ValueError as exc:
        return not_testable(
            CATALOG_VALUES_ID, rule, failure_code=FAILURE_CODE, observed=str(exc)
        )
    catalog = load_catalog(_REPO_ROOT)
    resolutions = [
        resolve_series(str(query), catalog=catalog, period=(months[0], months[-1]))
        for query in queries
    ]
    if any(item.verdict != "exact" for item in resolutions):
        return failed(
            CATALOG_VALUES_ID, rule, failure_code=FAILURE_CODE,
            observed="ifadeler katalogda tekil çözülmüyor",
        )
    series_ids = tuple(dict.fromkeys(str(item.series_id) for item in resolutions))
    try:
        expected = build_series_table(
            series_ids,
            catalog=catalog,
            repo_root=_REPO_ROOT,
            start_period=months[0],
            end_period=months[-1],
        )
    except LakehouseError as exc:
        return failed(
            CATALOG_VALUES_ID, rule, failure_code=FAILURE_CODE, observed=str(exc)
        )
    columns = [column.name for column in expected.columns]
    added = [name for name in data.columns if name not in data.parent_columns]
    if added != columns or data.evidence.get("added_columns") != columns:
        return failed(
            CATALOG_VALUES_ID, rule, failure_code=FAILURE_CODE,
            observed=f"eklenen {added}, beklenen {columns}",
        )
    lakehouse = {
        str(row[expected.period_column])[:7]: row for row in expected.rows
    }
    try:
        for row in data.table_rows:
            month = _period(row)
            source = lakehouse.get(month)
            if source is None:
                return failed(
                    CATALOG_VALUES_ID, rule, failure_code=FAILURE_CODE,
                    observed=f"{month} lakehouse okumasında yok",
                )
            for column in columns:
                if Decimal(str(row.get(column))) != Decimal(str(source.get(column))):
                    return failed(
                        CATALOG_VALUES_ID, rule, failure_code=FAILURE_CODE,
                        observed=f"{month}: {column} lakehouse değeriyle aynı değil",
                    )
    except (InvalidOperation, ValueError) as exc:
        return not_testable(
            CATALOG_VALUES_ID, rule, failure_code=FAILURE_CODE, observed=str(exc)
        )
    summary = data.summary
    reported = (
        summary.get("added_count"), summary.get("row_count"),
        summary.get("start_month"), summary.get("end_month"),
    )
    actual = (len(columns), len(data.table_rows), months[0], months[-1])
    if reported != actual:
        return failed(
            CATALOG_VALUES_ID, rule, failure_code="summary_mismatch",
            observed=f"özet {reported}, tablo {actual}",
        )
    return passed(
        CATALOG_VALUES_ID, rule,
        observed=f"{len(columns)} seri, {len(data.table_rows)} ay lakehouse ile aynı",
    )
