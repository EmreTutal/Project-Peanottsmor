"""The analysis plan and the capability references that gate its execution.

The model fills in an `AnalysisPlan`. It never writes SQL, Python, file paths or
physical table names. Everything it can say is an enum or a catalog identifier.

Capability refs implement the DataFoundry lesson: the object that was validated
is the object that gets executed, so no value can be swapped in between.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class PlanStep(BaseModel):
    """One allowed operation. `operation` must exist in the primitive registry."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    step_id: str
    operation: str = Field(description="Registered primitive name, e.g. 'resample'")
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
    recipe_id: str | None = Field(
        default=None, description="Registered recipe version, e.g. housing_causal_screen_v1"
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
    recipe_version: str | None
    policy_version: str
    resolution_ref: SeriesResolutionRef


class ExecutionRef(BaseModel):
    """Binds one execution attempt to the exact plan and input versions used."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    execution_id: str
    validated_plan_ref: ValidatedPlanRef
    input_snapshot_ids: list[str]
