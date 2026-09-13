"""Q02 recipe: append a CPI-deflated housing-credit column."""

from __future__ import annotations

from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from ...contracts import ExecutionStatus, RecipePayload, ScriptRef, ScriptResult
from ...scripts.spec import ExecutionContext, ScriptExecutionError
from ...validation import load_housing_dataset
from .housing_credit_rate import SCRIPT_REF as Q01_SCRIPT_REF


SCRIPT_REF = ScriptRef(script_id="deflate_housing_credit", version="1.0.0")


def defaulted_base_month_warning(base_month: str) -> str:
    """Warn that no reference month was extracted, so the table's last month was used.

    The selector may silently drop a month the user did state, which would deflate
    against the wrong prices; surfacing the fallback keeps that visible.
    """

    return (
        f"Soruda referans ay saptanamadigi icin aktif tablonun son ayi ({base_month}) "
        "baz alindi. Baska bir ay istiyorsaniz ayi acikca belirtin."
    )


class DeflateHousingCreditParams(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    base_month: str | None = Field(
        default=None,
        pattern=r"^\d{4}-(0[1-9]|1[0-2])$",
        description="Only set when the user explicitly requests a reference month.",
    )


def deflate_housing_credit(params: BaseModel, context: ExecutionContext) -> RecipePayload:
    if not isinstance(params, DeflateHousingCreditParams):
        raise TypeError("DeflateHousingCreditParams is required")
    if (
        context.active_artifact is None
        or context.active_rows is None
        or context.active_producer != Q01_SCRIPT_REF
    ):
        raise ScriptExecutionError(
            "missing_context", "Q02 requires an active Q01 housing-credit table"
        )
    if not context.active_rows:
        raise ScriptExecutionError("missing_context", "Active Q01 table is empty")

    dataset = load_housing_dataset(
        context.repo_root,
        required_series=("evds.cpi",),
    )
    cpi_by_month = {
        row["month_start"][:7]: Decimal(row["cpi_2025_100"]) for row in dataset.rows
    }
    active_months = [row["month_start"][:7] for row in context.active_rows]
    base_month_defaulted = params.base_month is None
    base_month = params.base_month or active_months[-1]
    if base_month not in active_months or base_month not in cpi_by_month:
        raise ScriptExecutionError(
            "data_out_of_range", f"Base month {base_month} is outside the active table"
        )
    base_cpi = cpi_by_month[base_month]
    real_column = f"housing_loans_real_{base_month.replace('-', '_')}_try_million"
    output: list[dict[str, str | float | bool | None]] = []
    for row in context.active_rows:
        month = row["month_start"][:7]
        if month not in cpi_by_month:
            raise ScriptExecutionError(
                "data_precondition_failed", f"CPI is missing for {month}"
            )
        nominal = Decimal(str(row["housing_loans_total_try_million"]))
        real = (nominal * base_cpi / cpi_by_month[month]).quantize(Decimal("0.01"))
        enriched: dict[str, str | float | bool | None] = dict(row)
        enriched[real_column] = float(real)
        output.append(enriched)

    evidence_id = "q02-deflated-housing-credit-v1"
    warnings_tr = (
        [defaulted_base_month_warning(base_month)] if base_month_defaulted else []
    )
    answer = (
        f"Nominal konut kredisi sütunu korunarak {base_month} fiyatlarıyla reel "
        f"konut kredisi sütunu eklendi. {len(output)} aylık satır ve önceki kolonlar korundu."
    )
    if base_month_defaulted:
        answer = f"{answer} Referans ay soruda saptanamadı; {base_month} varsayıldı."
    return RecipePayload(
        result=ScriptResult(
            status=ExecutionStatus.OK,
            script_ref=SCRIPT_REF,
            summary={
                "month_count": len(output),
                "base_month": base_month,
                "cpi_index_base": "2025=100",
                "real_column": real_column,
                "base_month_defaulted": base_month_defaulted,
            },
            warnings_tr=warnings_tr,
            evidence_ids=[evidence_id],
            sources=["https://evds3.tcmb.gov.tr/tumSeriler/2005/bie_tukfiy2025"],
        ),
        answer_tr=answer,
        table_rows=output,
        evidence={
            "evidence_id": evidence_id,
            "series_ids": ["evds.cpi"],
            "dataset_sha256": dataset.dataset_sha256,
            "index_base": "2025=100",
            "deflation_reference_month": base_month,
            "deflation_reference_month_defaulted": base_month_defaulted,
            "deflation_reference_cpi": float(base_cpi),
            "formula": "nominal_t * CPI_reference_month / CPI_t",
            "parent": context.active_artifact.model_dump(mode="json"),
        },
    )

