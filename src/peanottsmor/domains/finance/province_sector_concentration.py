"""Q15 recipe: provincial tourism and agriculture credit concentration."""

from __future__ import annotations

import hashlib
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from ...catalog import load_catalog
from ...contracts import ExecutionStatus, RecipePayload, ScriptRef, ScriptResult
from ...lakehouse import build_panel_table, column_name
from ...scripts.spec import ExecutionContext, ScriptExecutionError


SCRIPT_REF = ScriptRef(script_id="analyze_province_sector_concentration", version="1.0.0")
TOURISM = "finturk.sectoral.tourism"
AGRICULTURE = "finturk.sectoral.agriculture"
SERIES_IDS = (TOURISM, AGRICULTURE)
SECTORS = ("tourism", "agriculture")
SERIES_BY_SECTOR = {"tourism": TOURISM, "agriculture": AGRICULTURE}
EXPECTED_PROVINCES = 81
GROUP_SIZE = 10
DISPLAY_QUANTUM = Decimal("0.000001")
MILLION = Decimal("1000")
HUNDRED = Decimal("100")


class ProvinceSectorConcentrationParams(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    start_year: int = Field(default=2021, ge=1900, le=2100)
    start_quarter: int = Field(default=1, ge=1, le=4)
    end_year: int = Field(default=2026, ge=1900, le=2100)
    end_quarter: int = Field(default=2, ge=1, le=4)

    @model_validator(mode="after")
    def _ordered(self) -> "ProvinceSectorConcentrationParams":
        if (self.start_year, self.start_quarter) >= (self.end_year, self.end_quarter):
            raise ValueError("Başlangıç çeyreği bitiş çeyreğinden önce olmalıdır")
        return self


def _period(year: int, quarter: int) -> str:
    return f"{year:04d}-{quarter * 3:02d}"


def _quarter_periods(start: str, end: str) -> tuple[str, ...]:
    year, month = (int(part) for part in start.split("-"))
    end_year, end_month = (int(part) for part in end.split("-"))
    periods: list[str] = []
    while (year, month) <= (end_year, end_month):
        periods.append(f"{year:04d}-{month:02d}")
        month += 3
        if month > 12:
            year, month = year + 1, month - 12
    return tuple(periods)


def _decimal(row: dict[str, object], series_id: str) -> Decimal | None:
    value = row.get(column_name(series_id))
    return None if value is None else Decimal(str(value))


def _rank_desc(value: Decimal, values: list[Decimal]) -> int:
    return 1 + sum(other > value for other in values)


def _digest(snapshot_ids: tuple[str, ...]) -> str:
    return hashlib.sha256("|".join(sorted(snapshot_ids)).encode("utf-8")).hexdigest()


def _display(value: Decimal) -> float:
    return float(value.quantize(DISPLAY_QUANTUM))


def _comparison(tourism_hhi: Decimal, agriculture_hhi: Decimal) -> str:
    if tourism_hhi > agriculture_hhi:
        return "tourism"
    if agriculture_hhi > tourism_hhi:
        return "agriculture"
    return "equal"


def analyze_province_sector_concentration(
    params: BaseModel, context: ExecutionContext
) -> RecipePayload:
    if not isinstance(params, ProvinceSectorConcentrationParams):
        raise TypeError("ProvinceSectorConcentrationParams is required")

    start = _period(params.start_year, params.start_quarter)
    end = _period(params.end_year, params.end_quarter)
    expected_periods = _quarter_periods(start, end)
    catalog = load_catalog(context.repo_root)
    panel = build_panel_table(
        SERIES_IDS,
        catalog=catalog,
        repo_root=context.repo_root,
        start_period=start,
        end_period=end,
    )

    if tuple(panel.periods) != expected_periods:
        raise ScriptExecutionError(
            "data_limitation",
            f"Q15 için eksiksiz çeyrek dizisi gerekir: {len(expected_periods)} beklenirken "
            f"{len(panel.periods)} bulundu",
        )
    if len(panel.entities) != EXPECTED_PROVINCES:
        raise ScriptExecutionError(
            "data_limitation",
            f"Q15 için {EXPECTED_PROVINCES} yerli il gerekir; {len(panel.entities)} bulundu",
        )
    if tuple(panel.aggregate_entities) != ("YURT DIŞI",):
        raise ScriptExecutionError(
            "data_limitation", "Q15 için ayrı ve tek YURT DIŞI satırı gerekir"
        )

    indexed: dict[tuple[str, str], dict[str, object]] = {}
    for source_row in panel.rows:
        entity = str(source_row[panel.entity_column])
        period = str(source_row[panel.period_column])
        key = (entity, period)
        if key in indexed:
            raise ScriptExecutionError("data_limitation", f"Q15 yinelenen panel anahtarı: {key}")
        indexed[key] = dict(source_row)

    balances: dict[str, dict[str, dict[str, Decimal]]] = {
        sector: {} for sector in SECTORS
    }
    shares: dict[str, dict[str, dict[str, Decimal]]] = {
        sector: {} for sector in SECTORS
    }
    concentration_rows: list[dict[str, object]] = []
    aggregate_rows: list[dict[str, object]] = []
    boundary_ties: dict[str, dict[str, int]] = {sector: {} for sector in SECTORS}

    for sector in SECTORS:
        series_id = SERIES_BY_SECTOR[sector]
        for period in expected_periods:
            period_balances: dict[str, Decimal] = {}
            for entity in panel.entities:
                row = indexed.get((entity, period))
                if row is None:
                    raise ScriptExecutionError(
                        "data_limitation", f"Q15 eksik panel hücresi: {entity}/{period}"
                    )
                value = _decimal(row, series_id)
                if value is None or not value.is_finite() or value < 0:
                    raise ScriptExecutionError(
                        "data_limitation",
                        f"Q15 geçersiz sektör bakiyesi: {sector}/{entity}/{period}",
                    )
                period_balances[entity] = value
            total = sum(period_balances.values(), Decimal("0"))
            if total <= 0:
                raise ScriptExecutionError(
                    "data_limitation", f"Q15 pozitif sektör toplamı yok: {sector}/{period}"
                )
            period_shares = {
                entity: value / total * HUNDRED
                for entity, value in period_balances.items()
            }
            ordered = sorted(period_shares.items(), key=lambda item: (-item[1], item[0]))
            tenth_share = ordered[GROUP_SIZE - 1][1]
            tie_count = sum(share == tenth_share for _, share in ordered)
            boundary_ties[sector][period] = tie_count
            cr10 = sum((share for _, share in ordered[:GROUP_SIZE]), Decimal("0"))
            hhi = sum((share * share for share in period_shares.values()), Decimal("0"))
            concentration_rows.append(
                {
                    "sector": sector,
                    "period": f"{period[:4]}-Q{int(period[5:7]) // 3}",
                    "domestic_total_thousand_try": str(total),
                    "cr10_percent": str(cr10),
                    "hhi_0_10000": str(hhi),
                    "tenth_share_percent": str(tenth_share),
                    "tenth_boundary_tie_count": tie_count,
                }
            )
            balances[sector][period] = period_balances
            shares[sector][period] = period_shares

            aggregate = _decimal(indexed[("YURT DIŞI", period)], series_id)
            if aggregate is None or not aggregate.is_finite() or aggregate < 0:
                raise ScriptExecutionError(
                    "data_limitation", f"Q15 geçersiz YURT DIŞI bakiyesi: {sector}/{period}"
                )
            aggregate_rows.append(
                {
                    "sector": sector,
                    "period": f"{period[:4]}-Q{int(period[5:7]) // 3}",
                    "balance_thousand_try": str(aggregate),
                    "included_in_domestic_denominator": False,
                }
            )

    selected: dict[str, dict[str, set[str]]] = {}
    for sector in SECTORS:
        selected[sector] = {}
        for label, period in (("start", start), ("end", end)):
            ordered_values = sorted(shares[sector][period].values(), reverse=True)
            threshold = ordered_values[GROUP_SIZE - 1]
            selected[sector][label] = {
                entity
                for entity, share in shares[sector][period].items()
                if share >= threshold
            }

    table_rows: list[dict[str, object]] = []
    trajectory_rows: list[dict[str, object]] = []
    endpoint_groups: dict[str, dict[str, object]] = {}
    for sector in SECTORS:
        start_values = list(shares[sector][start].values())
        end_values = list(shares[sector][end].values())
        tracked = selected[sector]["start"] | selected[sector]["end"]
        endpoint_groups[sector] = {
            "start": sorted(selected[sector]["start"]),
            "end": sorted(selected[sector]["end"]),
            "tracked_union": sorted(tracked),
        }
        ordered_entities = sorted(
            tracked,
            key=lambda entity: (
                _rank_desc(shares[sector][end][entity], end_values),
                _rank_desc(shares[sector][start][entity], start_values),
                entity,
            ),
        )
        for entity in ordered_entities:
            start_share = shares[sector][start][entity]
            end_share = shares[sector][end][entity]
            start_rank = _rank_desc(start_share, start_values)
            end_rank = _rank_desc(end_share, end_values)
            relative_change = (
                None
                if start_share == 0
                else (end_share / start_share - Decimal("1")) * HUNDRED
            )
            table_rows.append(
                {
                    "month_start": f"{start}-01",
                    "end_month": end,
                    "entity": entity,
                    "sector": sector,
                    "start_rank_desc": start_rank,
                    "end_rank_desc": end_rank,
                    "rank_change": start_rank - end_rank,
                    "start_share_percent": _display(start_share),
                    "end_share_percent": _display(end_share),
                    "share_change_percentage_points": _display(end_share - start_share),
                    "relative_share_change_percent": (
                        None if relative_change is None else _display(relative_change)
                    ),
                    "start_balance_million_try": _display(
                        balances[sector][start][entity] / MILLION
                    ),
                    "end_balance_million_try": _display(
                        balances[sector][end][entity] / MILLION
                    ),
                    "in_start_top_group": entity in selected[sector]["start"],
                    "in_end_top_group": entity in selected[sector]["end"],
                }
            )
            for period in expected_periods:
                trajectory_rows.append(
                    {
                        "sector": sector,
                        "entity": entity,
                        "period": f"{period[:4]}-Q{int(period[5:7]) // 3}",
                        "share_percent": str(shares[sector][period][entity]),
                        "balance_thousand_try": str(balances[sector][period][entity]),
                    }
                )

    concentration = {
        (row["sector"], row["period"]): row for row in concentration_rows
    }
    start_label = f"{params.start_year:04d}-Q{params.start_quarter}"
    end_label = f"{params.end_year:04d}-Q{params.end_quarter}"
    start_tourism_hhi = Decimal(str(concentration[("tourism", start_label)]["hhi_0_10000"]))
    start_agriculture_hhi = Decimal(
        str(concentration[("agriculture", start_label)]["hhi_0_10000"])
    )
    end_tourism_hhi = Decimal(str(concentration[("tourism", end_label)]["hhi_0_10000"]))
    end_agriculture_hhi = Decimal(
        str(concentration[("agriculture", end_label)]["hhi_0_10000"])
    )

    snapshots = tuple(sorted(set(panel.snapshot_ids)))
    evidence_id = "q15-province-sector-concentration-v1"
    return RecipePayload(
        result=ScriptResult(
            status=ExecutionStatus.OK,
            script_ref=SCRIPT_REF,
            summary={
                "start_period": start_label,
                "end_period": end_label,
                "period_count": len(expected_periods),
                "province_count": len(panel.entities),
                "tourism_start_top_count": len(selected["tourism"]["start"]),
                "tourism_end_top_count": len(selected["tourism"]["end"]),
                "agriculture_start_top_count": len(selected["agriculture"]["start"]),
                "agriculture_end_top_count": len(selected["agriculture"]["end"]),
                "tourism_tracked_count": len(endpoint_groups["tourism"]["tracked_union"]),
                "agriculture_tracked_count": len(endpoint_groups["agriculture"]["tracked_union"]),
                "start_tourism_hhi": _display(start_tourism_hhi),
                "start_agriculture_hhi": _display(start_agriculture_hhi),
                "end_tourism_hhi": _display(end_tourism_hhi),
                "end_agriculture_hhi": _display(end_agriculture_hhi),
                "start_more_concentrated_sector": _comparison(
                    start_tourism_hhi, start_agriculture_hhi
                ),
                "end_more_concentrated_sector": _comparison(
                    end_tourism_hhi, end_agriculture_hhi
                ),
                "broad_exposure_status": "not_testable",
                "map_status": "limitation",
            },
            evidence_ids=[evidence_id],
            sources=["https://www.bddk.org.tr/BultenFinturk/tr/Home/VeriGetir"],
            warnings_tr=[
                "Değerler nominal sektör kredi stokudur; yeni kredi kullandırımını veya reel büyümeyi göstermez.",
                "Geniş maruziyet bileşenlerinin ayrık olduğu doğrulanmadığı için ikincil kontrol test edilemedi.",
                "Harita, güvenilir il-geometri eşlemesi bulunmadığı için yayımlanmadı.",
            ],
        ),
        answer_tr="Q15 sonucu bağımsız doğrulamayı bekliyor.",
        table_rows=table_rows,
        evidence={
            "evidence_id": evidence_id,
            "dataset_sha256": _digest(snapshots),
            "snapshot_ids": list(snapshots),
            "series_ids": list(SERIES_IDS),
            "period": {
                "start_quarter": start_label,
                "end_quarter": end_label,
                "quarter_count": len(expected_periods),
            },
            "coverage": {
                "status": "complete",
                "expected_province_count": EXPECTED_PROVINCES,
                "observed_province_count": len(panel.entities),
                "expected_quarter_count": len(expected_periods),
                "observed_quarter_count": len(panel.periods),
                "aggregate_entities": list(panel.aggregate_entities),
                "imputation": False,
            },
            "units": {
                "source_balance": "nominal_TRY_thousand_stock",
                "display_balance": "nominal_TRY_million_stock",
                "province_share": "percent",
                "share_change": "percentage_points",
                "hhi": "0_to_10000",
            },
            "rules": {
                "entity_universe": "81_domestic_provinces",
                "aggregate_policy": "YURT_DISI_excluded_and_reported_separately",
                "denominator": "same_sector_same_quarter_domestic_total",
                "endpoint_selection": "separate_start_and_end_top10_then_union",
                "ranking_precision": "unrounded_decimal",
                "published_boundary_ties": "include_all_exact_ties",
                "cr10": "exactly_10_largest_shares",
                "hhi": "sum_of_squared_percentage_shares",
                "primary_concentration_metric": "hhi",
                "trajectory": "observed_quarterly_unsmoothed",
                "missing": "fail_no_imputation",
                "claim_level": "descriptive",
                "materiality_threshold": "none",
            },
            "endpoint_groups": endpoint_groups,
            "province_share_series": trajectory_rows,
            "concentration_series": concentration_rows,
            "aggregate_context": aggregate_rows,
            "broad_exposure_robustness": {
                "status": "not_testable",
                "reason_code": "component_non_overlap_not_documented",
                "requested_components": [
                    "registered_sector_credit",
                    "nonperforming_sector_credit",
                    "noncash_sector_exposure",
                ],
                "silent_sum_used": False,
                "primary_result_affected": False,
            },
            "map": {
                "status": "limitation",
                "code": "map_limitation",
                "required_views": [
                    "tourism_2021Q1",
                    "tourism_2026Q2",
                    "agriculture_2021Q1",
                    "agriculture_2026Q2",
                ],
                "reason_tr": "Depoda doğrulanmış 81-il geometri kimlik eşlemesi bulunmuyor.",
                "fixed_scale_within_sector": True,
                "fallback_used": False,
            },
        },
    )

