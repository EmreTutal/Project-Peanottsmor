"""Q02 recipe: append a CPI-deflated housing-credit column.

The arithmetic moved to `deflate@1.0.0`. What stays here is everything that is
Q02 rather than deflation: it continues Q01's table, it may default the
reference month and say so, and it publishes the column names four verifiers,
the claims renderer and the UI already read.

The split is where it is because those are genuinely different jobs. `x_t *
P_base / P_t` is one rule any question may ask for; "continue the active housing
table, and if the user named no month use its last one" is a decision about this
question. Folding the second into the operator would put a recipe's defaulting
rule inside a primitive; leaving the first here would keep one formula in two
places, which is what `tests/test_deflate_equivalence.py` was written to stop
being true.

The values are unchanged, and deliberately so: that test fixes the recipe's
numbers against the operator's, month by month, for two base months, so this
migration can show it preserved them instead of claiming it.

One thing does change, and it is the point rather than a side effect. CPI now
arrives through the lakehouse, so `evds.cpi`'s snapshot is in the produced
table's evidence. Reading CPI through `load_housing_dataset` published a number
whose second input named no file.
"""

from __future__ import annotations

from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from ...catalog import load_catalog
from ...contracts import (
    DerivedTable,
    ExecutionStatus,
    RecipePayload,
    ScriptRef,
    ScriptResult,
    lift_series_table,
)
from ...lakehouse import LakehouseError, build_series_table, column_name
from ...scripts.spec import ExecutionContext, ScriptExecutionError
from ...validation import load_housing_dataset
from ...analytics.operators import DeflateParams, OperatorError, apply_deflate
from .housing_credit_rate import CREDIT_SERIES, SCRIPT_REF as Q01_SCRIPT_REF

CPI_SERIES = "evds.cpi"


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


def _deflate_through_the_operator(
    context: ExecutionContext, active_months: list[str], base_month: str
) -> tuple[DerivedTable, str, Decimal]:
    """Run `deflate@1.0.0` over the active window and hand back the real values.

    The operator takes a `DerivedTable`, and Q01's rows are not one -- they are
    keyed on `month_start` and carry the recipe's own column names, with no
    `TableColumn` behind them. Building a `DerivedTable` out of them would mean
    inventing the dataset ids and snapshots those columns never had, which is
    the exact impersonation `DerivedColumn` exists as a separate type to
    prevent. So the window is re-read through the lakehouse instead, where both
    series are described, and only the resulting column is carried across.

    Q01 already reads its credit numbers through the lakehouse, so the nominal
    values here are the same ones the active table holds; the equivalence test
    is what keeps that true rather than assumed.
    """

    try:
        table = lift_series_table(
            build_series_table(
                (CREDIT_SERIES, CPI_SERIES),
                catalog=load_catalog(context.repo_root),
                repo_root=context.repo_root,
                start_period=active_months[0],
                end_period=active_months[-1],
            )
        )
        outcome = apply_deflate(
            DeflateParams(
                column=column_name(CREDIT_SERIES),
                price_column=column_name(CPI_SERIES),
                base_period=base_month,
            ),
            table,
        )
    except (LakehouseError, OperatorError) as exc:
        # Both declare an `error_code`, so a refusal keeps the code its own
        # layer chose -- `series_not_ready`, `base_period_out_of_range` -- rather
        # than becoming a generic recipe failure three levels up.
        raise ScriptExecutionError(exc.error_code, str(exc)) from exc

    produced = outcome.table
    base_cpi = Decimal("0")
    for row in produced.rows:
        if str(row[produced.period_column]) == base_month:
            base_cpi = Decimal(str(row[column_name(CPI_SERIES)]))
            break
    return produced, produced.derived_columns[-1].name, base_cpi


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
        required_series=(CPI_SERIES,),
    )
    active_months = [row["month_start"][:7] for row in context.active_rows]
    base_month_defaulted = params.base_month is None
    base_month = params.base_month or active_months[-1]
    if base_month not in active_months:
        raise ScriptExecutionError(
            "data_out_of_range", f"Base month {base_month} is outside the active table"
        )

    derived, operator_column, base_cpi = _deflate_through_the_operator(
        context, active_months, base_month
    )
    snapshot_ids = derived.snapshot_ids
    deflated = {
        str(row[derived.period_column]): row[operator_column]
        for row in derived.rows
        if row[operator_column] is not None
    }
    real_column = f"housing_loans_real_{base_month.replace('-', '_')}_try_million"
    output: list[dict[str, str | float | bool | None]] = []
    for row in context.active_rows:
        month = row["month_start"][:7]
        value = deflated.get(month)
        if value is None:
            raise ScriptExecutionError(
                "data_precondition_failed", f"CPI is missing for {month}"
            )
        enriched: dict[str, str | float | bool | None] = dict(row)
        enriched[real_column] = value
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
        # Carried so `operator.deflate_recomputed` can redo the division and
        # `deflate.matches_operator` can check that what was published is what
        # the operator produced. Without it both report NOT_APPLICABLE on a run
        # that used an operator throughout.
        derived_table=derived,
        evidence={
            "evidence_id": evidence_id,
            "operator_column": operator_column,
            "series_ids": [CPI_SERIES],
            "dataset_sha256": dataset.dataset_sha256,
            # The CPI file the division actually read. `dataset_sha256` is the
            # reviewed package as a whole; this names the bytes behind the
            # second input, which the recipe could not say while it read CPI
            # off the dataset by column name.
            "snapshot_ids": list(snapshot_ids),
            "operator": "deflate@1.0.0",
            "index_base": "2025=100",
            "deflation_reference_month": base_month,
            "deflation_reference_month_defaulted": base_month_defaulted,
            "deflation_reference_cpi": float(base_cpi),
            "formula": "nominal_t * CPI_reference_month / CPI_t",
            "parent": context.active_artifact.model_dump(mode="json"),
        },
    )


