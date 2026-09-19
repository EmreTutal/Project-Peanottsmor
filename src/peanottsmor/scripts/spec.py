"""Typed registry entries and execution context for internal scripts.

`docs/SCRIPT_REGISTRY_PLANI.md` declares `script_id` a single namespace for
primitives, recipes **and operators**, so operators register here rather than in
a second book. What separates them is `kind`, and what `kind` really decides is
the handler's shape: a recipe reads the world through an `ExecutionContext` and
returns a payload with an answer in it; an operator reads nothing, takes the
table it was handed and returns the table plus one column.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Literal

from pydantic import BaseModel, ConfigDict, Field

from ..contracts import ActiveArtifactRef, DerivedTable, RecipePayload, ScriptRef


class ScriptSpec(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: Literal["recipe", "operator", "workflow"] = "recipe"
    script_ref: ScriptRef
    name_tr: str = Field(min_length=3)
    description_tr: str = Field(min_length=20)
    lifecycle: Literal["stable"] = "stable"
    audience: Literal["planner"] = "planner"
    result_contract: Literal["ScriptResult"] = "ScriptResult"
    allowed_phases: tuple[Literal["recipe_execution"], ...] = Field(min_length=1)
    parameters_schema: dict[str, object]
    requires_active_artifact: bool = False


@dataclass(frozen=True)
class ExecutionContext:
    repo_root: Path
    active_artifact: ActiveArtifactRef | None = None
    active_rows: tuple[dict[str, str], ...] | None = None
    active_producer: ScriptRef | None = None
    active_evidence: dict[str, object] | None = None


ScriptHandler = Callable[[BaseModel, ExecutionContext], RecipePayload]

#: An operator's handler. The return is `OperatorOutcome`
#: (`analytics/operators/base.py`) and is spelled `object` here because naming
#: it would make this module import the package that imports it.
OperatorHandler = Callable[[BaseModel, DerivedTable], object]


@dataclass(frozen=True)
class RegisteredScript:
    spec: ScriptSpec
    params_model: type[BaseModel]
    handler: ScriptHandler


@dataclass(frozen=True)
class RegisteredOperator:
    """Same book, different handler shape.

    Kept as a separate dataclass rather than a union-typed `handler` field on
    `RegisteredScript`, so a caller that reaches for `.handler` on a recipe
    cannot be silently handed an operator's -- the two take different second
    arguments and the mistake would only surface at call time.
    """

    spec: ScriptSpec
    params_model: type[BaseModel]
    handler: OperatorHandler


@dataclass(frozen=True)
class RegisteredWorkflow:
    """A bounded multi-step workflow: selectable, but never executed as one handler.

    The model may pick it and fill its closed parameters (a window). What runs is
    decided here, in code: `build_steps` turns the validated parameters into
    registered recipe plan steps, each verified and published before the next
    one reads it. Hiding the steps inside one composite handler would be a fixed
    pipeline recipe, not orchestration; this keeps every step its own verified
    artifact version.

    `build_steps` returns `RecipePlanStep`s and is typed `object` here for the
    same reason `OperatorHandler` is: naming the type would make this module
    import the orchestration package that imports it.
    """

    spec: ScriptSpec
    params_model: type[BaseModel]
    build_steps: Callable[[BaseModel], tuple[object, ...]]
    requirement_ids: tuple[str, ...]


class ScriptExecutionError(RuntimeError):
    def __init__(self, error_code: str, message: str) -> None:
        super().__init__(message)
        self.error_code = error_code
