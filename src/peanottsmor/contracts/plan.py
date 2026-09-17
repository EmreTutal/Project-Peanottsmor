"""The analysis plan and the capability references that gate its execution.

The model fills in an `AnalysisPlan`. It never writes SQL, Python, file paths or
physical table names. Everything it can say is an enum or a catalog identifier.

Capability refs implement the DataFoundry lesson: the object that was validated
is the object that gets executed, so no value can be swapped in between.
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from .script import ScriptRef
from .tool import ToolName

#: Small outputs a later step may bind. Raw HTML/PDF/OCR/rows are not on this list.
BindingSourceKey = Literal[
    "candidate_id",
    "document_artifact_ref",
    "extraction_artifact_ref",
    "table_artifact_ref",
]


class PlanStep(BaseModel):
    """One exact, versioned script invocation in the validated plan."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    step_id: str
    script_ref: ScriptRef
    inputs: list[str] = Field(
        default_factory=list,
        description="series_id values or earlier step_id values",
    )
    parameters: dict[str, str | int | float | bool] = Field(default_factory=dict)


class AnalysisPlan(BaseModel):
    """What the planner model is allowed to produce. Validated before anything runs."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    intent: str = Field(description="Short restatement of the user's question")
    analysis_family: str = Field(description="Registered family, e.g. 'compare_series'")
    recipe_ref: ScriptRef | None = Field(
        default=None,
        description="Exact registered recipe selected for this analysis, when applicable.",
    )

    series_ids: list[str] = Field(description="Must all exist in the catalog revision")
    date_range: tuple[str, str] | None = Field(
        default=None, description="ISO period bounds, e.g. ('2021-08', '2026-07')"
    )
    steps: list[PlanStep] = Field(default_factory=list)

    base_artifact_id: str | None = Field(
        default=None, description="Table being continued, for follow-up questions"
    )
    base_version: int | None = None
    preserve_columns: list[str] = Field(default_factory=list)
    preserve_row_keys: list[str] = Field(default_factory=list)

    requested_output: list[Literal["table", "chart", "report", "evidence_card"]] = Field(
        default_factory=lambda: ["table"]
    )
    assumptions: list[str] = Field(default_factory=list)
    clarification_needed: str | None = Field(
        default=None,
        description="Set when the model must ask instead of act. Blocks execution.",
    )


class InputBinding(BaseModel):
    """Bind one previous step's allowed small output into a later argument.

    The model never writes these. Templates and ``compile_plan`` do.
    ``source_key`` is closed: candidate id, document/extraction/table artifact
    refs. It must also equal the source step's ``output_key``.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    source_step_id: str = Field(min_length=1)
    source_key: BindingSourceKey
    target_argument: str = Field(min_length=1)


class ToolPlanStep(BaseModel):
    """One public-tool invocation in a code-owned compiled plan."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    step_kind: Literal["tool"] = "tool"
    step_id: str = Field(min_length=1)
    tool_name: ToolName
    arguments: dict[str, object] = Field(default_factory=dict)
    input_bindings: tuple[InputBinding, ...] = ()
    output_key: BindingSourceKey
    satisfies_requirement_ids: tuple[str, ...] = ()


class RecipePlanStep(BaseModel):
    """One registered recipe invocation in a code-owned compiled plan.

    Existing single-recipe plans wrap as this type. ``script_ref`` keeps the
    field name callers already read off ``plan.steps[0]``.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    step_kind: Literal["recipe"] = "recipe"
    step_id: str = Field(min_length=1)
    script_ref: ScriptRef
    arguments: dict[str, object] = Field(default_factory=dict)
    input_bindings: tuple[InputBinding, ...] = ()
    output_key: BindingSourceKey = "table_artifact_ref"
    satisfies_requirement_ids: tuple[str, ...] = Field(min_length=1)
    verifier_ids: tuple[str, ...] = Field(min_length=1)
    requires_active_artifact: bool = False


CompiledPlanStep = Annotated[
    RecipePlanStep | ToolPlanStep,
    Field(discriminator="step_kind"),
]
#: Back-compat alias of the discriminated union. Do not construct this name.
CompiledStep = CompiledPlanStep


class SeriesResolutionRef(BaseModel):
    """Proof that these series were resolved and semantically checked."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    resolution_id: str
    run_id: str
    series_ids: list[str]
    catalog_revision: str
    semantic_checks_hash: str


class ValidatedPlanRef(BaseModel):
    """Capability token issued by the validator. `run_recipe` accepts only this."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    validated_plan_id: str
    run_id: str
    plan_hash: str
    registry_revision: str
    policy_version: str
    resolution_ref: SeriesResolutionRef


class ExecutionRef(BaseModel):
    """Binds one execution attempt to the exact plan and input versions used."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    execution_id: str
    validated_plan_ref: ValidatedPlanRef
    input_snapshot_ids: list[str]
