"""The typed shapes of the agentic loop: one action per turn, one observation back.

Everything here is small on purpose: a model this size (MIA serves
Qwen3.8-27B) has to produce exactly one of these per turn in `json_prompt`
mode, with no guided decoding to fall back on.

Two fields ride on every action and are never optional: `thought_tr` (why this
action, this turn) and `goal_tr` (what it should produce). They are model text,
not a decision; they live in the in-memory transcript and the UI's live
progress line only.
"""

from __future__ import annotations

import json
from typing import Annotated, Literal, get_args

from pydantic import BaseModel, ConfigDict, Field, RootModel, ValidationError, model_validator

from ..contracts import ActiveArtifactRef, ArtifactRef, ExecutionStatus, ToolName

ToolActionName = ToolName

# Tool names have one typed declaration at the public tool boundary
# (`contracts/tool.py`). Agent actions add only their four control actions;
# repeating the complete tool list here made a registry addition easy to
# expose in one layer while silently omitting it in another.
AgentActionName = Literal[
    ToolActionName,
    "answer",
    "stop",
    "reply",
    "plan",
    "revise_plan",
]

#: Actions that dispatch to a real tool call. `answer` and `stop` are
#: control actions the loop itself resolves.
TOOL_ACTION_NAMES: frozenset[str] = frozenset(get_args(ToolActionName))

#: Measured against MIA live: a valid `lakehouse` call's own `thought_tr`
#: reaches 182 characters describing which two series and why. The old caps
#: (200/120) left almost no headroom -- a correct tool call could be refused
#: purely for the length of its own explanation, a turn no repair fixes.
_THOUGHT_MAX = 400
_GOAL_MAX = 200

#: A planning turn's `thought_tr` explains a whole `AnalysisPlan`, not one tool
#: call, and measured live against MIA it runs to ~460 characters. The 400-cap
#: above is the tool-call measurement; applying it to a plan refused a complete,
#: valid, 100-second plan over the length of its own preamble -- the same
#: "refused for explaining itself" failure the note above records, one action
#: type further on. The cap still exists: it bounds what the UI must render.
_PLAN_THOUGHT_MAX = 800


# =============================================================================
# Deliverable and Plan Models
# =============================================================================

#: What a deliverable *is*, not how it will be checked. Section 4.1 of the
#: implementation plan drops the old per-kind acceptance object (hash,
#: predicate AST, expected values, output_column name) from the model-facing
#: contract entirely: a deliverable is evaluated from the real artifact the
#: step(s) bound to it actually produced (`deliverables.py`), never from a
#: name the model promised in advance. `chart`/`report` are reserved for a
#: later phase; no tool produces them yet, so `plan_validation.py` never sees
#: a step claim to satisfy one.
DeliverableKind = Literal["table", "summary", "analysis", "evidence", "chart", "report"]


class DeliverableSpec(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str = Field(min_length=1)
    description_tr: str = Field(min_length=1)
    required: bool = True
    kind: DeliverableKind


#: A first plan may name at most this many deliverables/steps
#: (`config/agent/runtime.v1.json`'s `max_plan_deliverables`/`max_plan_steps`).
_MAX_PLAN_DELIVERABLES = 6
_MAX_PLAN_STEPS = 8


class PlannedStep(BaseModel):
    """One entry in the model's sequential to-do list.

    `outputs_for` may be empty: a discovery/preparation step (for example a
    `web_search` that only narrows a later `web_url` call) does not have to
    invent a deliverable id to satisfy. Execution itself stays strictly
    sequential -- one step at a time, chosen by the model turn by turn -- so
    there is no `depends_on` graph to declare or validate; a tool that needs
    an active table simply refuses (`executor.py`) until one exists.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str = Field(min_length=1)
    tool: ToolActionName
    purpose_tr: str = Field(min_length=1, max_length=_GOAL_MAX)
    outputs_for: tuple[str, ...] = ()  # DeliverableSpec.id values, may be empty


class AnalysisPlan(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    version: int = Field(default=1, ge=1)
    question_summary_tr: str = Field(min_length=1)
    deliverables: tuple[DeliverableSpec, ...] = Field(min_length=1, max_length=_MAX_PLAN_DELIVERABLES)
    steps: tuple[PlannedStep, ...] = Field(min_length=1, max_length=_MAX_PLAN_STEPS)

    @model_validator(mode="after")
    def _validate_unique_ids(self) -> AnalysisPlan:
        seen_d: set[str] = set()
        for d in self.deliverables:
            if d.id in seen_d:
                raise ValueError(f"duplicate deliverable id: {d.id!r}")
            seen_d.add(d.id)
        seen_s: set[str] = set()
        for s in self.steps:
            if s.id in seen_s:
                raise ValueError(f"duplicate step id: {s.id!r}")
            seen_s.add(s.id)
        return self


# =============================================================================
# Action Models
# =============================================================================

class _BaseAction(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    thought_tr: str = Field(min_length=1, max_length=_THOUGHT_MAX)
    goal_tr: str = Field(min_length=1, max_length=_GOAL_MAX)


class PlanAgentAction(_BaseAction):
    action: Literal["plan"] = "plan"
    thought_tr: str = Field(min_length=1, max_length=_PLAN_THOUGHT_MAX)
    plan: AnalysisPlan


class RevisePlanAgentAction(_BaseAction):
    action: Literal["revise_plan"] = "revise_plan"
    thought_tr: str = Field(min_length=1, max_length=_PLAN_THOUGHT_MAX)
    reason_code: Literal[
        "tool_refused",
        "data_shape_discovered",
        "data_limitation",
        "source_required",
        "verification_failed",
    ]
    plan: AnalysisPlan


class ToolAgentAction(_BaseAction):
    """One tool call. `arguments` is validated downstream by that tool's own
    params model (`LakehouseToolRequest`, `WebSearchArgs`, `ApplyOperatorParams`,
    ...) -- this layer only fixes the envelope shape, the same split
    `tools/boundary.py` already draws between the envelope and the library."""

    action: ToolActionName
    planned_step_id: str = Field(min_length=1)
    outputs_for: tuple[str, ...] = ()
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

    `reason_code` is a closed set so planner failures remain machine-readable
    already uses one bar up -- a free-text reason would be model prose
    standing in for a routing decision."""

    action: Literal["stop"] = "stop"
    reason_code: Literal["no_matching_data", "missing_context", "unsupported_question"]


class ReplyAgentAction(_BaseAction):
    """A conversational answer to a message that is not a data question:
    who the assistant is, what it can do, small talk, or an off-topic question.

    Only valid on the first turn, before any plan. Unlike `answer`, this does
    carry model prose -- but `agent/conversation.py:safe_reply` rejects any
    `reply_tr` containing a digit, so it can carry tone, never an unverified
    number; a rejected reply falls back to the intent's template."""

    action: Literal["reply"] = "reply"
    intent: Literal["identity", "capabilities", "smalltalk", "off_topic"]
    reply_tr: str = Field(min_length=1, max_length=2000)


AgentAction = Annotated[
    PlanAgentAction
    | RevisePlanAgentAction
    | ToolAgentAction
    | AnswerAgentAction
    | StopAgentAction
    | ReplyAgentAction,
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


_CLOSER_FOR = {"{": "}", "[": "]"}
_OPENER_FOR = {"}": "{", "]": "["}


def balance_json_brackets(raw: str) -> str | None:
    """Drop unmatched closing brackets and close what is still open.

    Measured against MIA on 2026-09-20: asked for a five-step `action="plan"`
    object, the model finished its reply cleanly (`finish_reason="stop"`) but
    wrote one closing bracket too many -- `...}]}]}}` where the structure calls
    for `...}]}}`. Nothing else about the reply was wrong; the whole plan was
    there. Handing that to the one-shot LLM repair costs another ~90 s round
    trip against a model that just made the mistake, so the purely syntactic
    case is fixed here instead, deterministically.

    This is normalisation, not interpretation. Only brackets outside string
    literals are touched: a closer that does not match the open stack is
    dropped, and a stack still open at the end is closed. No key, value or
    ordering is invented, and the result goes straight back through
    `_reject_duplicate_keys` and the same pydantic models (`extra="forbid"`,
    discriminated union) as an untouched reply -- a repair that produces a
    structurally different action still fails validation.

    Returns `None` when nothing was changed, or when the reply ends inside an
    unterminated string: a value cut mid-token is missing content, not
    punctuation, and guessing the rest would be exactly the invention this
    layer refuses.
    """

    out: list[str] = []
    stack: list[str] = []
    in_string = False
    escaped = False
    changed = False

    for char in raw:
        if in_string:
            out.append(char)
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
            out.append(char)
            continue
        if char in _CLOSER_FOR:
            stack.append(char)
            out.append(char)
            continue
        if char in _OPENER_FOR:
            if stack and stack[-1] == _OPENER_FOR[char]:
                stack.pop()
                out.append(char)
            else:
                changed = True
            continue
        out.append(char)

    if in_string:
        return None
    while stack:
        out.append(_CLOSER_FOR[stack.pop()])
        changed = True
    return "".join(out) if changed else None


#: How many field errors travel back into the transcript. A rejected action's
#: message becomes an observation's `warnings_tr`, which the next planning turn
#: reads -- so this is the only channel through which the model learns *which*
#: field it got wrong. A bare "does not match the required schema" left it
#: guessing, and a 460-character `thought_tr` was retried verbatim until the
#: run gave up. The list is capped because the whole message is prompt text.
_MAX_REPORTED_FIELD_ERRORS = 5


def _field_errors_tr(exc: ValidationError) -> str:
    """`plan.thought_tr: String should have at most 400 characters` -- the
    field path and the rule, never the offending value.

    The value is left out on purpose: this string ends up in the transcript and
    in the UI's warning line, and a rejected action's own text is exactly the
    unverified model prose this package keeps out of both.
    """

    seen: list[str] = []
    for error in exc.errors():
        # Pydantic prefixes a discriminated-union error with the tag it
        # matched (`plan`, `lakehouse`, ...); keep it, it names the action.
        location = ".".join(str(part) for part in error["loc"]) or "(kök)"
        line = f"{location}: {error['msg']}"
        if line not in seen:
            seen.append(line)
        if len(seen) == _MAX_REPORTED_FIELD_ERRORS:
            break
    return "; ".join(seen) if seen else "(alan bilgisi yok)"


def _parse_with_balanced_brackets(raw: str) -> dict[str, object] | None:
    """Re-parse `raw` once with its brackets balanced, or `None` if that fails.

    Duplicate keys are refused here too (by returning `None`): the repair may
    only fix punctuation, so it can never rescue a reply the un-repaired rule
    would have rejected on meaning.
    """

    repaired = balance_json_brackets(raw)
    if repaired is None:
        return None
    try:
        payload = json.loads(repaired, object_pairs_hook=_reject_duplicate_keys)
    except ValueError:
        return None
    return payload if isinstance(payload, dict) else None


#: `action="plan"`/`"revise_plan"` explain a whole `AnalysisPlan`
#: (`_PLAN_THOUGHT_MAX`); every other action explains one tool call
#: (`_THOUGHT_MAX`). Kept in sync with the `Field(max_length=...)` caps above
#: -- this only decides which cap a given action is truncated to.
_PLAN_LIKE_ACTIONS = frozenset({"plan", "revise_plan"})


def _truncate_prose_fields(action: dict[str, object]) -> dict[str, object]:
    """Clip `thought_tr`/`goal_tr` to their field caps before validation.

    Both fields are the model explaining itself, not semantic content the
    action depends on -- unlike a wrong `operation` or a missing `column`,
    a merely long explanation is not a reason to throw away an otherwise
    correct, expensive-to-produce action. Measured live: a valid `compute`
    call was refused outright by `action_invalid` for a 460-character
    `thought_tr`, ending the run. Clipping here is silent on purpose: the
    truncated text still satisfies `Field(max_length=...)`, so validation
    sees only a slightly shorter string, never a rejection.
    """

    thought_cap = _PLAN_THOUGHT_MAX if action.get("action") in _PLAN_LIKE_ACTIONS else _THOUGHT_MAX
    for field_name, cap in (("thought_tr", thought_cap), ("goal_tr", _GOAL_MAX)):
        value = action.get(field_name)
        if isinstance(value, str) and len(value) > cap:
            action[field_name] = value[:cap]
    return action


_REPLY_FIELDS = ("intent", "reply_tr")


def _lift_reply_fields(action: dict[str, object]) -> dict[str, object]:
    """Move a `reply`'s own fields out of a tool-style `arguments` object.

    Measured live against MIA (2026-09-21): asked "neler yapabilirsin?", the
    model wrote `{"action": "reply", "arguments": {"intent": ..., "reply_tr":
    ...}}` -- the envelope every tool action uses -- and the turn was refused.
    This only relocates the model's own two fields; nothing is invented, and
    any other key under `arguments` still fails `extra="forbid"`.
    """

    if action.get("action") != "reply":
        return action
    arguments = action.get("arguments")
    if not isinstance(arguments, dict):
        return action
    lifted = dict(action)
    remaining = dict(arguments)
    for field_name in _REPLY_FIELDS:
        if field_name not in lifted and field_name in remaining:
            lifted[field_name] = remaining.pop(field_name)
    if remaining:
        lifted["arguments"] = remaining
    else:
        lifted.pop("arguments")
    return lifted


def _bind_missing_tool_plan_fields(
    action: dict[str, object],
    *,
    current_plan: AnalysisPlan | None,
    completed_step_ids: tuple[str, ...],
) -> dict[str, object]:
    """Fill redundant tool-envelope fields from one unambiguous plan step.

    ``planned_step_id`` and ``satisfies`` are execution metadata already owned
    by the validated server-side plan.  A small model may omit them while still
    choosing the right tool and arguments.  Rejecting that call throws away a
    verified table before the tool boundary is reached, as happened in the Q1
    live run recorded in ``docs/logs/log.md``.

    Binding is deliberately narrow: the action must name a registered tool and
    there must be exactly one not-yet-completed step for that tool. An
    explicit model value is never overwritten, and an ambiguous plan (more
    than one pending step for the same tool) remains invalid instead of
    choosing a step by order. The resulting action still passes through
    ``ToolAgentAction`` and later through ``validate_plan_step`` unchanged.
    """

    action_name = action.get("action")
    if current_plan is None or action_name not in TOOL_ACTION_NAMES:
        return action

    bound = dict(action)
    completed = set(completed_step_ids)
    step_by_id = {step.id: step for step in current_plan.steps}
    planned_step_id = bound.get("planned_step_id")

    if "planned_step_id" not in bound:
        eligible = [
            step
            for step in current_plan.steps
            if step.tool == action_name and step.id not in completed
        ]
        if len(eligible) == 1:
            planned_step_id = eligible[0].id
            bound["planned_step_id"] = planned_step_id

    if "outputs_for" not in bound and isinstance(planned_step_id, str):
        planned_step = step_by_id.get(planned_step_id)
        if planned_step is not None:
            bound["outputs_for"] = list(planned_step.outputs_for)

    return bound


def parse_agent_action(
    raw: str,
    *,
    current_plan: AnalysisPlan | None = None,
    completed_step_ids: tuple[str, ...] = (),
) -> AgentAction:
    """Parse one planner turn's raw text into a validated `AgentAction`.

    Mirrors `llm/selector.py:parse_selection` field for field: a JSON decode
    failure is reported as repairable (the one-shot format fix may still save
    it); a duplicate key or a schema mismatch is not, because both are
    semantic problems a format-only repair would paper over rather than fix.

    One step is taken before giving up on a decode failure:
    `balance_json_brackets` retries the parse with unmatched brackets dropped,
    which is the single malformation this planner's longest replies (a whole
    `action="plan"` object) were measured to produce. The repaired text is
    validated by exactly the same rules as an untouched one.

    Two envelope shapes are accepted for the same reason `tools/boundary.py`
    already tolerates more than one call shape: MIA (measured live against
    this endpoint) reliably answers with the action object itself --
    `{"thought_tr": ..., "action": "lakehouse", ...}` -- never the
    `{"action": {...}}` wrapper `action_output_schema()` used to describe.
    Both are accepted here; nothing about the discriminator, `Literal` action
    names or `extra="forbid"` loosens for either one.

    When the caller supplies the current plan, missing tool-step metadata may
    be bound by `_bind_missing_tool_plan_fields`.  That is not a schema repair:
    it copies server-owned values only from one unambiguous ready step, after
    which the ordinary action and runtime plan validators still apply.
    """

    try:
        payload = json.loads(raw, object_pairs_hook=_reject_duplicate_keys)
    except json.JSONDecodeError as exc:
        payload = _parse_with_balanced_brackets(raw)
        if payload is None:
            raise AgentActionError(
                "action_invalid", "Agent action is not valid JSON", repairable_format=True
            ) from exc
    except ValueError as exc:
        raise AgentActionError(
            "action_invalid", "Agent action has duplicate JSON keys"
        ) from exc
    try:
        wrapped = payload.get("action") if isinstance(payload, dict) else None
        action = wrapped if isinstance(wrapped, dict) else payload
        if isinstance(action, dict):
            action = _bind_missing_tool_plan_fields(
                action,
                current_plan=current_plan,
                completed_step_ids=completed_step_ids,
            )
            action = _lift_reply_fields(action)
            action = _truncate_prose_fields(action)
        return AgentActionEnvelope.model_validate(action).root
    except ValidationError as exc:
        raise AgentActionError(
            "action_invalid",
            f"Agent action does not match the required schema: {_field_errors_tr(exc)}",
        ) from exc
    except (KeyError, TypeError) as exc:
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


# =============================================================================
# Observation, Claims, Budget, and Conversation State
# =============================================================================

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
    #: Set only for a step whose tool rendered a verified sentence
    #: (`compute`/`anomaly`/`change_detection`/`causality` on success). This is
    #: the only text the final answer may quote.
    verified_answer_tr: str | None = None
    planned_step_id: str | None = None
    outputs_for: tuple[str, ...] = ()
    #: The short ref (`t1`, `t2`, ...) this step's own published table was
    #: registered under, when it published one. `sql`'s `inputs` and a later
    #: `lakehouse`/`compute`/`sql` step's own continuation both name a table
    #: by this ref, never by its long `artifact_id` (P02 section 4.2: "kısa
    #: ref'leri sunucu üretir; model yalnız kendisine gösterilmiş ref'i kullanır").
    table_ref: str | None = None
    #: A server-assigned short document reference (doc1, doc2) for a
    #: document published by web_url. Only this reference may cross from
    #: one document operation to the next; raw URLs and artifact identifiers
    #: do not enter the planner protocol.
    document_ref: str | None = None

    # Step runtime measurements (in milliseconds)
    planned_ms: float = 0.0
    executed_ms: float = 0.0
    verified_ms: float = 0.0
    published_ms: float = 0.0
    total_ms: float = 0.0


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


class VerifiedClaimRef(BaseModel):
    """Reference to a claim verified against a safe artifact version for a deliverable."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    claim_id: str
    deliverable_id: str
    observation_step: int
    artifact_id: str
    artifact_version: int
    evidence_ids: tuple[str, ...]
    answer_tr: str


class DeliverableSummary(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    deliverable_id: str
    kind: str
    description_tr: str
    status: Literal["pending", "verified", "failed", "unavailable"] = "verified"
    artifact_id: str | None = None
    artifact_version: int | None = None


class AgentConversationState(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    conversation_id: str
    revision: int = 0
    active_artifact: ActiveArtifactRef | None = None
    completed_deliverables: tuple[DeliverableSummary, ...] = ()
    last_successful_run_id: str | None = None


class AgentBudget(BaseModel):
    """Hard limits for one agentic run, values spent alongside them.

    The step and wall-clock defaults are sized for the plan-first loop against
    the measured MIA endpoint (~11 tokens/second, `config/settings.py`). One
    planning turn that emits a whole `AnalysisPlan` takes ~90 s on its own, and
    it now spends a step of its own before the first tool call -- so the
    pre-plan defaults (8 steps, 120 s) could not have finished a five-step
    question even with a planner that answered instantly.
    """

    model_config = ConfigDict(extra="forbid")

    #: Defaults below mirror `config/agent/runtime.v1.json` (`agent/runtime.py:
    #: load_agent_budget`). They are adjustable starting limits, not a claim
    #: about model capability (Goal_Uygulama_Plani.md P01 item 9).
    max_agent_steps: int = Field(default=24, ge=1)
    max_planner_turns: int = Field(default=24, ge=1)
    max_tool_calls: int = Field(default=18, ge=1)
    #: Measured live on Q1 (2026-09-20): the run needed exactly two revisions,
    #: both genuine discoveries the plan could not have known in advance
    #: (`pct_change` refused on a rate column, then a `lag1` column the flag's
    #: predicate assumed but the table did not have). `loop.py` refuses a
    #: revision that changes nothing (`plan_unchanged`) without charging it
    #: here, so the cap bounds real re-planning only.
    max_plan_revisions: int = Field(default=4, ge=0)
    max_runtime_seconds: float = Field(default=900.0, gt=0.0)
    max_tool_runtime_seconds: float = Field(default=30.0, gt=0.0)
    max_search_calls: int = Field(default=3, ge=0)
    max_document_fetches: int = Field(default=6, ge=0)
    max_ocr_pages: int = Field(default=5, ge=0)
    #: Consecutive non-`ok` steps (a parse failure counts as one) before the
    #: loop gives up rather than let the model spin. Reset on any `ok` step.
    #: Three, not two: a plan-first run reaches a turn holding a verified table
    #: and a validated plan, and two consecutive slips of the same kind -- a
    #: 27B model forgetting `planned_step_id` right after a revision, measured
    #: live on Q1 -- threw all of that away. The counter still resets on every
    #: productive step, so this bounds a stuck loop, not a working one.
    max_consecutive_unproductive: int = Field(default=3, ge=0)

    agent_steps: int = Field(default=0, ge=0)
    planner_turns: int = Field(default=0, ge=0)
    tool_calls: int = Field(default=0, ge=0)
    plan_revisions: int = Field(default=0, ge=0)
    search_calls: int = Field(default=0, ge=0)
    document_fetches: int = Field(default=0, ge=0)
    ocr_pages: int = Field(default=0, ge=0)
    consecutive_unproductive: int = Field(default=0, ge=0)

    #: Fingerprints of actions already attempted this run; a repeat is refused
    #: without re-executing. Only actions that actually ran are recorded here
    #: -- one rejected purely on `arguments_invalid` never executed, so its
    #: fingerprint must not block a corrected retry of the same call.
    spent_fingerprints: tuple[str, ...] = ()
    #: `step_index` each entry in `spent_fingerprints` was recorded at, same
    #: order, so a repeat's own warning can name the step it repeats.
    spent_fingerprint_steps: dict[str, int] = Field(default_factory=dict)
    started_at: float | None = None
    deadline: float | None = None

    def steps_remaining(self) -> int:
        return max(0, self.max_agent_steps - self.agent_steps)

    def remaining_time(self, now: float | None = None) -> float:
        if self.deadline is None:
            return self.max_runtime_seconds
        import time

        current = now if now is not None else time.monotonic()
        return max(0.0, self.deadline - current)


class AgentResumeState(BaseModel):
    """Server-owned state for replaying one user-approved ingestion step."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    run_id: str
    question_tr: str
    plan: AnalysisPlan
    transcript: tuple[AgentObservation, ...]
    budget: AgentBudget
    completed_step_ids: tuple[str, ...] = ()
    verified_deliverable_ids: tuple[str, ...] = ()
    active_artifact: ActiveArtifactRef | None = None
    published_tables: tuple[ArtifactRef, ...] = ()
    documents: tuple[ArtifactRef, ...] = ()
    claims: tuple[VerifiedClaimRef, ...] = ()
    pending_action: ToolAgentAction
    pending_step_index: int = Field(ge=1)
