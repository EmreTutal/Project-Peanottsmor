"""Independent panel, concentration, ranking, and claim checks for Q15."""

from __future__ import annotations

from decimal import Decimal
from functools import lru_cache
from pathlib import Path

from ....catalog import load_catalog
from ....contracts.orchestration import VerificationCheck
from ....lakehouse import build_panel_table, column_name
from ....verification.base import VerificationInput, decimal_of, failed, passed


SHAPE_ID = "province_sector_concentration.panel_coverage"
ARITHMETIC_ID = "province_sector_concentration.share_concentration"
RANKING_ID = "province_sector_concentration.endpoint_rankings"
SEMANTICS_ID = "province_sector_concentration.robustness_claims"
TOURISM = "finturk.sectoral.tourism"
AGRICULTURE = "finturk.sectoral.agriculture"
SERIES_IDS = (TOURISM, AGRICULTURE)
SECTORS = ("tourism", "agriculture")
SERIES_BY_SECTOR = {"tourism": TOURISM, "agriculture": AGRICULTURE}
EXPECTED_PROVINCES = 81
GROUP_SIZE = 10
HUNDRED = Decimal("100")
MILLION = Decimal("1000")
TOLERANCE = Decimal("0.0000005")
_REPO_ROOT = Path(__file__).resolve().parents[5]

REQUIRED_COLUMNS = (
    "month_start",
    "end_month",
    "entity",
    "sector",
    "start_rank_desc",
    "end_rank_desc",
    "rank_change",
    "start_share_percent",
    "end_share_percent",
    "share_change_percentage_points",
    "relative_share_change_percent",
    "start_balance_million_try",
    "end_balance_million_try",
    "in_start_top_group",
    "in_end_top_group",
)


def _period(year: int, quarter: int) -> str:
    return f"{year:04d}-{quarter * 3:02d}"


def _quarter_periods(start: str, end: str) -> tuple[str, ...]:
    year, month = (int(part) for part in start.split("-"))
    end_year, end_month = (int(part) for part in end.split("-"))
    result: list[str] = []
    while (year, month) <= (end_year, end_month):
        result.append(f"{year:04d}-{month:02d}")
        month += 3
        if month > 12:
            year, month = year + 1, month - 12
    return tuple(result)


def _arguments(data: VerificationInput) -> tuple[str, str, tuple[str, ...]]:
    defaults = {"start_year": 2021, "start_quarter": 1, "end_year": 2026, "end_quarter": 2}
    values: dict[str, int] = {}
    for name, default in defaults.items():
        value = data.arguments.get(name, default)
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValueError(f"{name} okunamadı")
        values[name] = value
    if not 1 <= values["start_quarter"] <= 4 or not 1 <= values["end_quarter"] <= 4:
        raise ValueError("geçersiz çeyrek")
    if (values["start_year"], values["start_quarter"]) >= (
        values["end_year"],
        values["end_quarter"],
    ):
        raise ValueError("geçersiz dönem sırası")
    start = _period(values["start_year"], values["start_quarter"])
    end = _period(values["end_year"], values["end_quarter"])
    return start, end, _quarter_periods(start, end)


def _rank(value: Decimal, population: dict[str, Decimal]) -> int:
    return 1 + sum(other > value for other in population.values())


def _comparison(tourism: Decimal, agriculture: Decimal) -> str:
    return "tourism" if tourism > agriculture else "agriculture" if agriculture > tourism else "equal"


@lru_cache(maxsize=8)
def _reference(start: str, end: str) -> dict[str, object]:
    catalog = load_catalog(_REPO_ROOT)
    panel = build_panel_table(
        SERIES_IDS,
        catalog=catalog,
        repo_root=_REPO_ROOT,
        start_period=start,
        end_period=end,
    )
    expected_periods = _quarter_periods(start, end)
    if tuple(panel.periods) != expected_periods:
        raise ValueError("çeyrek dizisi eksik")
    if len(panel.entities) != EXPECTED_PROVINCES:
        raise ValueError("il evreni eksik")
    if tuple(panel.aggregate_entities) != ("YURT DIŞI",):
        raise ValueError("YURT DIŞI ayrımı eksik")

    indexed: dict[tuple[str, str], dict[str, object]] = {}
    for source_row in panel.rows:
        key = (str(source_row[panel.entity_column]), str(source_row[panel.period_column]))
        if key in indexed:
            raise ValueError(f"yinelenen panel anahtarı: {key}")
        indexed[key] = dict(source_row)

    balances: dict[str, dict[str, dict[str, Decimal]]] = {sector: {} for sector in SECTORS}
    shares: dict[str, dict[str, dict[str, Decimal]]] = {sector: {} for sector in SECTORS}
    concentration: dict[tuple[str, str], dict[str, object]] = {}
    aggregate: dict[tuple[str, str], Decimal] = {}
    for sector in SECTORS:
        column = column_name(SERIES_BY_SECTOR[sector])
        for period in expected_periods:
            values: dict[str, Decimal] = {}
            for entity in panel.entities:
                raw = indexed[(entity, period)].get(column)
                if raw is None:
                    raise ValueError(f"eksik hücre: {sector}/{entity}/{period}")
                value = Decimal(str(raw))
                if not value.is_finite() or value < 0:
                    raise ValueError(f"geçersiz hücre: {sector}/{entity}/{period}")
                values[entity] = value
            total = sum(values.values(), Decimal("0"))
            if total <= 0:
                raise ValueError(f"pozitif toplam yok: {sector}/{period}")
            share_values = {entity: value / total * HUNDRED for entity, value in values.items()}
            ordered = sorted(share_values.items(), key=lambda item: (-item[1], item[0]))
            tenth = ordered[GROUP_SIZE - 1][1]
            label = f"{period[:4]}-Q{int(period[5:7]) // 3}"
            concentration[(sector, label)] = {
                "total": total,
                "cr10": sum((value for _, value in ordered[:GROUP_SIZE]), Decimal("0")),
                "hhi": sum((value * value for value in share_values.values()), Decimal("0")),
                "tenth": tenth,
                "tie_count": sum(value == tenth for _, value in ordered),
            }
            balances[sector][period] = values
            shares[sector][period] = share_values
            aggregate_raw = indexed[("YURT DIŞI", period)].get(column)
            if aggregate_raw is None:
                raise ValueError(f"YURT DIŞI eksik: {sector}/{period}")
            aggregate_value = Decimal(str(aggregate_raw))
            if not aggregate_value.is_finite() or aggregate_value < 0:
                raise ValueError(f"YURT DIŞI geçersiz: {sector}/{period}")
            aggregate[(sector, label)] = aggregate_value

    selected: dict[str, dict[str, set[str]]] = {}
    expected_rows: dict[tuple[str, str], dict[str, object]] = {}
    endpoint_groups: dict[str, dict[str, list[str]]] = {}
    for sector in SECTORS:
        selected[sector] = {}
        for label, period in (("start", start), ("end", end)):
            threshold = sorted(shares[sector][period].values(), reverse=True)[GROUP_SIZE - 1]
            selected[sector][label] = {
                entity for entity, value in shares[sector][period].items() if value >= threshold
            }
        tracked = selected[sector]["start"] | selected[sector]["end"]
        endpoint_groups[sector] = {
            "start": sorted(selected[sector]["start"]),
            "end": sorted(selected[sector]["end"]),
            "tracked_union": sorted(tracked),
        }
        for entity in tracked:
            start_share = shares[sector][start][entity]
            end_share = shares[sector][end][entity]
            start_rank = _rank(start_share, shares[sector][start])
            end_rank = _rank(end_share, shares[sector][end])
            expected_rows[(sector, entity)] = {
                "start_rank_desc": start_rank,
                "end_rank_desc": end_rank,
                "rank_change": start_rank - end_rank,
                "start_share": start_share,
                "end_share": end_share,
                "share_change": end_share - start_share,
                "relative_change": (
                    None
                    if start_share == 0
                    else (end_share / start_share - Decimal("1")) * HUNDRED
                ),
                "start_balance_million": balances[sector][start][entity] / MILLION,
                "end_balance_million": balances[sector][end][entity] / MILLION,
                "in_start": entity in selected[sector]["start"],
                "in_end": entity in selected[sector]["end"],
            }
    return {
        "periods": expected_periods,
        "entities": tuple(panel.entities),
        "balances": balances,
        "shares": shares,
        "concentration": concentration,
        "aggregate": aggregate,
        "selected": selected,
        "endpoint_groups": endpoint_groups,
        "rows": expected_rows,
    }


def _rows(data: VerificationInput) -> dict[tuple[str, str], dict[str, object]]:
    if tuple(data.columns) != REQUIRED_COLUMNS:
        raise ValueError(f"kolon sözleşmesi farklı: {data.columns}")
    indexed: dict[tuple[str, str], dict[str, object]] = {}
    for row in data.table_rows:
        key = (str(row.get("sector")), str(row.get("entity")))
        if key in indexed:
            raise ValueError(f"yinelenen sonuç satırı: {key}")
        indexed[key] = dict(row)
    return indexed


def _close(actual: object, expected: Decimal) -> bool:
    return abs(decimal_of(actual) - expected) <= TOLERANCE


def verify_panel_coverage(data: VerificationInput) -> VerificationCheck:
    rule = "Q15 tam 81-il x 22-çeyrek paneli ve ayrı YURT DIŞI bağlamını kullanmalı"
    try:
        start, end, periods = _arguments(data)
        reference = _reference(start, end)
        rows = _rows(data)
        expected_rows = reference["rows"]
        if set(rows) != set(expected_rows):
            raise ValueError("uç-dönem birleşik il kümesi farklı")
        expected_summary = {
            "start_period": f"{start[:4]}-Q{int(start[5:7]) // 3}",
            "end_period": f"{end[:4]}-Q{int(end[5:7]) // 3}",
            "period_count": len(periods),
            "province_count": EXPECTED_PROVINCES,
            "tourism_start_top_count": len(reference["selected"]["tourism"]["start"]),
            "tourism_end_top_count": len(reference["selected"]["tourism"]["end"]),
            "agriculture_start_top_count": len(reference["selected"]["agriculture"]["start"]),
            "agriculture_end_top_count": len(reference["selected"]["agriculture"]["end"]),
            "tourism_tracked_count": len(reference["endpoint_groups"]["tourism"]["tracked_union"]),
            "agriculture_tracked_count": len(reference["endpoint_groups"]["agriculture"]["tracked_union"]),
        }
        for name, expected in expected_summary.items():
            if data.summary.get(name) != expected:
                raise ValueError(f"özet farklı: {name}")
        coverage = data.evidence.get("coverage")
        if not isinstance(coverage, dict) or coverage != {
            "status": "complete",
            "expected_province_count": 81,
            "observed_province_count": 81,
            "expected_quarter_count": len(periods),
            "observed_quarter_count": len(periods),
            "aggregate_entities": ["YURT DIŞI"],
            "imputation": False,
        }:
            raise ValueError("kapsama kanıtı farklı")
    except (ValueError, KeyError, TypeError) as exc:
        return failed(
            SHAPE_ID,
            rule,
            failure_code="province_sector_concentration_coverage_mismatch",
            observed=str(exc),
        )
    return passed(SHAPE_ID, rule, observed=f"{EXPECTED_PROVINCES} il; {len(periods)} çeyrek")


def verify_share_concentration(data: VerificationInput) -> VerificationCheck:
    rule = "Q15 il paylarını aynı sektör-çeyrek toplamından, CR10 ve HHI'yı bağımsız hesaplamalı"
    try:
        start, end, periods = _arguments(data)
        reference = _reference(start, end)
        rows = _rows(data)
        for key, expected in reference["rows"].items():
            row = rows[key]
            numeric = {
                "start_share_percent": expected["start_share"],
                "end_share_percent": expected["end_share"],
                "share_change_percentage_points": expected["share_change"],
                "start_balance_million_try": expected["start_balance_million"],
                "end_balance_million_try": expected["end_balance_million"],
            }
            for name, value in numeric.items():
                if not _close(row.get(name), value):
                    raise ValueError(f"satır aritmetiği farklı: {key}/{name}")
            relative = expected["relative_change"]
            if relative is None:
                if row.get("relative_share_change_percent") is not None:
                    raise ValueError(f"sıfır taban göreli değişimi tanımlı: {key}")
            elif not _close(row.get("relative_share_change_percent"), relative):
                raise ValueError(f"göreli değişim farklı: {key}")

        concentration_rows = data.evidence.get("concentration_series")
        if not isinstance(concentration_rows, list) or len(concentration_rows) != len(periods) * 2:
            raise ValueError("yoğunlaşma serisi eksik")
        observed_concentration: dict[tuple[str, str], dict[str, object]] = {}
        for item in concentration_rows:
            if not isinstance(item, dict):
                raise ValueError("yoğunlaşma satırı nesne değil")
            key = (str(item.get("sector")), str(item.get("period")))
            if key in observed_concentration:
                raise ValueError(f"yinelenen yoğunlaşma satırı: {key}")
            observed_concentration[key] = item
        for key, expected in reference["concentration"].items():
            observed = observed_concentration.get(key)
            if observed is None:
                raise ValueError(f"yoğunlaşma satırı yok: {key}")
            for field, name in (
                ("domestic_total_thousand_try", "total"),
                ("cr10_percent", "cr10"),
                ("hhi_0_10000", "hhi"),
                ("tenth_share_percent", "tenth"),
            ):
                if decimal_of(observed.get(field)) != expected[name]:
                    raise ValueError(f"yoğunlaşma değeri farklı: {key}/{field}")
            if observed.get("tenth_boundary_tie_count") != expected["tie_count"]:
                raise ValueError(f"eşitlik metadatası farklı: {key}")

        start_label = f"{start[:4]}-Q{int(start[5:7]) // 3}"
        end_label = f"{end[:4]}-Q{int(end[5:7]) // 3}"
        summary_hhi = {
            "start_tourism_hhi": reference["concentration"][("tourism", start_label)]["hhi"],
            "start_agriculture_hhi": reference["concentration"][("agriculture", start_label)]["hhi"],
            "end_tourism_hhi": reference["concentration"][("tourism", end_label)]["hhi"],
            "end_agriculture_hhi": reference["concentration"][("agriculture", end_label)]["hhi"],
        }
        for name, expected in summary_hhi.items():
            if not _close(data.summary.get(name), expected):
                raise ValueError(f"özet HHI farklı: {name}")

        shares = reference["shares"]
        for sector in SECTORS:
            for period in periods:
                share_total = sum(shares[sector][period].values(), Decimal("0"))
                if abs(share_total - HUNDRED) > Decimal("1e-24"):
                    raise ValueError(f"pay toplamı yüzde 100 değil: {sector}/{period}")
    except (ValueError, KeyError, TypeError) as exc:
        return failed(
            ARITHMETIC_ID,
            rule,
            failure_code="province_sector_concentration_arithmetic_mismatch",
            observed=str(exc),
        )
    return passed(ARITHMETIC_ID, rule, observed=f"{len(periods) * 2} sektör-çeyrek")


def verify_endpoint_rankings(data: VerificationInput) -> VerificationCheck:
    rule = "Q15 iki uç dönemi ayrı sıralamalı, tam eşitlikleri korumalı ve birleşik kümeyi izlemeli"
    try:
        start, end, periods = _arguments(data)
        reference = _reference(start, end)
        rows = _rows(data)
        for key, expected in reference["rows"].items():
            row = rows[key]
            fields = {
                "start_rank_desc": expected["start_rank_desc"],
                "end_rank_desc": expected["end_rank_desc"],
                "rank_change": expected["rank_change"],
                "in_start_top_group": expected["in_start"],
                "in_end_top_group": expected["in_end"],
            }
            for name, value in fields.items():
                if row.get(name) != value:
                    raise ValueError(f"sıralama alanı farklı: {key}/{name}")
        if data.evidence.get("endpoint_groups") != reference["endpoint_groups"]:
            raise ValueError("uç dönem grupları farklı")

        trajectory = data.evidence.get("province_share_series")
        expected_count = sum(
            len(reference["endpoint_groups"][sector]["tracked_union"]) * len(periods)
            for sector in SECTORS
        )
        if not isinstance(trajectory, list) or len(trajectory) != expected_count:
            raise ValueError("izleme serisi satır sayısı farklı")
        trajectory_index: dict[tuple[str, str, str], dict[str, object]] = {}
        for item in trajectory:
            if not isinstance(item, dict):
                raise ValueError("izleme satırı nesne değil")
            key = (str(item.get("sector")), str(item.get("entity")), str(item.get("period")))
            if key in trajectory_index:
                raise ValueError(f"yinelenen izleme satırı: {key}")
            trajectory_index[key] = item
        for sector in SECTORS:
            for entity in reference["endpoint_groups"][sector]["tracked_union"]:
                for period in periods:
                    label = f"{period[:4]}-Q{int(period[5:7]) // 3}"
                    observed = trajectory_index.get((sector, entity, label))
                    if observed is None:
                        raise ValueError(f"izleme noktası yok: {sector}/{entity}/{label}")
                    if decimal_of(observed.get("share_percent")) != reference["shares"][sector][period][entity]:
                        raise ValueError(f"izleme payı farklı: {sector}/{entity}/{label}")
    except (ValueError, KeyError, TypeError) as exc:
        return failed(
            RANKING_ID,
            rule,
            failure_code="province_sector_concentration_ranking_mismatch",
            observed=str(exc),
        )
    return passed(RANKING_ID, rule, observed=f"{len(rows)} birleşik uç-dönem satırı")


def verify_robustness_claims(data: VerificationInput) -> VerificationCheck:
    rule = "Q15 geniş maruziyeti koşullu bırakmalı, harita uydurmamalı ve yalnız betimsel dil kullanmalı"
    try:
        start, end, periods = _arguments(data)
        reference = _reference(start, end)
        broad = data.evidence.get("broad_exposure_robustness")
        if broad != {
            "status": "not_testable",
            "reason_code": "component_non_overlap_not_documented",
            "requested_components": [
                "registered_sector_credit",
                "nonperforming_sector_credit",
                "noncash_sector_exposure",
            ],
            "silent_sum_used": False,
            "primary_result_affected": False,
        }:
            raise ValueError("geniş maruziyet kapısı farklı")
        map_evidence = data.evidence.get("map")
        if not isinstance(map_evidence, dict):
            raise ValueError("harita kanıtı yok")
        if (
            map_evidence.get("status") != "limitation"
            or map_evidence.get("code") != "map_limitation"
            or map_evidence.get("fixed_scale_within_sector") is not True
            or map_evidence.get("fallback_used") is not False
        ):
            raise ValueError("harita sınırlaması farklı")
        rules = data.evidence.get("rules")
        if not isinstance(rules, dict) or any(
            rules.get(name) != value
            for name, value in {
                "entity_universe": "81_domestic_provinces",
                "aggregate_policy": "YURT_DISI_excluded_and_reported_separately",
                "denominator": "same_sector_same_quarter_domestic_total",
                "primary_concentration_metric": "hhi",
                "claim_level": "descriptive",
                "materiality_threshold": "none",
            }.items()
        ):
            raise ValueError("kural kanıtı farklı")
        aggregate_rows = data.evidence.get("aggregate_context")
        if not isinstance(aggregate_rows, list) or len(aggregate_rows) != len(periods) * 2:
            raise ValueError("YURT DIŞI bağlamı eksik")
        observed_aggregate = {
            (str(item.get("sector")), str(item.get("period"))): item
            for item in aggregate_rows
            if isinstance(item, dict)
        }
        for key, expected in reference["aggregate"].items():
            observed = observed_aggregate.get(key)
            if observed is None or observed.get("included_in_domestic_denominator") is not False:
                raise ValueError(f"YURT DIŞI politikası farklı: {key}")
            if decimal_of(observed.get("balance_thousand_try")) != expected:
                raise ValueError(f"YURT DIŞI bakiyesi farklı: {key}")

        concentration = reference["concentration"]
        start_label = f"{start[:4]}-Q{int(start[5:7]) // 3}"
        end_label = f"{end[:4]}-Q{int(end[5:7]) // 3}"
        summary_values = {
            "start_more_concentrated_sector": _comparison(
                concentration[("tourism", start_label)]["hhi"],
                concentration[("agriculture", start_label)]["hhi"],
            ),
            "end_more_concentrated_sector": _comparison(
                concentration[("tourism", end_label)]["hhi"],
                concentration[("agriculture", end_label)]["hhi"],
            ),
            "broad_exposure_status": "not_testable",
            "map_status": "limitation",
        }
        for name, value in summary_values.items():
            if data.summary.get(name) != value:
                raise ValueError(f"iddia özeti farklı: {name}")
        forbidden = (
            "neden oldu",
            "sebep oldu",
            "anlamlı artış",
            "önemli artış",
            "yeni kredi kullandırımını gösterir",
        )
        text = " ".join(data.warnings_tr).casefold()
        if any(term in text for term in forbidden):
            raise ValueError("yasaklı nedensel/maddilik/akım dili")
    except (ValueError, KeyError, TypeError) as exc:
        return failed(
            SEMANTICS_ID,
            rule,
            failure_code="province_sector_concentration_semantics_mismatch",
            observed=str(exc),
        )
    return passed(SEMANTICS_ID, rule, observed="betimsel; geniş görünüm/harita sınırlı")
