"""Property and metamorphic checks for the Q02 deflated table.

Q02 is a continuation: it must leave the previous table intact and add exactly
one column. So most of these compare against `parent_rows` rather than against a
recomputed value — the claim being checked is preservation.

Two checks are about the arithmetic, and neither recomputes the deflator from
CPI. They use properties that must hold whatever the CPI series says:

* at the reference month the deflator is 1, so real equals nominal;
* real and nominal sit on one side of each other and may cross at most once,
  because the ratio is a single monotone transform of the price index.

A verifier that fetched CPI itself would be re-running the recipe, and would
agree with it for the same reason the recipe was wrong.
"""

from __future__ import annotations

from decimal import Decimal

from ....contracts.orchestration import VerificationCheck
from ....verification.base import (
    VerificationInput,
    decimal_of,
    failed,
    month_key,
    not_applicable,
    passed,
)


COLUMNS_PRESERVED_ID = "deflate.columns_preserved"
ROW_KEYS_ID = "deflate.row_keys_preserved"
BASE_MONTH_IDENTITY_ID = "deflate.base_month_identity"
REFERENCE_MONTH_ID = "deflate.reference_month_matches_request"
DIRECTION_ID = "deflate.real_vs_nominal_direction"
INDEX_BASE_ID = "deflate.index_base"
MATCHES_OPERATOR_ID = "deflate.matches_operator"

NOMINAL_COLUMN = "housing_loans_total_try_million"
REAL_COLUMN_PREFIX = "housing_loans_real_"

#: The recipe rounds to kuruş, so equality is asserted at that resolution.
ROUNDING_TOLERANCE = Decimal("0.01")


def verify_matches_operator(data: VerificationInput) -> VerificationCheck:
    """The published real column is the one `deflate@1.0.0` produced, month for month.

    This closes a seam the migration opened rather than one it invented. Q02
    runs the operator over a lakehouse window keyed on `period`, then copies the
    result onto Q01's rows, which are keyed on `month_start`. Two things can go
    wrong in that copy and neither is arithmetic: a month can pick up another
    month's value, and a month can quietly keep whatever was there before.

    `operator.deflate_recomputed` proves the operator divided correctly and says
    nothing about the copy; the other five Q02 checks read the published table
    and say nothing about the operator. Without this one, a run could pass every
    check with a correctly computed column mapped onto the wrong rows.
    """

    rule = (
        "Yayımlanan reel sütunun her ayı, operatörün o ay için ürettiği değere "
        "eşit olmalı"
    )
    table = data.derived_table
    operator_column = str(data.evidence.get("operator_column", ""))
    if table is None or not operator_column:
        return not_applicable(
            MATCHES_OPERATOR_ID, rule, observed="operatör tablosu taşınmamış"
        )

    real_columns = [
        name for name in data.columns if name.startswith(REAL_COLUMN_PREFIX)
    ]
    if len(real_columns) != 1:
        return failed(
            MATCHES_OPERATOR_ID,
            rule,
            failure_code="real_column_not_identified",
            observed=f"{len(real_columns)} reel sütun bulundu",
        )
    published_column = real_columns[0]

    try:
        by_month = {
            str(row[table.period_column]): row[operator_column] for row in table.rows
        }
        for row in data.table_rows:
            month = month_key(row)
            expected = by_month.get(month)
            if expected is None:
                return failed(
                    MATCHES_OPERATOR_ID,
                    rule,
                    failure_code="operator_month_missing",
                    observed=f"{month} operatör tablosunda yok",
                )
            difference = abs(decimal_of(row[published_column]) - decimal_of(expected))
            if difference > ROUNDING_TOLERANCE:
                return failed(
                    MATCHES_OPERATOR_ID,
                    rule,
                    failure_code="operator_value_not_carried",
                    observed=f"{month}: yayımlanan {row[published_column]}, "
                    f"operatör {expected}",
                )
    except (KeyError, ValueError, ArithmeticError) as exc:
        return failed(
            MATCHES_OPERATOR_ID,
            rule,
            failure_code="operator_comparison_unreadable",
            observed=str(exc),
        )

    return passed(
        MATCHES_OPERATOR_ID, rule, observed=f"{len(data.table_rows)} ay eşleşti"
    )


def verify_columns_preserved(data: VerificationInput) -> VerificationCheck:
    """Previous columns and their values survive; one real column is added."""
    rule = (
        "Önceki tablonun bütün sütunları ve değerleri korunmalı; tek bir reel "
        "sütun eklenmeli"
    )
    if data.parent_rows is None:
        return failed(
            COLUMNS_PRESERVED_ID,
            rule,
            failure_code="missing_active_artifact",
            observed="devam edilecek tablo yok",
        )

    parent = data.parent_columns
    produced = data.columns
    dropped = [column for column in parent if column not in produced]
    if dropped:
        return failed(
            COLUMNS_PRESERVED_ID,
            rule,
            failure_code="parent_columns_dropped",
            observed=f"düşen sütunlar: {', '.join(dropped)}",
        )

    added = [column for column in produced if column not in parent]
    if len(added) != 1 or not added[0].startswith(REAL_COLUMN_PREFIX):
        return failed(
            COLUMNS_PRESERVED_ID,
            rule,
            failure_code="unexpected_columns_added",
            observed=f"eklenen sütunlar: {', '.join(added) or 'yok'}",
        )
    for index, (original, produced_row) in enumerate(zip(data.parent_rows, data.table_rows)):
        for column in parent:
            if column not in produced_row:
                return failed(
                    COLUMNS_PRESERVED_ID, rule, failure_code="parent_columns_dropped",
                    observed=f"{index}. satırda {column} eksik",
                )
            before, after = original[column], produced_row[column]
            equal = before == after
            if not equal:
                try:
                    equal = decimal_of(before) == decimal_of(after)
                except ValueError:
                    equal = str(before) == str(after)
            if not equal:
                return failed(
                    COLUMNS_PRESERVED_ID, rule,
                    failure_code="parent_column_values_changed",
                    observed=f"{index}. satırda {column} değeri değişti",
                )
    return passed(COLUMNS_PRESERVED_ID, rule, observed=added[0])


def verify_row_keys_preserved(data: VerificationInput) -> VerificationCheck:
    """The same months, in the same order, neither added nor dropped."""
    rule = "Satır anahtarları önceki tabloyla aynı sırada ve aynı sayıda olmalı"
    if data.parent_rows is None:
        return failed(
            ROW_KEYS_ID,
            rule,
            failure_code="missing_active_artifact",
            observed="devam edilecek tablo yok",
        )
    try:
        produced = tuple(month_key(row) for row in data.table_rows)
        parent = tuple(month_key(row) for row in data.parent_rows)
    except ValueError as exc:
        return failed(
            ROW_KEYS_ID, rule, failure_code="month_keys_unreadable", observed=str(exc)
        )

    if produced != parent:
        return failed(
            ROW_KEYS_ID,
            rule,
            failure_code="row_keys_changed",
            observed=f"{len(produced)} satır, önceki {len(parent)} satır",
        )
    return passed(ROW_KEYS_ID, rule, observed=f"{len(produced)} satır korundu")


def verify_base_month_identity(data: VerificationInput) -> VerificationCheck:
    """At the reference month the deflator is 1, so real must equal nominal."""
    rule = "Baz ayda reel tutar nominal tutara eşit olmalı (deflatör 1)"
    base_month = data.summary.get("base_month")
    real_column = data.summary.get("real_column")
    if not isinstance(base_month, str) or not isinstance(real_column, str):
        return failed(
            BASE_MONTH_IDENTITY_ID,
            rule,
            failure_code="base_month_not_reported",
            observed=f"base_month={base_month!r} real_column={real_column!r}",
        )

    try:
        row = next(
            (item for item in data.table_rows if month_key(item) == base_month), None
        )
    except ValueError as exc:
        return failed(
            BASE_MONTH_IDENTITY_ID,
            rule,
            failure_code="month_keys_unreadable",
            observed=str(exc),
        )
    if row is None:
        return failed(
            BASE_MONTH_IDENTITY_ID,
            rule,
            failure_code="base_month_not_in_table",
            observed=base_month,
        )
    try:
        nominal = decimal_of(row[NOMINAL_COLUMN])
        real = decimal_of(row[real_column])
    except (KeyError, ValueError) as exc:
        return failed(
            BASE_MONTH_IDENTITY_ID,
            rule,
            failure_code="deflated_columns_unreadable",
            observed=str(exc),
        )

    difference = abs(real - nominal)
    if difference > ROUNDING_TOLERANCE:
        return failed(
            BASE_MONTH_IDENTITY_ID,
            rule,
            failure_code="base_month_identity_broken",
            observed=f"{base_month}: reel {real}, nominal {nominal}",
        )
    return passed(
        BASE_MONTH_IDENTITY_ID, rule, observed=f"{base_month}: fark {difference}"
    )


def verify_reference_month_matches_request(
    data: VerificationInput,
) -> VerificationCheck:
    """A month the user stated must be the month that was used.

    When the question named no month the recipe defaults to the last month of
    the active table. That is a legitimate choice but not a verified one, so it
    is reported rather than quietly passing.
    """
    rule = "Soruda açıkça belirtilen referans ayı, hesapta kullanılan baz ay olmalı"
    used = data.summary.get("base_month")
    requested = data.requested_reference_month

    if requested is None:
        defaulted = bool(data.summary.get("base_month_defaulted"))
        observed = f"soruda ay yok; kullanılan {used}"
        last_month = month_key(data.parent_rows[-1]) if data.parent_rows else None
        if defaulted and used == last_month:
            return not_applicable(REFERENCE_MONTH_ID, rule, observed=observed)
        # No month was asked for, yet one was chosen as if it had been: the
        # constraint the answer reports is not the constraint the user gave.
        return failed(
            REFERENCE_MONTH_ID,
            rule,
            failure_code="explicit_constraint_unbound",
            observed=observed,
        )

    if used != requested or data.summary.get("base_month_defaulted") is not False:
        return failed(
            REFERENCE_MONTH_ID,
            rule,
            failure_code="explicit_constraint_unbound",
            observed=f"istenen {requested}, kullanılan {used}, default={data.summary.get('base_month_defaulted')}",
        )
    return passed(REFERENCE_MONTH_ID, rule, observed=requested)


def verify_index_base(data: VerificationInput) -> VerificationCheck:
    """Index metadata must agree with the pinned CPI series definition."""

    rule = "TÜFE endeks bazı summary ve evidence'ta 2025=100 olarak aynı olmalı"
    summary_base = data.summary.get("cpi_index_base")
    evidence_base = data.evidence.get("index_base")
    if summary_base != "2025=100" or evidence_base != summary_base:
        return failed(
            INDEX_BASE_ID, rule, failure_code="cpi_index_base_mismatch",
            observed=f"summary={summary_base}, evidence={evidence_base}",
        )
    return passed(INDEX_BASE_ID, rule, observed=summary_base)


def verify_real_vs_nominal_direction(data: VerificationInput) -> VerificationCheck:
    """Metamorphic: real and nominal may cross each other at most once.

    Deflating by a single reference month makes real/nominal one monotone
    transform of the price index. Under a price index that does not oscillate,
    the sign of (real - nominal) can therefore change at most once across the
    table. More crossings than that means the deflator was not applied uniformly
    — a per-row or per-period base, for instance, which no formula here allows.
    """
    rule = (
        "Reel ve nominal arasındaki farkın işareti tablo boyunca en fazla bir kez "
        "yön değiştirmeli"
    )
    base_month = data.summary.get("base_month")
    real_column = data.summary.get("real_column")
    if not isinstance(base_month, str) or not isinstance(real_column, str):
        return failed(
            DIRECTION_ID,
            rule,
            failure_code="base_month_not_reported",
            observed=f"base_month={base_month!r} real_column={real_column!r}",
        )

    try:
        signs: list[int] = []
        for row in data.table_rows:
            difference = decimal_of(row[real_column]) - decimal_of(row[NOMINAL_COLUMN])
            if abs(difference) <= ROUNDING_TOLERANCE:
                signs.append(0)
            else:
                signs.append(1 if difference > 0 else -1)
    except (KeyError, ValueError) as exc:
        return failed(
            DIRECTION_ID,
            rule,
            failure_code="deflated_columns_unreadable",
            observed=str(exc),
        )

    non_zero = [sign for sign in signs if sign != 0]
    flips = sum(1 for left, right in zip(non_zero, non_zero[1:]) if left != right)
    if flips > 1:
        return failed(
            DIRECTION_ID,
            rule,
            failure_code="deflator_direction_inconsistent",
            observed=f"{flips} yön değişimi",
        )
    return passed(DIRECTION_ID, rule, observed=f"{flips} yön değişimi")

