"""Independent source and continuation checks for Q03's KFE append step."""

from __future__ import annotations

from decimal import Decimal
from functools import lru_cache
from pathlib import Path

from ....contracts.orchestration import VerificationCheck
from ....validation import load_housing_dataset
from ....verification.base import VerificationInput, decimal_of, failed, month_key, passed


COLUMNS_ID = "housing_price_index.columns_preserved"
ROWS_ID = "housing_price_index.row_keys_preserved"
VALUES_ID = "housing_price_index.source_values"
SUMMARY_ID = "housing_price_index.summary"
KFE_COLUMN = "housing_price_index"
TOLERANCE = Decimal("0.0000001")
_REPO_ROOT = Path(__file__).resolve().parents[5]


@lru_cache(maxsize=1)
def _source_rows() -> dict[str, Decimal]:
    dataset = load_housing_dataset(
        _REPO_ROOT, required_series=("evds.housing_price_index",)
    )
    return {
        row["month_start"][:7]: Decimal(row[KFE_COLUMN]) for row in dataset.rows
    }


def verify_columns_preserved(data: VerificationInput) -> VerificationCheck:
    rule = "Q03 onceki tablonun her hucre degerini koruyup yalniz KFE sutununu eklemeli"
    if data.parent_rows is None or len(data.parent_rows) != len(data.table_rows):
        return failed(COLUMNS_ID, rule, failure_code="parent_rows_changed")
    parent_columns = tuple(data.parent_rows[0])
    added = [name for name in data.columns if name not in parent_columns]
    if added != [KFE_COLUMN]:
        return failed(
            COLUMNS_ID, rule, failure_code="unexpected_columns", observed=str(added)
        )
    for index, (parent, produced) in enumerate(
        zip(data.parent_rows, data.table_rows, strict=True)
    ):
        for column, before in parent.items():
            if produced.get(column) != before:
                return failed(
                    COLUMNS_ID,
                    rule,
                    failure_code="parent_column_values_changed",
                    observed=f"{index}. satir {column}",
                )
    return passed(COLUMNS_ID, rule, observed=KFE_COLUMN)


def verify_row_keys_preserved(data: VerificationInput) -> VerificationCheck:
    rule = "Q03 ay anahtarlarini ve satir sirasini onceki tabloyla aynen korumali"
    if data.parent_rows is None:
        return failed(ROWS_ID, rule, failure_code="missing_active_artifact")
    try:
        parent = tuple(month_key(row) for row in data.parent_rows)
        produced = tuple(month_key(row) for row in data.table_rows)
    except ValueError as exc:
        return failed(
            ROWS_ID, rule, failure_code="month_keys_unreadable", observed=str(exc)
        )
    if parent != produced:
        return failed(ROWS_ID, rule, failure_code="row_keys_changed")
    return passed(ROWS_ID, rule, observed=f"{len(produced)} satir")


def verify_source_values(data: VerificationInput) -> VerificationCheck:
    rule = "Her aylik KFE degeri gozden gecirilmis EVDS serisinden yeniden okunmali"
    source = _source_rows()
    try:
        for row in data.table_rows:
            month = month_key(row)
            observed = decimal_of(row.get(KFE_COLUMN))
            expected = source[month]
            if abs(observed - expected) > TOLERANCE:
                return failed(
                    VALUES_ID,
                    rule,
                    failure_code="housing_price_index_mismatch",
                    observed=f"{month}: {observed} != {expected}",
                )
    except (ValueError, KeyError) as exc:
        return failed(
            VALUES_ID,
            rule,
            failure_code="housing_price_index_unreadable",
            observed=str(exc),
        )
    return passed(VALUES_ID, rule, observed=f"{len(data.table_rows)} ay")


def verify_summary(data: VerificationInput) -> VerificationCheck:
    rule = "Q03 ozeti yayinlanan KFE tablosunun donemini ve uc degerlerini yansitmali"
    try:
        first = data.table_rows[0]
        last = data.table_rows[-1]
        expected = {
            "month_count": len(data.table_rows),
            "start_month": month_key(first),
            "end_month": month_key(last),
            "index_column": KFE_COLUMN,
            "opening_index": float(decimal_of(first.get(KFE_COLUMN))),
            "closing_index": float(decimal_of(last.get(KFE_COLUMN))),
        }
    except ValueError as exc:
        return failed(
            SUMMARY_ID, rule, failure_code="housing_price_index_summary_unreadable", observed=str(exc)
        )
    observed = {name: data.summary.get(name) for name in expected}
    if observed != expected:
        return failed(
            SUMMARY_ID,
            rule,
            failure_code="housing_price_index_summary_mismatch",
            observed=str(observed),
        )
    return passed(SUMMARY_ID, rule, observed=str(expected))
