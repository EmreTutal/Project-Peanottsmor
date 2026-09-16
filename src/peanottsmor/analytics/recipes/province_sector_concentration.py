"""Q15 recipe: quarterly provincial concentration of two sector credit stocks."""

from __future__ import annotations

import hashlib
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict

from ...catalog import load_catalog
from ...contracts import ExecutionStatus, RecipePayload, ScriptRef, ScriptResult
from ...lakehouse import build_panel_table
from ...scripts.spec import ExecutionContext
from ..operators.panel_hhi import PanelHHIParams, apply_panel_hhi


SCRIPT_REF = ScriptRef(script_id="analyze_province_sector_concentration", version="1.0.0")
TOURISM = "finturk.sectoral.tourism"
AGRICULTURE = "finturk.sectoral.agriculture"
SERIES_IDS = (TOURISM, AGRICULTURE)
EXPECTED_PROVINCES = 81
TOP_GROUP_SIZE = 10
AGGREGATE_ENTITY = "YURT DIŞI"

SECTORS = (
    ("tourism", "Turizm", TOURISM),
    (
        "agriculture_and_fisheries",
        "Ziraat ve Balıkçılık (sorudaki tarım)",
        AGRICULTURE,
    ),
)


class ProvinceSectorConcentrationParams(BaseModel):
    """The locked Q15 horizon; alternative windows require a design amendment."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    start_year: Literal[2021] = 2021
    start_quarter: Literal[1] = 1
    end_year: Literal[2026] = 2026
    end_quarter: Literal[2] = 2


def _month(year: int, quarter: int) -> str:
    return f"{year:04d}-{quarter * 3:02d}"


def _quarter_label(period: str) -> str:
    year, month = period.split("-")
    return f"{year}-Q{int(month) // 3}"


def _quarter_periods(start_year: int, start_quarter: int, end_year: int, end_quarter: int) -> tuple[str, ...]:
    periods: list[str] = []
    year, quarter = start_year, start_quarter
    while (year, quarter) <= (end_year, end_quarter):
        periods.append(_month(year, quarter))
        quarter += 1
        if quarter == 5:
            year, quarter = year + 1, 1
    return tuple(periods)


def _q6(value: Decimal) -> float:
    return float(value.quantize(Decimal("0.000001")))


def _digest(snapshot_ids: tuple[str, ...]) -> str:
    return hashlib.sha256("|".join(sorted(snapshot_ids)).encode("utf-8")).hexdigest()


def analyze_province_sector_concentration(
    params: BaseModel, context: ExecutionContext
) -> RecipePayload:
    if not isinstance(params, ProvinceSectorConcentrationParams):
        raise TypeError("ProvinceSectorConcentrationParams is required")

    start = _month(params.start_year, params.start_quarter)
    end = _month(params.end_year, params.end_quarter)
    expected_periods = _quarter_periods(
        params.start_year,
        params.start_quarter,
        params.end_year,
        params.end_quarter,
    )
    panel = build_panel_table(
        SERIES_IDS,
        catalog=load_catalog(context.repo_root),
        repo_root=context.repo_root,
        start_period=start,
        end_period=end,
    )

    outcomes = tuple(
        apply_panel_hhi(
            PanelHHIParams(
                sector_id=sector_id,
                sector_label_tr=label,
                value_series_id=series_id,
                expected_periods=expected_periods,
                expected_entity_count=EXPECTED_PROVINCES,
                aggregate_entity=AGGREGATE_ENTITY,
                top_group_size=TOP_GROUP_SIZE,
            ),
            panel,
        )
        for sector_id, label, series_id in SECTORS
    )

    rows: list[dict[str, object]] = []
    source_values: list[dict[str, object]] = []
    period_summaries: list[dict[str, object]] = []
    foreign_context: list[dict[str, object]] = []
    maximum_increases: list[dict[str, object]] = []
    for outcome in outcomes:
        by_period = {item.period: item for item in outcome.periods}
        for item in outcome.periods:
            is_max = item.period in outcome.max_increase_periods
            period_summaries.append(
                {
                    "sector": outcome.sector_id,
                    "period": item.period,
                    "period_label": _quarter_label(item.period),
                    "domestic_total_try_thousand": str(item.domestic_total),
                    "hhi_unrounded": str(item.hhi),
                    "hhi_change_qoq_unrounded": (
                        None if item.delta_hhi is None else str(item.delta_hhi)
                    ),
                    "is_max_increase_period": is_max,
                }
            )
            foreign_context.append(
                {
                    "sector": outcome.sector_id,
                    "period": item.period,
                    "entity": AGGREGATE_ENTITY,
                    "balance_try_thousand": str(item.foreign_balance),
                    "share_of_all_rows_unrounded": str(item.foreign_share_all_rows),
                    "included_in_domestic_hhi": False,
                }
            )
            for province in item.provinces:
                row = {
                    "month_start": f"{item.period}-01",
                    "period_label": _quarter_label(item.period),
                    "sector": outcome.sector_id,
                    "sector_label_tr": outcome.sector_label_tr,
                    "entity": province.entity,
                    "rank_desc": province.rank_desc,
                    "balance_try_million": _q6(province.balance / Decimal("1000")),
                    "province_share_percent": _q6(province.share * Decimal("100")),
                    "hhi_0_10000": _q6(item.hhi),
                    "hhi_change_qoq": None if item.delta_hhi is None else _q6(item.delta_hhi),
                    "hhi_contribution_qoq": (
                        None
                        if province.contribution_qoq is None
                        else _q6(province.contribution_qoq)
                    ),
                    "is_top_group": province.in_top_group,
                    "is_max_increase_period": is_max,
                }
                rows.append(row)
                source_values.append(
                    {
                        "sector": outcome.sector_id,
                        "period": item.period,
                        "entity": province.entity,
                        "balance_try_thousand": str(province.balance),
                        "share_unrounded": str(province.share),
                        "hhi_unrounded": str(item.hhi),
                        "hhi_change_qoq_unrounded": (
                            None if item.delta_hhi is None else str(item.delta_hhi)
                        ),
                        "hhi_contribution_qoq_unrounded": (
                            None
                            if province.contribution_qoq is None
                            else str(province.contribution_qoq)
                        ),
                        "rank_desc": province.rank_desc,
                        "is_top_group": province.in_top_group,
                    }
                )

        for period in outcome.max_increase_periods:
            current = by_period[period]
            index = expected_periods.index(period)
            previous = expected_periods[index - 1]
            contribution_total = sum(
                (
                    province.contribution_qoq
                    for province in current.provinces
                    if province.contribution_qoq is not None
                ),
                Decimal("0"),
            )
            maximum_increases.append(
                {
                    "sector": outcome.sector_id,
                    "from_period": previous,
                    "to_period": period,
                    "from_period_label": _quarter_label(previous),
                    "to_period_label": _quarter_label(period),
                    "hhi_change_unrounded": str(outcome.max_increase_delta),
                    "province_contribution_sum_unrounded": str(contribution_total),
                }
            )

    summary_by_sector = {item.sector_id: item for item in outcomes}
    evidence_id = "q15-province-sector-concentration-v1"
    top_group_rows = sum(1 for row in rows if row["is_top_group"])
    return RecipePayload(
        result=ScriptResult(
            status=ExecutionStatus.OK,
            script_ref=SCRIPT_REF,
            summary={
                "start_period": _quarter_label(start),
                "end_period": _quarter_label(end),
                "period_count": len(expected_periods),
                "expected_province_count": EXPECTED_PROVINCES,
                "sector_count": len(outcomes),
                "row_count": len(rows),
                "top_group_row_count": top_group_rows,
                "max_increase_transition_count": len(maximum_increases),
                "coverage_status": "complete",
                "tourism_max_increase_periods": ",".join(
                    _quarter_label(item)
                    for item in summary_by_sector["tourism"].max_increase_periods
                ),
                "tourism_max_hhi_change": _q6(
                    summary_by_sector["tourism"].max_increase_delta
                ),
                "agriculture_max_increase_periods": ",".join(
                    _quarter_label(item)
                    for item in summary_by_sector[
                        "agriculture_and_fisheries"
                    ].max_increase_periods
                ),
                "agriculture_max_hhi_change": _q6(
                    summary_by_sector[
                        "agriculture_and_fisheries"
                    ].max_increase_delta
                ),
            },
            evidence_ids=[evidence_id],
            sources=["https://www.bddk.org.tr/BultenFinturk/tr/Home/VeriGetir"],
            warnings_tr=[
                "Kaynak değerler çeyrek sonu stok bakiyeleridir; yeni kredi kullandırımını göstermez.",
                "YURT DIŞI bakiyesi yurt içi il HHI hesabından ayrılmış ve kanıtta korunmuştur.",
                "Harita, güvenilir il-geometri eşlemesi bulunmadığı için yayımlanmadı.",
            ],
        ),
        answer_tr="Q15 sonucu bağımsız doğrulamayı bekliyor.",
        table_rows=rows,
        evidence={
            "evidence_id": evidence_id,
            "dataset_sha256": _digest(panel.snapshot_ids),
            "snapshot_ids": list(panel.snapshot_ids),
            "series_ids": list(SERIES_IDS),
            "period": {
                "start_quarter": _quarter_label(start),
                "end_quarter": _quarter_label(end),
                "expected_months": list(expected_periods),
            },
            "coverage": {
                "status": "complete",
                "expected_period_count": len(expected_periods),
                "observed_period_count": len(panel.periods),
                "expected_province_count": EXPECTED_PROVINCES,
                "observed_province_count": len(panel.entities),
                "aggregate_entities": list(panel.aggregate_entities),
                "missing_or_invalid_rows": [],
                "imputation": False,
            },
            "units": {
                "source_balance": {"currency": "TRY", "scale": "thousand", "measure": "stock"},
                "display_balance": {"currency": "TRY", "scale": "million", "conversion": "/1000"},
                "province_share": "percent",
                "hhi": "0_to_10000",
                "hhi_change_and_contribution": "HHI_points",
            },
            "rules": {
                "sectors": {
                    "tourism": TOURISM,
                    "agriculture_and_fisheries": AGRICULTURE,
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
            },
            "operator_pipeline": {
                "operator_ref": "panel_hhi@1.0.0",
                "invocations": [
                    {
                        "sector": outcome.sector_id,
                        "series_id": outcome.value_series_id,
                        "expected_period_count": len(expected_periods),
                        "expected_province_count": EXPECTED_PROVINCES,
                        "aggregate_entity": AGGREGATE_ENTITY,
                        "top_group_size": TOP_GROUP_SIZE,
                    }
                    for outcome in outcomes
                ],
            },
            "period_summaries": period_summaries,
            "source_values": source_values,
            "maximum_increases": maximum_increases,
            "foreign_context": foreign_context,
            "map": {
                "status": "limitation",
                "code": "map_limitation",
                "reason_tr": "Depoda doğrulanmış il-geometri kimlik eşlemesi bulunmuyor.",
                "fallback_used": False,
            },
        },
    )
