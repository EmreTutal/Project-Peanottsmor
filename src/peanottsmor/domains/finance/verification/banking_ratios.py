"""Independent summary and Q09 decomposition checks for T01 ratios."""

from __future__ import annotations

from decimal import Decimal

from ....contracts import MeasureType
from ....contracts.orchestration import VerificationCheck
from ....verification.base import VerificationInput, decimal_of, failed, passed

SUMMARY_ID = "banking_ratio.summary"
DECOMPOSITION_ID = "banking_ratio.npl_decomposition"

_CONFIG = {
    "analyze_credit_deposit_ratio": {
        "ratio": "bddk_total_credit_month_end_share_of_bddk_total_deposits_month_end",
        "delta": "bddk_total_credit_month_end_share_of_bddk_total_deposits_month_end_delta",
    },
    "analyze_nonperforming_loan_ratio": {
        "ratio": "bddk_nonperforming_loans_month_end_share_of_bddk_total_credit_month_end",
        "delta": "bddk_nonperforming_loans_month_end_share_of_bddk_total_credit_month_end_delta",
    },
}

NPL_COLUMN = "bddk_nonperforming_loans_month_end"
CREDIT_COLUMN = "bddk_total_credit_month_end"
NPL_RATIO_COLUMN = _CONFIG["analyze_nonperforming_loan_ratio"]["ratio"]
NPL_DELTA_COLUMN = _CONFIG["analyze_nonperforming_loan_ratio"]["delta"]
NUMERATOR_CONTRIBUTION = "npl_ratio_numerator_contribution_percentage_point"
DENOMINATOR_CONTRIBUTION = "npl_ratio_denominator_contribution_percentage_point"

_HUNDRED = Decimal("100")
_HALF = Decimal("0.5")
_CENT = Decimal("0.01")


def _period(row: dict[str, object]) -> str:
    value = row.get("period")
    if not isinstance(value, str) or len(value) != 7:
        raise ValueError(f"ay okunamadı: {value!r}")
    return value


def verify_summary(data: VerificationInput) -> VerificationCheck:
    rule = (
        "Bankacılık oranı özeti yayımlanan oran farklarından dönem uçlarını ve "
        "en hızlı artış/düşüş aylarını yeniden üretmeli"
    )
    try:
        config = _CONFIG[data.script_ref.script_id]
        rows = [dict(row) for row in data.table_rows]
        ratio_column, delta_column = config["ratio"], config["delta"]
        for row in rows:
            _period(row)
            decimal_of(row[ratio_column])
        changes = [
            (_period(row), decimal_of(row[delta_column]))
            for row in rows
            if row.get(delta_column) is not None
        ]
        if not changes:
            raise ValueError("oran farkı hesaplanabilen ay yok")
        highest = max(value for _month, value in changes)
        lowest = min(value for _month, value in changes)
        expected: dict[str, object] = {
            "month_count": len(rows),
            "start_month": _period(rows[0]),
            "end_month": _period(rows[-1]),
            "ratio_column": ratio_column,
            "ratio_delta_column": delta_column,
            "opening_ratio_percent": float(decimal_of(rows[0][ratio_column])),
            "closing_ratio_percent": float(decimal_of(rows[-1][ratio_column])),
            "fastest_increase_periods": ", ".join(
                month for month, value in changes if value == highest
            ),
            "fastest_increase_percentage_point": float(highest),
            "fastest_decrease_periods": ", ".join(
                month for month, value in changes if value == lowest
            ),
            "fastest_decrease_percentage_point": float(lowest),
            "change_point_column": ratio_column,
            "change_point_transform": "none",
        }
        mismatches = {
            name: (data.summary.get(name), value)
            for name, value in expected.items()
            if data.summary.get(name) != value
        }
        if mismatches:
            raise ValueError(f"özet uyuşmuyor: {mismatches}")
        requested_start = data.arguments.get("start_month")
        requested_end = data.arguments.get("end_month")
        if requested_start is not None and requested_start != expected["start_month"]:
            raise ValueError("başlangıç ayı istekle uyuşmuyor")
        if requested_end is not None and requested_end != expected["end_month"]:
            raise ValueError("bitiş ayı istekle uyuşmuyor")
    except (KeyError, TypeError, ValueError) as exc:
        return failed(
            SUMMARY_ID,
            rule,
            failure_code="banking_ratio_summary_mismatch",
            observed=str(exc),
        )
    return passed(
        SUMMARY_ID,
        rule,
        observed=(
            f"{len(rows)} ay; artış {expected['fastest_increase_periods']}, "
            f"düşüş {expected['fastest_decrease_periods']}"
        ),
    )


def verify_npl_decomposition(data: VerificationInput) -> VerificationCheck:
    rule = (
        "Q09 oran farkını iki-sıralı simetrik pay/payda katkısına ayırmalı ve "
        "yayımlanan katkılar her ay oran farkına tam uzlaşmalı"
    )
    try:
        if data.script_ref.script_id != "analyze_nonperforming_loan_ratio":
            raise ValueError("Q09 recipe'si değil")
        table = data.derived_table
        if table is None:
            raise ValueError("türetilmiş tablo yok")
        for name in (NUMERATOR_CONTRIBUTION, DENOMINATOR_CONTRIBUTION):
            column = table.column(name)
            if (
                column is None
                or column.unit != "yüzde puan"
                or column.measure_type is not MeasureType.FLOW
                or column.inputs != (NPL_COLUMN, CREDIT_COLUMN, NPL_DELTA_COLUMN)
                or column.producer != data.script_ref
            ):
                raise ValueError(f"{name}: kolon sözleşmesi yanlış")

        previous_numerator: Decimal | None = None
        previous_denominator: Decimal | None = None
        eligible: list[dict[str, object]] = []
        for row in data.table_rows:
            numerator = decimal_of(row[NPL_COLUMN])
            denominator = decimal_of(row[CREDIT_COLUMN])
            ratio_delta = row.get(NPL_DELTA_COLUMN)
            top = row.get(NUMERATOR_CONTRIBUTION)
            bottom = row.get(DENOMINATOR_CONTRIBUTION)
            if previous_numerator is None:
                if ratio_delta is not None or top is not None or bottom is not None:
                    raise ValueError("ilk ayın fark veya katkısı boş değil")
            elif previous_denominator == 0 or denominator == 0:
                if top is not None or bottom is not None:
                    raise ValueError(f"{_period(dict(row))}: sıfır paydada katkı yayımlandı")
            else:
                if ratio_delta is None or top is None or bottom is None:
                    raise ValueError(f"{_period(dict(row))}: katkı eksik")
                displayed_delta = decimal_of(ratio_delta)
                numerator_raw = (
                    _HALF
                    * _HUNDRED
                    * (numerator - previous_numerator)
                    * (Decimal("1") / previous_denominator + Decimal("1") / denominator)
                )
                expected_top = numerator_raw.quantize(_CENT)
                expected_bottom = displayed_delta - expected_top
                if decimal_of(top) != expected_top or decimal_of(bottom) != expected_bottom:
                    raise ValueError(f"{_period(dict(row))}: katkı hesabı yanlış")
                if decimal_of(top) + decimal_of(bottom) != displayed_delta:
                    raise ValueError(f"{_period(dict(row))}: katkılar oran farkına uzlaşmıyor")
                eligible.append(dict(row))
            previous_numerator, previous_denominator = numerator, denominator

        selected = max(
            eligible,
            key=lambda row: abs(decimal_of(row[NPL_DELTA_COLUMN])),
        )
        expected_summary = {
            "decomposition_period": _period(selected),
            "decomposition_ratio_change_percentage_point": float(
                decimal_of(selected[NPL_DELTA_COLUMN])
            ),
            "decomposition_numerator_contribution_percentage_point": float(
                decimal_of(selected[NUMERATOR_CONTRIBUTION])
            ),
            "decomposition_denominator_contribution_percentage_point": float(
                decimal_of(selected[DENOMINATOR_CONTRIBUTION])
            ),
        }
        if any(data.summary.get(name) != value for name, value in expected_summary.items()):
            raise ValueError("ayrıştırma özeti yayımlanan tabloyla uyuşmuyor")
        if data.evidence.get("decomposition") != {
            "method": "two_order_shapley",
            "display_rounding": "0.01 percentage point",
            "display_residual_component": "denominator",
        }:
            raise ValueError("ayrıştırma yöntemi kanıtı eksik")
    except (KeyError, TypeError, ValueError) as exc:
        return failed(
            DECOMPOSITION_ID,
            rule,
            failure_code="npl_ratio_decomposition_mismatch",
            observed=str(exc),
        )
    return passed(
        DECOMPOSITION_ID,
        rule,
        observed=(
            f"{len(eligible)} aylık hareket; en büyük mutlak hareket "
            f"{expected_summary['decomposition_period']}"
        ),
    )

