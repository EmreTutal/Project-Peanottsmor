"""Checks for an operator applied to the active table as a new version.

`operator.lineage_intact` cannot be bound here, and the reason is the shape of a
continuation rather than a gap: it asserts that the published rows *are* the
operator table's rows, while a continuation publishes the whole parent table
plus one column and hands the operator only the columns it reads. So its three
guarantees are split across the three checks below, each read from material the
recipe cannot shape to agree with itself:

* `parent_preserved` -- against `parent_rows`, which the orchestrator reads from
  the artifact store, not from the recipe: every parent column and month is
  unchanged, and the only addition is the column the evidence names.
* `inputs_match_parent` -- the cells the operator was handed are the parent's
  cells for the same months. Without it, a correct computation over the wrong
  inputs would pass the operator's own recomputation.
* `matches_operator` -- the published column is the operator's column, month for
  month, and the summary counts the recipe reports are the table's.

The arithmetic itself is `operator.*_recomputed`, bound beside these.
"""

from __future__ import annotations

from ..contracts.orchestration import VerificationCheck
from .base import VerificationInput, decimal_of, failed, not_testable, passed

PARENT_PRESERVED_ID = "continuation.parent_preserved"
INPUTS_MATCH_PARENT_ID = "continuation.inputs_match_parent"
MATCHES_OPERATOR_ID = "continuation.matches_operator"

FAILURE_CODE = "operator_continuation_rejected"


def _period(row: dict[str, object]) -> str:
    for name in ("month_start", "period"):
        raw = row.get(name)
        if isinstance(raw, str) and len(raw) >= 7:
            return raw[:7]
    raise ValueError("ay sütunu (month_start/period) okunamadı")


def _empty(value: object) -> bool:
    return value is None or value == ""


def _same(before: object, after: object) -> bool:
    """Equal as published: CSV strings and floats compare as exact decimals."""

    if before == after or (_empty(before) and _empty(after)):
        return True
    if _empty(before) or _empty(after):
        return False
    try:
        return decimal_of(before) == decimal_of(after)
    except ValueError:
        return str(before) == str(after)


def verify_parent_preserved(data: VerificationInput) -> VerificationCheck:
    rule = (
        "Aktif tablonun bütün sütunları, ayları ve değerleri korunmalı; yalnız "
        "kanıtta adı geçen sütunlar, o sırayla eklenmeli"
    )
    if data.parent_rows is None:
        return failed(
            PARENT_PRESERVED_ID, rule, failure_code="missing_active_artifact",
            observed="devam edilecek tablo yok",
        )
    # An operator adds one column and names it `operator_column`; an append of
    # catalog series adds several and lists them in order as `added_columns`.
    declared = data.evidence.get("added_columns")
    expected = (
        [str(item) for item in declared]
        if isinstance(declared, (list, tuple))
        else [str(data.evidence.get("operator_column", ""))]
    )
    added = [name for name in data.columns if name not in data.parent_columns]
    dropped = [name for name in data.parent_columns if name not in data.columns]
    if dropped:
        return failed(
            PARENT_PRESERVED_ID, rule, failure_code="parent_columns_dropped",
            observed=f"düşen sütunlar: {', '.join(dropped)}",
        )
    if not all(expected) or not expected or added != expected:
        return failed(
            PARENT_PRESERVED_ID, rule, failure_code="unexpected_columns_added",
            observed=f"eklenen: {', '.join(added) or 'yok'}; kanıt: {expected}",
        )
    if len(data.table_rows) != len(data.parent_rows):
        return failed(
            PARENT_PRESERVED_ID, rule, failure_code="row_keys_changed",
            observed=f"{len(data.table_rows)} satır, önceki {len(data.parent_rows)}",
        )
    try:
        for index, (before, after) in enumerate(zip(data.parent_rows, data.table_rows)):
            if _period(before) != _period(after):
                return failed(
                    PARENT_PRESERVED_ID, rule, failure_code="row_keys_changed",
                    observed=f"{index}. satır: {_period(before)} -> {_period(after)}",
                )
            for column in data.parent_columns:
                if not _same(before.get(column), after.get(column)):
                    return failed(
                        PARENT_PRESERVED_ID, rule,
                        failure_code="parent_column_values_changed",
                        observed=f"{_period(before)}: {column} değişti",
                    )
    except ValueError as exc:
        return not_testable(
            PARENT_PRESERVED_ID, rule, failure_code="month_keys_unreadable", observed=str(exc)
        )
    return passed(
        PARENT_PRESERVED_ID, rule,
        observed=f"{len(data.parent_columns)} sütun, {len(data.parent_rows)} satır korundu",
    )


def verify_inputs_match_parent(data: VerificationInput) -> VerificationCheck:
    rule = "Operatöre verilen her hücre, aktif tablonun aynı aydaki hücresine eşit olmalı"
    table = data.derived_table
    if table is None or data.parent_rows is None:
        return failed(
            INPUTS_MATCH_PARENT_ID, rule, failure_code=FAILURE_CODE,
            observed="operatör tablosu veya aktif tablo taşınmamış",
        )
    inputs = data.evidence.get("input_columns")
    if not isinstance(inputs, (list, tuple)) or not inputs:
        return failed(
            INPUTS_MATCH_PARENT_ID, rule, failure_code=FAILURE_CODE,
            observed="kanıtta girdi sütunları yok",
        )
    declared = [column.name for column in table.source_columns]
    if declared != [str(item) for item in inputs]:
        return failed(
            INPUTS_MATCH_PARENT_ID, rule, failure_code=FAILURE_CODE,
            observed=f"operatör girdileri {declared}, kanıt {list(inputs)}",
        )
    try:
        parent = {_period(row): row for row in data.parent_rows}
        if len(parent) != len(data.parent_rows) or len(table.rows) != len(parent):
            return failed(
                INPUTS_MATCH_PARENT_ID, rule, failure_code=FAILURE_CODE,
                observed=f"{len(table.rows)} operatör satırı, {len(parent)} aktif ay",
            )
        for row in table.rows:
            month = str(row.get(table.period_column))
            source = parent.get(month)
            if source is None:
                return failed(
                    INPUTS_MATCH_PARENT_ID, rule, failure_code=FAILURE_CODE,
                    observed=f"{month} aktif tabloda yok",
                )
            for column in declared:
                if not _same(source.get(column), row.get(column)):
                    return failed(
                        INPUTS_MATCH_PARENT_ID, rule, failure_code=FAILURE_CODE,
                        observed=f"{month}: {column} aktif tablodakinden farklı",
                    )
    except ValueError as exc:
        return not_testable(
            INPUTS_MATCH_PARENT_ID, rule, failure_code="month_keys_unreadable",
            observed=str(exc),
        )
    return passed(
        INPUTS_MATCH_PARENT_ID, rule, observed=f"{len(table.rows)} ay, {len(declared)} sütun"
    )


def verify_matches_operator(data: VerificationInput) -> VerificationCheck:
    rule = (
        "Yayımlanan yeni sütunun her ayı operatörün o ay için ürettiği değere eşit "
        "olmalı; özet sayaçları tablodan okunanla aynı olmalı"
    )
    table = data.derived_table
    operator_column = str(data.evidence.get("operator_column", ""))
    if table is None or not operator_column:
        return failed(
            MATCHES_OPERATOR_ID, rule, failure_code=FAILURE_CODE,
            observed="operatör tablosu taşınmamış",
        )
    if not table.derived_columns or table.derived_columns[-1].name != operator_column:
        return failed(
            MATCHES_OPERATOR_ID, rule, failure_code=FAILURE_CODE,
            observed=f"{operator_column!r} operatörün ürettiği sütun değil",
        )
    producer = table.derived_columns[-1].producer
    if str(data.evidence.get("operator", "")) != f"{producer.script_id}@{producer.version}":
        return failed(
            MATCHES_OPERATOR_ID, rule, failure_code=FAILURE_CODE,
            observed=f"kanıttaki operatör sütunu üreten {producer.script_id} değil",
        )
    try:
        by_month = {
            str(row[table.period_column]): row.get(operator_column) for row in table.rows
        }
        empty = 0
        months: list[str] = []
        for row in data.table_rows:
            month = _period(row)
            months.append(month)
            if month not in by_month:
                return failed(
                    MATCHES_OPERATOR_ID, rule, failure_code="operator_month_missing",
                    observed=f"{month} operatör tablosunda yok",
                )
            published = row.get(operator_column)
            if _empty(published):
                empty += 1
            if not _same(published, by_month[month]):
                return failed(
                    MATCHES_OPERATOR_ID, rule, failure_code="operator_value_not_carried",
                    observed=f"{month}: yayımlanan {published}, operatör {by_month[month]}",
                )
    except (KeyError, ValueError, ArithmeticError) as exc:
        return not_testable(
            MATCHES_OPERATOR_ID, rule, failure_code="operator_comparison_unreadable",
            observed=str(exc),
        )
    summary = data.summary
    reported = (
        summary.get("new_column"),
        summary.get("row_count"),
        summary.get("empty_cell_count"),
        summary.get("start_month"),
        summary.get("end_month"),
    )
    actual = (operator_column, len(data.table_rows), empty, months[0], months[-1])
    if reported != actual:
        return failed(
            MATCHES_OPERATOR_ID, rule, failure_code="summary_mismatch",
            observed=f"özet {reported}, tablo {actual}",
        )
    return passed(
        MATCHES_OPERATOR_ID, rule, observed=f"{len(data.table_rows)} ay eşleşti, {empty} boş"
    )
