"""Contracts for the single-pass Q01/Q02 product slice."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, RootModel

from .common import ExecutionStatus
from .script import ScriptRef, ScriptResult


class ActiveArtifactRef(BaseModel):
    """Server-owned pointer to the table continued by a follow-up question."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    artifact_id: str = Field(pattern=r"^[a-zA-Z0-9_-]+$")
    version: int = Field(ge=1)


class QuestionRequest(BaseModel):
    """One user question and the optional table it continues."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    question_tr: str = Field(min_length=5, max_length=4000)
    active_artifact: ActiveArtifactRef | None = None


class ExecuteSelection(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    decision: Literal["execute"]
    script_ref: ScriptRef
    arguments: dict[str, object] = Field(default_factory=dict)


class UnsupportedSelection(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    decision: Literal["unsupported"]
    reason_code: Literal[
        "no_matching_script",
        "missing_context",
        "unsupported_data",
    ]


SelectionDecision = Annotated[
    ExecuteSelection | UnsupportedSelection,
    Field(discriminator="decision"),
]


class SelectionEnvelope(RootModel[SelectionDecision]):
    """Root wrapper used to generate and validate the model-facing JSON schema."""


class ArtifactRef(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    artifact_id: str
    version: int = Field(ge=1)
    kind: Literal["table", "evidence"]
    relative_path: str
    media_type: str
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    parent: ActiveArtifactRef | None = None


class AnswerResponse(BaseModel):
    """Application response returned by CLI and, later, the UI."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    run_id: str
    status: ExecutionStatus
    selected_script: ScriptRef | None = None
    answer_tr: str
    artifacts: list[ArtifactRef] = Field(default_factory=list)
    sources: list[str] = Field(default_factory=list)
    warnings_tr: list[str] = Field(default_factory=list)
    error_code: str | None = None


CellValue = str | float | int | bool | None


class RecipePayload(BaseModel):
    """A script result plus the table/evidence waiting to be published."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    result: ScriptResult
    answer_tr: str
    table_rows: list[dict[str, CellValue]]
    evidence: dict[str, object]

