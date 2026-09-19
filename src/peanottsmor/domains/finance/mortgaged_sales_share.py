"""Q21 recipe: append mortgaged-sales share to the active Q02 table."""

from __future__ import annotations

from decimal import Decimal

from pydantic import BaseModel, ConfigDict

from ...contracts import ExecutionStatus, RecipePayload, ScriptRef, ScriptResult
from ...scripts.spec import ExecutionContext, ScriptExecutionError
from ...validation import load_housing_dataset
from ...analytics.primitives import AppendSeriesError, append_columns_by_key
from .deflate_housing_credit import SCRIPT_REF as Q02_SCRIPT_REF


SCRIPT_REF = ScriptRef(script_id="append_mortgaged_sales_share", version="1.0.0")
SHARE_COLUMN = "mortgaged_housing_sales_share_percent"


class MortgagedSalesShareParams(BaseModel):
    """Q21 has no free analytical choices; it inherits the active table period."""

    model_config = ConfigDict(frozen=True, extra="forbid")


def _share(mortgaged: Decimal, total: Decimal, *, month: str) -> Decimal:
    if total <= 0:
        raise ScriptExecutionError(
            "data_precondition_failed",
            f"{month} toplam konut satisi sifir veya negatif; pay hesaplanamaz",
        )
    return (mortgaged / total * Decimal("100")).quantize(Decimal("0.0001"))


def _rate_decreased(value: object, *, month: str) -> bool:
    """Read the bool both before and after CSV artifact serialization."""

    if isinstance(value, bool):
        return value
    if isinstance(value, str) and value.casefold() in {"true", "false"}:
        return value.casefold() == "true"
    raise ScriptExecutionError(
        "data_precondition_failed", f"{month} rate_decreased boolean degil: {value!r}"
    )


def append_mortgaged_sales_share(
    params: BaseModel, context: ExecutionContext
) -> RecipePayload:
    if not isinstance(params, MortgagedSalesShareParams):
        raise TypeError("MortgagedSalesShareParams is required")
    if (
        context.active_artifact is None
        or context.active_rows is None
        or context.active_producer != Q02_SCRIPT_REF
    ):
        raise ScriptExecutionError(
            "missing_context", "Q21 requires an active Q02 deflated housing table"
        )
    if not context.active_rows:
        raise ScriptExecutionError("missing_context", "Active Q02 table is empty")

    dataset = load_housing_dataset(
        context.repo_root,
        required_series=(
            "evds.housing_sales.mortgaged",
            "evds.housing_sales.total",
            "evds.housing_loan_rate",
        ),
    )
    source = {row["month_start"][:7]: row for row in dataset.rows}
    months = tuple(str(parent.get("month_start", ""))[:7] for parent in context.active_rows)
    shares: dict[str, Decimal] = {}
    appended: dict[str, dict[str, object]] = {}
    for month in months:
        row = source.get(month)
        if row is None:
            raise ScriptExecutionError(
                "data_precondition_failed", f"{month} icin konut satis verisi yok"
            )
        share = _share(
            Decimal(row["housing_sales_mortgaged_count"]),
            Decimal(row["housing_sales_total_count"]),
            month=month,
        )
        shares[month] = share
        appended[month] = {SHARE_COLUMN: float(share)}
    try:
        output = append_columns_by_key(
            tuple(dict(row) for row in context.active_rows),
            keys=months,
            values_by_key=appended,
            added_columns=(SHARE_COLUMN,),
        )
    except AppendSeriesError as exc:
        if exc.reason == "column_exists":
            raise ScriptExecutionError(
                "data_precondition_failed", f"Aktif tabloda {SHARE_COLUMN} zaten var"
            ) from exc
        month = exc.details[0].split(":", 1)[0]
        raise ScriptExecutionError(
            "data_precondition_failed", f"{month} icin konut satis verisi yok"
        ) from exc

    previous_share: Decimal | None = None
    rate_down = increased = decreased = unchanged = 0
    for month, parent in zip(months, context.active_rows, strict=True):
        share = shares[month]
        if _rate_decreased(parent.get("rate_decreased"), month=month):
            if previous_share is None:
                raise ScriptExecutionError(
                    "data_precondition_failed",
                    f"{month} faiz dususu icin onceki ay payi yok",
                )
            rate_down += 1
            if share > previous_share:
                increased += 1
            elif share < previous_share:
                decreased += 1
            else:
                unchanged += 1
        previous_share = share

    evidence_id = "q21-mortgaged-sales-share-v1"
    return RecipePayload(
        result=ScriptResult(
            status=ExecutionStatus.OK,
            script_ref=SCRIPT_REF,
            summary={
                "month_count": len(output),
                "share_column": SHARE_COLUMN,
                "rate_down_month_count": rate_down,
                "share_increased_month_count": increased,
                "share_decreased_month_count": decreased,
                "share_unchanged_month_count": unchanged,
            },
            evidence_ids=[evidence_id],
            sources=["https://evds3.tcmb.gov.tr/"],
        ),
        answer_tr=(
            f"Ipotekli satis payi {len(output)} aylik tabloya eklendi. Faizin dustugu "
            f"{rate_down} ayin {increased} tanesinde pay artti, {decreased} tanesinde "
            f"azaldi, {unchanged} tanesinde degismedi."
        ),
        table_rows=output,
        evidence={
            "evidence_id": evidence_id,
            "dataset_sha256": dataset.dataset_sha256,
            "series_ids": [
                "evds.housing_sales.mortgaged",
                "evds.housing_sales.total",
                "evds.housing_loan_rate",
            ],
            "formula": "housing_sales_mortgaged_count / housing_sales_total_count * 100",
            "unit": "percent",
            "rate_decrease_rule": "active Q02 row's Q01-derived rate_decreased is true",
            "parent": context.active_artifact.model_dump(mode="json"),
        },
    )

