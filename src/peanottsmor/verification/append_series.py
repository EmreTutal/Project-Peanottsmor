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

from ..catalog import load_catalog
from ..catalog.repo_resolve import resolve_for_repo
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
    catalog = load_catalog((data.repo_root or _REPO_ROOT))
    resolutions = [
        resolve_for_repo(
            str(query),
            catalog=catalog,
            period=(months[0], months[-1]),
            repo_root=data.repo_root or _REPO_ROOT,
        )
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
            repo_root=(data.repo_root or _REPO_ROOT),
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


PARENT_WINDOW_ID = "continuation.parent_window_preserved"
EXTERNAL_VALUES_ID = "append.external_values"


def _months(start: str, end: str) -> list[str]:
    year, month = (int(part) for part in start.split("-"))
    last = tuple(int(part) for part in end.split("-"))
    out: list[str] = []
    while (year, month) <= last:
        out.append(f"{year:04d}-{month:02d}")
        month += 1
        if month == 13:
            year, month = year + 1, 1
    return out


def _same(before: object, after: object) -> bool:
    if before == after:
        return True
    try:
        return Decimal(str(before)) == Decimal(str(after))
    except (InvalidOperation, ValueError):
        return str(before) == str(after)


def verify_parent_window_preserved(data: VerificationInput):
    """A windowed continuation kept exactly the parent's rows inside its stated window.

    The window and the dropped months are the recipe's claim; this recomputes both
    from `parent_rows`, which the orchestrator reads from the store. Under
    `require_full_coverage` nothing may be dropped at all.
    """

    rule = (
        "Yayımlanan aylar hizalama penceresine eşit olmalı; pencere içindeki her önceki "
        "hücre aynen korunmalı; düşen aylar tam olarak pencere dışındakiler olmalı"
    )
    alignment = data.evidence.get("alignment")
    if data.parent_rows is None or not isinstance(alignment, dict):
        return failed(
            PARENT_WINDOW_ID, rule, failure_code="missing_active_artifact",
            observed="aktif tablo veya hizalama kaydı yok",
        )
    try:
        parent = {_period(row): row for row in data.parent_rows}
        parent_months = [_period(row) for row in data.parent_rows]
        published = [_period(row) for row in data.table_rows]
        window = alignment.get("window") or {}
        expected = _months(str(window.get("start")), str(window.get("end")))
    except (ValueError, TypeError) as exc:
        return not_testable(PARENT_WINDOW_ID, rule, failure_code=FAILURE_CODE, observed=str(exc))
    first = parent_months.index(expected[0]) if expected and expected[0] in parent_months else -1
    if published != expected or first < 0 or parent_months[first : first + len(expected)] != expected:
        return failed(
            PARENT_WINDOW_ID, rule, failure_code="row_keys_changed",
            observed=f"yayımlanan {published[:1]}..{published[-1:]}, pencere {expected[:1]}..{expected[-1:]}",
        )
    dropped = [month for month in parent_months if month not in set(expected)]
    policy = alignment.get("policy")
    if dropped != alignment.get("dropped_months") or len(dropped) != alignment.get("dropped_count"):
        return failed(
            PARENT_WINDOW_ID, rule, failure_code="dropped_months_misreported",
            observed=f"hesaplanan {len(dropped)} düşen ay, kayıtta {alignment.get('dropped_count')}",
        )
    if policy == "require_full_coverage" and dropped:
        return failed(
            PARENT_WINDOW_ID, rule, failure_code="full_coverage_violated",
            observed=f"tam kapsam istendi, {len(dropped)} ay düştü",
        )
    added = [name for name in data.columns if name not in data.parent_columns]
    if added != data.evidence.get("added_columns") or any(
        name not in data.columns for name in data.parent_columns
    ):
        return failed(
            PARENT_WINDOW_ID, rule, failure_code="unexpected_columns_added",
            observed=f"eklenen {added}",
        )
    for row in data.table_rows:
        source = parent[_period(row)]
        for column in data.parent_columns:
            if not _same(source.get(column), row.get(column)):
                return failed(
                    PARENT_WINDOW_ID, rule, failure_code="parent_column_values_changed",
                    observed=f"{_period(row)}: {column} değişti",
                )
    summary = data.summary
    reported = (summary.get("row_count"), summary.get("dropped_count"),
                summary.get("start_month"), summary.get("end_month"),
                summary.get("parent_start_month"), summary.get("parent_end_month"))
    actual = (len(published), len(dropped), expected[0], expected[-1],
              parent_months[0], parent_months[-1])
    if reported != actual:
        return failed(
            PARENT_WINDOW_ID, rule, failure_code="summary_mismatch",
            observed=f"özet {reported}, tablo {actual}",
        )
    return passed(
        PARENT_WINDOW_ID, rule,
        observed=f"{len(published)} ay korundu, {len(dropped)} ay pencere dışında ({policy})",
    )


def verify_external_values(data: VerificationInput):
    """Every appended cell is the extracted observation for its month, under confirmed semantics."""

    rule = (
        "Eklenen her hücre, onaylı dış kaynaktan o ay için çıkarılan gözleme eşit olmalı; "
        "birim, ölçü türü ve kaynak kullanıcı onayıyla uyuşmalı"
    )
    added = data.evidence.get("added_columns")
    observations = data.evidence.get("extracted_observations")
    semantics = data.evidence.get("runtime_column_semantics")
    runtime_series = data.evidence.get("runtime_series")
    if (
        not isinstance(added, list) or len(added) != 1
        or not isinstance(observations, list) or not isinstance(semantics, dict)
        or not isinstance(runtime_series, list)
    ):
        return not_testable(
            EXTERNAL_VALUES_ID, rule, failure_code=FAILURE_CODE, observed="dış seri kanıtı okunamadı"
        )
    column = str(added[0])
    meaning = semantics.get(column)
    record = next(
        (item for item in runtime_series
         if isinstance(item, dict) and isinstance(meaning, dict)
         and item.get("series_id") == meaning.get("series_id")),
        None,
    )
    if (
        data.arguments.get("confirmed") is not True
        or not isinstance(meaning, dict) or record is None
        or record.get("confirmed") is not True
        or meaning.get("unit") != data.arguments.get("unit")
        or meaning.get("stock_or_flow") != data.arguments.get("measure_type")
        or meaning.get("source_url") not in data.sources
    ):
        return failed(
            EXTERNAL_VALUES_ID, rule, failure_code=FAILURE_CODE,
            observed="onaylı semantik veya kaynak bağı uyuşmuyor",
        )
    by_month = {
        str(item.get("period")): item.get("value")
        for item in observations if isinstance(item, dict)
    }
    try:
        for row in data.table_rows:
            month = _period(row)
            if month not in by_month or not _same(by_month[month], row.get(column)):
                return failed(
                    EXTERNAL_VALUES_ID, rule, failure_code=FAILURE_CODE,
                    observed=f"{month}: {column} çıkarılan gözlemle aynı değil",
                )
    except ValueError as exc:
        return not_testable(EXTERNAL_VALUES_ID, rule, failure_code=FAILURE_CODE, observed=str(exc))
    return passed(
        EXTERNAL_VALUES_ID, rule, observed=f"{len(data.table_rows)} hücre kaynak gözlemiyle aynı"
    )
