"""Q04 and Q09: verified banking ratios with change context.

Both questions start from two reviewed BDDK stock series.  The fixed recipes
keep those source columns, compute the ratio, and add its month-to-month change
in percentage points.  Q09 additionally decomposes each displayed ratio change
into numerator and denominator contributions with the two-order Shapley rule.
The published denominator contribution absorbs only the display-rounding
residual, so the two displayed contributions add exactly to the displayed
ratio change.
"""

from __future__ import annotations

from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from ...catalog import load_catalog
from ...contracts import (
    DerivedColumn,
    DerivedTable,
    ExecutionStatus,
    MeasureType,
    RecipePayload,
    ScriptRef,
    ScriptResult,
)
from ...lakehouse import bind_series, column_name
from ...scripts.spec import ExecutionContext, ScriptExecutionError
from ..operators import DeltaParams, RatioParams, apply_delta, apply_ratio
from ..operators.base import (
    OperatorOutcome,
    append_derived_column,
    cell_decimal,
    rounded,
)
from ..operators.delta import SUFFIX as DELTA_SUFFIX
from ..operators.ratio import suffix_for as ratio_suffix
from .pipeline import lakehouse_table, published_rows, step

CREDIT_DEPOSIT_SCRIPT_REF = ScriptRef(
    script_id="analyze_credit_deposit_ratio", version="1.0.0"
)
NPL_RATIO_SCRIPT_REF = ScriptRef(
    script_id="analyze_nonperforming_loan_ratio", version="1.0.0"
)

NPL_SERIES = "bddk.nonperforming_loans.month_end"
CREDIT_SERIES = "bddk.total_credit.month_end"
DEPOSIT_SERIES = "bddk.total_deposits.month_end"

NPL_COLUMN = column_name(NPL_SERIES)
CREDIT_COLUMN = column_name(CREDIT_SERIES)
DEPOSIT_COLUMN = column_name(DEPOSIT_SERIES)

CREDIT_DEPOSIT_RATIO_COLUMN = f"{CREDIT_COLUMN}_{ratio_suffix(DEPOSIT_COLUMN)}"
CREDIT_DEPOSIT_DELTA_COLUMN = f"{CREDIT_DEPOSIT_RATIO_COLUMN}_{DELTA_SUFFIX}"
NPL_RATIO_COLUMN = f"{NPL_COLUMN}_{ratio_suffix(CREDIT_COLUMN)}"
NPL_RATIO_DELTA_COLUMN = f"{NPL_RATIO_COLUMN}_{DELTA_SUFFIX}"
NPL_NUMERATOR_CONTRIBUTION_COLUMN = "npl_ratio_numerator_contribution_percentage_point"
NPL_DENOMINATOR_CONTRIBUTION_COLUMN = "npl_ratio_denominator_contribution_percentage_point"

#: `change_point`'s "auto" transform is refused on these because they are
#: computed ratios, not a registered series -- `analytics/column_semantics.py`
#: deliberately does not resolve derived columns, since guessing a stock/flow
#: transform for one it does not recognise is not safe. Both of these are
#: already-normalised percentages, so "none" (analyse in level) is the correct
#: explicit value; proven by
#: `test_change_point_accepts_each_ratio_as_the_next_turn`. A continuation
#: question naming one of these columns has no way to know that on its own --
#: `orchestration/execution.py` fills it in from this map when the caller
#: left `transform` at its default.
RATIO_COLUMN_TRANSFORM_HINTS: dict[str, str] = {
    CREDIT_DEPOSIT_RATIO_COLUMN: "none",
    NPL_RATIO_COLUMN: "none",
}

_HUNDRED = Decimal("100")
_HALF = Decimal("0.5")
_DISPLAY_PLACES = "0.01"
_BDDK_MONTHLY_URL = "https://www.bddk.org.tr/BultenAylik/tr/Home/GelismisRaporGetir"


class CreditDepositRatioParams(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    start_month: str = Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")
    end_month: str = Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")


class NonperformingLoanRatioParams(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    start_month: str = Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")
    end_month: str = Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")


def _single_dataset_sha256(
    context: ExecutionContext,
    series_ids: tuple[str, ...],
    start_month: str,
    end_month: str,
) -> str:
    bound = bind_series(
        series_ids,
        catalog=load_catalog(context.repo_root),
        repo_root=context.repo_root,
        period=(start_month, end_month),
    )
    hashes = {item.snapshot.sha256 for item in bound}
    if len(hashes) != 1:
        raise ScriptExecutionError(
            "evidence_binding_incomplete",
            "Bankacılık oranı için tek bir ortak BDDK snapshot'ı gerekir",
        )
    return hashes.pop()


def _ratio_summary(
    rows: list[dict[str, str | float | None]],
    *,
    ratio_column: str,
    delta_column: str,
) -> dict[str, str | float | int]:
    changes = [
        (str(row["period"]), Decimal(str(row[delta_column])))
        for row in rows
        if row[delta_column] is not None
    ]
    highest = max(value for _period, value in changes)
    lowest = min(value for _period, value in changes)
    return {
        "month_count": len(rows),
        "start_month": str(rows[0]["period"]),
        "end_month": str(rows[-1]["period"]),
        "ratio_column": ratio_column,
        "ratio_delta_column": delta_column,
        "opening_ratio_percent": float(rows[0][ratio_column]),
        "closing_ratio_percent": float(rows[-1][ratio_column]),
        "fastest_increase_periods": ", ".join(
            period for period, value in changes if value == highest
        ),
        "fastest_increase_percentage_point": float(highest),
        "fastest_decrease_periods": ", ".join(
            period for period, value in changes if value == lowest
        ),
        "fastest_decrease_percentage_point": float(lowest),
    }


def _apply_npl_decomposition(table: DerivedTable) -> OperatorOutcome:
    numerator = table.column(NPL_COLUMN)
    denominator = table.column(CREDIT_COLUMN)
    if numerator is None or denominator is None:
        raise ValueError("Q09 kaynak kolonları türetilmiş tabloda bulunamadı")

    numerator_values: list[float | None] = []
    denominator_values: list[float | None] = []
    previous_numerator: Decimal | None = None
    previous_denominator: Decimal | None = None

    for row in table.rows:
        current_numerator = cell_decimal(row, NPL_COLUMN)
        current_denominator = cell_decimal(row, CREDIT_COLUMN)
        displayed_change = cell_decimal(row, NPL_RATIO_DELTA_COLUMN)
        if (
            previous_numerator is None
            or previous_denominator in {None, Decimal("0")}
            or current_numerator is None
            or current_denominator in {None, Decimal("0")}
            or displayed_change is None
        ):
            numerator_values.append(None)
            denominator_values.append(None)
        else:
            # Average the two valid update orders: numerator-then-denominator
            # and denominator-then-numerator.  This is the symmetric two-factor
            # Shapley decomposition of 100 * numerator / denominator.
            numerator_raw = (
                _HALF
                * _HUNDRED
                * (current_numerator - previous_numerator)
                * (
                    Decimal("1") / previous_denominator
                    + Decimal("1") / current_denominator
                )
            )
            numerator_display = Decimal(str(rounded(numerator_raw, _DISPLAY_PLACES)))
            # Assign the cent-level display residual to the denominator leg so
            # the published components reconcile exactly to the published delta.
            denominator_display = displayed_change - numerator_display
            numerator_values.append(float(numerator_display))
            denominator_values.append(float(denominator_display))
        previous_numerator = current_numerator
        previous_denominator = current_denominator

    common = {
        "inputs": (NPL_COLUMN, CREDIT_COLUMN, NPL_RATIO_DELTA_COLUMN),
        "unit": "yüzde puan",
        "measure_type": MeasureType.FLOW,
        "frequency": numerator.frequency,
    }
    with_numerator = append_derived_column(
        table,
        column=DerivedColumn(
            name=NPL_NUMERATOR_CONTRIBUTION_COLUMN,
            producer=NPL_RATIO_SCRIPT_REF,
            **common,
        ),
        values=numerator_values,
        producer=NPL_RATIO_SCRIPT_REF,
        arguments={"component": "numerator", "method": "two_order_shapley"},
    )
    with_denominator = append_derived_column(
        with_numerator,
        column=DerivedColumn(
            name=NPL_DENOMINATOR_CONTRIBUTION_COLUMN,
            producer=NPL_RATIO_SCRIPT_REF,
            **common,
        ),
        values=denominator_values,
        producer=NPL_RATIO_SCRIPT_REF,
        arguments={
            "component": "denominator",
            "method": "two_order_shapley_with_display_residual",
        },
    )
    return OperatorOutcome(table=with_denominator)


def _decomposition_summary(
    rows: list[dict[str, str | float | None]],
) -> dict[str, str | float]:
    candidates = [
        row for row in rows if row[NPL_RATIO_DELTA_COLUMN] is not None
    ]
    selected = max(
        candidates,
        key=lambda row: abs(Decimal(str(row[NPL_RATIO_DELTA_COLUMN]))),
    )
    return {
        "decomposition_period": str(selected["period"]),
        "decomposition_ratio_change_percentage_point": float(
            selected[NPL_RATIO_DELTA_COLUMN]
        ),
        "decomposition_numerator_contribution_percentage_point": float(
            selected[NPL_NUMERATOR_CONTRIBUTION_COLUMN]
        ),
        "decomposition_denominator_contribution_percentage_point": float(
            selected[NPL_DENOMINATOR_CONTRIBUTION_COLUMN]
        ),
    }


def analyze_credit_deposit_ratio(
    params: BaseModel, context: ExecutionContext
) -> RecipePayload:
    if not isinstance(params, CreditDepositRatioParams):
        raise TypeError("CreditDepositRatioParams is required")

    warnings: list[str] = []
    table = lakehouse_table(
        context, (CREDIT_SERIES, DEPOSIT_SERIES), params.start_month, params.end_month
    )
    with_ratio = step(
        lambda: apply_ratio(
            RatioParams(numerator=CREDIT_COLUMN, denominator=DEPOSIT_COLUMN), table
        ),
        warnings,
    )
    result_table = step(
        lambda: apply_delta(
            DeltaParams(column=CREDIT_DEPOSIT_RATIO_COLUMN), with_ratio
        ),
        warnings,
    )
    rows = published_rows(result_table)
    summary = _ratio_summary(
        rows,
        ratio_column=CREDIT_DEPOSIT_RATIO_COLUMN,
        delta_column=CREDIT_DEPOSIT_DELTA_COLUMN,
    )
    evidence_id = "q04-credit-deposit-ratio-v1"
    return RecipePayload(
        result=ScriptResult(
            status=ExecutionStatus.OK,
            script_ref=CREDIT_DEPOSIT_SCRIPT_REF,
            summary={
                **summary,
                "operators": ["ratio@1.0.0", "delta@1.0.0"],
                "change_point_column": CREDIT_DEPOSIT_RATIO_COLUMN,
                "change_point_transform": "none",
            },
            warnings_tr=warnings,
            evidence_ids=[evidence_id],
            sources=[_BDDK_MONTHLY_URL],
        ),
        answer_tr=(
            f"Kredi/mevduat oranı {summary['start_month']}–{summary['end_month']} "
            f"arasında hesaplandı; en hızlı artış {summary['fastest_increase_periods']}, "
            f"en hızlı düşüş {summary['fastest_decrease_periods']} dönemindedir."
        ),
        table_rows=rows,
        derived_table=result_table,
        evidence={
            "evidence_id": evidence_id,
            "dataset_sha256": _single_dataset_sha256(
                context,
                (CREDIT_SERIES, DEPOSIT_SERIES),
                params.start_month,
                params.end_month,
            ),
            "series_ids": [CREDIT_SERIES, DEPOSIT_SERIES],
            "snapshot_ids": list(result_table.snapshot_ids),
            "period": {"start": params.start_month, "end": params.end_month},
            "continuation": {
                "script_id": "change_point",
                "column": CREDIT_DEPOSIT_RATIO_COLUMN,
                "transform": "none",
            },
        },
    )


def analyze_nonperforming_loan_ratio(
    params: BaseModel, context: ExecutionContext
) -> RecipePayload:
    if not isinstance(params, NonperformingLoanRatioParams):
        raise TypeError("NonperformingLoanRatioParams is required")

    warnings: list[str] = []
    table = lakehouse_table(
        context, (NPL_SERIES, CREDIT_SERIES), params.start_month, params.end_month
    )
    with_ratio = step(
        lambda: apply_ratio(
            RatioParams(numerator=NPL_COLUMN, denominator=CREDIT_COLUMN), table
        ),
        warnings,
    )
    with_delta = step(
        lambda: apply_delta(DeltaParams(column=NPL_RATIO_COLUMN), with_ratio), warnings
    )
    result_table = step(lambda: _apply_npl_decomposition(with_delta), warnings)
    rows = published_rows(result_table)
    summary = {
        **_ratio_summary(
            rows, ratio_column=NPL_RATIO_COLUMN, delta_column=NPL_RATIO_DELTA_COLUMN
        ),
        **_decomposition_summary(rows),
    }
    evidence_id = "q09-nonperforming-loan-ratio-v1"
    return RecipePayload(
        result=ScriptResult(
            status=ExecutionStatus.OK,
            script_ref=NPL_RATIO_SCRIPT_REF,
            summary={
                **summary,
                "operators": [
                    "ratio@1.0.0",
                    "delta@1.0.0",
                    "analyze_nonperforming_loan_ratio@1.0.0:two_order_shapley",
                ],
                "change_point_column": NPL_RATIO_COLUMN,
                "change_point_transform": "none",
            },
            warnings_tr=warnings,
            evidence_ids=[evidence_id],
            sources=[_BDDK_MONTHLY_URL],
        ),
        answer_tr=(
            f"Takipteki alacak oranı {summary['start_month']}–{summary['end_month']} "
            f"arasında hesaplandı. En büyük aylık oran hareketi "
            f"{summary['decomposition_period']} döneminde pay ve payda katkılarına ayrıldı."
        ),
        table_rows=rows,
        derived_table=result_table,
        evidence={
            "evidence_id": evidence_id,
            "dataset_sha256": _single_dataset_sha256(
                context,
                (NPL_SERIES, CREDIT_SERIES),
                params.start_month,
                params.end_month,
            ),
            "series_ids": [NPL_SERIES, CREDIT_SERIES],
            "snapshot_ids": list(result_table.snapshot_ids),
            "period": {"start": params.start_month, "end": params.end_month},
            "decomposition": {
                "method": "two_order_shapley",
                "display_rounding": "0.01 percentage point",
                "display_residual_component": "denominator",
            },
            "continuation": {
                "script_id": "change_point",
                "column": NPL_RATIO_COLUMN,
                "transform": "none",
            },
        },
    )
