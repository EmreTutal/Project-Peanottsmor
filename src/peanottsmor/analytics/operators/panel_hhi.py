"""Versioned panel operator for entity shares and HHI concentration.

Unlike the column operators, this operator consumes a :class:`PanelTable`: its
calculation depends on an explicit entity universe within every period.  The
Q15 recipe invokes it once per sector and records the exact operator version in
evidence.  Independent verification deliberately does not import this module.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from pydantic import BaseModel, ConfigDict, Field

from ...contracts import Frequency, MeasureType, PanelTable, ScriptRef
from ...lakehouse import column_name
from ...scripts.spec import ScriptExecutionError


SCRIPT_REF = ScriptRef(script_id="panel_hhi", version="1.0.0")
HHI_SCALE = Decimal("10000")
HUNDRED = Decimal("100")


class PanelHHIParams(BaseModel):
    """All substantive choices are explicit and therefore auditable."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    sector_id: str = Field(min_length=1)
    sector_label_tr: str = Field(min_length=1)
    value_series_id: str = Field(min_length=1)
    expected_periods: tuple[str, ...] = Field(min_length=2)
    expected_entity_count: int = Field(default=81, ge=2)
    aggregate_entity: str = Field(default="YURT DIŞI", min_length=1)
    top_group_size: int = Field(default=10, ge=1)


@dataclass(frozen=True)
class ProvinceHHIValue:
    entity: str
    balance: Decimal
    share: Decimal
    rank_desc: int
    in_top_group: bool
    contribution_qoq: Decimal | None


@dataclass(frozen=True)
class PeriodHHIValue:
    period: str
    domestic_total: Decimal
    hhi: Decimal
    delta_hhi: Decimal | None
    foreign_balance: Decimal
    foreign_share_all_rows: Decimal
    provinces: tuple[ProvinceHHIValue, ...]


@dataclass(frozen=True)
class PanelHHIOutcome:
    operator_ref: ScriptRef
    sector_id: str
    sector_label_tr: str
    value_series_id: str
    periods: tuple[PeriodHHIValue, ...]
    max_increase_periods: tuple[str, ...]
    max_increase_delta: Decimal


def _decimal(value: object, *, field: str) -> Decimal:
    if value is None or value == "":
        raise ScriptExecutionError(
            "data_precondition_failed", f"{field}: eksik bakiye"
        )
    try:
        parsed = Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise ScriptExecutionError(
            "data_precondition_failed", f"{field}: sayısal olmayan bakiye"
        ) from exc
    if not parsed.is_finite() or parsed < 0:
        raise ScriptExecutionError(
            "data_precondition_failed", f"{field}: negatif veya sonlu olmayan bakiye"
        )
    return parsed


def apply_panel_hhi(params: PanelHHIParams, panel: PanelTable) -> PanelHHIOutcome:
    """Calculate full-precision domestic shares, HHI, deltas and contributions."""

    if tuple(panel.periods) != params.expected_periods:
        raise ScriptExecutionError(
            "data_precondition_failed",
            "Q15 dönem paneli beklenen çeyreklerle birebir eşleşmiyor",
        )
    if len(panel.entities) != params.expected_entity_count:
        raise ScriptExecutionError(
            "data_precondition_failed",
            f"Q15 {params.expected_entity_count} il bekliyor; {len(panel.entities)} bulundu",
        )
    if set(panel.aggregate_entities) != {params.aggregate_entity}:
        raise ScriptExecutionError(
            "data_precondition_failed",
            "Q15 YURT DIŞI satırını ayrı ve tek aggregate varlık olarak bekliyor",
        )
    if params.top_group_size > params.expected_entity_count:
        raise ScriptExecutionError(
            "arguments_invalid", "Q15 ilk-grup boyutu il sayısını aşamaz"
        )

    value_column = column_name(params.value_series_id)
    metadata = next((item for item in panel.columns if item.name == value_column), None)
    if metadata is None:
        raise ScriptExecutionError(
            "data_precondition_failed", f"Q15 seri kolonu yok: {params.value_series_id}"
        )
    if (
        metadata.unit != "TRY_thousand"
        or metadata.measure_type is not MeasureType.STOCK
        or metadata.frequency is not Frequency.QUARTERLY
    ):
        raise ScriptExecutionError(
            "data_precondition_failed",
            f"Q15 seri metaverisi uyumsuz: {metadata.unit}/"
            f"{metadata.measure_type.value}/{metadata.frequency.value}",
        )

    indexed: dict[tuple[str, str], dict[str, object]] = {}
    for raw_row in panel.rows:
        entity = str(raw_row.get(panel.entity_column, ""))
        period = str(raw_row.get(panel.period_column, ""))
        key = (period, entity)
        if not entity or not period or key in indexed:
            raise ScriptExecutionError(
                "data_precondition_failed", f"Q15 geçersiz/yinelenen panel anahtarı: {key}"
            )
        indexed[key] = dict(raw_row)

    expected_entities = set(panel.entities) | {params.aggregate_entity}
    expected_keys = {
        (period, entity)
        for period in params.expected_periods
        for entity in expected_entities
    }
    if set(indexed) != expected_keys:
        raise ScriptExecutionError(
            "data_precondition_failed", "Q15 dönem-il paneli eksik veya fazla anahtar içeriyor"
        )

    raw_periods: list[dict[str, object]] = []
    previous_shares: dict[str, Decimal] | None = None
    previous_hhi: Decimal | None = None
    for period in params.expected_periods:
        balances = {
            entity: _decimal(
                indexed[(period, entity)].get(value_column),
                field=f"{params.sector_id}/{period}/{entity}",
            )
            for entity in panel.entities
        }
        domestic_total = sum(balances.values(), Decimal("0"))
        if domestic_total <= 0:
            raise ScriptExecutionError(
                "data_precondition_failed",
                f"{params.sector_id}/{period}: yurt içi sektör toplamı pozitif değil",
            )
        foreign = _decimal(
            indexed[(period, params.aggregate_entity)].get(value_column),
            field=f"{params.sector_id}/{period}/{params.aggregate_entity}",
        )
        shares = {entity: balance / domestic_total for entity, balance in balances.items()}
        hhi = HHI_SCALE * sum((share * share for share in shares.values()), Decimal("0"))
        delta = None if previous_hhi is None else hhi - previous_hhi
        contributions = (
            {entity: None for entity in shares}
            if previous_shares is None
            else {
                entity: HHI_SCALE * (share * share - previous_shares[entity] * previous_shares[entity])
                for entity, share in shares.items()
            }
        )
        descending = sorted(shares.values(), reverse=True)
        threshold = descending[params.top_group_size - 1]
        values = tuple(
            ProvinceHHIValue(
                entity=entity,
                balance=balances[entity],
                share=shares[entity],
                rank_desc=1 + sum(other > shares[entity] for other in shares.values()),
                in_top_group=shares[entity] >= threshold,
                contribution_qoq=contributions[entity],
            )
            for entity in sorted(panel.entities, key=lambda item: (-shares[item], item))
        )
        raw_periods.append(
            {
                "period": period,
                "domestic_total": domestic_total,
                "hhi": hhi,
                "delta_hhi": delta,
                "foreign_balance": foreign,
                "foreign_share_all_rows": foreign / (domestic_total + foreign),
                "provinces": values,
            }
        )
        previous_hhi = hhi
        previous_shares = shares

    deltas = [item["delta_hhi"] for item in raw_periods[1:]]
    max_delta = max(value for value in deltas if isinstance(value, Decimal))
    max_periods = tuple(
        str(item["period"])
        for item in raw_periods[1:]
        if item["delta_hhi"] == max_delta
    )
    return PanelHHIOutcome(
        operator_ref=SCRIPT_REF,
        sector_id=params.sector_id,
        sector_label_tr=params.sector_label_tr,
        value_series_id=params.value_series_id,
        periods=tuple(PeriodHHIValue(**item) for item in raw_periods),
        max_increase_periods=max_periods,
        max_increase_delta=max_delta,
    )
