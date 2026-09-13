"""Run state, phases and execution attempts.

Completion authority belongs to the runtime, not the model. `Phase.SYNTHESIS`
is reachable only when the phase guard says every invariant holds; a model that
declares itself finished does not end a run.
"""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field

from .plan import AnalysisPlan, ValidatedPlanRef


class Phase(StrEnum):
    """Ordered phases. Each one allows a fixed set of actions."""

    CLASSIFY = "classify"
    SERIES_GROUNDING = "series_grounding"
    METHOD_GROUNDING = "method_grounding"
    PLAN_VALIDATION = "plan_validation"
    RECIPE_EXECUTION = "recipe_execution"
    RESULT_VERIFICATION = "result_verification"
    EVIDENCE_BINDING = "evidence_binding"
    SYNTHESIS = "synthesis"


class RunOutcome(StrEnum):
    """Terminal states. `DEGRADED` records that a fallback path was taken."""

    RUNNING = "running"
    COMPLETED = "completed"
    DEGRADED = "degraded"
    INCONCLUSIVE = "inconclusive"
    CLARIFICATION_REQUIRED = "clarification_required"
    REJECTED = "rejected"
    FAILED = "failed"


class ExecutionAttempt(BaseModel):
    """One immutable attempt. A retry appends a new attempt, never overwrites."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    attempt_id: str
    run_id: str
    parent_attempt_id: str | None = None
    validated_plan_ref: ValidatedPlanRef
    started_at_utc: str
    completed_at_utc: str | None = None
    outcome: RunOutcome = RunOutcome.RUNNING
    artifact_ids: list[str] = Field(default_factory=list)
    error_code: str | None = None


class AnalysisRunState(BaseModel):
    """Small, typed process state. Never a message log or a table store.

    Big tables live in Parquet/DuckDB; this holds identifiers only.
    """

    model_config = ConfigDict(extra="forbid")

    run_id: str
    session_id: str
    phase: Phase = Phase.CLASSIFY
    outcome: RunOutcome = RunOutcome.RUNNING

    question_tr: str
    clarified_intent_tr: str | None = None

    plan: AnalysisPlan | None = None
    catalog_revision: str | None = None
    snapshot_ids: list[str] = Field(default_factory=list)

    active_artifact_id: str | None = None
    active_table_version: int | None = None

    attempts: list[ExecutionAttempt] = Field(default_factory=list)
    requirement_ids: list[str] = Field(default_factory=list)
    finding_ids: list[str] = Field(default_factory=list)

    pending_user_question_tr: str | None = None
    warnings_tr: list[str] = Field(default_factory=list)
    graph_version: str = "0.1.0"
