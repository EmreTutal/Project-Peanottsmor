"""Independent raw-source recomputation for the Q15 concentration result."""

from __future__ import annotations

import csv
from decimal import Decimal, InvalidOperation
from functools import lru_cache
from pathlib import Path

from ..contracts.orchestration import VerificationCheck
from .base import VerificationInput, decimal_of, failed, passed


SHAPE_ID = "province_sector_concentration.panel_shape"
ARITHMETIC_ID = "province_sector_concentration.shares_hhi"
CHANGE_ID = "province_sector_concentration.change_contributions"
RANKING_ID = "province_sector_concentration.ranking_ties"
SEMANTICS_ID = "province_sector_concentration.units_population_claims"

EXPECTED_PROVINCES = 81
TOP_GROUP_SIZE = 10
AGGREGATE_ENTITY = "YURT DIŞI"
HHI_SCALE = Decimal("10000")
DISPLAY_TOLERANCE = Decimal("0.0000005")
SECTORS = (
    ("tourism", "Turizm", "turizm"),
    (
        "agriculture_and_fisheries",
        "Ziraat ve Balıkçılık (sorudaki tarım)",
        "ziraat_ve_balikcilik",
    ),
)
REQUIRED_COLUMNS = (
    "month_start",
    "period_label",
    "sector",
    "sector_label_tr",
    "entity",
    "rank_desc",
    "balance_try_million",
    "province_share_percent",
    "hhi_0_10000",
    "hhi_change_qoq",
    "hhi_contribution_qoq",
    "is_top_group",
    "is_max_increase_period",
)
_REPO_ROOT = Path(__file__).resolve().parents[3]
_SOURCE = _REPO_ROOT / "data/handoff/agent_questions_full_v1/finturk_sectoral_credits.csv"


def _periods() -> tuple[str, ...]:
    values: list[str] = []
    year, quarter = 2021, 1
    while (year, quarter) <= (2026, 2):
        values.append(f"{year:04d}-{quarter * 3:02d}")
        quarter += 1
        if quarter == 5:
            year, quarter = year + 1, 1
    return tuple(values)


def _label(period: str) -> str:
    year, month = period.split("-")
    return f"{year}-Q{int(month) // 3}"


def _q6(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.000001"))


def _arguments(data: VerificationInput) -> None:
    expected = {
        "start_year": 2021,
        "start_quarter": 1,
        "end_year": 2026,
        "end_quarter": 2,
    }
    for name, wanted in expected.items():
        observed = data.arguments.get(name, wanted)
        if isinstance(observed, bool) or observed != wanted:
            raise ValueError(f"{name} kilitli Q15 ufkuyla uyuşmuyor")


def _raw_decimal(row: dict[str, str], column: str, key: str) -> Decimal:
    raw = (row.get(column) or "").strip()
    try:
        value = Decimal(raw)
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(f"{key}/{column}: bakiye okunamadı") from exc
    if not value.is_finite() or value < 0:
        raise ValueError(f"{key}/{column}: bakiye negatif veya sonlu değil")
    return value


@lru_cache(maxsize=1)
def _expected() -> dict[str, object]:
    periods = _periods()
    with _SOURCE.open("r", encoding="utf-8-sig", newline="") as handle:
        raw_rows = list(csv.DictReader(handle))

    indexed: dict[tuple[str, str], dict[str, str]] = {}
    for row in raw_rows:
        try:
            period = f"{int(row['yil']):04d}-{int(row['ay']):02d}"
        except (KeyError, ValueError) as exc:
            raise ValueError("kaynak dönem anahtarı okunamadı") from exc
        if period not in periods:
            continue
        entity = (row.get("sehir") or "").strip()
        key = (period, entity)
        if not entity or key in indexed:
            raise ValueError(f"kaynakta boş/yinelenen dönem-il anahtarı: {key}")
        indexed[key] = row

    observed_periods = tuple(sorted({period for period, _entity in indexed}))
    if observed_periods != periods:
        raise ValueError("kaynakta istenen çeyreklerden biri eksik veya fazla")
    entities_by_period = {
        period: {entity for p, entity in indexed if p == period}
        for period in periods
    }
    first_entities = entities_by_period[periods[0]]
    if any(entities != first_entities for entities in entities_by_period.values()):
        raise ValueError("kaynak dönemlerinin varlık evreni değişiyor")
    if AGGREGATE_ENTITY not in first_entities:
        raise ValueError("YURT DIŞI kaynak satırı yok")
    domestic = tuple(sorted(first_entities - {AGGREGATE_ENTITY}))
    if len(domestic) != EXPECTED_PROVINCES:
        raise ValueError(f"81 il beklenirken {len(domestic)} bulundu")

    calculated: dict[str, dict[str, dict[str, object]]] = {}
    for sector, label, source_column in SECTORS:
        by_period: dict[str, dict[str, object]] = {}
        previous_shares: dict[str, Decimal] | None = None
        previous_hhi: Decimal | None = None
        for period in periods:
            balances = {
                entity: _raw_decimal(
                    indexed[(period, entity)], source_column, f"{period}/{entity}"
                )
                for entity in domestic
            }
            total = sum(balances.values(), Decimal("0"))
            if total <= 0:
                raise ValueError(f"{sector}/{period}: pozitif yurt içi toplam yok")
            foreign = _raw_decimal(
                indexed[(period, AGGREGATE_ENTITY)],
                source_column,
                f"{period}/{AGGREGATE_ENTITY}",
            )
            shares = {entity: balance / total for entity, balance in balances.items()}
            hhi = HHI_SCALE * sum((value * value for value in shares.values()), Decimal("0"))
            delta = None if previous_hhi is None else hhi - previous_hhi
            contributions = (
                {entity: None for entity in domestic}
                if previous_shares is None
                else {
                    entity: HHI_SCALE
                    * (shares[entity] * shares[entity] - previous_shares[entity] * previous_shares[entity])
                    for entity in domestic
                }
            )
            ordered_shares = sorted(shares.values(), reverse=True)
            threshold = ordered_shares[TOP_GROUP_SIZE - 1]
            ordered_entities = tuple(sorted(domestic, key=lambda item: (-shares[item], item)))
            by_period[period] = {
                "label": label,
                "total": total,
                "foreign": foreign,
                "foreign_share": foreign / (total + foreign),
                "shares": shares,
                "balances": balances,
                "hhi": hhi,
                "delta": delta,
                "contributions": contributions,
                "ordered_entities": ordered_entities,
                "top_entities": {entity for entity in domestic if shares[entity] >= threshold},
            }
            previous_shares, previous_hhi = shares, hhi
        max_delta = max(
            value["delta"]
            for value in list(by_period.values())[1:]
            if isinstance(value["delta"], Decimal)
        )
        max_periods = tuple(
            period for period in periods[1:] if by_period[period]["delta"] == max_delta
        )
        calculated[sector] = {
            "label": label,
            "source_column": source_column,
            "periods": by_period,
            "max_delta": max_delta,
            "max_periods": max_periods,
        }
    return {"periods": periods, "domestic": domestic, "calculated": calculated}


def _rows(data: VerificationInput) -> dict[tuple[str, str, str], dict[str, object]]:
    indexed: dict[tuple[str, str, str], dict[str, object]] = {}
    for row in data.table_rows:
        key = (
            str(row.get("sector", "")),
            str(row.get("month_start", ""))[:7],
            str(row.get("entity", "")),
        )
        if not all(key) or key in indexed:
            raise ValueError(f"çıktıda geçersiz/yinelenen anahtar: {key}")
        indexed[key] = dict(row)
    return indexed


def _expected_keys(expected: dict[str, object]) -> set[tuple[str, str, str]]:
    periods = expected["periods"]
    domestic = expected["domestic"]
    return {
        (sector, period, entity)
        for sector, _label_tr, _column in SECTORS
        for period in periods  # type: ignore[union-attr]
        for entity in domestic  # type: ignore[union-attr]
    }


def _expected_summary(expected: dict[str, object]) -> dict[str, object]:
    calculated = expected["calculated"]
    tourism = calculated["tourism"]  # type: ignore[index]
    agriculture = calculated["agriculture_and_fisheries"]  # type: ignore[index]
    top_rows = sum(
        len(values["top_entities"])
        for sector_data in calculated.values()  # type: ignore[union-attr]
        for values in sector_data["periods"].values()
    )
    return {
        "start_period": "2021-Q1",
        "end_period": "2026-Q2",
        "period_count": 22,
        "expected_province_count": EXPECTED_PROVINCES,
        "sector_count": 2,
        "row_count": 22 * EXPECTED_PROVINCES * 2,
        "top_group_row_count": top_rows,
        "max_increase_transition_count": len(tourism["max_periods"])
        + len(agriculture["max_periods"]),
        "coverage_status": "complete",
        "tourism_max_increase_periods": ",".join(_label(item) for item in tourism["max_periods"]),
        "tourism_max_hhi_change": float(_q6(tourism["max_delta"])),
        "agriculture_max_increase_periods": ",".join(
            _label(item) for item in agriculture["max_periods"]
        ),
        "agriculture_max_hhi_change": float(_q6(agriculture["max_delta"])),
    }


def verify_panel_shape(data: VerificationInput) -> VerificationCheck:
    rule = "Q15 tam 22 çeyrek, 81 il ve iki kilitli sektörün bütün dönem-il satırlarını yayımlamalı"
    try:
        _arguments(data)
        expected = _expected()
        rows = _rows(data)
        if data.columns != REQUIRED_COLUMNS:
            raise ValueError(f"kolonlar yanlış: {data.columns}")
        if set(rows) != _expected_keys(expected):
            raise ValueError(f"satır evreni yanlış: {len(rows)}")
        calculated = expected["calculated"]
        for (sector, period, entity), row in rows.items():
            sector_data = calculated[sector]  # type: ignore[index]
            if (
                row.get("month_start") != f"{period}-01"
                or row.get("period_label") != _label(period)
                or row.get("sector_label_tr") != sector_data["label"]
                or row.get("entity") != entity
            ):
                raise ValueError(f"{sector}/{period}/{entity}: kimlik alanı yanlış")
        expected_summary = _expected_summary(expected)
        if data.summary != expected_summary:
            raise ValueError("özet kaynak referansıyla uyuşmuyor")
        coverage = data.evidence.get("coverage")
        if coverage != {
            "status": "complete",
            "expected_period_count": 22,
            "observed_period_count": 22,
            "expected_province_count": EXPECTED_PROVINCES,
            "observed_province_count": EXPECTED_PROVINCES,
            "aggregate_entities": [AGGREGATE_ENTITY],
            "missing_or_invalid_rows": [],
            "imputation": False,
        }:
            raise ValueError("kapsama kanıtı yanlış")
    except (ValueError, KeyError, TypeError) as exc:
        return failed(
            SHAPE_ID,
            rule,
            failure_code="province_sector_concentration_shape_mismatch",
            observed=str(exc),
        )
    return passed(SHAPE_ID, rule, observed="22 çeyrek x 81 il x 2 sektör")


def verify_shares_hhi(data: VerificationInput) -> VerificationCheck:
    rule = "Q15 il paylarını 81-il toplamından, HHI'yi 10000*pay-kareleri toplamından bağımsız yeniden hesaplamalı"
    try:
        _arguments(data)
        expected = _expected()
        rows = _rows(data)
        calculated = expected["calculated"]
        source_rows = data.evidence.get("source_values")
        if not isinstance(source_rows, list):
            raise ValueError("tam hassasiyetli kaynak değer kanıtı yok")
        source_index: dict[tuple[str, str, str], dict[str, object]] = {}
        for raw in source_rows:
            if not isinstance(raw, dict):
                raise ValueError("kaynak değer satırı nesne değil")
            key = (str(raw.get("sector")), str(raw.get("period")), str(raw.get("entity")))
            if key in source_index:
                raise ValueError(f"yinelenen kaynak değer satırı: {key}")
            source_index[key] = raw
        if set(source_index) != _expected_keys(expected):
            raise ValueError("kaynak değer satır evreni yanlış")

        for key, row in rows.items():
            sector, period, entity = key
            period_data = calculated[sector]["periods"][period]  # type: ignore[index]
            balance = period_data["balances"][entity]
            share = period_data["shares"][entity]
            hhi = period_data["hhi"]
            comparisons = {
                "balance_try_million": balance / Decimal("1000"),
                "province_share_percent": share * Decimal("100"),
                "hhi_0_10000": hhi,
            }
            for name, wanted in comparisons.items():
                if abs(decimal_of(row.get(name)) - wanted) > DISPLAY_TOLERANCE:
                    raise ValueError(f"{key}: {name} yanlış")
            raw = source_index[key]
            if (
                decimal_of(raw.get("balance_try_thousand")) != balance
                or decimal_of(raw.get("share_unrounded")) != share
                or decimal_of(raw.get("hhi_unrounded")) != hhi
            ):
                raise ValueError(f"{key}: tam hassasiyetli bakiye/pay/HHI kanıtı yanlış")
        if data.evidence.get("units") != {
            "source_balance": {"currency": "TRY", "scale": "thousand", "measure": "stock"},
            "display_balance": {"currency": "TRY", "scale": "million", "conversion": "/1000"},
            "province_share": "percent",
            "hhi": "0_to_10000",
            "hhi_change_and_contribution": "HHI_points",
        }:
            raise ValueError("birim/ölçek kanıtı yanlış")
    except (ValueError, KeyError, TypeError) as exc:
        return failed(
            ARITHMETIC_ID,
            rule,
            failure_code="province_sector_concentration_arithmetic_mismatch",
            observed=str(exc),
        )
    return passed(ARITHMETIC_ID, rule, observed=f"{len(rows)} il-pay satırı yeniden hesaplandı")


def verify_change_contributions(data: VerificationInput) -> VerificationCheck:
    rule = "Q15 çeyreklik HHI farkını ve 10000*(pay_t^2-pay_t-1^2) il katkılarını tam hassasiyetle uzlaştırmalı"
    try:
        expected = _expected()
        rows = _rows(data)
        calculated = expected["calculated"]
        source_rows = data.evidence.get("source_values")
        if not isinstance(source_rows, list):
            raise ValueError("kaynak değer kanıtı yok")
        source_index = {
            (str(item["sector"]), str(item["period"]), str(item["entity"])): item
            for item in source_rows
            if isinstance(item, dict)
        }
        for key, row in rows.items():
            sector, period, entity = key
            period_data = calculated[sector]["periods"][period]  # type: ignore[index]
            delta = period_data["delta"]
            contribution = period_data["contributions"][entity]
            raw = source_index[key]
            if delta is None:
                if row.get("hhi_change_qoq") is not None or raw.get("hhi_change_qoq_unrounded") is not None:
                    raise ValueError(f"{key}: ilk dönem HHI farkı boş değil")
            else:
                if abs(decimal_of(row.get("hhi_change_qoq")) - delta) > DISPLAY_TOLERANCE:
                    raise ValueError(f"{key}: HHI farkı yanlış")
                if decimal_of(raw.get("hhi_change_qoq_unrounded")) != delta:
                    raise ValueError(f"{key}: tam HHI farkı yanlış")
            if contribution is None:
                if row.get("hhi_contribution_qoq") is not None or raw.get("hhi_contribution_qoq_unrounded") is not None:
                    raise ValueError(f"{key}: ilk dönem katkısı boş değil")
            else:
                if abs(decimal_of(row.get("hhi_contribution_qoq")) - contribution) > DISPLAY_TOLERANCE:
                    raise ValueError(f"{key}: katkı yanlış")
                if decimal_of(raw.get("hhi_contribution_qoq_unrounded")) != contribution:
                    raise ValueError(f"{key}: tam katkı yanlış")

        expected_max: list[dict[str, object]] = []
        periods = expected["periods"]
        for sector, _label_tr, _source_column in SECTORS:
            sector_data = calculated[sector]  # type: ignore[index]
            for period in sector_data["max_periods"]:
                previous = periods[periods.index(period) - 1]  # type: ignore[union-attr]
                period_data = sector_data["periods"][period]
                contribution_sum = sum(
                    (
                        value
                        for value in period_data["contributions"].values()
                        if value is not None
                    ),
                    Decimal("0"),
                )
                if abs(contribution_sum - sector_data["max_delta"]) > Decimal("1e-20"):
                    raise ValueError(f"{sector}/{period}: katkı toplamı HHI farkıyla uzlaşmıyor")
                expected_max.append(
                    {
                        "sector": sector,
                        "from_period": previous,
                        "to_period": period,
                        "from_period_label": _label(previous),
                        "to_period_label": _label(period),
                        "hhi_change_unrounded": sector_data["max_delta"],
                        "province_contribution_sum_unrounded": contribution_sum,
                    }
                )
        observed_max = data.evidence.get("maximum_increases")
        if not isinstance(observed_max, list) or len(observed_max) != len(expected_max):
            raise ValueError("en büyük artış satırları eksik/fazla")
        for observed, wanted in zip(observed_max, expected_max, strict=True):
            if not isinstance(observed, dict):
                raise ValueError("en büyük artış satırı nesne değil")
            for name in ("sector", "from_period", "to_period", "from_period_label", "to_period_label"):
                if observed.get(name) != wanted[name]:
                    raise ValueError(f"en büyük artış {name} alanı yanlış")
            for name in ("hhi_change_unrounded", "province_contribution_sum_unrounded"):
                if abs(decimal_of(observed.get(name)) - wanted[name]) > Decimal("1e-20"):
                    raise ValueError(f"en büyük artış {name} alanı yanlış")
    except (ValueError, KeyError, TypeError, IndexError) as exc:
        return failed(
            CHANGE_ID,
            rule,
            failure_code="province_sector_concentration_change_mismatch",
            observed=str(exc),
        )
    return passed(CHANGE_ID, rule, observed=f"{len(expected_max)} maksimum geçiş ve tüm il katkıları")


def verify_ranking_ties(data: VerificationInput) -> VerificationCheck:
    rule = "Q15 yuvarlanmamış payla sıralamalı ve onuncu sıra tam eşitliklerinin tamamını korumalı"
    try:
        expected = _expected()
        rows = _rows(data)
        calculated = expected["calculated"]
        expected_order: list[tuple[str, str, str]] = []
        for sector, _label_tr, _source_column in SECTORS:
            sector_data = calculated[sector]  # type: ignore[index]
            for period in expected["periods"]:  # type: ignore[union-attr]
                values = sector_data["periods"][period]
                shares = values["shares"]
                top_entities = values["top_entities"]
                for entity in values["ordered_entities"]:
                    key = (sector, period, entity)
                    expected_order.append(key)
                    rank = 1 + sum(other > shares[entity] for other in shares.values())
                    row = rows[key]
                    if row.get("rank_desc") != rank or row.get("is_top_group") != (entity in top_entities):
                        raise ValueError(f"{key}: sıra veya ilk-grup üyeliği yanlış")
                    if row.get("is_max_increase_period") != (period in sector_data["max_periods"]):
                        raise ValueError(f"{key}: maksimum-artış işareti yanlış")
        observed_order = [
            (str(row["sector"]), str(row["month_start"])[:7], str(row["entity"]))
            for row in data.table_rows
        ]
        if observed_order != expected_order:
            raise ValueError("çıktı dönem/pay sırası yanlış")
    except (ValueError, KeyError, TypeError) as exc:
        return failed(
            RANKING_ID,
            rule,
            failure_code="province_sector_concentration_ranking_mismatch",
            observed=str(exc),
        )
    return passed(RANKING_ID, rule, observed=f"{data.summary['top_group_row_count']} ilk-grup satırı")


def verify_units_population_claims(data: VerificationInput) -> VerificationCheck:
    rule = "Q15 yalnız ana nakdi sektör stoklarını, 81 ili ve ayrı YURT DIŞI kanıtını kullanmalı; harita ve nedensellik uydurmamalı"
    try:
        expected = _expected()
        calculated = expected["calculated"]
        if data.evidence.get("series_ids") != [
            "finturk.sectoral.tourism",
            "finturk.sectoral.agriculture",
        ]:
            raise ValueError("yanlış sektör serileri kullanıldı")
        expected_rules = {
            "sectors": {
                "tourism": "finturk.sectoral.tourism",
                "agriculture_and_fisheries": "finturk.sectoral.agriculture",
            },
            "agriculture_label": "Ziraat ve Balıkçılık (sorudaki tarım)",
            "entity_universe": "81_domestic_provinces",
            "aggregate_policy": "exclude_YURT_DISI_from_domestic_HHI_keep_as_context",
            "share": "province_balance / domestic_81_province_total",
            "hhi": "10000 * sum(province_share^2)",
            "change": "HHI_t - HHI_t_minus_1",
            "province_contribution": "10000 * (share_t^2 - share_t_minus_1^2)",
            "ranking_precision": "unrounded_decimal",
            "boundary_ties": "include_all_exact_ties_at_rank_10",
            "missing": "fail_closed_no_imputation",
            "claim_level": "descriptive",
        }
        if data.evidence.get("rules") != expected_rules:
            raise ValueError("formül/evren/iddia kuralları yanlış")
        pipeline = data.evidence.get("operator_pipeline")
        if not isinstance(pipeline, dict) or pipeline.get("operator_ref") != "panel_hhi@1.0.0":
            raise ValueError("sürümlü panel HHI operatör lineage'ı yok")
        invocations = pipeline.get("invocations")
        if not isinstance(invocations, list) or len(invocations) != 2:
            raise ValueError("panel HHI operatör çağrıları eksik")

        foreign = data.evidence.get("foreign_context")
        if not isinstance(foreign, list) or len(foreign) != 44:
            raise ValueError("YURT DIŞI kanıt satırları eksik")
        observed_foreign = {
            (str(item.get("sector")), str(item.get("period"))): item
            for item in foreign
            if isinstance(item, dict)
        }
        if len(observed_foreign) != 44:
            raise ValueError("YURT DIŞI kanıt anahtarları yineleniyor")
        for sector, _label_tr, _source_column in SECTORS:
            for period in expected["periods"]:  # type: ignore[union-attr]
                item = observed_foreign[(sector, period)]
                values = calculated[sector]["periods"][period]  # type: ignore[index]
                if (
                    item.get("entity") != AGGREGATE_ENTITY
                    or item.get("included_in_domestic_hhi") is not False
                    or decimal_of(item.get("balance_try_thousand")) != values["foreign"]
                    or decimal_of(item.get("share_of_all_rows_unrounded")) != values["foreign_share"]
                ):
                    raise ValueError(f"{sector}/{period}: YURT DIŞI kanıtı yanlış")
        if data.evidence.get("map") != {
            "status": "limitation",
            "code": "map_limitation",
            "reason_tr": "Depoda doğrulanmış il-geometri kimlik eşlemesi bulunmuyor.",
            "fallback_used": False,
        }:
            raise ValueError("güvenilmez harita/fallback yayımlandı")
        warnings = " ".join(data.warnings_tr).casefold()
        forbidden = (
            "neden oldu",
            "sebep oldu",
            "yol açtı",
            "nedensellik kanıtlandı",
            "yeni kredi kullandırımı arttı",
        )
        if any(phrase in warnings for phrase in forbidden):
            raise ValueError("nedensel veya stoktan-akıma geçen dil yayımlandı")
    except (ValueError, KeyError, TypeError) as exc:
        return failed(
            SEMANTICS_ID,
            rule,
            failure_code="province_sector_concentration_semantics_mismatch",
            observed=str(exc),
        )
    return passed(SEMANTICS_ID, rule, observed="ana nakdi stok; 81 il; YURT DIŞI ayrı; iddia betimsel")
