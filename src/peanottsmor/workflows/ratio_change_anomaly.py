"""Bounded workflow: two-series table → ratio → monthly change → unusual months.

One natural-language question runs four general core capabilities in order:

1. `build_registered_series_table` — non-performing loans and total credit;
2. `apply_operator_to_active_table(ratio)` — the NPL ratio;
3. `apply_operator_to_active_table(delta)` — its month-on-month change;
4. `anomaly(transform=none)` — unusual months in that change.

The model chooses only this workflow and, optionally, the window. The series,
the columns, the formulas, the order and every verifier are fixed here in code;
nothing the model writes becomes a step.

Step 3 is `delta`, not `pct_change`. A ratio's relative change is refused by
`operators/measures.py` on purpose ("+50%" for a move from 2% to 3% is read as
"+1 point" far more often than not), so the honest "monthly change" of a ratio
is its difference in percentage points. The first month has no previous month,
which is why step 4 starts one month after the window.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, model_validator

from ..analytics.recipes.anomaly import DEFINITION as ANOMALY_DEFINITION
from ..analytics.recipes.operator_continuation import (
    DEFINITION as OPERATOR_DEFINITION,
)
from ..analytics.recipes.registered_series_table import (
    DEFINITION as TABLE_DEFINITION,
)
from ..contracts import ScriptRef
from ..contracts.plan import InputBinding, RecipePlanStep
from ..lakehouse import column_name
from ..scripts.spec import RecipeDefinition

SCRIPT_REF = ScriptRef(script_id="workflow_ratio_change_anomaly", version="1.0.0")
REQUIREMENT_ID = "R_workflow_ratio_change_anomaly"

NUMERATOR_SERIES = "bddk.nonperforming_loans.month_end"
DENOMINATOR_SERIES = "bddk.total_credit.month_end"
#: The catalog phrases step 1 resolves; each must resolve to the series above.
SERIES_QUERIES = ("takipteki alacaklar", "toplam krediler")

NUMERATOR_COLUMN = column_name(NUMERATOR_SERIES)
DENOMINATOR_COLUMN = column_name(DENOMINATOR_SERIES)
RATIO_COLUMN = f"{NUMERATOR_COLUMN}_share_of_{DENOMINATOR_COLUMN}"
CHANGE_COLUMN = f"{RATIO_COLUMN}_delta"

_MONTH = r"^\d{4}-(0[1-9]|1[0-2])$"

STEP_IDS = ("s1_table", "s2_ratio", "s3_change", "s4_anomaly")
#: The one binding target a recipe step accepts: the previous step's published
#: table becomes this step's active artifact.
ACTIVE_ARTIFACT = "active_artifact"


class RatioChangeAnomalyParams(BaseModel):
    """The only choice left to the model: the window, when the user states one."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    start_month: str = Field(
        default="2021-01",
        pattern=_MONTH,
        description="Kullanıcı bir başlangıç ayı söylediyse (YYYY-MM); yoksa boş bırak.",
    )
    end_month: str = Field(
        default="2026-06",
        pattern=_MONTH,
        description="Kullanıcı bir bitiş ayı söylediyse (YYYY-MM); yoksa boş bırak.",
    )

    @model_validator(mode="after")
    def _window_is_ordered(self) -> "RatioChangeAnomalyParams":
        if self.start_month >= self.end_month:
            raise ValueError("start_month must be before end_month")
        return self


def _next_month(month: str) -> str:
    year, index = (int(part) for part in month.split("-"))
    return f"{year + index // 12:04d}-{index % 12 + 1:02d}"


def _step(
    step_id: str,
    definition: RecipeDefinition,
    arguments: dict[str, object],
    *,
    bound: bool,
) -> RecipePlanStep:
    script_ref = definition.spec.script_ref
    previous = STEP_IDS[STEP_IDS.index(step_id) - 1]
    return RecipePlanStep(
        step_id=step_id,
        script_ref=script_ref,
        arguments=arguments,
        input_bindings=(
            (
                InputBinding(
                    source_step_id=previous,
                    source_key="table_artifact_ref",
                    target_argument=ACTIVE_ARTIFACT,
                ),
            )
            if bound
            else ()
        ),
        satisfies_requirement_ids=definition.requirement_ids,
        verifier_ids=definition.verifier_ids,
        requires_active_artifact=definition.spec.requires_active_artifact,
    )


def build_steps(params: BaseModel) -> tuple[RecipePlanStep, ...]:
    """The four steps, fully determined by the validated window."""

    if not isinstance(params, RatioChangeAnomalyParams):
        raise TypeError("RatioChangeAnomalyParams is required")
    return (
        _step(
            STEP_IDS[0],
            TABLE_DEFINITION,
            {
                "series_queries": list(SERIES_QUERIES),
                "start_month": params.start_month,
                "end_month": params.end_month,
            },
            bound=False,
        ),
        _step(
            STEP_IDS[1],
            OPERATOR_DEFINITION,
            {"operation": "ratio", "column": NUMERATOR_COLUMN, "other_column": DENOMINATOR_COLUMN},
            bound=True,
        ),
        _step(
            STEP_IDS[2],
            OPERATOR_DEFINITION,
            {"operation": "delta", "column": RATIO_COLUMN},
            bound=True,
        ),
        _step(
            STEP_IDS[3],
            ANOMALY_DEFINITION,
            {
                "column": CHANGE_COLUMN,
                "transform": "none",
                "start_month": _next_month(params.start_month),
                "end_month": params.end_month,
            },
            bound=True,
        ),
    )
