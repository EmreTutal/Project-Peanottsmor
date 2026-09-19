"""Independent source, unit, ranking, map, and claim checks for Q13."""

from __future__ import annotations

import unicodedata
from decimal import Decimal
from functools import lru_cache
from pathlib import Path

from ....catalog import load_catalog
from ....contracts.orchestration import VerificationCheck
from ....lakehouse import build_panel_table, column_name
from ....verification.base import VerificationInput, decimal_of, failed, passed


SHAPE_ID = "province_credit_deposit.panel_shape"
ARITHMETIC_ID = "province_credit_deposit.arithmetic_units"
RANKING_ID = "province_credit_deposit.ranking_ties"
SEMANTICS_ID = "province_credit_deposit.map_claim_semantics"
TOTAL_CREDIT = "finturk.credits.total_cash"
TOTAL_DEPOSIT = "finturk.deposits.total"
CASH = "finturk.credits.cash"
NPL = "finturk.credits.npl"
SERIES_IDS = (TOTAL_CREDIT, TOTAL_DEPOSIT, CASH, NPL)
EXPECTED_PROVINCES = 81
GROUP_SIZE = 10
DISPLAY_TOLERANCE = Decimal("0.0000005")
REQUIRED_COLUMNS = (
    "month_start",
    "period_label",
    "entity",
    "row_type",
    "ratio_group",
    "ratio_rank_desc",
    "total_credit_try_million",
    "total_deposit_try_million",
    "credit_deposit_ratio_percent",
)
_REPO_ROOT = Path(__file__).resolve().parents[5]


def _normalise(value: str) -> str:
    folded = unicodedata.normalize("NFKD", value.casefold())
    return "".join(ch for ch in folded if not unicodedata.combining(ch)).replace("ı", "i")


def _period(data: VerificationInput) -> tuple[int, int, str]:
    year, quarter = data.arguments.get("year"), data.arguments.get("quarter")
    if (
        isinstance(year, bool)
        or not isinstance(year, int)
        or isinstance(quarter, bool)
        or not isinstance(quarter, int)
        or not 1 <= quarter <= 4
    ):
        raise ValueError("year/quarter okunamadı")
    return year, quarter, f"{year:04d}-{quarter * 3:02d}"


@lru_cache(maxsize=16)
def _source_table(period: str):
    return build_panel_table(
        SERIES_IDS,
        catalog=load_catalog(_REPO_ROOT),
        repo_root=_REPO_ROOT,
        start_period=period,
        end_period=period,
    )


def _source_rows(data: VerificationInput):
    _year, _quarter, period = _period(data)
    table = _source_table(period)
    aggregates = set(table.aggregate_entities)
    rows: dict[str, tuple[Decimal, Decimal, Decimal, Decimal]] = {}
    for row in table.rows:
        entity = str(row[table.entity_column])
        credit = decimal_of(row.get(column_name(TOTAL_CREDIT)))
        deposit = decimal_of(row.get(column_name(TOTAL_DEPOSIT)))
        cash = decimal_of(row.get(column_name(CASH)))
        npl = decimal_of(row.get(column_name(NPL)))
        rows[entity] = (credit, deposit, cash, npl)
    return table, aggregates, rows


def _reserved(entity: str, aggregates: set[str]) -> bool:
    return entity in aggregates or _normalise(entity) in {"yurt disi", "toplam"}


def _valid_source(data: VerificationInput):
    table, aggregates, rows = _source_rows(data)
    valid = {
        entity: (credit, deposit, credit / deposit * Decimal("100"))
        for entity, (credit, deposit, _cash, _npl) in rows.items()
        if not _reserved(entity, aggregates) and deposit > 0
    }
    context = {
        entity: (credit, deposit, credit / deposit * Decimal("100"))
        for entity, (credit, deposit, _cash, _npl) in rows.items()
        if _reserved(entity, aggregates) and deposit > 0
    }
    return table, rows, valid, context


def _output(data: VerificationInput) -> dict[str, dict[str, object]]:
    indexed: dict[str, dict[str, object]] = {}
    for row in data.table_rows:
        entity = row.get("entity")
        if not isinstance(entity, str) or not entity or entity in indexed:
            raise ValueError(f"geçersiz/yinelenen entity: {entity!r}")
        indexed[entity] = dict(row)
    return indexed


def _expected_groups(valid: dict[str, tuple[Decimal, Decimal, Decimal]]):
    ratios = [values[2] for values in valid.values()]
    top_threshold = sorted(ratios, reverse=True)[min(GROUP_SIZE, len(ratios)) - 1]
    bottom_threshold = sorted(ratios)[min(GROUP_SIZE, len(ratios)) - 1]
    groups: dict[str, str] = {}
    for entity, (_credit, _deposit, ratio) in valid.items():
        top, bottom = ratio >= top_threshold, ratio <= bottom_threshold
        if top or bottom:
            groups[entity] = (
                "highest_and_lowest" if top and bottom else "highest" if top else "lowest"
            )
    return groups


def verify_panel_shape(data: VerificationInput) -> VerificationCheck:
    rule = "Q13 tek çeyreği korumalı, geçerli illeri saymalı ve toplam/Yurt Dışı satırlarını il evreninden ayırmalı"
    try:
        year, quarter, period = _period(data)
        _table, _source, valid, context = _valid_source(data)
        output = _output(data)
        groups = _expected_groups(valid)
    except (ValueError, KeyError, IndexError) as exc:
        return failed(SHAPE_ID, rule, failure_code="province_panel_shape_unreadable", observed=str(exc))
    if data.columns != REQUIRED_COLUMNS:
        return failed(SHAPE_ID, rule, failure_code="province_panel_columns_mismatch", observed=str(data.columns))
    expected_entities = set(groups) | set(context)
    if set(output) != expected_entities:
        return failed(
            SHAPE_ID,
            rule,
            failure_code="province_panel_rows_mismatch",
            observed=f"beklenen={len(expected_entities)}, gözlenen={len(output)}",
        )
    for entity, row in output.items():
        expected_type = "aggregate_context" if entity in context else "province"
        if (
            row.get("month_start") != f"{period}-01"
            or row.get("period_label") != f"{year:04d}-Q{quarter}"
            or row.get("row_type") != expected_type
        ):
            return failed(SHAPE_ID, rule, failure_code="province_panel_key_mismatch", observed=entity)
    coverage = "complete" if len(valid) == EXPECTED_PROVINCES else "partial_result"
    expected_summary = {
        "year": year,
        "quarter": quarter,
        "period": period,
        "coverage_status": coverage,
        "expected_province_count": EXPECTED_PROVINCES,
        "valid_province_count": len(valid),
        "excluded_entity_count": 0,
        "aggregate_context_count": len(context),
    }
    if any(data.summary.get(name) != value for name, value in expected_summary.items()):
        return failed(
            SHAPE_ID,
            rule,
            failure_code="province_panel_summary_mismatch",
            observed=str({name: data.summary.get(name) for name in expected_summary}),
        )
    return passed(SHAPE_ID, rule, observed=f"{len(valid)} il; {len(context)} ayrı bağlam satırı")


def verify_arithmetic_units(data: VerificationInput) -> VerificationCheck:
    rule = "Q13 oranı aynı ölçekli ham değerlerden hesaplamalı ve bin TL kaynağını milyon TL gösterime tam dönüştürmeli"
    try:
        _table, source, valid, context = _valid_source(data)
        output = _output(data)
        raw_rows = data.evidence.get("source_scale_rows")
        if not isinstance(raw_rows, list):
            raise ValueError("ham ölçek satırları yok")
        raw = {str(row["entity"]): row for row in raw_rows if isinstance(row, dict)}
        for entity, (credit, deposit, ratio) in {**valid, **context}.items():
            if entity not in output:
                continue
            row = output[entity]
            if decimal_of(row.get("total_credit_try_million")) != credit / Decimal("1000"):
                raise ValueError(f"{entity}: kredi ölçeği yanlış")
            if decimal_of(row.get("total_deposit_try_million")) != deposit / Decimal("1000"):
                raise ValueError(f"{entity}: mevduat ölçeği yanlış")
            if abs(decimal_of(row.get("credit_deposit_ratio_percent")) - ratio) > DISPLAY_TOLERANCE:
                raise ValueError(f"{entity}: oran yanlış")
            raw_row = raw.get(entity)
            if (
                raw_row is None
                or decimal_of(raw_row.get("total_credit_try_thousand")) != credit
                or decimal_of(raw_row.get("total_deposit_try_thousand")) != deposit
                or decimal_of(raw_row.get("ratio_percent_unrounded")) != ratio
            ):
                raise ValueError(f"{entity}: ham kanıt yanlış")
        detail = data.evidence.get("optional_decomposition")
        if not isinstance(detail, dict) or detail.get("status") != "available":
            raise ValueError("mevcut kaynakta kredi alt kırılımı kanıta bağlanmadı")
        detail_rows = detail.get("rows")
        if not isinstance(detail_rows, list):
            raise ValueError("kredi alt kırılım satırları yok")
        detail_index = {str(row["entity"]): row for row in detail_rows if isinstance(row, dict)}
        for entity, (total, _deposit, cash, npl) in source.items():
            item = detail_index.get(entity)
            if item is None or cash + npl != total:
                raise ValueError(f"{entity}: kaynak alt kırılımı uzlaşmıyor")
            if (
                decimal_of(item.get("cash_credit_try_thousand")) != cash
                or decimal_of(item.get("npl_try_thousand")) != npl
                or decimal_of(item.get("total_cash_credit_try_thousand")) != total
            ):
                raise ValueError(f"{entity}: alt kırılım kanıtı yanlış")
    except (ValueError, KeyError, TypeError) as exc:
        return failed(ARITHMETIC_ID, rule, failure_code="province_arithmetic_units_mismatch", observed=str(exc))
    units = data.evidence.get("units")
    if units != {
        "source": {"currency": "TRY", "scale": "thousand"},
        "display": {"currency": "TRY", "scale": "million"},
        "ratio": "percent",
        "fx_conversion": False,
    }:
        return failed(ARITHMETIC_ID, rule, failure_code="province_unit_contract_mismatch", observed=str(units))
    return passed(ARITHMETIC_ID, rule, observed=f"{len(output)} yayımlanan satır")


def verify_ranking_ties(data: VerificationInput) -> VerificationCheck:
    rule = "Q13 ilk/son grupları yuvarlanmamış oranla kurmalı ve sınırdaki tüm tam eşitlikleri dahil etmeli"
    try:
        _table, _source, valid, context = _valid_source(data)
        output = _output(data)
        groups = _expected_groups(valid)
        ratios = [values[2] for values in valid.values()]
        if set(entity for entity in output if entity not in context) != set(groups):
            raise ValueError("ilk/son il üyeliği yanlış")
        for entity, expected_group in groups.items():
            row = output[entity]
            ratio = valid[entity][2]
            expected_rank = 1 + sum(other > ratio for other in ratios)
            if row.get("ratio_group") != expected_group or row.get("ratio_rank_desc") != expected_rank:
                raise ValueError(f"{entity}: grup veya sıra yanlış")
        for entity in context:
            row = output[entity]
            if row.get("ratio_group") != "aggregate_context" or row.get("ratio_rank_desc") is not None:
                raise ValueError(f"{entity}: aggregate sıralamaya katıldı")
        top_count = sum(group in {"highest", "highest_and_lowest"} for group in groups.values())
        bottom_count = sum(group in {"lowest", "highest_and_lowest"} for group in groups.values())
        if data.summary.get("top_row_count") != top_count or data.summary.get("bottom_row_count") != bottom_count:
            raise ValueError("grup sayısı özeti yanlış")
    except (ValueError, KeyError, TypeError) as exc:
        return failed(RANKING_ID, rule, failure_code="province_ranking_ties_mismatch", observed=str(exc))
    return passed(RANKING_ID, rule, observed=f"üst={top_count}, alt={bottom_count}")


def verify_map_claim_semantics(data: VerificationInput) -> VerificationCheck:
    rule = "Q13 haritayı yalnız güvenilir geometri eşlemesiyle yayımlamalı; hipotezleri test edilmemiş ve il bazlı neden atfetmeden ayırmalı"
    map_info = data.evidence.get("map")
    hypotheses = data.evidence.get("research_hypotheses")
    coverage = data.evidence.get("coverage")
    rules = data.evidence.get("rules")
    try:
        _table, _source, valid, context = _valid_source(data)
        province_names = {_normalise(name) for name in valid}
        if not isinstance(map_info, dict):
            raise ValueError("harita sözleşmesi yok")
        if map_info != {
            "status": "limitation",
            "code": "map_limitation",
            "reason_tr": "Depoda doğrulanmış il-geometri kimlik eşlemesi bulunmuyor.",
            "fallback_used": False,
        }:
            raise ValueError("güvenilmez harita/fallback yayımlandı")
        if not isinstance(hypotheses, list) or not hypotheses:
            raise ValueError("test edilmemiş hipotez bölümü yok")
        for item in hypotheses:
            if not isinstance(item, dict) or item.get("status") != "untested":
                raise ValueError("hipotez test edilmemiş olarak işaretlenmedi")
            text = _normalise(str(item.get("hypothesis_tr", "")))
            if not item.get("required_data") or not item.get("test"):
                raise ValueError("hipotezin veri/test gereksinimi yok")
            if any(token in text for token in ("cunku", "neden oldu", "sebep oldu", "yol acti")):
                raise ValueError("hipotez nedensel sonuç gibi yazıldı")
            if any(name in text for name in province_names):
                raise ValueError("hipotez belirli bir ile neden atfediyor")
        expected_coverage = "complete" if len(valid) == EXPECTED_PROVINCES else "partial_result"
        if (
            not isinstance(coverage, dict)
            or coverage.get("status") != expected_coverage
            or coverage.get("valid_province_count") != len(valid)
            or coverage.get("aggregate_entities") != sorted(context)
        ):
            raise ValueError("kapsama sözleşmesi yanlış")
        if not isinstance(rules, dict) or rules.get("missing_denominator") != "exclude_no_imputation":
            raise ValueError("eksik payda politikası yanlış")
    except (ValueError, TypeError) as exc:
        return failed(SEMANTICS_ID, rule, failure_code="province_map_claim_semantics_mismatch", observed=str(exc))
    return passed(SEMANTICS_ID, rule, observed="harita sınırlaması ve test edilmemiş hipotezler açık")
