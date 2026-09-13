"""Typed registry entries and execution context for internal MVP recipes."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Literal

from pydantic import BaseModel, ConfigDict, Field

from ..contracts import ActiveArtifactRef, RecipePayload, ScriptRef


class ScriptSpec(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: Literal["recipe"] = "recipe"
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


ScriptHandler = Callable[[BaseModel, ExecutionContext], RecipePayload]


@dataclass(frozen=True)
class RegisteredScript:
    spec: ScriptSpec
    params_model: type[BaseModel]
    handler: ScriptHandler


class ScriptExecutionError(RuntimeError):
    def __init__(self, error_code: str, message: str) -> None:
        super().__init__(message)
        self.error_code = error_code

