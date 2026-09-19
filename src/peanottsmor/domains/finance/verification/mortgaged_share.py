"""Independent source and continuation checks for Q21."""

from __future__ import annotations

from decimal import Decimal
from functools import lru_cache
from pathlib import Path

from ....contracts.orchestration import VerificationCheck
from ....validation import load_housing_dataset
from ....verification.base import VerificationInput, decimal_of, failed, month_key, passed


COLUMNS_ID = "mortgage_share.columns_preserved"
ROWS_ID = "mortgage_share.row_keys_preserved"
ARITHMETIC_ID = "mortgage_share.arithmetic"
RELATION_ID = "mortgage_share.rate_down_relation"
SHARE_COLUMN = "mortgaged_housing_sales_share_percent"
TOLERANCE = Decimal("0.00005")
_REPO_ROOT = Path(__file__).resolve().parents[5]


@lru_cache(maxsize=1)
def _source_rows() -> dict[str, dict[str, str]]:
    dataset = load_housing_dataset(
        _REPO_ROOT,
        required_series=(
            "evds.housing_sales.mortgaged",
            "evds.housing_sales.total",
        ),
    )
    return {row["month_start"][:7]: row for row in dataset.rows}


def _expected_share(month: str) -> Decimal:
    source = _source_rows().get(month)
    if source is None:
        raise ValueError(f"{month} kaynakta yok")
    total = Decimal(source["housing_sales_total_count"])
    if total <= 0:
        raise ValueError(f"{month} toplam satis sifir veya negatif")
    return (Decimal(source["housing_sales_mortgaged_count"]) / total * 100).quantize(
        Decimal("0.0001")
    )


def _rate_decreased(value: object, *, month: str) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str) and value.casefold() in {"true", "false"}:
        return value.casefold() == "true"
    raise ValueError(f"{month} rate_decreased boolean degil: {value!r}")


def verify_columns_preserved(data: VerificationInput) -> VerificationCheck:
    rule = "Q21 onceki tablonun her hucre degerini koruyup yalniz pay sutununu eklemeli"
    if data.parent_rows is None or len(data.parent_rows) != len(data.table_rows):
        return failed(COLUMNS_ID, rule, failure_code="parent_rows_changed")
    parent_columns = tuple(data.parent_rows[0])
    added = [name for name in data.columns if name not in parent_columns]
    if added != [SHARE_COLUMN]:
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
    return passed(COLUMNS_ID, rule, observed=SHARE_COLUMN)


def verify_row_keys_preserved(data: VerificationInput) -> VerificationCheck:
    rule = "Q21 ay anahtarlarini ve satir sirasini onceki tabloyla aynen korumali"
    if data.parent_rows is None:
        return failed(ROWS_ID, rule, failure_code="missing_active_artifact")
    try:
        parent = tuple(month_key(row) for row in data.parent_rows)
        produced = tuple(month_key(row) for row in data.table_rows)
    except ValueError as exc:
        return failed(ROWS_ID, rule, failure_code="month_keys_unreadable", observed=str(exc))
    if parent != produced:
        return failed(ROWS_ID, rule, failure_code="row_keys_changed")
    return passed(ROWS_ID, rule, observed=f"{len(produced)} satir")


def verify_share_arithmetic(data: VerificationInput) -> VerificationCheck:
    rule = "Her ay ipotekli satis payi resmi pay ve toplam satis serilerinden yeniden hesaplanmali"
    try:
        for row in data.table_rows:
            month = month_key(row)
            observed = decimal_of(row.get(SHARE_COLUMN))
            expected = _expected_share(month)
            if abs(observed - expected) > TOLERANCE:
                return failed(
                    ARITHMETIC_ID,
                    rule,
                    failure_code="mortgaged_share_mismatch",
                    observed=f"{month}: {observed} != {expected}",
                )
    except (ValueError, KeyError) as exc:
        return failed(
            ARITHMETIC_ID,
            rule,
            failure_code="mortgaged_share_unreadable",
            observed=str(exc),
        )
    return passed(ARITHMETIC_ID, rule, observed=f"{len(data.table_rows)} ay")


def verify_rate_down_relation(data: VerificationInput) -> VerificationCheck:
    rule = "Faiz dusus aylarindaki pay yonu kaynak paylardan ve aktif tablonun bayragindan yeniden sayilmali"
    if data.parent_rows is None:
        return failed(RELATION_ID, rule, failure_code="missing_active_artifact")
    down = increased = decreased = unchanged = 0
    previous: Decimal | None = None
    try:
        for parent in data.parent_rows:
            month = month_key(parent)
            current = _expected_share(month)
            if _rate_decreased(parent.get("rate_decreased"), month=month):
                if previous is None:
                    raise ValueError(f"{month} icin onceki pay yok")
                down += 1
                if current > previous:
                    increased += 1
                elif current < previous:
                    decreased += 1
                else:
                    unchanged += 1
            previous = current
    except ValueError as exc:
        return failed(
            RELATION_ID, rule, failure_code="rate_down_relation_unreadable", observed=str(exc)
        )
    expected = {
        "rate_down_month_count": down,
        "share_increased_month_count": increased,
        "share_decreased_month_count": decreased,
        "share_unchanged_month_count": unchanged,
    }
    observed = {name: data.summary.get(name) for name in expected}
    if observed != expected or increased + decreased + unchanged != down:
        return failed(
            RELATION_ID,
            rule,
            failure_code="rate_down_relation_mismatch",
            observed=str(observed),
        )
    return passed(RELATION_ID, rule, observed=str(expected))
