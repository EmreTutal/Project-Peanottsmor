"""Q03 continuation: append the monthly house-price index to Q02."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict

from ...contracts import ExecutionStatus, RecipePayload, ScriptRef, ScriptResult
from ...scripts.spec import ExecutionContext, ScriptExecutionError
from ...validation import load_housing_dataset
from ...analytics.primitives import AppendSeriesError, append_columns_by_key
from .deflate_housing_credit import SCRIPT_REF as Q02_SCRIPT_REF


SCRIPT_REF = ScriptRef(script_id="append_housing_price_index", version="1.0.0")
KFE_SERIES = "evds.housing_price_index"
KFE_COLUMN = "housing_price_index"
KFE_SOURCE = "https://evds3.tcmb.gov.tr/tumSeriler/2003/bie_kfe/TP.KFE.TR"


class HousingPriceIndexParams(BaseModel):
    """The continuation inherits its period from the active Q02 table."""

    model_config = ConfigDict(frozen=True, extra="forbid")


def append_housing_price_index(
    params: BaseModel, context: ExecutionContext
) -> RecipePayload:
    if not isinstance(params, HousingPriceIndexParams):
        raise TypeError("HousingPriceIndexParams is required")
    if (
        context.active_artifact is None
        or context.active_rows is None
        or context.active_producer != Q02_SCRIPT_REF
    ):
        raise ScriptExecutionError(
            "missing_context", "Q03 requires an active Q02 deflated housing table"
        )
    if not context.active_rows:
        raise ScriptExecutionError("missing_context", "Active Q02 table is empty")

    real_columns = [
        name
        for name in context.active_rows[0]
        if name.startswith("housing_loans_real_")
    ]
    if len(real_columns) != 1:
        raise ScriptExecutionError(
            "data_precondition_failed",
            "Active Q02 table must contain exactly one real housing-credit column",
        )
    real_column = real_columns[0]

    dataset = load_housing_dataset(
        context.repo_root, required_series=(KFE_SERIES,)
    )
    source = {
        row["month_start"][:7]: {KFE_COLUMN: float(row[KFE_COLUMN])}
        for row in dataset.rows
    }
    months = tuple(str(parent.get("month_start", ""))[:7] for parent in context.active_rows)
    try:
        output = append_columns_by_key(
            tuple(dict(row) for row in context.active_rows),
            keys=months,
            values_by_key=source,
            added_columns=(KFE_COLUMN,),
        )
    except AppendSeriesError as exc:
        if exc.reason == "column_exists":
            raise ScriptExecutionError(
                "data_precondition_failed", f"Aktif tabloda {KFE_COLUMN} zaten var"
            ) from exc
        month = exc.details[0].split(":", 1)[0]
        raise ScriptExecutionError(
            "data_precondition_failed", f"{month} icin KFE verisi yok"
        ) from exc

    first_month = str(output[0]["month_start"])[:7]
    last_month = str(output[-1]["month_start"])[:7]
    opening_index = float(output[0][KFE_COLUMN])
    closing_index = float(output[-1][KFE_COLUMN])
    evidence_id = "q03-housing-price-index-v1"
    return RecipePayload(
        result=ScriptResult(
            status=ExecutionStatus.OK,
            script_ref=SCRIPT_REF,
            summary={
                "month_count": len(output),
                "start_month": first_month,
                "end_month": last_month,
                "index_column": KFE_COLUMN,
                "opening_index": opening_index,
                "closing_index": closing_index,
            },
            evidence_ids=[evidence_id],
            sources=[KFE_SOURCE],
        ),
        answer_tr=(
            f"{first_month}–{last_month} arasindaki {len(output)} aylik Q02 tablosuna "
            f"Konut Fiyat Endeksi sutunu eklendi; onceki hucreler korundu."
        ),
        table_rows=output,
        evidence={
            "evidence_id": evidence_id,
            "dataset_sha256": dataset.dataset_sha256,
            "series_ids": [KFE_SERIES],
            "column": KFE_COLUMN,
            "unit": "index",
            "parent": context.active_artifact.model_dump(mode="json"),
            "continuation": {
                "script_id": "lagged_association",
                "cause_column": KFE_COLUMN,
                "effect_column": real_column,
                "claim_level": "causal",
                "max_lag": 3,
                "transform": "auto",
            },
        },
    )

