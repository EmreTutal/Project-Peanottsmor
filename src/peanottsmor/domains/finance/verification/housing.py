"""Property checks for the Q01 housing-credit table.

The recipe counts how many months the rate fell and how many of those months the
credit stock failed to rise. Those two numbers are the answer's only quantified
claims, so `verify_rate_counters` recomputes both from the published columns in
a loop written here, and compares. Nothing in this module imports the recipe:
if both used the same helper they would agree while both were wrong.
"""

from __future__ import annotations

from ....contracts.orchestration import VerificationCheck
from ....verification.base import (
    VerificationInput,
    decimal_of,
    failed,
    month_key,
    month_range,
    passed,
)


ROW_COUNT_ID = "housing.row_count"
MONTH_KEYS_ID = "housing.month_keys"
RATE_COUNTERS_ID = "housing.rate_counters"
NOMINAL_WARNING_ID = "housing.nominal_warning"

CREDIT_COLUMN = "housing_loans_total_try_million"
RATE_COLUMN = "housing_loan_rate_percent"


def verify_row_count(data: VerificationInput) -> VerificationCheck:
    """The table covers exactly the months the question asked for."""
    rule = (
        "Tablo, istenen başlangıç ve bitiş ayları arasındaki her ayı tam olarak "
        "bir kez taşımalı"
    )
    start = data.arguments.get("start_month")
    end = data.arguments.get("end_month")
    if not isinstance(start, str) or not isinstance(end, str):
        return failed(
            ROW_COUNT_ID,
            rule,
            failure_code="requested_period_missing",
            observed=f"start={start!r} end={end!r}",
        )

    expected = month_range(start, end)
    if len(data.table_rows) != len(expected):
        return failed(
            ROW_COUNT_ID,
            rule,
            failure_code="row_count_mismatch",
            observed=f"{len(data.table_rows)} satır, beklenen {len(expected)}",
        )
    return passed(ROW_COUNT_ID, rule, observed=len(data.table_rows))


def verify_month_keys(data: VerificationInput) -> VerificationCheck:
    """The months are the right ones, in order, with no gap and no repeat."""
    rule = (
        "Ay anahtarları artan sırada, boşluksuz ve tekrarsız olmalı; "
        "istenen dönemle birebir eşleşmeli"
    )
    start = data.arguments.get("start_month")
    end = data.arguments.get("end_month")
    if not isinstance(start, str) or not isinstance(end, str):
        return failed(
            MONTH_KEYS_ID,
            rule,
            failure_code="requested_period_missing",
            observed=f"start={start!r} end={end!r}",
        )

    try:
        observed = tuple(month_key(row) for row in data.table_rows)
    except ValueError as exc:
        return failed(
            MONTH_KEYS_ID, rule, failure_code="month_keys_unreadable", observed=str(exc)
        )

    expected = month_range(start, end)
    if observed != expected:
        return failed(
            MONTH_KEYS_ID,
            rule,
            failure_code="month_keys_mismatch",
            observed=_first_difference(observed, expected),
        )
    if any(str(row.get("month_start", ""))[8:10] != "01" for row in data.table_rows):
        return failed(
            MONTH_KEYS_ID,
            rule,
            failure_code="month_keys_not_first_of_month",
            observed="month_start ayın ilk günü değil",
        )
    return passed(MONTH_KEYS_ID, rule, observed=f"{observed[0]}..{observed[-1]}")


def verify_rate_counters(data: VerificationInput) -> VerificationCheck:
    """Recount the two claimed numbers from the table itself.

    This is the reference oracle: a second, independent implementation of the
    rule stated in the answer. It reads only the nominal credit and rate columns
    and ignores the recipe's own delta and flag columns, so a bug in those shows
    up here as a disagreement instead of being confirmed.
    """
    rule = (
        "Faizin düştüğü ay sayısı ve bu aylardan kredinin artmadığı ay sayısı, "
        "tablodan bağımsız yeniden hesapla birebir aynı çıkmalı"
    )
    try:
        rate_down = 0
        rate_down_credit_flat = 0
        exception_months: list[str] = []
        rows = data.table_rows
        for previous, current in zip(rows, rows[1:]):
            rate_delta = decimal_of(current[RATE_COLUMN]) - decimal_of(
                previous[RATE_COLUMN]
            )
            credit_delta = decimal_of(current[CREDIT_COLUMN]) - decimal_of(
                previous[CREDIT_COLUMN]
            )
            if rate_delta < 0:
                rate_down += 1
                if credit_delta <= 0:
                    rate_down_credit_flat += 1
                    exception_months.append(month_key(current))
    except (KeyError, ValueError) as exc:
        return failed(
            RATE_COUNTERS_ID,
            rule,
            failure_code="counter_columns_unreadable",
            observed=str(exc),
        )

    claimed_down = data.summary.get("rate_decreased_month_count")
    claimed_flat = data.summary.get("rate_down_credit_not_increased_month_count")
    claimed_months = list(data.summary.get("rate_down_credit_not_increased_months", []))

    disagreements: list[str] = []
    if claimed_down != rate_down:
        disagreements.append(f"faiz düşüşü {claimed_down} iddia, {rate_down} sayıldı")
    if claimed_flat != rate_down_credit_flat:
        disagreements.append(
            f"istisna {claimed_flat} iddia, {rate_down_credit_flat} sayıldı"
        )
    if claimed_months != exception_months:
        disagreements.append("istisna ayların listesi uyuşmuyor")

    if disagreements:
        return failed(
            RATE_COUNTERS_ID,
            rule,
            failure_code="counter_disagreement",
            observed="; ".join(disagreements),
        )
    return passed(
        RATE_COUNTERS_ID,
        rule,
        observed=f"{rate_down} faiz düşüşü, {rate_down_credit_flat} istisna",
    )


def verify_nominal_warning(data: VerificationInput) -> VerificationCheck:
    """Nominal TRY levels must be labelled as such.

    The property is checked, not the exact sentence: the warning has to say the
    figures are nominal and not inflation-adjusted. Comparing against the
    recipe's own constant would only prove the constant was copied.
    """
    rule = (
        "Nominal TL tutarları için, enflasyondan arındırılmamış olduklarını "
        "söyleyen bir uyarı bulunmalı"
    )
    joined = " ".join(data.warnings_tr).lower()
    says_nominal = "nominal" in joined
    says_unadjusted = "arındırılmamış" in joined or "enflasyondan" in joined
    if not (says_nominal and says_unadjusted):
        return failed(
            NOMINAL_WARNING_ID,
            rule,
            failure_code="nominal_warning_missing",
            observed=f"{len(data.warnings_tr)} uyarı, nominal uyarısı yok",
        )
    return passed(NOMINAL_WARNING_ID, rule, observed=f"{len(data.warnings_tr)} uyarı")


def _first_difference(observed: tuple[str, ...], expected: tuple[str, ...]) -> str:
    for index, (left, right) in enumerate(zip(observed, expected)):
        if left != right:
            return f"{index}. ayda {left} bulundu, {right} bekleniyordu"
    return f"{len(observed)} ay bulundu, {len(expected)} bekleniyordu"

