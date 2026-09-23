"""The agentic loop: plan first, execute validated steps, and verify completion.

Explicit state machine:
NEEDS_PLAN -> PLAN_READY -> EXECUTING -> REVISION_REQUIRED -> PLAN_READY -> COMPLETION_CHECK -> TERMINAL

No incomplete run returns OK. Incomplete runs finish INCONCLUSIVE with the genuine error code.
All claims and warnings are bound to deliverables and deduplicated.
"""

from __future__ import annotations

import logging
import re
import time
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Literal, get_args
from urllib.parse import urlsplit, urlunsplit

from ..contracts import (
    ActiveArtifactRef,
    AnswerResponse,
    ApprovalRequest,
    ArtifactRef,
    ExecutionStatus,
    UserDecision,
)
from ..evidence.artifacts import LoadedArtifact
from ..tools import CatalogToolRequest, run_catalog
from ..web.artifacts import load_web_document
from .completion import CompletionGate
from .conversation import Persona, load_persona, prefilter_reply, reply_or_fallback
from .narration import AnswerNarrator
from .context import active_metadata
from .deliverables import compute_deliverable_statuses, produced_real_output
from .series_provenance import series_selections
from .contracts import (
    AgentActionError,
    AgentActionName,
    AgentBudget,
    AgentConversationState,
    AgentObservation,
    AgentProgressEvent,
    AgentResumeState,
    AgentTranscript,
    AnalysisPlan,
    AnswerAgentAction,
    ConversationTurn,
    DeliverableSummary,
    MAX_CONVERSATION_TURNS,
    MAX_TURN_STATEMENT_CHARS,
    MAX_TURN_STATEMENTS,
    PlanAgentAction,
    ReplyAgentAction,
    RevisePlanAgentAction,
    StopAgentAction,
    ToolAgentAction,
    VerifiedClaimRef,
)
from .executor import execute_action
from .plan_validation import validate_analysis_plan, validate_plan_step
from .planner import AgentPlanner, PlannerUnavailableError
from .runtime import ToolRuntime

logger = logging.getLogger(__name__)

#: Matches `AgentObservation.action`'s own type (`ObservationActionName` --
#: `AgentActionName` plus `"parse_error"`, see `contracts.py`), so every
#: value that type accepts also forwards cleanly to
#: `AgentProgressEvent.action` (`extra="forbid"`, `Literal`-typed) below.
#: `get_args(AgentActionName)` already flattens the model-facing names;
#: `"parse_error"` is added by hand rather than via
#: `get_args(ObservationActionName)`, which (a `Literal | Literal` union)
#: returns the two `Literal` type objects themselves, not bare strings.
_ACTION_NAMES: frozenset[str] = frozenset(get_args(AgentActionName)) | {"parse_error"}

ProgressCallback = Callable[[AgentProgressEvent], None]

LoopState = Literal[
    "NEEDS_PLAN",
    "PLAN_READY",
    "EXECUTING",
    "REVISION_REQUIRED",
    "COMPLETION_CHECK",
    "COMPLETED",
    "INCONCLUSIVE",
    "ERROR",
]


@dataclass(frozen=True)
class AgentRunResult:
    """`AnswerResponse` the UI already knows how to render, plus the full
    transcript for the trace panel."""

    answer: AnswerResponse
    transcript: AgentTranscript
    pending_approval: ApprovalRequest | None = None
    resume_state: AgentResumeState | None = None


def _detail_tr(observation: AgentObservation) -> str | None:
    if observation.verified_answer_tr:
        return observation.verified_answer_tr
    if observation.warnings_tr:
        return observation.warnings_tr[0]
    return None


def _record(observations: list[AgentObservation], emit: ProgressCallback) -> None:
    """Append the just-finished turn's observation to the transcript, and emit
    both the matching progress event and a terminal log line for it.

    Every branch of the loop that appends to `observations` for a turn that
    is *not* a plan-first `plan`/`stop`/`answer` terminal event (those already
    emit their own) must call this immediately after appending, so a turn
    that only `continue`s -- a rejected plan, a repeated step, a budget cap --
    still reaches the live status block instead of leaving it stuck on
    "Düşünüyor...". Measured live on Q1 (2026-09-20): five of seven turns in
    one run emitted nothing, so the UI showed only the planning label for
    several minutes while real (if unproductive) turns were happening.
    """

    observation = observations[-1]
    logger.info(
        "agent step %s action=%s status=%s error_code=%s planned_ms=%.0f",
        observation.step_index,
        observation.action,
        observation.status.value,
        observation.error_code,
        observation.planned_ms,
    )
    emit(
        AgentProgressEvent(
            step_index=observation.step_index,
            stage="acting",
            action=observation.action if observation.action in _ACTION_NAMES else None,
            thought_tr=observation.thought_tr,
            goal_tr=observation.goal_tr,
            status=observation.status,
            detail_tr=_detail_tr(observation),
        )
    )


def _register_outcome(
    budget: AgentBudget,
    observation: AgentObservation,
    *,
    is_productive: bool | None = None,
) -> bool:
    """Update the unproductive-streak counter; return False when the run must stop."""
    if is_productive is None:
        is_productive = (observation.status is ExecutionStatus.OK)
    if is_productive:
        budget.consecutive_unproductive = 0
        return True
    budget.consecutive_unproductive += 1
    return budget.consecutive_unproductive < budget.max_consecutive_unproductive


#: Tools that transform the active table in place, so their output keeps its lineage.
_ACTIVE_TABLE_TOOLS = frozenset({"compute", "anomaly", "change_detection", "causality"})

_QUESTION_URL = re.compile(r"https?://[^\s<>\"'«»]+", re.IGNORECASE)


def _normalise_url(url: str) -> str:
    parts = urlsplit(url.strip())
    return urlunsplit(
        (parts.scheme.lower(), parts.netloc.lower(), parts.path.rstrip("/"), parts.query, "")
    )


def _https(url: str) -> str:
    """The HTTPS form of a link, as the fetcher requests it."""

    parts = urlsplit(url)
    return urlunsplit(("https", *parts[1:])) if parts.scheme.lower() == "http" else url


#: Words with which a person points at a file they handed over. Deliberately
#: not "tablo" or "veri": those name catalog data just as often.
_UPLOAD_MENTION = re.compile(
    r"yükle|yukle|dosya|pdf|excel|xlsx|csv|görsel|gorsel|resim|belge|ekledi",
    re.IGNORECASE,
)


def question_names_uploads(question_tr: str) -> bool:
    """Does the question refer to the files the person uploaded?

    When it does, those files are the named source of the answer, exactly as
    a URL written in the question is: answering from catalog data instead
    answers a different question, however correct its numbers are.
    """

    return _UPLOAD_MENTION.search(question_tr.casefold()) is not None


def requested_source_urls(question_tr: str) -> tuple[str, ...]:
    """URLs the person named in the question, in order, trailing punctuation removed.

    A named source is part of the request: answering from other data (a
    registered series standing in for the linked spreadsheet, say) answers a
    different question, however correct its numbers are.
    """

    found = (match.rstrip(".,;:!?)]}") for match in _QUESTION_URL.findall(question_tr))
    return tuple(dict.fromkeys(_normalise_url(url) for url in found if url))


def _retroactive_deliverable_error(
    old_plan: AnalysisPlan,
    new_plan: AnalysisPlan,
    verified_deliverable_ids: set[str],
    completed_step_ids: set[str],
) -> str | None:
    """Refuse a revision that would verify an unmet request after the fact.

    Deleting a required deliverable is already refused; these are the two
    quieter ways to reach the same false success. Changing an unverified
    deliverable's `kind` (a requested table becoming mere `evidence`) lowers
    what counts as delivered, and binding it to a step that has already run
    credits output produced for something else. Both were measured live: an
    image-extraction table was re-declared as evidence of the fetch step and
    the run answered OK without the image ever being read.
    """

    old_deliverables = {d.id: d for d in old_plan.deliverables}
    old_bindings = {
        step.id: set(step.outputs_for) for step in old_plan.steps
    }
    for deliverable in new_plan.deliverables:
        previous = old_deliverables.get(deliverable.id)
        if previous is None or deliverable.id in verified_deliverable_ids:
            continue
        if previous.required and deliverable.kind != previous.kind:
            return (
                f"Henüz doğrulanmamış zorunlu teslimin ({deliverable.id!r}) türü "
                f"{previous.kind!r} iken {deliverable.kind!r} yapılamaz; teslimi üreten "
                "adımı çalıştır ya da eksik kaldığını bildir."
            )
    for step in new_plan.steps:
        if step.id not in completed_step_ids:
            continue
        newly_bound = set(step.outputs_for) - old_bindings.get(step.id, set())
        retroactive = sorted(newly_bound - verified_deliverable_ids)
        if retroactive:
            return (
                f"Tamamlanmış adım {step.id!r}, sonradan eklenen teslim(ler)i "
                f"({', '.join(retroactive)}) karşılayamaz; bu teslim için yeni bir adım planla."
            )
    return None


def _parse_failure_observation(
    step_index: int,
    exc: Exception,
    planned_ms: float = 0.0,
) -> AgentObservation:
    """The model's reply never became a valid `AgentAction`.

    Labelled `action="parse_error"`, never `"stop"`: a real `stop` is the
    model's own decision to give up, reported in `AgentObservation` history
    the same way. Mislabelling a parse failure as `stop` let a later
    planning turn read its own unreadable output back as if it had chosen
    to stop -- a different, wrong signal about what happened. The warning
    is Turkish and names the concrete, actionable rule the raw exception
    message (English, `AgentActionError`'s own `str()`) does not: control
    actions carry no `arguments` field.
    """

    error_code = getattr(exc, "error_code", "action_invalid")
    status = (
        ExecutionStatus.ERROR
        if isinstance(exc, PlannerUnavailableError)
        else ExecutionStatus.INVALID
    )
    # `str(exc)` still carries whatever specific detail the raised error
    # constructed -- field names from a pydantic mismatch, or (since Faz
    # 1.2) an already-Turkish, already-actionable sentence naming the open
    # step ids for an ambiguous `planned_step_id`. It is kept as the first
    # warning rather than replaced outright; the general envelope-shape
    # reminder is appended unconditionally as a second, since a model whose
    # reply had no readable shape at all benefits from it even when the
    # specific detail is missing or in English.
    detail = str(exc)
    guidance = (
        "Model çıktısı geçerli, tek bir düz JSON aksiyon nesnesi değildi. "
        "Aksiyonu başka bir nesnenin içine sarmalama; kontrol aksiyonlarında "
        "(plan/revise_plan/answer/stop) arguments alanı yoktur, alanlar "
        "doğrudan aksiyon nesnesinin kökünde bulunur."
    )
    return AgentObservation(
        step_index=step_index,
        action="parse_error",
        thought_tr="(model çıktısı okunabilir bir aksiyona dönüşmedi)",
        goal_tr="(model çıktısı okunabilir bir aksiyona dönüşmedi)",
        status=status,
        error_code=error_code,
        warnings_tr=(detail, guidance) if detail else (guidance,),
        planned_ms=planned_ms,
        total_ms=planned_ms,
    )


def conversation_turn(question_tr: str, result: AgentRunResult) -> ConversationTurn:
    """What a follow-up question may build on from one finished run.

    Statements come from the run's own verified observations, never from the
    (possibly narrated) final text; tables and documents travel by reference.
    """

    statements: list[str] = []
    for observation in result.transcript:
        text = (observation.verified_answer_tr or "").strip()
        if text and text not in statements:
            statements.append(text[:MAX_TURN_STATEMENT_CHARS])
    tables: dict[str, ArtifactRef] = {}
    documents: dict[str, ArtifactRef] = {}
    for artifact in result.answer.artifacts:
        if artifact.kind == "table":
            tables[artifact.artifact_id] = artifact
        elif artifact.kind == "document":
            documents[artifact.artifact_id] = artifact
    return ConversationTurn(
        run_id=result.answer.run_id,
        question_tr=question_tr[:2000],
        status=result.answer.status,
        verified_statements_tr=tuple(statements[-MAX_TURN_STATEMENTS:]),
        tables=tuple(tables.values()),
        documents=tuple(documents.values()),
        sources=tuple(dict.fromkeys(result.answer.sources))[:8],
    )


def advance_conversation_state(
    state: AgentConversationState,
    result: AgentRunResult,
    plan: AnalysisPlan | None = None,
    question_tr: str | None = None,
) -> AgentConversationState:
    """Advance the active table on any run that did not fail verification,
    but only record deliverables as done on a genuine `OK`.

    These are two different claims. `ERROR` means a verification/lineage
    check failed, so nothing this run published is trustworthy and the prior
    table is kept. `INCONCLUSIVE` -- the budget ran out, or a later
    deliverable was never verified -- can still have published a table from
    its earlier, independently verified steps, and `Acilis_Konusmasi.md`
    wants a follow-up question able to keep working on that table
    regardless. Marking every required deliverable "verified" is a stronger
    claim than "a table exists" and stays gated on `OK`, the same status
    `CompletionGate` itself requires before it would say the same thing.
    """

    # A conversational reply ran no plan and published nothing: a "teşekkürler"
    # between two analysis questions must not move the conversation at all.
    if result.answer.status is ExecutionStatus.ERROR or result.answer.conversational:
        return state

    latest_table = next(
        (a for a in reversed(result.answer.artifacts) if a.kind == "table"),
        None,
    )
    active_ref = (
        ActiveArtifactRef(artifact_id=latest_table.artifact_id, version=latest_table.version)
        if latest_table is not None
        else state.active_artifact
    )

    completed: list[DeliverableSummary] = list(state.completed_deliverables)
    if plan and result.answer.status is ExecutionStatus.OK:
        for d in plan.deliverables:
            if d.required and not any(cd.deliverable_id == d.id for cd in completed):
                completed.append(
                    DeliverableSummary(
                        deliverable_id=d.id,
                        kind=d.kind,
                        description_tr=d.description_tr,
                        status="verified",
                        artifact_id=active_ref.artifact_id if active_ref else None,
                        artifact_version=active_ref.version if active_ref else None,
                    )
                )

    turns = state.turns
    if question_tr is not None:
        turns = (*turns, conversation_turn(question_tr, result))[-MAX_CONVERSATION_TURNS:]

    return AgentConversationState(
        conversation_id=state.conversation_id,
        revision=state.revision + 1,
        active_artifact=active_ref,
        completed_deliverables=tuple(completed),
        turns=turns,
        last_successful_run_id=(
            result.answer.run_id
            if result.answer.status is ExecutionStatus.OK
            else state.last_successful_run_id
        ),
    )


def _finish_with_gate(
    gate: CompletionGate,
    run_id: str,
    plan: AnalysisPlan | None,
    action: str,
    observations: list[AgentObservation],
    claims: list[VerifiedClaimRef],
    published_tables: dict[str, ArtifactRef],
    documents: list[ArtifactRef],
    presentations: list[ArtifactRef],
    budget: AgentBudget,
    fallback_error_code: str | None = None,
    reason_code: str | None = None,
) -> AgentRunResult:
    outcome = gate.evaluate(
        run_id=run_id,
        plan=plan,
        action=action,
        observations=observations,
        claims=claims,
        budget=budget,
        fallback_error_code=fallback_error_code,
        reason_code=reason_code,
    )
    sources = tuple(
        dict.fromkeys(source for obs in observations for source in obs.sources)
    )
    return AgentRunResult(
        answer=AnswerResponse(
            run_id=run_id,
            status=outcome.status,
            answer_tr=outcome.answer_tr,
            artifacts=[*published_tables.values(), *documents, *presentations],
            sources=list(sources),
            warnings_tr=list(outcome.warnings_tr),
            error_code=outcome.error_code,
        ),
        transcript=tuple(observations),
    )


def _conversational_result(
    run_id: str,
    answer_tr: str,
    observations: list[AgentObservation],
) -> AgentRunResult:
    """An `OK` run with no plan, no claim and no artifact: the reply itself.

    `OK` because the run did what the message asked for -- a greeting was
    greeted, an identity question answered. `conversational=True` is what
    keeps it from reading as a verified analysis anywhere downstream.
    """

    return AgentRunResult(
        answer=AnswerResponse(
            run_id=run_id,
            status=ExecutionStatus.OK,
            answer_tr=answer_tr,
            conversational=True,
        ),
        transcript=tuple(observations),
    )


def _search_before_no_data(
    action: StopAgentAction,
    *,
    question_tr: str,
    runtime: ToolRuntime,
    step_index: int,
    observations: list[AgentObservation],
    emit: ProgressCallback,
) -> None:
    """Search the catalogue once before a `no_matching_data` stop that never searched.

    Measured live against MIA (2026-09-21): asked for a series the catalogue
    does not hold, the planner stopped on its first turn without a single
    catalog search, so the refusal could only say "bulamadım" -- never where
    it looked, nor what the nearest registered series were. Forcing the model
    to search first would cost two or three more planner turns; this is one
    deterministic tool call over the question's own words, no model involved.

    The observation lands in the transcript like any other step, so
    `search_trail.py` narrates it. A crashed search records nothing: the
    refusal must never claim a look that did not happen.
    """

    if action.reason_code != "no_matching_data":
        return
    if any(
        obs.action == "catalog"
        and obs.summary.get("operation") == "search"
        and obs.status is not ExecutionStatus.INVALID
        for obs in observations
    ):
        return
    query = " ".join(question_tr.split())[:300]
    if len(query) < 3:
        return
    t_start = time.perf_counter()
    result = run_catalog(
        CatalogToolRequest(operation="search", query=query),
        catalog=runtime.load_catalog(),
        repo_root=runtime.repo_root,
        semantic=runtime.semantic_search,
    ).result
    if result.status is ExecutionStatus.ERROR:
        logger.warning("pre-refusal catalog search failed: %s", result.error_code)
        return
    total_ms = (time.perf_counter() - t_start) * 1000.0
    observations.append(
        AgentObservation(
            step_index=step_index,
            action="catalog",
            thought_tr="Veri bulunamadı demeden önce kataloğu soruyla bir kez taradım",
            goal_tr="Durma kararının gerçekten aranmış bir kataloğa dayanması",
            status=result.status,
            summary=result.summary,
            error_code=result.error_code,
            warnings_tr=tuple(result.warnings_tr),
            executed_ms=total_ms,
            total_ms=total_ms,
        )
    )
    _record(observations, emit)


def _waiting_for_ingestion_approval(
    *,
    run_id: str,
    question_tr: str,
    plan: AnalysisPlan,
    observations: list[AgentObservation],
    approval: ApprovalRequest,
    action: ToolAgentAction,
    step_index: int,
    budget: AgentBudget,
    completed_step_ids: set[str],
    closed_step_ids: set[str],
    verified_deliverable_ids: set[str],
    active: LoadedArtifact | None,
    published_tables: dict[str, ArtifactRef],
    documents: list[ArtifactRef],
    presentations: list[ArtifactRef],
    claims: list[VerifiedClaimRef],
    table_refs: dict[str, ActiveArtifactRef],
    next_table_ref_n: int,
    document_refs: dict[str, ArtifactRef],
    next_document_ref_n: int,
    requested_urls: tuple[str, ...],
    requested_document_refs: dict[str, str],
    linked_from_named: dict[str, str],
    named_artifacts: dict[str, set[str]],
    named_extractions: set[str],
    used_urls: set[str],
    catalog_exact_ids: set[str],
    catalog_shown: dict[str, str],
    seeded_documents: bool,
    conversation_context: dict[str, object] | None,
) -> AgentRunResult:
    """Park, rather than finish, a run waiting on an external fetch decision."""

    resume_state = AgentResumeState(
        run_id=run_id,
        question_tr=question_tr,
        plan=plan,
        transcript=tuple(observations),
        budget=budget,
        completed_step_ids=tuple(sorted(completed_step_ids)),
        closed_step_ids=tuple(sorted(closed_step_ids)),
        verified_deliverable_ids=tuple(sorted(verified_deliverable_ids)),
        active_artifact=active.ref if active is not None else None,
        published_tables=tuple(published_tables.values()),
        documents=tuple(documents),
        presentations=tuple(presentations),
        claims=tuple(claims),
        table_refs=table_refs,
        next_table_ref_n=next_table_ref_n,
        document_refs=document_refs,
        next_document_ref_n=next_document_ref_n,
        requested_urls=requested_urls,
        requested_document_refs=requested_document_refs,
        linked_from_named=linked_from_named,
        named_artifacts={key: tuple(sorted(value)) for key, value in named_artifacts.items()},
        named_extractions=tuple(sorted(named_extractions)),
        used_urls=tuple(sorted(used_urls)),
        catalog_exact_ids=tuple(sorted(catalog_exact_ids)),
        catalog_shown=catalog_shown,
        seeded_documents=seeded_documents,
        conversation_context=conversation_context,
        pending_action=action,
        pending_step_index=step_index,
    )
    sources = list(
        dict.fromkeys(source for observation in observations for source in observation.sources)
    )
    return AgentRunResult(
        answer=AnswerResponse(
            run_id=run_id,
            status=ExecutionStatus.WAITING,
            answer_tr=f"{approval.title_tr}\n\n{approval.summary_tr}",
            artifacts=[*published_tables.values(), *documents],
            sources=sources,
            warnings_tr=list(observations[-1].warnings_tr),
            error_code="approval_required",
        ),
        transcript=tuple(observations),
        pending_approval=approval,
        resume_state=resume_state,
    )


#: Read-only calls that may run as a detour under any open step: they look,
#: they never publish a deliverable (`_is_exploratory_detour`).
_EXPLORATORY_DOCUMENT_OPERATIONS = frozenset({"inspect"})


def _is_exploratory_detour(
    action: ToolAgentAction, plan: AnalysisPlan, closed_step_ids: set[str]
) -> bool:
    """A look the plan did not name, taken under a step that is still open."""

    if action.action == "catalog":
        exploratory = True
    elif action.action == "document":
        exploratory = action.arguments.get("operation") in _EXPLORATORY_DOCUMENT_OPERATIONS
    else:
        exploratory = False
    if not exploratory:
        return False
    return any(
        step.id == action.planned_step_id and step.id not in closed_step_ids
        for step in plan.steps
    )


def _track_series_choice(
    action: ToolAgentAction,
    observation: AgentObservation,
    *,
    catalog_exact_ids: set[str],
    catalog_shown: dict[str, str],
) -> AgentObservation:
    """Record catalog candidates, and which of them the model chose itself.

    Returns the observation, with a `model_secimi` entry added to a
    `lakehouse` step's summary when it read a series that was only ever an
    ambiguous candidate. The answer's sentence about the choice comes from
    `series_provenance.py`, which classifies every id the step read.
    """

    if action.action == "catalog" and observation.status in (
        ExecutionStatus.OK,
        ExecutionStatus.INCONCLUSIVE,
    ):
        results = observation.summary.get("results") or []
        rows = [row for row in results if isinstance(row, dict) and row.get("id")]
        if observation.summary.get("verdict") == "exact" and rows:
            catalog_exact_ids.add(str(rows[0]["id"]))
        for phrase in observation.summary.get("sorgular") or []:
            if isinstance(phrase, dict) and phrase.get("verdict") == "exact" and phrase.get("id"):
                catalog_exact_ids.add(str(phrase["id"]))
        for row in rows:
            catalog_shown.setdefault(str(row["id"]), str(row.get("ad") or row["id"]))
        return observation
    if action.action != "lakehouse":
        return observation
    if observation.status is not ExecutionStatus.OK:
        # A refused read still settled which candidate was meant; the stop
        # reason is the refusal, not the search (`search_trail.py`).
        requested = [str(series_id) for series_id in action.arguments.get("series_ids") or ()]
        if not requested:
            return observation
        return observation.model_copy(
            update={"summary": {**observation.summary, "istenen_seriler": requested}}
        )
    chosen = {
        str(series_id): catalog_shown[str(series_id)]
        for series_id in action.arguments.get("series_ids") or ()
        if str(series_id) in catalog_shown and str(series_id) not in catalog_exact_ids
    }
    if not chosen:
        return observation
    return observation.model_copy(
        update={"summary": {**observation.summary, "model_secimi": sorted(chosen)}}
    )


def _resolve_ambiguous_searches(observations: list[AgentObservation]) -> None:
    """An ambiguous search whose candidate the model then read is resolved.

    The search step did its job -- it showed the candidates, one was chosen
    with a reason and read successfully -- so it now carries that choice as
    its evidence (the catalog entry) instead of staying `inconclusive`. The
    verdict stays `ambiguous` in the record; `cozum` says how it was closed.
    """

    latest = observations[-1]
    chosen = latest.summary.get("model_secimi") if latest.action == "lakehouse" else None
    if not chosen:
        return
    from ..tools.catalog import catalog_source

    for index, observation in enumerate(observations[:-1]):
        if observation.action != "catalog" or observation.status is not ExecutionStatus.INCONCLUSIVE:
            continue
        shown = {
            str(row.get("id"))
            for row in observation.summary.get("results") or []
            if isinstance(row, dict)
        }
        picked = sorted(shown & {str(item) for item in chosen})
        if not picked:
            continue
        observations[index] = observation.model_copy(
            update={
                "status": ExecutionStatus.OK,
                "summary": {**observation.summary, "cozum": "gerekceli_secim", "secilen": picked},
                "sources": (*observation.sources, *(catalog_source(item) for item in picked)),
            }
        )


def _with_ref(
    metadata: dict[str, object] | None,
    active: LoadedArtifact | None,
    table_refs: dict[str, ActiveArtifactRef],
) -> dict[str, object] | None:
    """The active table's metadata with the `t` ref a `sql` step can name."""

    if metadata is None or active is None:
        return metadata
    for name, ref in table_refs.items():
        if ref == active.ref:
            return {**metadata, "ref": name}
    return metadata


def _register_prior_turns(
    conversation: AgentConversationState | None,
    *,
    runtime: ToolRuntime,
    assign_table_ref,
    assign_document_ref,
    table_refs: dict[str, ActiveArtifactRef],
) -> dict[str, object] | None:
    """Give earlier turns' tables/documents refs again; describe the turns.

    A table that can no longer be loaded (its session was cleared, a file
    changed) is left out rather than offered: the planner is never shown a
    ref it cannot use.
    """

    if conversation is None or not conversation.turns:
        return None
    turns: list[dict[str, object]] = []
    for number, turn in enumerate(conversation.turns[-MAX_CONVERSATION_TURNS:], start=1):
        tables: list[dict[str, object]] = []
        for ref in turn.tables:
            active_ref = ActiveArtifactRef(artifact_id=ref.artifact_id, version=ref.version)
            if active_ref in table_refs.values():
                continue
            try:
                loaded = runtime.artifact_store.load(active_ref)
            except Exception:  # noqa: BLE001 - a missing old table is simply not offered
                continue
            tables.append(
                {
                    "ref": assign_table_ref(active_ref),
                    "columns": list(loaded.columns)[:24],
                    "row_count": len(loaded.rows),
                }
            )
        documents = [
            {"ref": assign_document_ref(ref), "media_type": ref.media_type}
            for ref in turn.documents
        ]
        turns.append(
            {
                "tur": number,
                "soru": turn.question_tr,
                "durum": turn.status.value,
                "dogrulanmis_ifadeler": list(turn.verified_statements_tr),
                "tablolar": tables,
                "belgeler": documents,
                "kaynaklar": list(turn.sources),
            }
        )
    return {
        "aciklama": (
            "Aynı oturumdaki önceki sorular. Devam sorusundaki 'bu dönemler', "
            "'aynı tablo', 'o seri' gibi göndermeleri buradan çöz. Tablo ve belge "
            "ref'leri bu çalıştırmada doğrudan kullanılabilir (sql inputs, document "
            "input_ref). Buradaki ifadeler önceki doğrulanmış sonuçlardır; yeni "
            "sayı üretmek için yine araç çalıştır."
        ),
        "turlar": turns,
    }


def _uploaded_document_observation(
    runtime: ToolRuntime, ref: ArtifactRef, step_index: int
) -> AgentObservation:
    """What the planner is told about a file the user uploaded before the run."""

    document = load_web_document(runtime.artifact_store, ref)
    parsed = document.parsed
    name = str(document.source.url).rsplit("/", 1)[-1]
    return AgentObservation(
        step_index=step_index,
        action="upload",
        thought_tr="Kullanıcı soruyu sormadan önce bu dosyayı yükledi.",
        goal_tr=f"{name} dosyasını belge olarak hazır tut",
        status=ExecutionStatus.OK,
        summary={
            "kullanici_yukledi": True,
            "dosya_adi": name,
            "media_type": ref.media_type,
            "kind": parsed.kind,
            "table_count": len(parsed.tables),
            "text_chars": len(parsed.text),
            "nasil_kullanilir": (
                "document aracıyla bu belgenin document_ref'i üzerinden inspect "
                "(section=tables|text), extract (tablo yayımlar) veya excerpt yap; "
                "web_url ile yeniden getirme."
            ),
        },
        artifact_ids=(ref.artifact_id,),
        sources=(str(document.source.url),),
    )


def run_agent(
    question_tr: str,
    *,
    planner: AgentPlanner,
    runtime: ToolRuntime,
    budget: AgentBudget | None = None,
    run_id: str | None = None,
    on_progress: ProgressCallback | None = None,
    initial_active_artifact: ActiveArtifactRef | None = None,
    resume: AgentResumeState | None = None,
    approval_decision: UserDecision | None = None,
    narrator: AnswerNarrator | None = None,
    persona: Persona | None = None,
    conversation: AgentConversationState | None = None,
    initial_documents: Sequence[ArtifactRef] = (),
) -> AgentRunResult:
    """Run, or resume, one question through the plan-first agentic loop.

    `conversation` carries the earlier turns of the same session (Goal.md §2
    "Oturum Bağlamı"): their tables and documents get `t`/`doc` refs again so
    a follow-up can reuse them, and their verified statements go to the
    planner so "bu dönemler" can be read from what was already shown.

    ``initial_documents``: document artifacts the user uploaded before asking
    (`tools/upload.py`). Each gets a `docN` ref and one synthetic `upload`
    observation before the first planning turn, so the planner sees them
    exactly as it would see a `web_url` result, and the answer cites them.
    """
    if resume is not None:
        if approval_decision not in (UserDecision.APPROVE, UserDecision.REJECT):
            raise ValueError("Bekleyen ingestion yalnız approve veya reject ile sürdürülebilir")
        run_id = resume.run_id
        question_tr = resume.question_tr
        budget = resume.budget
    else:
        if approval_decision is not None:
            raise ValueError("approval_decision yalnız bekleyen bir run ile kullanılabilir")
        run_id = run_id or f"agent_run_{uuid.uuid4().hex}"
        budget = budget or AgentBudget()

    # Initialise monotonic clock and deadline
    budget.started_at = time.monotonic()
    budget.deadline = budget.started_at + budget.max_runtime_seconds

    gate = CompletionGate(narrator=narrator, question_tr=question_tr)
    observations: list[AgentObservation] = []
    published_tables: dict[str, ArtifactRef] = {}
    documents: list[ArtifactRef] = []
    presentations: list[ArtifactRef] = []
    verified_claims: list[VerifiedClaimRef] = []
    # Steps that ran successfully at least once (what the planner is shown,
    # and what a revision may not re-bind), and the subset closed to further
    # calls because they produced their deliverables. A step bound to no
    # deliverable is exploratory and never closes: paging through a
    # document's links under it must not need a plan revision per page.
    completed_step_ids: set[str] = set()
    closed_step_ids: set[str] = set()
    verified_deliverable_ids: set[str] = set()
    requested_urls = requested_source_urls(question_tr)
    # A named source counts as used only when the answer rests on it: a
    # verified statement derived from its content (quoted passages, or a
    # computation whose inputs trace back to a table extracted from it).
    # Downloading it, or extracting it and then answering from other data,
    # is not use. With no verified statement at all, the extracted table
    # itself is the answer. `named_artifacts` carries that lineage forward.
    requested_document_refs: dict[str, str] = {}
    # A link read off a named page (its "Altın İşlemleri" PDF) leads back to
    # that named source: fetching it continues the same source's lineage.
    linked_from_named: dict[str, str] = {}
    named_artifacts: dict[str, set[str]] = {}
    named_extractions: set[str] = set()
    used_urls: set[str] = set()
    # T04.4 (b): a series the model read that a catalog search showed only as
    # one of several candidates -- never as its `exact` winner -- is the
    # model's own reasoned choice. The answer says so deterministically.
    catalog_exact_ids: set[str] = set()
    catalog_shown: dict[str, str] = {}

    active: LoadedArtifact | None = None
    # Short refs (`t1`, `t2`, ...) every published table gets, so a later
    # `sql` step can name one without ever seeing its real `artifact_id`
    # (Goal_Uygulama_Plani.md P02 section 4.2). The carried-over table from a
    # prior conversation turn already counts as one.
    table_refs: dict[str, ActiveArtifactRef] = {}
    next_table_ref_n = 1
    document_refs: dict[str, ArtifactRef] = {}
    next_document_ref_n = 1

    def _assign_table_ref(ref: ActiveArtifactRef) -> str:
        nonlocal next_table_ref_n
        name = f"t{next_table_ref_n}"
        next_table_ref_n += 1
        table_refs[name] = ref
        return name

    def _assign_document_ref(ref: ArtifactRef) -> str:
        nonlocal next_document_ref_n
        name = f"doc{next_document_ref_n}"
        next_document_ref_n += 1
        document_refs[name] = ref
        return name

    if initial_active_artifact is None and conversation is not None:
        initial_active_artifact = conversation.active_artifact
    conversation_context = _register_prior_turns(
        conversation,
        runtime=runtime,
        assign_table_ref=_assign_table_ref,
        assign_document_ref=_assign_document_ref,
        table_refs=table_refs,
    )

    if initial_active_artifact is not None:
        active = runtime.artifact_store.load(initial_active_artifact)
        if initial_active_artifact not in table_refs.values():
            _assign_table_ref(initial_active_artifact)

    uploads_named = bool(initial_documents) and question_names_uploads(question_tr)
    for uploaded in initial_documents:
        observations.append(_uploaded_document_observation(runtime, uploaded, len(observations) + 1))
        documents.append(uploaded)
        document_ref = _assign_document_ref(uploaded)
        observations[-1] = observations[-1].model_copy(update={"document_ref": document_ref})
        if uploads_named:
            # The upload is a named source: the answer must rest on it, and
            # an `answer` that does not is refused like one ignoring a URL
            # the question spelled out. A CSV's table was extracted at upload
            # time, so that lineage is seeded too.
            upload_url = observations[-1].sources[0]
            requested_urls = (*requested_urls, upload_url)
            requested_document_refs[document_ref] = upload_url
            source_document = active.evidence.get("source_document") if active is not None else None
            if (
                isinstance(source_document, dict)
                and source_document.get("artifact_id") == uploaded.artifact_id
            ):
                named_artifacts.setdefault(active.ref.artifact_id, set()).add(upload_url)
                named_extractions.add(upload_url)
    seeded_documents = bool(initial_documents)

    current_plan: AnalysisPlan | None = None
    state: LoopState = "NEEDS_PLAN"
    step_index = 0
    resume_action: ToolAgentAction | None = None
    reject_resume = False

    if resume is not None:
        observations = list(resume.transcript)
        current_plan = resume.plan
        completed_step_ids = set(resume.completed_step_ids)
        closed_step_ids = set(resume.closed_step_ids)
        verified_deliverable_ids = set(resume.verified_deliverable_ids)
        published_tables = {item.artifact_id: item for item in resume.published_tables}
        documents = list(resume.documents)
        presentations = list(resume.presentations)
        verified_claims = list(resume.claims)
        table_refs = dict(resume.table_refs)
        next_table_ref_n = resume.next_table_ref_n
        document_refs = dict(resume.document_refs)
        next_document_ref_n = resume.next_document_ref_n
        if resume.requested_urls:
            requested_urls = resume.requested_urls
        requested_document_refs = dict(resume.requested_document_refs)
        linked_from_named = dict(resume.linked_from_named)
        named_artifacts = {key: set(value) for key, value in resume.named_artifacts.items()}
        named_extractions = set(resume.named_extractions)
        used_urls = set(resume.used_urls)
        catalog_exact_ids = set(resume.catalog_exact_ids)
        catalog_shown = dict(resume.catalog_shown)
        seeded_documents = resume.seeded_documents
        conversation_context = resume.conversation_context
        active = (
            runtime.artifact_store.load(resume.active_artifact)
            if resume.active_artifact is not None
            else None
        )
        step_index = resume.pending_step_index
        state = "EXECUTING"
        if approval_decision is UserDecision.APPROVE:
            resume_action = resume.pending_action
        else:
            reject_resume = True

    def emit(event: AgentProgressEvent) -> None:
        if on_progress is not None:
            on_progress(event)

    def finish(
        action: str,
        *,
        fallback_error_code: str | None = None,
        reason_code: str | None = None,
    ) -> AgentRunResult:
        # Every terminal path funnels through here so the status block always
        # sees a `stage="done"` event -- `_finish_with_gate` itself has 15
        # call sites and none of them, on their own, closed the UI's
        # `st.status(...)` block. Measured live: a run that ended on the
        # `max_consecutive_unproductive` gate left the block spinning
        # "Düşünüyor..." forever even though the answer had rendered below it.
        result = _finish_with_gate(
            gate, run_id, current_plan, action, observations,
            verified_claims, published_tables, documents, presentations, budget,
            fallback_error_code=fallback_error_code,
            reason_code=reason_code,
        )
        emit(
            AgentProgressEvent(
                step_index=max(step_index, 1),
                stage="done",
                status=result.answer.status,
            )
        )
        return result

    if reject_resume:
        declined = AgentObservation(
            step_index=step_index,
            action="ingest_series",
            thought_tr="Kullanıcı veri edinme işlemini reddetti",
            goal_tr="Yan etki üretmeden çalışmayı durdurmak",
            status=ExecutionStatus.INCONCLUSIVE,
            error_code="user_declined",
            planned_step_id=resume.pending_action.planned_step_id if resume else None,
            outputs_for=resume.pending_action.outputs_for if resume else (),
        )
        observations.append(declined)
        _record(observations, emit)
        return finish("stop", reason_code="user_declined")

    persona = persona or load_persona()

    # A message that is only a greeting, a thanks or a "nasılsın" never reaches
    # the planner: there is nothing to plan, and a whole planner turn over the
    # action menu is the most expensive way to say "rica ederim".
    if resume is None:
        smalltalk = prefilter_reply(question_tr, persona, seed=run_id)
        if smalltalk is not None:
            emit(AgentProgressEvent(step_index=1, stage="done", status=ExecutionStatus.OK))
            return _conversational_result(run_id, smalltalk[1], observations)

    while True:
        approved_external_fetch = False
        if resume_action is not None:
            action = resume_action
            resume_action = None
            approved_external_fetch = True
            planned_ms = 0.0
        else:
            # Check budgets and deadlines
            if budget.agent_steps >= budget.max_agent_steps:
                return finish("budget_exhausted", fallback_error_code="budget_exhausted")
            if budget.remaining_time() <= 0:
                return finish("timeout", fallback_error_code="timeout")
            if budget.planner_turns >= budget.max_planner_turns:
                return finish("budget_exhausted", fallback_error_code="budget_exhausted")

            step_index += 1
            budget.agent_steps += 1
            budget.planner_turns += 1

            emit(AgentProgressEvent(step_index=step_index, stage="planning"))

            t_plan_start = time.perf_counter()
            # Passed only when there is something to pass, so a planner
            # written before sessions existed keeps its signature.
            extra_context: dict[str, object] = (
                {"conversation_context": conversation_context} if conversation_context else {}
            )
            try:
                action = planner.plan(
                    **extra_context,
                    question_tr=question_tr,
                    active_metadata=_with_ref(
                        active_metadata(active, repo_root=runtime.repo_root),
                        active,
                        table_refs,
                    ),
                    observations=tuple(observations),
                    step_index=step_index,
                    # The plan and what is already done are loop state, and every
                    # rule below validates the next action against them. A planner
                    # that cannot see them has to reconstruct its own ids from the
                    # transcript, and `plan_step_mismatch` is what that costs.
                    current_plan=current_plan,
                    completed_step_ids=tuple(sorted(completed_step_ids)),
                    closed_step_ids=tuple(sorted(closed_step_ids)),
                    deliverable_statuses=(
                        compute_deliverable_statuses(current_plan, observations, verified_claims)
                        if current_plan is not None
                        else None
                    ),
                    plan_revisions_left=(
                        max(budget.max_plan_revisions - budget.plan_revisions, 0)
                        if current_plan is not None
                        else None
                    ),
                )
            except (AgentActionError, PlannerUnavailableError) as exc:
                planned_ms = (time.perf_counter() - t_plan_start) * 1000.0
                observation = _parse_failure_observation(step_index, exc, planned_ms=planned_ms)
                observations.append(observation)
                _record(observations, emit)
                if not _register_outcome(budget, observation):
                    return finish(
                        "action_invalid",
                        fallback_error_code=getattr(exc, "error_code", "action_invalid"),
                    )
                continue
            planned_ms = (time.perf_counter() - t_plan_start) * 1000.0

        # Handle State Machine
        if state == "NEEDS_PLAN":
            if isinstance(action, StopAgentAction):
                _search_before_no_data(
                    action,
                    question_tr=question_tr,
                    runtime=runtime,
                    step_index=step_index,
                    observations=observations,
                    emit=emit,
                )
                obs = AgentObservation(
                    step_index=step_index,
                    action="stop",
                    thought_tr=action.thought_tr,
                    goal_tr=action.goal_tr,
                    status=ExecutionStatus.INCONCLUSIVE,
                    error_code=action.reason_code,
                    planned_ms=planned_ms,
                    total_ms=planned_ms,
                )
                observations.append(obs)
                _record(observations, emit)
                return finish("stop", reason_code=action.reason_code)

            if (
                isinstance(action, ReplyAgentAction)
                and action.intent == "off_topic"
                and conversation_context
            ):
                # A follow-up inside an analysis session ("bu dönemlerde
                # piyasalarda ne oldu?") builds on that analysis; calling it
                # off-topic drops it unanswered (measured live, demo turn 3).
                # When classification is uncertain the planned path wins
                # (Goal.md §1), so the model is asked to plan instead.
                obs = AgentObservation(
                    step_index=step_index,
                    action="reply",
                    thought_tr=action.thought_tr,
                    goal_tr=action.goal_tr,
                    status=ExecutionStatus.INVALID,
                    error_code="plan_required",
                    warnings_tr=(
                        "Bu mesaj aynı oturumdaki analizin devam sorusu; kapsam dışı "
                        "sayılmaz. oturum_gecmisi'ni kullanarak plan kur (gerekirse "
                        "web_search ile).",
                    ),
                    planned_ms=planned_ms,
                    total_ms=planned_ms,
                )
                observations.append(obs)
                _record(observations, emit)
                if not _register_outcome(budget, obs):
                    return finish("plan_required", fallback_error_code="plan_required")
                continue

            if isinstance(action, ReplyAgentAction):
                obs = AgentObservation(
                    step_index=step_index,
                    action="reply",
                    thought_tr=action.thought_tr,
                    goal_tr=action.goal_tr,
                    status=ExecutionStatus.OK,
                    summary={"intent": action.intent},
                    planned_ms=planned_ms,
                    total_ms=planned_ms,
                )
                observations.append(obs)
                _record(observations, emit)
                answer_tr = reply_or_fallback(
                    action.reply_tr, action.intent, persona, seed=run_id
                )
                emit(
                    AgentProgressEvent(
                        step_index=step_index, stage="done", status=ExecutionStatus.OK
                    )
                )
                return _conversational_result(run_id, answer_tr, observations)

            if not isinstance(action, PlanAgentAction):
                obs = AgentObservation(
                    step_index=step_index,
                    action=getattr(action, "action", "unknown"),
                    thought_tr=action.thought_tr,
                    goal_tr=action.goal_tr,
                    status=ExecutionStatus.INVALID,
                    error_code="plan_required",
                    warnings_tr=("İlk adım bir plan olmalıdır (action='plan').",),
                    planned_ms=planned_ms,
                    total_ms=planned_ms,
                )
                observations.append(obs)
                _record(observations, emit)
                if not _register_outcome(budget, obs):
                    return finish("action_invalid", fallback_error_code="plan_required")
                continue

            # Validate proposed plan
            is_valid, err_msg = validate_analysis_plan(
                action.plan, has_active_table=(active is not None), has_documents=seeded_documents
            )
            if not is_valid:
                obs = AgentObservation(
                    step_index=step_index,
                    action="plan",
                    thought_tr=action.thought_tr,
                    goal_tr=action.goal_tr,
                    status=ExecutionStatus.INVALID,
                    error_code="plan_invalid",
                    warnings_tr=(err_msg or "Plan doğrulanamadı.",),
                    planned_ms=planned_ms,
                    total_ms=planned_ms,
                )
                observations.append(obs)
                _record(observations, emit)
                if not _register_outcome(budget, obs):
                    return finish("action_invalid", fallback_error_code="plan_invalid")
                continue

            current_plan = action.plan
            state = "PLAN_READY"
            obs = AgentObservation(
                step_index=step_index,
                action="plan",
                thought_tr=action.thought_tr,
                goal_tr=action.goal_tr,
                status=ExecutionStatus.OK,
                summary={
                    "plan_version": current_plan.version,
                    "deliverables_count": len(current_plan.deliverables),
                    "steps_count": len(current_plan.steps),
                },
                planned_ms=planned_ms,
                total_ms=planned_ms,
            )
            observations.append(obs)
            _register_outcome(budget, obs)
            _record(observations, emit)
            continue

        # In PLAN_READY or EXECUTING states
        if isinstance(action, StopAgentAction):
            _search_before_no_data(
                action,
                question_tr=question_tr,
                runtime=runtime,
                step_index=step_index,
                observations=observations,
                emit=emit,
            )
            obs = AgentObservation(
                step_index=step_index,
                action="stop",
                thought_tr=action.thought_tr,
                goal_tr=action.goal_tr,
                status=ExecutionStatus.INCONCLUSIVE,
                error_code=action.reason_code,
                planned_ms=planned_ms,
                total_ms=planned_ms,
            )
            observations.append(obs)
            _record(observations, emit)
            return finish("stop", reason_code=action.reason_code)

        if isinstance(action, ReplyAgentAction):
            # A plan is already running: the question was a data question, and
            # a chat reply now would abandon it without saying why.
            obs = AgentObservation(
                step_index=step_index,
                action="reply",
                thought_tr=action.thought_tr,
                goal_tr=action.goal_tr,
                status=ExecutionStatus.INVALID,
                error_code="action_invalid",
                warnings_tr=(
                    "Plan kurulduktan sonra sohbet cevabı verilemez; planın bir "
                    "adımını çalıştır, answer veya stop seç.",
                ),
                planned_ms=planned_ms,
                total_ms=planned_ms,
            )
            observations.append(obs)
            _record(observations, emit)
            if not _register_outcome(budget, obs):
                return finish("action_invalid", fallback_error_code="action_invalid")
            continue

        if isinstance(action, PlanAgentAction):
            # Measured live (demo follow-up, 2026-09-23): right after its plan
            # was accepted the model sent `plan` again, twice. The generic
            # "unexpected action" warning did not say the plan had landed, so
            # the model repeated itself and the streak ended the run. Name the
            # accepted plan and the next open step instead.
            assert current_plan is not None
            open_steps = [
                f"{step.id} ({step.tool})"
                for step in current_plan.steps
                if step.id not in closed_step_ids
            ]
            unchanged = action.plan == current_plan
            error_code = "plan_unchanged" if unchanged else "action_invalid"
            warning = (
                "Plan zaten kabul edildi; yeniden plan gönderme. "
                + (
                    f"Açık adımlardan birini çalıştır: {', '.join(open_steps)}."
                    if open_steps
                    else "Tüm adımlar kapandı; answer veya stop seç."
                )
                + ("" if unchanged else " Planı değiştirmen gerekiyorsa revise_plan kullan.")
            )
            obs = AgentObservation(
                step_index=step_index,
                action="plan",
                thought_tr=action.thought_tr,
                goal_tr=action.goal_tr,
                status=ExecutionStatus.INVALID,
                error_code=error_code,
                warnings_tr=(warning,),
                planned_ms=planned_ms,
                total_ms=planned_ms,
            )
            observations.append(obs)
            _record(observations, emit)
            if not _register_outcome(budget, obs):
                return finish("action_invalid", fallback_error_code=error_code)
            continue

        if isinstance(action, RevisePlanAgentAction):
            # A revision that changes nothing is not a revision. Measured live
            # on Q1 (2026-09-20): after one accepted revision the model, unable
            # to tell that it had already landed, re-sent the identical plan on
            # every remaining turn until the budget ran out -- four turns, ~5
            # minutes, no step executed. Spending a revision on a no-op would
            # also let the model talk its way out of its own plan without ever
            # running it.
            if current_plan is not None and action.plan == current_plan:
                obs = AgentObservation(
                    step_index=step_index,
                    action="revise_plan",
                    thought_tr=action.thought_tr,
                    goal_tr=action.goal_tr,
                    status=ExecutionStatus.INVALID,
                    error_code="plan_unchanged",
                    warnings_tr=(
                        "Gönderilen plan yürürlükteki planın aynısı; revizyon "
                        "sayılmadı. Planı gerçekten değiştir ya da planın bir "
                        "adımını çalıştır.",
                    ),
                    planned_ms=planned_ms,
                    total_ms=planned_ms,
                )
                observations.append(obs)
                _record(observations, emit)
                if not _register_outcome(budget, obs):
                    return finish("action_invalid", fallback_error_code="plan_unchanged")
                continue

            if budget.plan_revisions >= budget.max_plan_revisions:
                obs = AgentObservation(
                    step_index=step_index,
                    action="revise_plan",
                    thought_tr=action.thought_tr,
                    goal_tr=action.goal_tr,
                    status=ExecutionStatus.INVALID,
                    error_code="budget_exhausted",
                    warnings_tr=("İzin verilen plan revizyonu sayısı aşıldı.",),
                    planned_ms=planned_ms,
                    total_ms=planned_ms,
                )
                observations.append(obs)
                _record(observations, emit)
                if not _register_outcome(budget, obs):
                    return finish("budget_exhausted", fallback_error_code="budget_exhausted")
                continue

            # Validate revised plan
            is_valid, err_msg = validate_analysis_plan(
                action.plan, has_active_table=(active is not None), has_documents=seeded_documents
            )
            # A revision may freely change steps that have not yet run, but it
            # may never make an accepted required deliverable disappear or go
            # optional -- whether or not it was verified yet. Dropping an
            # unverified required deliverable used to slip through here (the
            # old check only protected deliverables already in
            # `verified_deliverable_ids`), which is exactly the "revision
            # deletes the missing item to fake success" failure
            # Goal_Uygulama_Plani.md P01 item 6 rules out.
            if is_valid and current_plan is not None:
                rev_deliv_map = {d.id: d for d in action.plan.deliverables}
                for v_id in verified_deliverable_ids:
                    if v_id not in rev_deliv_map:
                        is_valid = False
                        err_msg = f"Plan revizyonu önceden tamamlanmış {v_id!r} teslimini silemez."
                        break
                if is_valid:
                    old_deliv_map = {d.id: d for d in current_plan.deliverables}
                    for old_id, old_d in old_deliv_map.items():
                        if old_d.required:
                            rev_d = rev_deliv_map.get(old_id)
                            if rev_d is None:
                                is_valid = False
                                err_msg = (
                                    f"Plan revizyonu kabul edilmiş zorunlu teslimi "
                                    f"({old_id!r}) silemez."
                                )
                                break
                            if not rev_d.required:
                                is_valid = False
                                err_msg = (
                                    f"Plan revizyonunda zorunlu teslim ({old_id!r}) "
                                    "isteğe bağlı (required=False) yapılamaz."
                                )
                                break
                if is_valid:
                    err_msg = _retroactive_deliverable_error(
                        current_plan, action.plan, verified_deliverable_ids, completed_step_ids
                    )
                    is_valid = err_msg is None

            if not is_valid:
                obs = AgentObservation(
                    step_index=step_index,
                    action="revise_plan",
                    thought_tr=action.thought_tr,
                    goal_tr=action.goal_tr,
                    status=ExecutionStatus.INVALID,
                    error_code="plan_invalid",
                    warnings_tr=(err_msg or "Revize plan doğrulanamadı.",),
                    planned_ms=planned_ms,
                    total_ms=planned_ms,
                )
                observations.append(obs)
                _record(observations, emit)
                if not _register_outcome(budget, obs):
                    return finish("action_invalid", fallback_error_code="plan_invalid")
                continue

            current_plan = action.plan
            budget.plan_revisions += 1
            state = "PLAN_READY"
            obs = AgentObservation(
                step_index=step_index,
                action="revise_plan",
                thought_tr=action.thought_tr,
                goal_tr=action.goal_tr,
                status=ExecutionStatus.OK,
                summary={
                    "plan_version": current_plan.version,
                    "reason_code": action.reason_code,
                },
                planned_ms=planned_ms,
                total_ms=planned_ms,
            )
            observations.append(obs)
            _register_outcome(budget, obs)
            _record(observations, emit)
            continue

        if isinstance(action, AnswerAgentAction):
            emit(AgentProgressEvent(step_index=step_index, stage="acting", action="answer"))
            # `answer` only ends the run when every required deliverable is
            # actually verified by the same rule `CompletionGate` will judge
            # it by (see `deliverables.py`). Ending unconditionally here, as
            # this used to, let the model declare victory mid-plan and the
            # gate silently turn the run INCONCLUSIVE afterwards -- the loop
            # never got a chance to revise the plan the way Goal.md's
            # plan-execute-observe-replan-answer cycle expects. Now a
            # premature `answer` costs a turn and names what is missing, and
            # the model can revise the plan or run the missing step instead.
            assert current_plan is not None
            statuses = compute_deliverable_statuses(current_plan, observations, verified_claims)
            missing = [
                d
                for d in current_plan.deliverables
                if d.required and statuses.get(d.id) != "verified"
            ]
            satisfied = used_urls if verified_claims else used_urls | named_extractions
            unused_sources = [url for url in requested_urls if url not in satisfied]
            if not missing and not unused_sources:
                # `finish()` itself only emits a `stage="done"` event, which
                # carries no `action` and is invisible as a transcript line
                # (`step_line_tr` needs both `status` and `action`) -- the
                # accepted `answer` turn used to vanish from the step list
                # the same way the refused one used to. This gives it the
                # same visible checkmark line every other successful action
                # gets, the full text still coming only from `answer.answer_tr`.
                obs = AgentObservation(
                    step_index=step_index,
                    action="answer",
                    thought_tr=action.thought_tr,
                    goal_tr=action.goal_tr,
                    status=ExecutionStatus.OK,
                    planned_ms=planned_ms,
                    total_ms=planned_ms,
                )
                observations.append(obs)
                _record(observations, emit)
                return finish("answer")

            if missing:
                error_code = "deliverable_not_verified"
                warning = (
                    f"Şu zorunlu teslimler henüz doğrulanmadı: {', '.join(d.id for d in missing)}. "
                    "Bunları üreten adımları çalıştırın, ya da acceptance "
                    "alanlarını adımların gerçekte ürettiği sütun adlarıyla "
                    "eşleşecek şekilde revize edin."
                )
            elif all(url.startswith("upload://") for url in unused_sources):
                error_code = "requested_source_not_used"
                refs = [ref for ref, url in requested_document_refs.items() if url in unused_sources]
                warning = (
                    "Soru yüklenen dosyaya atıf yapıyor ama cevap o dosyaya dayanmıyor: "
                    f"{', '.join(refs) or ', '.join(unused_sources)}. Dosyayı document aracıyla "
                    "(inspect/extract/excerpt) okuyup cevabı ona dayandırın. Dosya bu veriyi "
                    "içermiyorsa katalog veya web verisiyle cevaplamak yerine stop "
                    "(no_matching_data) ile bunu açıkça bildirin."
                )
            else:
                error_code = "requested_source_not_used"
                warning = (
                    "Soruda verilen kaynağın içeriği henüz sonuca girmedi: "
                    f"{', '.join(unused_sources)}. Kaynağı web_url ile açıp document "
                    "extract ile tablo olarak yayımlayın, sonra istenen sayıyı O tablonun "
                    "table_ref'i üzerinde sql (veya uygun analiz aracı) ile hesaplayın; yalnız "
                    "extract etmek yetmez, katalog serisinden gelen sayı da sayılmaz. Açılamıyor "
                    "veya okunamıyorsa başka veriyle cevaplamak yerine stop ile durumu bildirin."
                )
            obs = AgentObservation(
                step_index=step_index,
                action="answer",
                thought_tr=action.thought_tr,
                goal_tr=action.goal_tr,
                status=ExecutionStatus.INVALID,
                error_code=error_code,
                warnings_tr=(warning,),
                planned_ms=planned_ms,
                total_ms=planned_ms,
            )
            observations.append(obs)
            _record(observations, emit)
            if not _register_outcome(budget, obs):
                return finish("action_invalid", fallback_error_code=error_code)
            continue

        if not isinstance(action, ToolAgentAction):
            obs = AgentObservation(
                step_index=step_index,
                action=getattr(action, "action", "unknown"),
                thought_tr=action.thought_tr,
                goal_tr=action.goal_tr,
                status=ExecutionStatus.INVALID,
                error_code="action_invalid",
                warnings_tr=("Beklenmeyen aksiyon türü.",),
                planned_ms=planned_ms,
                total_ms=planned_ms,
            )
            observations.append(obs)
            _record(observations, emit)
            if not _register_outcome(budget, obs):
                return finish("action_invalid", fallback_error_code="action_invalid")
            continue

        # Step validation against current plan
        assert current_plan is not None
        step_valid, step_err = validate_plan_step(
            action, current_plan, closed_step_ids, verified_deliverable_ids
        )
        detour = False
        if not step_valid and _is_exploratory_detour(action, current_plan, closed_step_ids):
            # A read-only look (document inspect, catalog search) the plan did
            # not spell out -- the links of a landing page before the PDF it
            # points to. It runs under the open step it names, produces no
            # deliverable and closes nothing, so no plan revision is needed
            # for it (measured live: G14 looped on `plan_step_mismatch`).
            detour = True
            step_valid = True
            action = action.model_copy(update={"outputs_for": ()})
        if not step_valid:
            obs = AgentObservation(
                step_index=step_index,
                action=action.action,
                thought_tr=action.thought_tr,
                goal_tr=action.goal_tr,
                status=ExecutionStatus.INVALID,
                error_code="plan_step_mismatch",
                warnings_tr=(step_err or "Adım planla uyuşmuyor.",),
                planned_step_id=action.planned_step_id,
                outputs_for=action.outputs_for,
                planned_ms=planned_ms,
                total_ms=planned_ms,
            )
            observations.append(obs)
            _record(observations, emit)
            if not _register_outcome(budget, obs):
                return finish("plan_step_mismatch", fallback_error_code="plan_step_mismatch")
            continue

        # Step execution
        state = "EXECUTING"
        emit(
            AgentProgressEvent(
                step_index=step_index,
                stage="acting",
                action=action.action,
                thought_tr=action.thought_tr,
                goal_tr=action.goal_tr,
            )
        )

        outcome = execute_action(
            action,
            step_index=step_index,
            active=active,
            runtime=runtime,
            budget=budget,
            run_id=run_id,
            planned_ms=planned_ms,
            table_refs=table_refs,
            document_refs=document_refs,
            approved_external_fetch=approved_external_fetch,
        )
        prior_active_id = active.ref.artifact_id if active is not None else None
        # Only a step that produced a table replaces the working table. A
        # search, a document read or a refused call reports `active=None`
        # because it has no table of its own -- not because the table is
        # gone. Measured live (demo turn 4): "find TÜFE, then add it to the
        # table" lost the table at the search, and every extension after it
        # was refused with "no active table".
        if outcome.active is not None:
            active = outcome.active
        observations.append(
            _track_series_choice(
                action,
                outcome.observation,
                catalog_exact_ids=catalog_exact_ids,
                catalog_shown=catalog_shown,
            )
        )
        _resolve_ambiguous_searches(observations)
        if (
            outcome.observation.status is ExecutionStatus.WAITING
            and outcome.observation.error_code == "approval_required"
            and outcome.approval_request is not None
        ):
            _record(observations, emit)
            emit(
                AgentProgressEvent(
                    step_index=step_index,
                    stage="done",
                    status=ExecutionStatus.WAITING,
                )
            )
            assert current_plan is not None
            return _waiting_for_ingestion_approval(
                run_id=run_id,
                question_tr=question_tr,
                plan=current_plan,
                observations=observations,
                approval=outcome.approval_request,
                action=action,
                step_index=step_index,
                budget=budget,
                completed_step_ids=completed_step_ids,
                closed_step_ids=closed_step_ids,
                verified_deliverable_ids=verified_deliverable_ids,
                active=active,
                published_tables=published_tables,
                documents=documents,
                presentations=presentations,
                claims=verified_claims,
                table_refs=table_refs,
                next_table_ref_n=next_table_ref_n,
                document_refs=document_refs,
                next_document_ref_n=next_document_ref_n,
                requested_urls=requested_urls,
                requested_document_refs=requested_document_refs,
                linked_from_named=linked_from_named,
                named_artifacts=named_artifacts,
                named_extractions=named_extractions,
                used_urls=used_urls,
                catalog_exact_ids=catalog_exact_ids,
                catalog_shown=catalog_shown,
                seeded_documents=seeded_documents,
                conversation_context=conversation_context,
            )

        if (
            outcome.observation.status is ExecutionStatus.OK
            and action.action == "document"
            and action.arguments.get("input_ref") in requested_document_refs
        ):
            named = requested_document_refs[action.arguments["input_ref"]]
            for item in outcome.observation.summary.get("items") or []:
                if isinstance(item, dict) and isinstance(item.get("url"), str):
                    linked_from_named.setdefault(_normalise_url(_https(item["url"])), named)
        if outcome.observation.status is ExecutionStatus.OK:
            if action.action == "document":
                derived_from = (
                    {requested_document_refs[action.arguments["input_ref"]]}
                    if action.arguments.get("input_ref") in requested_document_refs
                    else set()
                )
            elif action.action in ("sql", "correlation", "visualize"):
                inputs = action.arguments.get("inputs") or [action.arguments.get("input_ref")]
                derived_from = {
                    url
                    for ref in inputs
                    if ref in table_refs
                    for url in named_artifacts.get(table_refs[ref].artifact_id, ())
                }
            elif action.action in _ACTIVE_TABLE_TOOLS:
                derived_from = set(named_artifacts.get(prior_active_id or "", ()))
            else:
                derived_from = set()
            if derived_from and outcome.observation.verified_answer_tr:
                used_urls.update(derived_from)
            if derived_from and outcome.published_table is not None:
                named_artifacts.setdefault(outcome.published_table.artifact_id, set()).update(
                    derived_from
                )
                if action.action == "document":
                    named_extractions.update(derived_from)
        assert current_plan is not None
        if outcome.published_table is not None:
            published_tables[outcome.published_table.artifact_id] = outcome.published_table
            new_ref = _assign_table_ref(
                ActiveArtifactRef(
                    artifact_id=outcome.published_table.artifact_id,
                    version=outcome.published_table.version,
                )
            )
            observations[-1] = observations[-1].model_copy(update={"table_ref": new_ref})
        if action.action == "lakehouse" and outcome.observation.status is ExecutionStatus.OK:
            # T04.4: every id the table was built from is classified from
            # this run's own searches and written to the trace.
            selections = series_selections(
                action.arguments,
                observations[:-1],
                lookup_names_tr=lambda ids: {
                    series.series_id: series.name_tr
                    for series in runtime.load_catalog()
                    if series.series_id in ids
                },
            )
            observations[-1] = observations[-1].model_copy(
                update={"series_selections": selections}
            )
        if outcome.document is not None:
            documents.append(outcome.document)
            new_document_ref = _assign_document_ref(outcome.document)
            requested_url = (
                _normalise_url(action.arguments["url"])
                if action.action == "web_url" and isinstance(action.arguments.get("url"), str)
                else None
            )
            if requested_url is None and action.action == "web_url" and outcome.observation.sources:
                # Opened through a search candidate: the page is still the one
                # the question named when its address is (measured live, G14).
                fetched = outcome.observation.sources[0]
                forms = (_normalise_url(fetched), _normalise_url(_https(fetched)))
                requested_url = next((form for form in forms if form in requested_urls), forms[1])
            if requested_url in requested_urls:
                requested_document_refs[new_document_ref] = requested_url
            elif (
                requested_url is not None
                and _normalise_url(_https(requested_url)) in linked_from_named
            ):
                requested_document_refs[new_document_ref] = linked_from_named[
                    _normalise_url(_https(requested_url))
                ]
            observations[-1] = observations[-1].model_copy(
                update={"document_ref": new_document_ref}
            )
        presentations.extend(outcome.artifacts)

        verified_outcome = (
            outcome.observation.status is ExecutionStatus.OK
            or (
                outcome.observation.status is ExecutionStatus.INCONCLUSIVE
                and outcome.observation.verified_answer_tr is not None
            )
        )
        deliverable_kinds = {d.id: d.kind for d in current_plan.deliverables}
        produced_deliverables = [
            deliv_id
            for deliv_id in action.outputs_for
            if produced_real_output(outcome.observation, deliverable_kinds.get(deliv_id, ""))
        ]
        if detour:
            observations[-1] = observations[-1].model_copy(
                update={
                    "planned_step_id": None,
                    "outputs_for": (),
                    "summary": {**observations[-1].summary, "plan_disi_kesif": True},
                }
            )
        if verified_outcome and not detour:
            # A step is complete once it produced what it is bound to. An
            # exploratory call under the same step (document inspect/excerpt,
            # one page of a paged read) leaves it open, so the producing call
            # that follows needs no plan revision.
            completed_step_ids.add(action.planned_step_id)
            if produced_deliverables:
                closed_step_ids.add(action.planned_step_id)
            verified_deliverable_ids.update(produced_deliverables)
            for deliv_id in action.outputs_for:
                if outcome.observation.verified_answer_tr:
                    if outcome.published_table is not None:
                        art_id = outcome.published_table.artifact_id
                        art_ver = outcome.published_table.version
                    elif active is not None:
                        art_id = active.ref.artifact_id
                        art_ver = active.ref.version
                    elif outcome.document is not None:
                        art_id = outcome.document.artifact_id
                        art_ver = outcome.document.version
                    else:
                        art_id = "none"
                        art_ver = 1

                    claim = VerifiedClaimRef(
                        claim_id=f"claim_{deliv_id}_{step_index}",
                        deliverable_id=deliv_id,
                        observation_step=step_index,
                        artifact_id=art_id,
                        artifact_version=art_ver,
                        evidence_ids=tuple(outcome.observation.artifact_ids),
                        answer_tr=outcome.observation.verified_answer_tr,
                    )
                    verified_claims.append(claim)

        _record(observations, emit)

        # A tool step reaches here only after `validate_plan_step` confirmed
        # its `planned_step_id` is in the plan and not in `closed_step_ids`
        # -- so any `OK` outcome here is, by construction, progress on an
        # open planned step. Narrowing "productive" further, as
        # this used to (requiring a newly-verified deliverable or a produced
        # column matching a required `output_column`), had no real target: it
        # excluded every successful step whose deliverable had no
        # `output_column` at all (`table`, `analysis`, `evidence`, `summary`
        # kinds) unless it happened to be the very first step naming that
        # deliverable, and three such steps in a row -- a lakehouse step, a
        # causality step, a change_detection step, none of them a defect --
        # ended the run with `execution_failed`. `_register_outcome`'s own
        # default (`is_productive=None` -> `status is OK`) is exactly this
        # rule, so no override is passed here at all.
        if not _register_outcome(
            budget, outcome.observation, is_productive=verified_outcome
        ):
            return finish(
                "execution_failed",
                fallback_error_code=outcome.observation.error_code or "execution_failed",
            )

        state = "PLAN_READY"
