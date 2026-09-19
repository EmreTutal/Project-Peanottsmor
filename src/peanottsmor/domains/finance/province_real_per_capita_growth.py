"""Q14 recipe: real per-capita provincial credit and deposit growth."""

from __future__ import annotations

import hashlib
import math
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from ...catalog import load_catalog
from ...contracts import ExecutionStatus, RecipePayload, ScriptRef, ScriptResult
from ...lakehouse import build_panel_table, build_series_table, column_name
from ...scripts.spec import ExecutionContext, ScriptExecutionError


SCRIPT_REF = ScriptRef(script_id="analyze_province_real_per_capita_growth", version="1.0.0")
CREDIT = "finturk.per_capita.cash_credit"
DEPOSIT = "finturk.per_capita.total_deposits"
CPI = "evds.cpi"
PANEL_SERIES = (CREDIT, DEPOSIT)
SERIES_IDS = (*PANEL_SERIES, CPI)
EXPECTED_PROVINCES = 81
GROUP_SIZE = 10
INDEX_BASE = Decimal("100")


class ProvinceRealPerCapitaGrowthParams(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    start_year: int = Field(default=2021, ge=1900, le=2100)
    start_quarter: int = Field(default=1, ge=1, le=4)
    end_year: int = Field(default=2026, ge=1900, le=2100)
    end_quarter: int = Field(default=2, ge=1, le=4)

    @model_validator(mode="after")
    def _ordered(self) -> "ProvinceRealPerCapitaGrowthParams":
        if (self.start_year, self.start_quarter) >= (self.end_year, self.end_quarter):
            raise ValueError("Başlangıç çeyreği bitiş çeyreğinden önce olmalıdır")
        return self


def _period(year: int, quarter: int) -> str:
    return f"{year:04d}-{quarter * 3:02d}"


def _decimal(row: dict[str, object], series_id: str) -> Decimal | None:
    value = row.get(column_name(series_id))
    return None if value is None else Decimal(str(value))


def _digest(snapshot_ids: tuple[str, ...]) -> str:
    return hashlib.sha256("|".join(sorted(snapshot_ids)).encode("utf-8")).hexdigest()


def _rank_desc(value: Decimal, values: list[Decimal]) -> int:
    return 1 + sum(other > value for other in values)


def _annualized_percent(end: Decimal, start: Decimal, years: Decimal) -> Decimal:
    rate = (math.pow(float(end / start), 1.0 / float(years)) - 1.0) * 100.0
    return Decimal(str(rate))


def analyze_province_real_per_capita_growth(
    params: BaseModel, context: ExecutionContext
) -> RecipePayload:
    if not isinstance(params, ProvinceRealPerCapitaGrowthParams):
        raise TypeError("ProvinceRealPerCapitaGrowthParams is required")

    start = _period(params.start_year, params.start_quarter)
    end = _period(params.end_year, params.end_quarter)
    catalog = load_catalog(context.repo_root)
    panel = build_panel_table(
        PANEL_SERIES,
        catalog=catalog,
        repo_root=context.repo_root,
        start_period=start,
        end_period=end,
    )
    cpi_table = build_series_table(
        (CPI,),
        catalog=catalog,
        repo_root=context.repo_root,
        start_period=start,
        end_period=end,
    )

    cpi_rows = {str(row[cpi_table.period_column]): row for row in cpi_table.rows}
    try:
        start_cpi = _decimal(cpi_rows[start], CPI)
        end_cpi = _decimal(cpi_rows[end], CPI)
    except KeyError as exc:
        raise ScriptExecutionError(
            "data_limitation", f"Q14 için tam TÜFE uç ayı bulunamadı: {exc.args[0]}"
        ) from exc
    if start_cpi is None or end_cpi is None or start_cpi <= 0 or end_cpi <= 0:
        raise ScriptExecutionError(
            "data_limitation", "Q14 için pozitif tam TÜFE uç ayları bulunamadı"
        )

    endpoint_rows: dict[str, dict[str, dict[str, object]]] = {}
    for row in panel.rows:
        entity = str(row[panel.entity_column])
        period = str(row[panel.period_column])
        if period in {start, end}:
            endpoint_rows.setdefault(entity, {})[period] = row

    eligible: dict[str, dict[str, Decimal]] = {}
    excluded: list[dict[str, str]] = []
    for entity in sorted(panel.entities):
        by_period = endpoint_rows.get(entity, {})
        if start not in by_period or end not in by_period:
            excluded.append({"entity": entity, "reason": "missing_exact_endpoint"})
            continue
        start_credit = _decimal(by_period[start], CREDIT)
        end_credit = _decimal(by_period[end], CREDIT)
        start_deposit = _decimal(by_period[start], DEPOSIT)
        end_deposit = _decimal(by_period[end], DEPOSIT)
        if any(value is None for value in (start_credit, end_credit, start_deposit, end_deposit)):
            excluded.append({"entity": entity, "reason": "missing_measure_endpoint"})
            continue
        values = (start_credit, end_credit, start_deposit, end_deposit)
        if any(value <= 0 for value in values if value is not None):
            excluded.append({"entity": entity, "reason": "nonpositive_measure_endpoint"})
            continue
        eligible[entity] = {
            "credit_start_nominal": start_credit,
            "credit_end_nominal": end_credit,
            "deposit_start_nominal": start_deposit,
            "deposit_end_nominal": end_deposit,
        }  # type: ignore[dict-item]

    if len(eligible) < GROUP_SIZE:
        raise ScriptExecutionError(
            "data_limitation",
            f"Q14 sıralaması için en az {GROUP_SIZE} ortak il gerekir; {len(eligible)} bulundu",
        )

    years = Decimal((params.end_year - params.start_year) * 4 + params.end_quarter - params.start_quarter) / Decimal("4")
    metrics: dict[str, dict[str, dict[str, Decimal]]] = {"credit": {}, "deposit": {}}
    for entity, source in eligible.items():
        for measure in ("credit", "deposit"):
            nominal_start = source[f"{measure}_start_nominal"]
            nominal_end = source[f"{measure}_end_nominal"]
            real_start = nominal_start * INDEX_BASE / start_cpi
            real_end = nominal_end * INDEX_BASE / end_cpi
            growth = (real_end / real_start - Decimal("1")) * Decimal("100")
            metrics[measure][entity] = {
                "nominal_start": nominal_start,
                "nominal_end": nominal_end,
                "real_start": real_start,
                "real_end": real_end,
                "growth": growth,
                "annualized": _annualized_percent(real_end, real_start, years),
                "absolute_change": real_end - real_start,
            }

    selected_entities: dict[str, set[str]] = {}
    for measure, by_entity in metrics.items():
        growth_values = sorted(
            (values["growth"] for values in by_entity.values()), reverse=True
        )
        threshold = growth_values[GROUP_SIZE - 1]
        selected_entities[measure] = {
            entity
            for entity, values in by_entity.items()
            if values["growth"] >= threshold
        }

    overlap = selected_entities["credit"] & selected_entities["deposit"]
    rows: list[dict[str, object]] = []
    source_rows: list[dict[str, str]] = []
    for measure in ("credit", "deposit"):
        growth_values = [item["growth"] for item in metrics[measure].values()]
        selected = sorted(
            selected_entities[measure],
            key=lambda entity: (
                -metrics[measure][entity]["growth"],
                -metrics[measure][entity]["absolute_change"],
                entity,
            ),
        )
        for entity in selected:
            values = metrics[measure][entity]
            rows.append(
                {
                    "month_start": f"{start}-01",
                    "end_month": end,
                    "entity": entity,
                    "measure": measure,
                    "rank_desc": _rank_desc(values["growth"], growth_values),
                    "start_real_try_per_person": float(values["real_start"].quantize(Decimal("0.000001"))),
                    "end_real_try_per_person": float(values["real_end"].quantize(Decimal("0.000001"))),
                    "real_change_try_per_person": float(values["absolute_change"].quantize(Decimal("0.000001"))),
                    "cumulative_real_growth_percent": float(values["growth"].quantize(Decimal("0.000001"))),
                    "annualized_real_growth_percent": float(values["annualized"].quantize(Decimal("0.000001"))),
                    "in_both_top_groups": entity in overlap,
                }
            )
            source_rows.append(
                {
                    "entity": entity,
                    "measure": measure,
                    "start_nominal_try_per_person": str(values["nominal_start"]),
                    "end_nominal_try_per_person": str(values["nominal_end"]),
                    "growth_percent_unrounded": str(values["growth"]),
                }
            )

    snapshots = tuple(sorted(set(panel.snapshot_ids) | set(cpi_table.snapshot_ids)))
    coverage_status = (
        "complete" if len(eligible) == EXPECTED_PROVINCES and not excluded else "partial_result"
    )
    evidence_id = "q14-province-real-per-capita-growth-v1"
    return RecipePayload(
        result=ScriptResult(
            status=ExecutionStatus.OK,
            script_ref=SCRIPT_REF,
            summary={
                "start_period": f"{params.start_year:04d}-Q{params.start_quarter}",
                "end_period": f"{params.end_year:04d}-Q{params.end_quarter}",
                "start_cpi_month": start,
                "end_cpi_month": end,
                "coverage_status": coverage_status,
                "expected_province_count": EXPECTED_PROVINCES,
                "eligible_province_count": len(eligible),
                "excluded_entity_count": len(excluded),
                "credit_top_count": len(selected_entities["credit"]),
                "deposit_top_count": len(selected_entities["deposit"]),
                "overlap_count": len(overlap),
                "population_robustness_status": "not_testable",
            },
            evidence_ids=[evidence_id],
            sources=[
                "https://www.bddk.org.tr/BultenFinturk/tr/Home/VeriGetir",
                "https://evds2.tcmb.gov.tr/",
                "https://data.tuik.gov.tr/Bulten/Index?p=Adrese-Dayali-Nufus-Kayit-Sistemi-Sonuclari-2025-53899",
            ],
            warnings_tr=[
                "Ulusal TÜFE bütün illere ortak uygulandığı için reel ve nominal büyüme sıralaması aynıdır.",
                "Sonuç il bazlı fiyat veya yaşam maliyeti farkını ölçmez.",
                "TÜİK nüfusu yıllık ve son doğrulanmış referans tarihi 2025 yıl sonu olduğu için 2026 ikinci çeyrek sağlamlık hesabı yapılmadı.",
                "Harita, güvenilir il-geometri eşlemesi bulunmadığı için yayımlanmadı.",
            ],
        ),
        answer_tr="Q14 sonucu bağımsız doğrulamayı bekliyor.",
        table_rows=rows,
        evidence={
            "evidence_id": evidence_id,
            "dataset_sha256": _digest(snapshots),
            "snapshot_ids": list(snapshots),
            "series_ids": list(SERIES_IDS),
            "period": {
                "start_quarter": f"{params.start_year:04d}-Q{params.start_quarter}",
                "end_quarter": f"{params.end_year:04d}-Q{params.end_quarter}",
                "start_month": start,
                "end_month": end,
            },
            "coverage": {
                "status": coverage_status,
                "expected_province_count": EXPECTED_PROVINCES,
                "eligible_province_count": len(eligible),
                "excluded_entities": excluded,
                "imputation": False,
            },
            "units": {
                "source": "nominal_TRY_per_person",
                "real": "constant_2025_TRY_per_person",
                "growth": "percent",
                "cpi_index_base": "2025=100",
            },
            "rules": {
                "deflation": "nominal_value * 100 / CPI_t",
                "growth": "(real_end / real_start - 1) * 100",
                "ranking": "cumulative_real_growth_percent_desc",
                "ranking_precision": "unrounded_decimal",
                "boundary_ties": "include_all_exact_ties",
                "tie_display_order": "real_change_try_per_person_desc_then_entity",
                "entity_universe": "shared_complete_case_credit_and_deposit",
                "missing": "exclude_no_imputation",
                "claim_level": "descriptive",
            },
            "cpi": {
                "start_month": start,
                "start_value": str(start_cpi),
                "end_month": end,
                "end_value": str(end_cpi),
            },
            "source_values": source_rows,
            "top_group_overlap": sorted(overlap),
            "population_robustness": {
                "status": "not_testable",
                "reason_code": "exact_2026q2_tuik_population_unavailable",
                "source_frequency": "annual",
                "latest_verified_reference_date": "2025-12-31",
                "projection_or_interpolation_used": False,
                "primary_result_affected": False,
            },
            "map": {
                "status": "limitation",
                "code": "map_limitation",
                "reason_tr": "Depoda doğrulanmış il-geometri kimlik eşlemesi bulunmuyor.",
                "fallback_used": False,
            },
        },
    )

