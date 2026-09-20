"""Contracts for the verified staged product slice."""

from __future__ import annotations

import unicodedata
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, RootModel, model_validator

from .common import ExecutionStatus
from .operators import DerivedTable
from .script import ScriptRef, ScriptResult

#: Whitespace allowed inside a question despite being a Unicode control
#: character -- everything else in category "Cc" (NUL, ESC, other C0/C1
#: controls) is refused. GUVENLIK_GUARDRAIL_PLANI.md section 5.1.
_ALLOWED_CONTROL_WHITESPACE = frozenset({"\n", "\r", "\t"})


class StepLifecycleState(StrEnum):
    """Lifecycle states of an execution step in the trace (C5)."""

    PLANNED = "planned"
    RUNNING = "running"
    VERIFIED = "verified"
    PUBLISHED = "published"
    WAITING_FOR_APPROVAL = "waiting_for_approval"
    REFUSED = "refused"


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

    @model_validator(mode="after")
    def validate_question_text(self) -> "QuestionRequest":
        if not self.question_tr.strip():
            raise ValueError("question_tr boşluktan ibaret olamaz")
        for character in self.question_tr:
            if (
                unicodedata.category(character) == "Cc"
                and character not in _ALLOWED_CONTROL_WHITESPACE
            ):
                raise ValueError("question_tr kontrol karakteri içeremez")
        return self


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
    kind: Literal["table", "evidence", "document"]
    relative_path: str
    media_type: str
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    parent: ActiveArtifactRef | None = None


class ClarificationOption(BaseModel):
    """One server-defined choice shown by the product surface."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    choice_id: str = Field(min_length=1)
    label_tr: str = Field(min_length=1)


class ClarificationView(BaseModel):
    """Public, resumable view of a pending clarification.

    The graph persists only the token hash. The opaque token is returned to the
    caller and must be supplied with the selected choice on resume.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    clarification_id: str = Field(min_length=1)
    question_tr: str = Field(min_length=1)
    reason_code: str = Field(min_length=1)
    choices: tuple[ClarificationOption, ...] = Field(min_length=1)
    resume_token: str = Field(min_length=16)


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
    #: Domain revision the next UI command must send as `expected_revision`.
    session_revision: int | None = Field(default=None, ge=0)
    clarification: ClarificationView | None = None


CellValue = str | float | int | bool | None


class RecipePayload(BaseModel):
    """A script result plus the table/evidence waiting to be published."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    result: ScriptResult
    answer_tr: str
    table_rows: list[dict[str, CellValue]]
    evidence: dict[str, object]

    #: The operator table behind these rows, when a recipe reached its numbers
    #: through one.
    #:
    #: It is not what gets published -- `table_rows` is -- and it is here so
    #: verification can see both. A recipe that calls an operator and hands on
    #: only its rows has moved the arithmetic somewhere checkable and then
    #: thrown away the thing that made it checkable: `operator.*` verifiers read
    #: `DerivedColumn`, and with this absent every one of them reports
    #: NOT_APPLICABLE on a run that did in fact use an operator.
    derived_table: DerivedTable | None = None
