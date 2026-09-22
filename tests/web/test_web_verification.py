from __future__ import annotations

from decimal import Decimal

import pytest

from peanottsmor.contracts import MeasureType
from peanottsmor.web.errors import WebError
from peanottsmor.web.verification import (
    WebObservation,
    percent_change,
    reconcile_values,
    require_comparable,
    require_measure_compatibility,
)


def observation(
    period: str,
    value: int,
    *,
    currency: str = "TRY",
    measure_type: MeasureType = MeasureType.STOCK,
) -> WebObservation:
    return WebObservation.build(
        period=period,
        value=value,
        unit="million",
        currency=currency,
        measure_type=measure_type,
        locator=f"Sheet1!B{period[-2:]}",
    )


def test_q17_stock_cannot_be_reported_as_new_lending_flow() -> None:
    with pytest.raises(WebError) as caught:
        require_measure_compatibility(
            source_measure=MeasureType.STOCK, requested_measure=MeasureType.FLOW
        )
    assert caught.value.error_code == "data_limitation_stock_flow"


def test_q19_reconciliation_preserves_both_values_on_mismatch() -> None:
    web = (observation("2025-12", 100), observation("2026-06", 120))
    lakehouse = (observation("2025-12", 100), observation("2026-06", 119))
    result = reconcile_values(web, lakehouse)
    assert not result.matched
    mismatch = result.rows[1]
    assert mismatch.web_value == Decimal("120")
    assert mismatch.reference_value == Decimal("119")
    assert percent_change(web[0], web[1]) == Decimal("20.0")


def test_q18_currency_and_unit_must_remain_separate() -> None:
    tl = observation("2026-08", 100, currency="TRY")
    usd = observation("2026-08", 3, currency="USD")
    with pytest.raises(WebError) as caught:
        require_comparable(tl, usd)
    assert caught.value.error_code == "period_unit_mismatch"
