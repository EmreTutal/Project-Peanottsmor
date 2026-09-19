"""Independent endpoint, deflation, ranking, and claim checks for Q14."""

from __future__ import annotations

import math
from decimal import Decimal
from functools import lru_cache
from pathlib import Path

from ....catalog import load_catalog
from ....contracts.orchestration import VerificationCheck
from ....lakehouse import build_panel_table, build_series_table, column_name
from ....verification.base import VerificationInput, decimal_of, failed, passed


SHAPE_ID = "province_real_growth.panel_endpoints"
ARITHMETIC_ID = "province_real_growth.deflation_growth"
RANKING_ID = "province_real_growth.ranking_ties"
SEMANTICS_ID = "province_real_growth.robustness_claims"
CREDIT = "finturk.per_capita.cash_credit"
DEPOSIT = "finturk.per_capita.total_deposits"
CPI = "evds.cpi"
EXPECTED_PROVINCES = 81
GROUP_SIZE = 10
DISPLAY_TOLERANCE = Decimal("0.0000005")
REQUIRED_COLUMNS = (
    "month_start",
    "end_month",
    "entity",
    "measure",
    "rank_desc",
    "start_real_try_per_person",
    "end_real_try_per_person",
    "real_change_try_per_person",
    "cumulative_real_growth_percent",
    "annualized_real_growth_percent",
    "in_both_top_groups",
)
_REPO_ROOT = Path(__file__).resolve().parents[5]


def _arguments(data: VerificationInput) -> tuple[int, int, int, int, str, str, Decimal]:
    names = ("start_year", "start_quarter", "end_year", "end_quarter")
    values: list[int] = []
    defaults = {"start_year": 2021, "start_quarter": 1, "end_year": 2026, "end_quarter": 2}
    for name in names:
        value = data.arguments.get(name, defaults[name])
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValueError(f"{name} okunamadı")
        values.append(value)
    sy, sq, ey, eq = values
    if not 1 <= sq <= 4 or not 1 <= eq <= 4 or (sy, sq) >= (ey, eq):
        raise ValueError("geçersiz çeyrek aralığı")
    start, end = f"{sy:04d}-{sq * 3:02d}", f"{ey:04d}-{eq * 3:02d}"
    years = Decimal((ey - sy) * 4 + eq - sq) / Decimal("4")
    return sy, sq, ey, eq, start, end, years


@lru_cache(maxsize=8)
def _source(start: str, end: str):
    catalog = load_catalog(_REPO_ROOT)
    panel = build_panel_table(
        (CREDIT, DEPOSIT),
        catalog=catalog,
        repo_root=_REPO_ROOT,
        start_period=start,
        end_period=end,
    )
    cpi = build_series_table(
        (CPI,),
        catalog=catalog,
        repo_root=_REPO_ROOT,
        start_period=start,
        end_period=end,
    )
    return panel, cpi


def _expected(data: VerificationInput):
    _sy, _sq, _ey, _eq, start, end, years = _arguments(data)
    panel, cpi_table = _source(start, end)
    cpi_rows = {str(row[cpi_table.period_column]): row for row in cpi_table.rows}
    start_cpi = decimal_of(cpi_rows[start][column_name(CPI)])
    end_cpi = decimal_of(cpi_rows[end][column_name(CPI)])
    if start_cpi <= 0 or end_cpi <= 0:
        raise ValueError("pozitif TÜFE uç ayı yok")

    endpoints: dict[str, dict[str, dict[str, object]]] = {}
    for row in panel.rows:
        period = str(row[panel.period_column])
        if period in {start, end}:
            endpoints.setdefault(str(row[panel.entity_column]), {})[period] = row

    eligible: dict[str, dict[str, Decimal]] = {}
    excluded: list[dict[str, str]] = []
    for entity in sorted(panel.entities):
        pair = endpoints.get(entity, {})
        if start not in pair or end not in pair:
            excluded.append({"entity": entity, "reason": "missing_exact_endpoint"})
            continue
        raw = {
            "credit_start": pair[start].get(column_name(CREDIT)),
            "credit_end": pair[end].get(column_name(CREDIT)),
            "deposit_start": pair[start].get(column_name(DEPOSIT)),
            "deposit_end": pair[end].get(column_name(DEPOSIT)),
        }
        if any(value is None for value in raw.values()):
            excluded.append({"entity": entity, "reason": "missing_measure_endpoint"})
            continue
        values = {name: decimal_of(value) for name, value in raw.items()}
        if any(value <= 0 for value in values.values()):
            excluded.append({"entity": entity, "reason": "nonpositive_measure_endpoint"})
            continue
        eligible[entity] = values

    calculated: dict[str, dict[str, dict[str, Decimal]]] = {"credit": {}, "deposit": {}}
    for entity, values in eligible.items():
        for measure in ("credit", "deposit"):
            nominal_start = values[f"{measure}_start"]
            nominal_end = values[f"{measure}_end"]
            real_start = nominal_start * Decimal("100") / start_cpi
            real_end = nominal_end * Decimal("100") / end_cpi
            growth = (real_end / real_start - Decimal("1")) * Decimal("100")
            annualized = Decimal(
                str((math.pow(float(real_end / real_start), 1.0 / float(years)) - 1.0) * 100.0)
            )
            calculated[measure][entity] = {
                "real_start": real_start,
                "real_end": real_end,
                "change": real_end - real_start,
                "growth": growth,
                "annualized": annualized,
            }
    selected: dict[str, set[str]] = {}
    for measure in ("credit", "deposit"):
        ordered = sorted(
            (values["growth"] for values in calculated[measure].values()), reverse=True
        )
        threshold = ordered[GROUP_SIZE - 1]
        selected[measure] = {
            entity
            for entity, values in calculated[measure].items()
            if values["growth"] >= threshold
        }
    return start, end, start_cpi, end_cpi, eligible, excluded, calculated, selected


def _rows(data: VerificationInput) -> dict[tuple[str, str], dict[str, object]]:
    indexed: dict[tuple[str, str], dict[str, object]] = {}
    for row in data.table_rows:
        key = (str(row.get("measure", "")), str(row.get("entity", "")))
        if not all(key) or key in indexed:
            raise ValueError(f"geçersiz/yinelenen satır: {key}")
        indexed[key] = dict(row)
    return indexed


def verify_panel_endpoints(data: VerificationInput) -> VerificationCheck:
    rule = "Q14 tam 2021-Q1/2026-Q2 uçlarını ve ortak, imputasyonsuz il evrenini kullanmalı"
    try:
        sy, sq, ey, eq, start, end, _years = _arguments(data)
        _s, _e, _scpi, _ecpi, eligible, excluded, _calc, selected = _expected(data)
        rows = _rows(data)
        expected_keys = {
            (measure, entity)
            for measure in ("credit", "deposit")
            for entity in selected[measure]
        }
        if data.columns != REQUIRED_COLUMNS:
            raise ValueError(f"kolonlar yanlış: {data.columns}")
        if set(rows) != expected_keys:
            raise ValueError(f"satırlar yanlış: beklenen={len(expected_keys)}, gözlenen={len(rows)}")
        for row in rows.values():
            if row.get("month_start") != f"{start}-01" or row.get("end_month") != end:
                raise ValueError("uç dönem anahtarı yanlış")
        coverage = "complete" if len(eligible) == EXPECTED_PROVINCES and not excluded else "partial_result"
        expected_summary = {
            "start_period": f"{sy:04d}-Q{sq}",
            "end_period": f"{ey:04d}-Q{eq}",
            "start_cpi_month": start,
            "end_cpi_month": end,
            "coverage_status": coverage,
            "expected_province_count": EXPECTED_PROVINCES,
            "eligible_province_count": len(eligible),
            "excluded_entity_count": len(excluded),
            "credit_top_count": len(selected["credit"]),
            "deposit_top_count": len(selected["deposit"]),
            "overlap_count": len(selected["credit"] & selected["deposit"]),
            "population_robustness_status": "not_testable",
        }
        if any(data.summary.get(name) != value for name, value in expected_summary.items()):
            raise ValueError("özet kaynakla uyuşmuyor")
        coverage_evidence = data.evidence.get("coverage")
        if coverage_evidence != {
            "status": coverage,
            "expected_province_count": EXPECTED_PROVINCES,
            "eligible_province_count": len(eligible),
            "excluded_entities": excluded,
            "imputation": False,
        }:
            raise ValueError("kapsama kanıtı yanlış")
    except (ValueError, KeyError, IndexError, TypeError) as exc:
        return failed(SHAPE_ID, rule, failure_code="province_real_growth_endpoint_mismatch", observed=str(exc))
    return passed(SHAPE_ID, rule, observed=f"{len(eligible)} ortak il; {start}..{end}")


def verify_deflation_growth(data: VerificationInput) -> VerificationCheck:
    rule = "Q14 kişi başı nominal değerleri aynı ay TÜFE'siyle 2025 fiyatlarına çevirmeli ve uçtan uca büyümeyi yeniden hesaplamalı"
    try:
        start, end, start_cpi, end_cpi, eligible, _excluded, calculated, selected = _expected(data)
        rows = _rows(data)
        raw_rows = data.evidence.get("source_values")
        if not isinstance(raw_rows, list):
            raise ValueError("kaynak değer kanıtı yok")
        raw = {
            (str(row.get("measure")), str(row.get("entity"))): row
            for row in raw_rows
            if isinstance(row, dict)
        }
        for measure in ("credit", "deposit"):
            for entity in selected[measure]:
                row = rows[(measure, entity)]
                values = calculated[measure][entity]
                comparisons = {
                    "start_real_try_per_person": values["real_start"],
                    "end_real_try_per_person": values["real_end"],
                    "real_change_try_per_person": values["change"],
                    "cumulative_real_growth_percent": values["growth"],
                    "annualized_real_growth_percent": values["annualized"],
                }
                for name, expected in comparisons.items():
                    if abs(decimal_of(row.get(name)) - expected) > DISPLAY_TOLERANCE:
                        raise ValueError(f"{entity}/{measure}: {name} yanlış")
                source = raw.get((measure, entity))
                if (
                    source is None
                    or decimal_of(source.get("start_nominal_try_per_person"))
                    != eligible[entity][f"{measure}_start"]
                    or decimal_of(source.get("end_nominal_try_per_person"))
                    != eligible[entity][f"{measure}_end"]
                    or decimal_of(source.get("growth_percent_unrounded")) != values["growth"]
                ):
                    raise ValueError(f"{entity}/{measure}: tam hassasiyetli kaynak kanıtı yanlış")
        if data.evidence.get("cpi") != {
            "start_month": start,
            "start_value": str(start_cpi),
            "end_month": end,
            "end_value": str(end_cpi),
        }:
            raise ValueError("TÜFE kanıtı yanlış")
        if data.evidence.get("units") != {
            "source": "nominal_TRY_per_person",
            "real": "constant_2025_TRY_per_person",
            "growth": "percent",
            "cpi_index_base": "2025=100",
        }:
            raise ValueError("birim sözleşmesi yanlış")
    except (ValueError, KeyError, TypeError) as exc:
        return failed(ARITHMETIC_ID, rule, failure_code="province_real_growth_arithmetic_mismatch", observed=str(exc))
    return passed(ARITHMETIC_ID, rule, observed=f"TÜFE {start_cpi}->{end_cpi}; {len(rows)} satır")


def verify_ranking_ties(data: VerificationInput) -> VerificationCheck:
    rule = "Q14 iki ölçüyü ayrı sıralamalı, tam hassasiyetli onuncu sıra eşitliklerini korumalı ve mutlak farkı yalnız sunumda kullanmalı"
    try:
        _start, _end, _scpi, _ecpi, _eligible, _excluded, calculated, selected = _expected(data)
        rows = _rows(data)
        overlap = selected["credit"] & selected["deposit"]
        expected_order: list[tuple[str, str]] = []
        for measure in ("credit", "deposit"):
            growths = [values["growth"] for values in calculated[measure].values()]
            ordered_entities = sorted(
                selected[measure],
                key=lambda entity: (
                    -calculated[measure][entity]["growth"],
                    -calculated[measure][entity]["change"],
                    entity,
                ),
            )
            expected_order.extend((measure, entity) for entity in ordered_entities)
            for entity in ordered_entities:
                row = rows[(measure, entity)]
                growth = calculated[measure][entity]["growth"]
                rank = 1 + sum(other > growth for other in growths)
                if row.get("rank_desc") != rank or row.get("in_both_top_groups") != (entity in overlap):
                    raise ValueError(f"{entity}/{measure}: sıra veya kesişim yanlış")
        observed_order = [(str(row["measure"]), str(row["entity"])) for row in data.table_rows]
        if observed_order != expected_order:
            raise ValueError("eşitlik içi sunum sırası yanlış")
        if data.evidence.get("top_group_overlap") != sorted(overlap):
            raise ValueError("kesişim kanıtı yanlış")
    except (ValueError, KeyError, TypeError) as exc:
        return failed(RANKING_ID, rule, failure_code="province_real_growth_ranking_mismatch", observed=str(exc))
    return passed(
        RANKING_ID,
        rule,
        observed=f"kredi={len(selected['credit'])}, mevduat={len(selected['deposit'])}, ortak={len(overlap)}",
    )


def verify_robustness_claims(data: VerificationInput) -> VerificationCheck:
    rule = "Q14 TÜİK uyumsuzluğunu not_testable bırakmalı, harita uydurmamalı ve yalnız betimsel iddia yayımlamalı"
    expected_robustness = {
        "status": "not_testable",
        "reason_code": "exact_2026q2_tuik_population_unavailable",
        "source_frequency": "annual",
        "latest_verified_reference_date": "2025-12-31",
        "projection_or_interpolation_used": False,
        "primary_result_affected": False,
    }
    expected_map = {
        "status": "limitation",
        "code": "map_limitation",
        "reason_tr": "Depoda doğrulanmış il-geometri kimlik eşlemesi bulunmuyor.",
        "fallback_used": False,
    }
    try:
        if data.evidence.get("population_robustness") != expected_robustness:
            raise ValueError("TÜİK sağlamlık durumu yanlış veya tahminle doldurulmuş")
        if data.evidence.get("map") != expected_map:
            raise ValueError("güvenilmez harita/fallback yayımlandı")
        rules = data.evidence.get("rules")
        if not isinstance(rules, dict) or rules.get("claim_level") != "descriptive":
            raise ValueError("betimsel iddia sınırı yok")
        if rules.get("missing") != "exclude_no_imputation" or rules.get("entity_universe") != "shared_complete_case_credit_and_deposit":
            raise ValueError("eksik değer veya il evreni politikası yanlış")
        warnings = " ".join(data.warnings_tr).casefold()
        forbidden = ("neden oldu", "sebep oldu", "yol açtı", "nedensellik kanıtlandı")
        if any(phrase in warnings for phrase in forbidden):
            raise ValueError("nedensel dil yayımlandı")
    except (ValueError, TypeError) as exc:
        return failed(SEMANTICS_ID, rule, failure_code="province_real_growth_semantics_mismatch", observed=str(exc))
    return passed(SEMANTICS_ID, rule, observed="TÜİK not_testable; harita limitation; iddia betimsel")
