"""The typed shapes of the agentic loop: one action per turn, one observation back.

This is the second bar's own contract layer, deliberately separate from
`orchestration/contracts` so the recipe-selector path keeps working unedited
(`docs` review: "recipe-selector demosunu bozarak ilerlemeyelim"). Everything
here is small on purpose: a model this size (MIA serves Qwen3.8-27B) has to
produce exactly one of these per turn in `json_prompt` mode, with no guided
decoding to fall back on -- the same constraint `llm/selector.py` already
lives under.

Two fields ride on every action and are never optional: `thought_tr` (why this
action, this turn) and `goal_tr` (what it should produce). They are model text,
not a decision -- so, like the question text itself, they never reach the
LangGraph checkpoint (`orchestration/graph_state.py`'s rule); they live in the
in-memory transcript and the UI's live progress line only.
"""

from __future__ import annotations

import json
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, RootModel, ValidationError

from ..contracts import ExecutionStatus

AgentActionName = Literal[
    "lakehouse",
    "web_search",
    "web_url",
    "compute",
    "anomaly",
    "change_detection",
    "causality",
    "answer",
    "stop",
]

#: Actions that dispatch to a real tool/recipe call. `answer` and `stop` are
#: control actions the loop itself resolves.
TOOL_ACTION_NAMES: frozenset[str] = frozenset(
    {
        "lakehouse",
        "web_search",
        "web_url",
        "compute",
        "anomaly",
        "change_detection",
        "causality",
    }
)

#: Measured against MIA live: a valid `lakehouse` call's own `thought_tr`
#: reaches 182 characters describing which two series and why. The old caps
#: (200/120) left almost no headroom -- a correct tool call could be refused
#: purely for the length of its own explanation, a turn no repair fixes.
_THOUGHT_MAX = 400
_GOAL_MAX = 200


class _BaseAction(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    thought_tr: str = Field(min_length=1, max_length=_THOUGHT_MAX)
    goal_tr: str = Field(min_length=1, max_length=_GOAL_MAX)


class ToolAgentAction(_BaseAction):
    """One tool call. `arguments` is validated downstream by that tool's own
    params model (`LakehouseToolRequest`, `WebSearchArgs`, `ApplyOperatorParams`,
    ...) -- this layer only fixes the envelope shape, the same split
    `tools/boundary.py` already draws between the envelope and the library."""

    action: Literal[
        "lakehouse",
        "web_search",
        "web_url",
        "compute",
        "anomaly",
        "change_detection",
        "causality",
    ]
    arguments: dict[str, object] = Field(default_factory=dict)


class AnswerAgentAction(_BaseAction):
    """Declares the loop has enough verified material to close the run.

    Carries no text of its own: `loop.py` composes the final `answer_tr` from
    the verified sentences each successful step already produced, never from
    the model's own prose (see `docs`: "Modelin serbest metni doğrulanmamış
    sayı taşıyamaz")."""

    action: Literal["answer"] = "answer"


class StopAgentAction(_BaseAction):
    """Declares the question cannot be answered with what is registered.

    `reason_code` is a closed set, the same shape `UnsupportedSelection`
    already uses one bar up -- a free-text reason would be model prose
    standing in for a routing decision."""

    action: Literal["stop"] = "stop"
    reason_code: Literal["no_matching_data", "missing_context", "unsupported_question"]


AgentAction = Annotated[
    ToolAgentAction | AnswerAgentAction | StopAgentAction,
    Field(discriminator="action"),
]


class AgentActionEnvelope(RootModel[AgentAction]):
    """Root wrapper used to generate and validate the model-facing JSON schema."""


class AgentActionError(RuntimeError):
    def __init__(
        self, error_code: str, message: str, *, repairable_format: bool = False
    ) -> None:
        super().__init__(message)
        self.error_code = error_code
        self.repairable_format = repairable_format


def _reject_duplicate_keys(pairs: list[tuple[str, object]]) -> dict[str, object]:
    """Same rule as `llm/selector.py`: a duplicate top-level key is ambiguous,
    not merely malformed, so it is refused rather than resolved by "last one
    wins"."""

    seen: set[str] = set()
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in seen:
            raise ValueError(f"duplicate key: {key!r}")
        seen.add(key)
        result[key] = value
    return result


def parse_agent_action(raw: str) -> AgentAction:
    """Parse one planner turn's raw text into a validated `AgentAction`.

    Mirrors `llm/selector.py:parse_selection` field for field: a JSON decode
    failure is reported as repairable (the one-shot format fix may still save
    it); a duplicate key or a schema mismatch is not, because both are
    semantic problems a format-only repair would paper over rather than fix.

    Two envelope shapes are accepted for the same reason `tools/boundary.py`
    already tolerates more than one call shape: MIA (measured live against
    this endpoint) reliably answers with the action object itself --
    `{"thought_tr": ..., "action": "lakehouse", ...}` -- never the
    `{"action": {...}}` wrapper `action_output_schema()` used to describe.
    Both are accepted here; nothing about the discriminator, `Literal` action
    names or `extra="forbid"` loosens for either one.
    """

    try:
        payload = json.loads(raw, object_pairs_hook=_reject_duplicate_keys)
    except json.JSONDecodeError as exc:
        raise AgentActionError(
            "action_invalid", "Agent action is not valid JSON", repairable_format=True
        ) from exc
    except ValueError as exc:
        raise AgentActionError(
            "action_invalid", "Agent action has duplicate JSON keys"
        ) from exc
    try:
        wrapped = payload["action"]
        action = wrapped if isinstance(wrapped, dict) else payload
        return AgentActionEnvelope.model_validate(action).root
    except (KeyError, TypeError, ValidationError) as exc:
        raise AgentActionError(
            "action_invalid", "Agent action does not match the required schema"
        ) from exc


def action_output_schema() -> dict[str, object]:
    """The schema shown to the model. Not used for guided decoding (MIA serves
    neither `json_schema` nor `tools` reliably, `config/settings.py:18-21`) --
    it is prompt text the model is asked to follow, then checked for real by
    `parse_agent_action`.

    Returned as-is from `model_json_schema()`: its `$ref`s point at `$defs` in
    this same document's root. Nesting it under `properties.action` (the
    prior shape) left those `$ref`s dangling against a root with no `$defs`
    of its own -- a broken schema shown to the model on every turn -- and
    described a wrapper shape MIA never actually produces.
    """

    return AgentActionEnvelope.model_json_schema(mode="validation")


class AgentObservation(BaseModel):
    """What one executed step reports back into the next planning turn.

    Deliberately the same shape discipline as `ToolResult`
    (`tools/boundary.py`): a small `summary`, a status, an optional error code.
    `thought_tr`/`goal_tr` travel with the observation too, so the transcript
    read back by the planner and the UI's step history are the same list.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    step_index: int = Field(ge=1)
    action: AgentActionName
    thought_tr: str
    goal_tr: str
    status: ExecutionStatus
    summary: dict[str, object] = Field(default_factory=dict)
    error_code: str | None = None
    warnings_tr: tuple[str, ...] = ()
    artifact_ids: tuple[str, ...] = ()
    sources: tuple[str, ...] = ()
    #: Set only for a step whose recipe rendered a verified sentence
    #: (`compute`/`anomaly`/`change_detection`/`causality` on success). This is
    #: the only text the final answer may quote.
    verified_answer_tr: str | None = None


AgentTranscript = tuple[AgentObservation, ...]


class AgentProgressEvent(BaseModel):
    """One line for the UI's live status. Never checkpointed, never logged to
    disk -- it exists for the duration of one Streamlit render."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    step_index: int = Field(ge=1)
    stage: Literal["planning", "acting", "done"]
    action: AgentActionName | None = None
    thought_tr: str | None = None
    goal_tr: str | None = None
    status: ExecutionStatus | None = None
    detail_tr: str | None = None


class AgentBudget(BaseModel):
    """Hard limits for one agentic run, values spent alongside them.

    Mirrors `contracts/orchestration.py:RunBudget`'s shape rather than
    importing it: that model's fields are named for the single-recipe run
    (`script_executions`, `plan_revisions`) and do not describe a step loop.
    """

    model_config = ConfigDict(extra="forbid")

    max_agent_steps: int = Field(default=8, ge=1)
    max_search_calls: int = Field(default=1, ge=0)
    max_document_fetches: int = Field(default=3, ge=0)
    max_ocr_pages: int = Field(default=5, ge=0)
    #: Consecutive non-`ok` steps (a parse failure counts as one) before the
    #: loop gives up rather than let the model spin. Reset on any `ok` step.
    max_consecutive_unproductive: int = Field(default=2, ge=0)

    agent_steps: int = Field(default=0, ge=0)
    search_calls: int = Field(default=0, ge=0)
    document_fetches: int = Field(default=0, ge=0)
    ocr_pages: int = Field(default=0, ge=0)
    consecutive_unproductive: int = Field(default=0, ge=0)

    #: Fingerprints of actions already attempted this run; a repeat is refused
    #: without re-executing (`orchestration/langgraph_adapter.py`'s
    #: `spent_fingerprints` pattern, reused here for the same reason: retrying
    #: byte-identical work is never the honest repair).
    spent_fingerprints: tuple[str, ...] = ()

    def steps_remaining(self) -> int:
        return max(0, self.max_agent_steps - self.agent_steps)
