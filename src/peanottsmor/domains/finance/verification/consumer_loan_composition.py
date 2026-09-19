"""Independent source, arithmetic, and semantics checks for Q05."""

from __future__ import annotations

from decimal import Decimal
from functools import lru_cache
from pathlib import Path

from ....catalog import load_catalog
from ....contracts.orchestration import VerificationCheck
from ....lakehouse import build_series_table, column_name
from ....verification.base import VerificationInput, decimal_of, failed, passed


SHAPE_ID = "consumer_loan.year_end_shape"
RECONCILIATION_ID = "consumer_loan.denominator_reconciliation"
ARITHMETIC_ID = "consumer_loan.arithmetic"
RANKING_ID = "consumer_loan.ranking"
SEMANTICS_ID = "consumer_loan.semantics"
TOLERANCE = Decimal("1")
DECIMAL_TOLERANCE = Decimal("0.00005")
DIRECT_TOTAL = "bddk.consumer_loans.month_end"
CPI = "evds.cpi"
COMPONENTS = (
    ("housing", "Konut", "bddk.housing_loans.month_end"),
    ("vehicle", "Taşıt", "bddk.vehicle_loans.month_end"),
    ("personal", "İhtiyaç", "bddk.personal_loans.month_end"),
)
SERIES_IDS = (DIRECT_TOTAL, *(item[2] for item in COMPONENTS), CPI)
REQUIRED_COLUMNS = (
    "month_start",
    "year",
    "component_id",
    "component_tr",
    "stock_try_million",
    "consumer_loans_total_try_million",
    "direct_total_try_million",
    "direct_total_difference_try_million",
    "share_percent",
    "cpi_2025_100",
    "nominal_yoy_percent",
    "real_yoy_percent",
    "share_rank",
    "rank_change",
)
_REPO_ROOT = Path(__file__).resolve().parents[5]


def _requested_years(data: VerificationInput) -> tuple[int, ...]:
    start = data.arguments.get("start_year")
    end = data.arguments.get("end_year")
    if (
        isinstance(start, bool)
        or isinstance(end, bool)
        or not isinstance(start, int)
        or not isinstance(end, int)
        or start > end
    ):
        raise ValueError("start_year/end_year okunamadı")
    return tuple(range(start, end + 1))


@lru_cache(maxsize=8)
def _source_table(start_year: int, end_year: int):
    return build_series_table(
        SERIES_IDS,
        catalog=load_catalog(_REPO_ROOT),
        repo_root=_REPO_ROOT,
        start_period=f"{start_year:04d}-12",
        end_period=f"{end_year:04d}-12",
    )


def _source_value(row: dict[str, object], series_id: str) -> Decimal:
    return decimal_of(row.get(column_name(series_id)))


def _output_index(data: VerificationInput) -> dict[tuple[int, str], dict[str, object]]:
    indexed: dict[tuple[int, str], dict[str, object]] = {}
    for row in data.table_rows:
        year = row.get("year")
        component = row.get("component_id")
        if isinstance(year, bool) or not isinstance(year, int) or not isinstance(component, str):
            raise ValueError("yıl veya bileşen anahtarı okunamadı")
        key = (year, component)
        if key in indexed:
            raise ValueError(f"yinelenen satır: {key}")
        indexed[key] = dict(row)
    return indexed


def verify_year_end_shape(data: VerificationInput) -> VerificationCheck:
    rule = "Q05 her istenen yıl sonu için konut, taşıt ve ihtiyaç satırını tekil üretmeli"
    try:
        years = _requested_years(data)
        indexed = _output_index(data)
    except ValueError as exc:
        return failed(SHAPE_ID, rule, failure_code="consumer_loan_shape_unreadable", observed=str(exc))
    if data.columns != REQUIRED_COLUMNS:
        return failed(
            SHAPE_ID,
            rule,
            failure_code="consumer_loan_columns_mismatch",
            observed=str(data.columns),
        )
    expected = {(year, item[0]) for year in years for item in COMPONENTS}
    if set(indexed) != expected:
        return failed(
            SHAPE_ID,
            rule,
            failure_code="consumer_loan_year_end_rows_mismatch",
            observed=f"{len(indexed)} satır",
        )
    labels = {item[0]: item[1] for item in COMPONENTS}
    for (year, component), row in indexed.items():
        if row.get("month_start") != f"{year:04d}-12-01" or row.get("component_tr") != labels[component]:
            return failed(
                SHAPE_ID,
                rule,
                failure_code="consumer_loan_row_key_mismatch",
                observed=f"{year}/{component}",
            )
    expected_summary = {
        "start_year": years[0],
        "end_year": years[-1],
        "year_count": len(years),
        "row_count": len(expected),
    }
    if any(data.summary.get(name) != value for name, value in expected_summary.items()):
        return failed(
            SHAPE_ID,
            rule,
            failure_code="consumer_loan_shape_summary_mismatch",
            observed=str({name: data.summary.get(name) for name in expected_summary}),
        )
    return passed(SHAPE_ID, rule, observed=f"{len(years)} yıl, {len(expected)} satır")


def verify_denominator_reconciliation(data: VerificationInput) -> VerificationCheck:
    rule = "Konut + taşıt + ihtiyaç toplamı doğrudan BDDK aylık toplamına en çok 1 milyon TL farkla uzlaşmalı"
    try:
        years = _requested_years(data)
        source = _source_table(years[0], years[-1])
        indexed = _output_index(data)
        exact = 0
        maximum = Decimal("0")
        source_by_year: dict[int, tuple[Decimal, Decimal, Decimal]] = {}
        for row in source.rows:
            direct = _source_value(row, DIRECT_TOTAL)
            derived = sum(
                (_source_value(row, series_id) for _id, _label, series_id in COMPONENTS),
                Decimal("0"),
            )
            difference = derived - direct
            maximum = max(maximum, abs(difference))
            if difference == 0:
                exact += 1
            if abs(difference) > TOLERANCE:
                return failed(
                    RECONCILIATION_ID,
                    rule,
                    failure_code="consumer_loan_denominator_mismatch",
                    observed=f"{row['period']}: {difference}",
                )
            if str(row["period"])[5:7] == "12":
                source_by_year[int(str(row["period"])[:4])] = (direct, derived, difference)
        for year in years:
            direct, derived, difference = source_by_year[year]
            for component, _label, _series_id in COMPONENTS:
                row = indexed[(year, component)]
                if (
                    decimal_of(row.get("direct_total_try_million")) != direct
                    or decimal_of(row.get("consumer_loans_total_try_million")) != derived
                    or decimal_of(row.get("direct_total_difference_try_million")) != difference
                ):
                    raise ValueError(f"{year}/{component} toplam kontrolü yanlış")
    except (ValueError, KeyError) as exc:
        return failed(
            RECONCILIATION_ID,
            rule,
            failure_code="consumer_loan_reconciliation_unreadable",
            observed=str(exc),
        )
    expected_summary = {
        "reconciliation_month_count": len(source.rows),
        "reconciliation_exact_match_month_count": exact,
        "reconciliation_max_abs_diff_try_million": float(maximum),
    }
    if any(data.summary.get(name) != value for name, value in expected_summary.items()):
        return failed(
            RECONCILIATION_ID,
            rule,
            failure_code="consumer_loan_reconciliation_summary_mismatch",
            observed=str({name: data.summary.get(name) for name in expected_summary}),
        )
    return passed(
        RECONCILIATION_ID,
        rule,
        observed=f"{len(source.rows)} ay; en büyük mutlak fark {maximum}",
    )


def verify_arithmetic(data: VerificationInput) -> VerificationCheck:
    rule = "Q05 pay, nominal yıllık değişim ve reel yıllık değişimi resmi yıl sonu stoklarından yeniden hesaplamalı"
    try:
        years = _requested_years(data)
        source = _source_table(years[0], years[-1])
        december = {
            int(str(row["period"])[:4]): row
            for row in source.rows
            if str(row["period"])[5:7] == "12"
        }
        indexed = _output_index(data)
        previous: dict[str, Decimal] = {}
        previous_cpi: Decimal | None = None
        for year in years:
            source_row = december[year]
            cpi = _source_value(source_row, CPI)
            values = {
                component: _source_value(source_row, series_id)
                for component, _label, series_id in COMPONENTS
            }
            total = sum(values.values(), Decimal("0"))
            for component, value in values.items():
                row = indexed[(year, component)]
                expected_share = (value / total * Decimal("100")).quantize(Decimal("0.0001"))
                if abs(decimal_of(row.get("share_percent")) - expected_share) > DECIMAL_TOLERANCE:
                    raise ValueError(f"{year}/{component} payı yanlış")
                if decimal_of(row.get("stock_try_million")) != value or decimal_of(row.get("cpi_2025_100")) != cpi:
                    raise ValueError(f"{year}/{component} kaynak değeri yanlış")
                nominal = row.get("nominal_yoy_percent")
                real = row.get("real_yoy_percent")
                if not previous:
                    if nominal is not None or real is not None:
                        raise ValueError(f"{year}/{component} ilk yıl değişimi null değil")
                else:
                    expected_nominal = ((value / previous[component] - 1) * 100).quantize(Decimal("0.0001"))
                    expected_real = (
                        ((value / cpi) / (previous[component] / previous_cpi) - 1) * 100
                    ).quantize(Decimal("0.0001"))
                    if (
                        abs(decimal_of(nominal) - expected_nominal) > DECIMAL_TOLERANCE
                        or abs(decimal_of(real) - expected_real) > DECIMAL_TOLERANCE
                    ):
                        raise ValueError(f"{year}/{component} yıllık değişimi yanlış")
            previous, previous_cpi = values, cpi
    except (ValueError, KeyError, TypeError) as exc:
        return failed(
            ARITHMETIC_ID,
            rule,
            failure_code="consumer_loan_arithmetic_mismatch",
            observed=str(exc),
        )
    return passed(ARITHMETIC_ID, rule, observed=f"{len(data.table_rows)} satır")


def verify_ranking(data: VerificationInput) -> VerificationCheck:
    rule = "Pay sırası stok büyüklüğünden yeniden kurulmalı ve yıllar arası sıra değişimi doğru sayılmalı"
    try:
        years = _requested_years(data)
        indexed = _output_index(data)
        previous_ranks: dict[str, int] = {}
        changes = 0
        for year in years:
            values = {
                component: decimal_of(indexed[(year, component)].get("stock_try_million"))
                for component, _label, _series_id in COMPONENTS
            }
            ranks = {
                component: 1 + len({other for other in values.values() if other > value})
                for component, value in values.items()
            }
            for component, expected_rank in ranks.items():
                row = indexed[(year, component)]
                if row.get("share_rank") != expected_rank:
                    raise ValueError(f"{year}/{component} sırası yanlış")
                expected_change = None if not previous_ranks else previous_ranks[component] - expected_rank
                if row.get("rank_change") != expected_change:
                    raise ValueError(f"{year}/{component} sıra değişimi yanlış")
                if previous_ranks and expected_change != 0:
                    changes += 1
            previous_ranks = ranks
    except (ValueError, KeyError) as exc:
        return failed(
            RANKING_ID,
            rule,
            failure_code="consumer_loan_ranking_mismatch",
            observed=str(exc),
        )
    if data.summary.get("ranking_change_count") != changes:
        return failed(
            RANKING_ID,
            rule,
            failure_code="consumer_loan_ranking_summary_mismatch",
            observed=str(data.summary.get("ranking_change_count")),
        )
    return passed(RANKING_ID, rule, observed=f"{changes} bileşen-yıl sıra değişimi")


def verify_semantics(data: VerificationInput) -> VerificationCheck:
    rule = "Q05 ay sonu stoklarını kullanmalı, kartları dışlamalı ve TÜFE 2025=100 bazını belgelemeli"
    semantics = data.evidence.get("semantics")
    rules = data.evidence.get("rules")
    expected_series = list(SERIES_IDS)
    valid = (
        isinstance(semantics, dict)
        and semantics.get("individual_credit_cards_included") is False
        and semantics.get("loan_values") == "BDDK monthly end-of-period stocks, TRY million"
        and semantics.get("cpi") == "monthly CPI index, 2025=100"
        and isinstance(rules, dict)
        and rules.get("operational_denominator") == "housing + vehicle + personal"
        and rules.get("direct_total_control") == DIRECT_TOTAL
        and rules.get("reconciliation_tolerance_try_million") == 1.0
        and data.summary.get("cpi_index_base") == "2025=100"
        and data.evidence.get("series_ids") == expected_series
    )
    if not valid:
        return failed(
            SEMANTICS_ID,
            rule,
            failure_code="consumer_loan_semantics_mismatch",
            observed="stok/payda/TÜFE sözleşmesi uyuşmuyor",
        )
    return passed(SEMANTICS_ID, rule, observed="ay sonu stok; kartlar hariç; TÜFE 2025=100")
