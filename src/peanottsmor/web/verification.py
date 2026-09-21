"""Domain checks that keep extracted web values from becoming silent claims."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from ..contracts import MeasureType
from .errors import WebError


@dataclass(frozen=True)
class WebObservation:
    period: str
    value: Decimal
    unit: str
    measure_type: MeasureType
    locator: str
    currency: str | None = None

    @classmethod
    def build(
        cls,
        *,
        period: str,
        value: str | int | float | Decimal,
        unit: str,
        measure_type: MeasureType,
        locator: str,
        currency: str | None = None,
    ) -> "WebObservation":
        try:
            number = Decimal(str(value))
        except InvalidOperation as exc:
            raise WebError("value_invalid", "Çıkarılan değer sayısal değil") from exc
        if not number.is_finite():
            raise WebError("value_invalid", "Çıkarılan değer sonlu değil")
        return cls(period, number, unit, measure_type, locator, currency)


@dataclass(frozen=True)
class ReconciliationRow:
    period: str
    unit: str
    currency: str | None
    web_value: Decimal | None
    reference_value: Decimal | None
    matched: bool


@dataclass(frozen=True)
class ReconciliationResult:
    rows: tuple[ReconciliationRow, ...]

    @property
    def matched(self) -> bool:
        return bool(self.rows) and all(row.matched for row in self.rows)


def require_measure_compatibility(
    *, source_measure: MeasureType, requested_measure: MeasureType
) -> None:
    if source_measure is MeasureType.STOCK and requested_measure is MeasureType.FLOW:
        raise WebError(
            "data_limitation_stock_flow",
            "Ay sonu kredi bakiyesi yeni kullandırım değildir; geri ödeme ve diğer akışlar ayrıştırılamaz",
        )
    if source_measure is not requested_measure:
        raise WebError(
            "measure_type_mismatch", "Kaynak ölçü türü istenen hesapla uyumlu değil"
        )


def percent_change(start: WebObservation, end: WebObservation) -> Decimal:
    require_comparable(start, end)
    if start.value == 0:
        raise WebError("division_by_zero", "Başlangıç değeri sıfır olduğu için değişim hesaplanamaz")
    return ((end.value / start.value) - Decimal(1)) * Decimal(100)


def require_comparable(left: WebObservation, right: WebObservation) -> None:
    if (
        left.unit != right.unit
        or left.currency != right.currency
        or left.measure_type is not right.measure_type
    ):
        raise WebError(
            "period_unit_mismatch",
            "Değerler birim, para birimi veya ölçü türü eşleşmeden karşılaştırılamaz",
        )


def reconcile_values(
    web_values: tuple[WebObservation, ...],
    reference_values: tuple[WebObservation, ...],
    *,
    tolerance: Decimal = Decimal("0"),
) -> ReconciliationResult:
    def key(item: WebObservation) -> tuple[str, str, str | None, MeasureType]:
        return item.period, item.unit, item.currency, item.measure_type

    web = {key(item): item for item in web_values}
    reference = {key(item): item for item in reference_values}
    rows: list[ReconciliationRow] = []
    for item_key in sorted(set(web) | set(reference), key=lambda item: tuple(str(x) for x in item)):
        observed = web.get(item_key)
        expected = reference.get(item_key)
        rows.append(
            ReconciliationRow(
                period=item_key[0],
                unit=item_key[1],
                currency=item_key[2],
                web_value=observed.value if observed else None,
                reference_value=expected.value if expected else None,
                matched=(
                    observed is not None
                    and expected is not None
                    and abs(observed.value - expected.value) <= tolerance
                ),
            )
        )
    return ReconciliationResult(tuple(rows))
