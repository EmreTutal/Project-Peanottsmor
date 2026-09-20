"""What a run carries through the graph, and what it is not allowed to carry.

LangGraph checkpoints this state to disk on every node boundary, which makes the
field list a privacy decision as much as a design one. The rule from the plan is
that the raw question, the assembled prompt and the raw model reply never reach
disk. So the state keeps `question_sha256` and not the question: the text lives
in memory for the duration of the call, and a resumed run is handed it again by
the caller, whose copy is checked against the hash.

Everything else here is an identifier, a hash, a phase or the model's structured
arguments — the same structured selection the artifact store already records.

Two representations exist on purpose. `OrchestratorGraphState` is the TypedDict
LangGraph serialises: JSON primitives only. `RunStateModel` is the Pydantic view
the adapter validates against at every node boundary. The plan requires both,
because `StateGraph`'s own validation does not cover every node output on the
pinned versions.
"""

from __future__ import annotations

from typing import TypedDict

from pydantic import BaseModel, ConfigDict, Field

from ..contracts import Phase
from .phases import require_valid_transition


class ArtifactPointer(BaseModel):
    """A table this run read or produced. The rows stay in the artifact store."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    artifact_id: str = Field(min_length=1)
    version: int = Field(ge=1)


class ScriptPointer(BaseModel):
    """An exact registered recipe. No `latest`, no invented name."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    script_id: str = Field(min_length=1)
    version: str = Field(min_length=1)


class PendingClarificationPointer(BaseModel):
    """Small resumable question stored in the checkpoint, without its token."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    clarification_id: str = Field(min_length=1)
    reason_code: str = Field(min_length=1)
    question_tr: str = Field(min_length=1)
    choice_ids: tuple[str, ...] = Field(min_length=1)
    resume_token_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class RunStateModel(BaseModel):
    """One run, as identifiers.

    Reading this tells you which question was asked (by hash), which recipe the
    model chose, which step ran, what came out and where the run stopped. It does
    not tell you what the user typed.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    run_id: str = Field(min_length=1)
    session_id: str = Field(min_length=1)
    command_id: str = Field(min_length=1)
    #: The session revision this run was reserved against, so a resumed run can
    #: still tell whether the session moved on beneath it.
    domain_revision: int = Field(ge=0)
    phase: Phase

    question_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    context_package_id: str | None = None

    selection: ScriptPointer | None = None
    #: The model's structured arguments, e.g. `{"base_month": "2024-06"}`. These
    #: are a decision, not prose, and the artifact store already persists them.
    arguments: dict[str, object] | None = None
    execution_fingerprint: str | None = None

    plan_version: int | None = Field(default=None, ge=1)
    step_id: str | None = None

    input_artifact: ArtifactPointer | None = None
    produced_artifact: ArtifactPointer | None = None
    verification_report_id: str | None = None
    pending_clarification: PendingClarificationPointer | None = None
    confirmed_facts: dict[str, object] | None = None
    error_code: str | None = None
    candidate_set_id: str | None = None
    document_artifact: ArtifactPointer | None = None
    web_dataset_artifact: ArtifactPointer | None = None
    completed_step_ids: list[str] | None = None
    #: Last public tool that `execute_step` recorded a pointer for. Absent on
    #: recipe-only plans. Elapsed time is not stored here: the step recorder
    #: does not perform I/O.
    last_tool_name: str | None = None
    #: External acquisitions this run has already spent, as fingerprints. It
    #: lives in the checkpoint rather than in the run carrier because the
    #: carrier is rebuilt on every resume, and a budget that resets whenever the
    #: user is asked something is not a budget: the confirmation pause is
    #: exactly the path an acquisition takes.
    spent_acquisitions: list[str] | None = None
    #: The acquisition awaiting the user's confirmation, as the tool's own
    #: arguments. It is deliberately not `selection`: `selection` names a
    #: registered script, and writing a source fetch there would put an id the
    #: script registry cannot look up into the checkpoint.
    acquisition_request: dict[str, object] | None = None
    #: The date this run judges data staleness against, chosen once when the run
    #: starts. It lives in the checkpoint so a replay reaches the same verdict
    #: the reader was given, rather than re-deciding it from today's clock.
    as_of_date: str | None = None


class OrchestratorGraphState(TypedDict, total=False):
    """The checkpointed shape: JSON primitives, nothing else.

    Kept in step with `RunStateModel` by `test_orchestration_graph`, which fails
    if a field is added to one and not the other.
    """

    run_id: str
    session_id: str
    command_id: str
    domain_revision: int
    phase: str
    question_sha256: str
    context_package_id: str | None
    selection: dict[str, str] | None
    arguments: dict[str, object] | None
    execution_fingerprint: str | None
    plan_version: int | None
    step_id: str | None
    input_artifact: dict[str, object] | None
    produced_artifact: dict[str, object] | None
    verification_report_id: str | None
    pending_clarification: dict[str, object] | None
    confirmed_facts: dict[str, object] | None
    error_code: str | None
    candidate_set_id: str | None
    document_artifact: dict[str, object] | None
    web_dataset_artifact: dict[str, object] | None
    completed_step_ids: list[str] | None
    last_tool_name: str | None
    spent_acquisitions: list[str] | None
    acquisition_request: dict[str, object] | None
    as_of_date: str | None


def to_graph_state(state: RunStateModel) -> OrchestratorGraphState:
    """Render the typed state as the primitives LangGraph will store."""
    return state.model_dump(mode="json")  # type: ignore[return-value]


def from_graph_state(state: OrchestratorGraphState) -> RunStateModel:
    """Read checkpointed primitives back, rejecting anything unexpected.

    `extra="forbid"` is the point of this direction: a checkpoint written by a
    different version of the code fails loudly here rather than half-loading.
    """
    return RunStateModel.model_validate(state)


def advance(state: RunStateModel, target: Phase, **updates: object) -> RunStateModel:
    """Move a run to its next phase, or refuse the move.

    Every node ends by calling this, so an invalid route is a Python exception at
    the moment it is attempted rather than a state that looks plausible later.
    """
    require_valid_transition(state.phase, target)
    return state.model_copy(update={"phase": target, **updates})
