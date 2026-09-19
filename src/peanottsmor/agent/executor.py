"""Dispatch one validated `ToolAgentAction` to the real tool it names.

Every branch here calls a function that already exists and is already tested
elsewhere -- `materialise_series`, `run_web_search`, `run_web_url`,
`run_compute`/`run_anomaly`/`run_change_detection`/`run_causality`. Nothing in
this module talks to a library directly; it only decides which existing public
tool a given action maps to, checks the phase guard, and translates the
resulting `ToolResult`/`AnalyticsCall`/`LakehouseCall`/`WebSearchCall`/
`WebUrlCall` into one `AgentObservation` plus whatever the next step should see
as the active table.

Two rules that would otherwise be easy to lose in a longer file:

* A refusal from a tool (`invalid`/`inconclusive`/`error`) becomes an
  observation, never an exception. The planner sees the same envelope a human
  reading `ToolResult` would, and gets a chance to repair on the next turn.
* Only a `compute`/`anomaly`/`change_detection`/`causality`/`lakehouse` call
  that actually publishes a new table version replaces `active`. A `web_url`
  read never does -- it is evidence, not a table, so continuing on it would
  hand the next `compute` a document instead of a series.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass

from pydantic import ValidationError

from ..contracts import (
    ActiveArtifactRef,
    ArtifactRef,
    ExecutionStatus,
    Phase,
    WebSearchArgs,
    WebUrlArgs,
)
from ..evidence.artifacts import LoadedArtifact
from ..orchestration.materialise import materialise_series
from ..orchestration.phases import PhaseViolation, require_action_allowed
from ..tools import (
    LakehouseToolRequest,
    run_anomaly,
    run_causality,
    run_change_detection,
    run_compute,
    run_web_search,
    run_web_url,
)
from ..tools.boundary import invalid_arguments_summary
from .contracts import AgentBudget, AgentObservation, ToolAgentAction
from .runtime import ToolRuntime


@dataclass(frozen=True)
class ActionOutcome:
    observation: AgentObservation
    active: LoadedArtifact | None
    published_table: ArtifactRef | None = None
    document: ArtifactRef | None = None


def _fingerprint(action: ToolAgentAction, active: LoadedArtifact | None) -> str:
    """Identify one attempted call by its action, arguments and input table.

    Mirrors `orchestration/langgraph_adapter.py`'s `spent_fingerprints`: the
    same call on the same table is never worth retrying byte-for-byte, so a
    repeat is refused before it reaches a real tool a second time.

    `active` only enters the fingerprint for the four actions that actually
    read it (`compute`/`anomaly`/`change_detection`/`causality`). `lakehouse`,
    `web_search` and `web_url` do not depend on the active table at all --
    `lakehouse` in particular always builds a fresh one (`parent=None` below)
    -- so keying on it would let a model stuck repeating the exact same
    `lakehouse` call succeed a fresh, wasted table every time, since the
    active table changes under it after each attempt and the fingerprint
    would never repeat.
    """

    payload: dict[str, object] = {"action": action.action, "arguments": action.arguments}
    if action.action not in ("lakehouse", "web_search", "web_url"):
        payload["active"] = (
            None if active is None else f"{active.ref.artifact_id}@v{active.ref.version:04d}"
        )
    encoded = json.dumps(payload, sort_keys=True, ensure_ascii=True, default=str)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _observation(
    action: ToolAgentAction,
    *,
    step_index: int,
    status: ExecutionStatus,
    summary: dict[str, object] | None = None,
    error_code: str | None = None,
    warnings_tr: tuple[str, ...] = (),
    artifact_ids: tuple[str, ...] = (),
    sources: tuple[str, ...] = (),
    verified_answer_tr: str | None = None,
) -> AgentObservation:
    return AgentObservation(
        step_index=step_index,
        action=action.action,
        thought_tr=action.thought_tr,
        goal_tr=action.goal_tr,
        status=status,
        summary=summary or {},
        error_code=error_code,
        warnings_tr=warnings_tr,
        artifact_ids=artifact_ids,
        sources=sources,
        verified_answer_tr=verified_answer_tr,
    )


def _repeated_call_outcome(action: ToolAgentAction, *, step_index: int, active: LoadedArtifact | None) -> ActionOutcome:
    return ActionOutcome(
        observation=_observation(
            action,
            step_index=step_index,
            status=ExecutionStatus.ERROR,
            error_code="execution_failed",
            warnings_tr=(
                "Bu aksiyon aynı argümanlarla aynı tablo üzerinde daha önce "
                "denendi; aynı çağrı tekrar çalıştırılmadı.",
            ),
        ),
        active=active,
    )


def _missing_active_table_outcome(action: ToolAgentAction, *, step_index: int) -> ActionOutcome:
    return ActionOutcome(
        observation=_observation(
            action,
            step_index=step_index,
            status=ExecutionStatus.INVALID,
            error_code="missing_context",
            warnings_tr=("Bu işlem aktif bir tablo gerektiriyor; önce lakehouse ile bir tablo oluşturulmalı.",),
        ),
        active=None,
    )


def _lakehouse_outcome(action: ToolAgentAction, *, step_index: int, runtime: ToolRuntime, run_id: str) -> ActionOutcome:
    try:
        request = LakehouseToolRequest.model_validate(action.arguments)
    except ValidationError as exc:
        return ActionOutcome(
            observation=_observation(
                action, step_index=step_index, status=ExecutionStatus.INVALID,
                error_code="arguments_invalid", summary=invalid_arguments_summary(exc),
                warnings_tr=("lakehouse parametreleri geçerli değil.",),
            ),
            active=None,
        )
    call = materialise_series(
        request=request,
        catalog=runtime.catalog,
        repo_root=runtime.repo_root,
        phase=Phase.RECIPE_EXECUTION,
        run_id=run_id,
        artifact_store=runtime.artifact_store,
        parent=None,  # `lakehouse` always starts a fresh table, never continues one.
    )
    result = call.result
    active = None
    published_table = None
    if result.status is ExecutionStatus.OK and call.artifact is not None:
        active = runtime.artifact_store.load(
            ActiveArtifactRef(artifact_id=call.artifact.artifact_id, version=call.artifact.version)
        )
        published_table = call.artifact.table
    return ActionOutcome(
        observation=_observation(
            action, step_index=step_index, status=result.status,
            summary=result.summary, error_code=result.error_code,
            warnings_tr=tuple(result.warnings_tr), artifact_ids=tuple(result.artifact_ids),
            sources=tuple(result.sources),
        ),
        active=active,
        published_table=published_table,
    )


def _web_search_outcome(action: ToolAgentAction, *, step_index: int, runtime: ToolRuntime, budget: AgentBudget, run_id: str) -> ActionOutcome:
    if budget.search_calls >= budget.max_search_calls:
        return ActionOutcome(
            observation=_observation(
                action, step_index=step_index, status=ExecutionStatus.INVALID,
                error_code="budget_exhausted",
                warnings_tr=("Bu çalıştırmada izin verilen web araması sayısı doldu.",),
            ),
            active=None,
        )
    try:
        args = WebSearchArgs.model_validate(action.arguments)
    except ValidationError as exc:
        return ActionOutcome(
            observation=_observation(
                action, step_index=step_index, status=ExecutionStatus.INVALID,
                error_code="arguments_invalid", summary=invalid_arguments_summary(exc),
                warnings_tr=("web_search parametreleri geçerli değil.",),
            ),
            active=None,
        )
    budget.search_calls += 1
    call = run_web_search(args, backend=runtime.search_backend, store=runtime.candidate_store, run_id=run_id)
    result = call.result
    summary = dict(result.summary)
    if call.candidates:
        # `ToolResult.summary["candidates"]` truncates `candidate_id` to 16
        # characters -- fine for a human reading a digest, but `web_url` needs
        # the exact 64-character id `resolve()` looks up. The next planning
        # turn is this loop's only consumer of this summary, so it gets the
        # id it can actually round-trip.
        summary["candidates"] = [
            {"candidate_id": candidate.candidate_id, "title": candidate.title[:80]}
            for candidate in call.candidates
        ]
    return ActionOutcome(
        observation=_observation(
            action, step_index=step_index, status=result.status,
            summary=summary, error_code=result.error_code,
            warnings_tr=tuple(result.warnings_tr), artifact_ids=tuple(result.artifact_ids),
            sources=tuple(result.sources),
        ),
        active=None,
    )


def _web_url_outcome(action: ToolAgentAction, *, step_index: int, runtime: ToolRuntime, budget: AgentBudget, run_id: str) -> ActionOutcome:
    if budget.document_fetches >= budget.max_document_fetches:
        return ActionOutcome(
            observation=_observation(
                action, step_index=step_index, status=ExecutionStatus.INVALID,
                error_code="budget_exhausted",
                warnings_tr=("Bu çalıştırmada izin verilen belge okuma sayısı doldu.",),
            ),
            active=None,
        )
    try:
        args = WebUrlArgs.model_validate(action.arguments)
    except ValidationError as exc:
        return ActionOutcome(
            observation=_observation(
                action, step_index=step_index, status=ExecutionStatus.INVALID,
                error_code="arguments_invalid", summary=invalid_arguments_summary(exc),
                warnings_tr=("web_url parametreleri geçerli değil.",),
            ),
            active=None,
        )
    budget.document_fetches += 1
    call = run_web_url(
        args,
        fetcher=runtime.fetcher,
        store=runtime.artifact_store,
        run_id=run_id,
        search_backend=runtime.search_backend,
        ocr_engine=runtime.ocr_engine,
    )
    result = call.result
    document = call.artifact.ref if call.artifact is not None else None
    return ActionOutcome(
        observation=_observation(
            action, step_index=step_index, status=result.status,
            summary=result.summary, error_code=result.error_code,
            warnings_tr=tuple(result.warnings_tr), artifact_ids=tuple(result.artifact_ids),
            sources=tuple(result.sources),
        ),
        active=None,
        document=document,
    )


#: The three analytics wrappers plus `compute`, all sharing one call shape:
#: `(arguments, *, registry, repo_root, active, run_id, store) -> AnalyticsCall`.
_ANALYTICS_RUNNERS = {
    "compute": run_compute,
    "anomaly": run_anomaly,
    "change_detection": run_change_detection,
    "causality": run_causality,
}


def _analytics_outcome(
    action: ToolAgentAction, *, step_index: int, active: LoadedArtifact, runtime: ToolRuntime, run_id: str
) -> ActionOutcome:
    runner = _ANALYTICS_RUNNERS[action.action]
    call = runner(
        action.arguments,
        registry=runtime.registry,
        repo_root=runtime.repo_root,
        active=active,
        run_id=run_id,
        store=runtime.artifact_store,
    )
    result = call.result
    new_active = active
    published_table = None
    verified_answer_tr = None
    if result.status is ExecutionStatus.OK and call.answer is not None:
        table = next((ref for ref in call.answer.artifacts if ref.kind == "table"), None)
        if table is not None:
            new_active = runtime.artifact_store.load(
                ActiveArtifactRef(artifact_id=table.artifact_id, version=table.version)
            )
            published_table = table
        verified_answer_tr = call.answer.answer_tr
    return ActionOutcome(
        observation=_observation(
            action, step_index=step_index, status=result.status,
            summary=result.summary, error_code=result.error_code,
            warnings_tr=tuple(result.warnings_tr), artifact_ids=tuple(result.artifact_ids),
            sources=tuple(result.sources), verified_answer_tr=verified_answer_tr,
        ),
        active=new_active,
        published_table=published_table,
    )


def execute_action(
    action: ToolAgentAction,
    *,
    step_index: int,
    active: LoadedArtifact | None,
    runtime: ToolRuntime,
    budget: AgentBudget,
    run_id: str,
) -> ActionOutcome:
    """Run one action for real, or refuse it inside an observation.

    Fingerprint dedup and the phase guard are checked here, before any branch,
    so no individual action forgets either.
    """

    try:
        require_action_allowed(Phase.RECIPE_EXECUTION, action.action)
    except PhaseViolation as exc:
        return ActionOutcome(
            observation=_observation(
                action, step_index=step_index, status=ExecutionStatus.ERROR,
                error_code="execution_failed", warnings_tr=(str(exc),),
            ),
            active=active,
        )

    fingerprint = _fingerprint(action, active)
    if fingerprint in budget.spent_fingerprints:
        return _repeated_call_outcome(action, step_index=step_index, active=active)
    budget.spent_fingerprints = (*budget.spent_fingerprints, fingerprint)

    if action.action == "lakehouse":
        return _lakehouse_outcome(action, step_index=step_index, runtime=runtime, run_id=run_id)
    if action.action == "web_search":
        return _web_search_outcome(action, step_index=step_index, runtime=runtime, budget=budget, run_id=run_id)
    if action.action == "web_url":
        return _web_url_outcome(action, step_index=step_index, runtime=runtime, budget=budget, run_id=run_id)

    # compute / anomaly / change_detection / causality: all require an active table.
    if active is None:
        return _missing_active_table_outcome(action, step_index=step_index)
    return _analytics_outcome(action, step_index=step_index, active=active, runtime=runtime, run_id=run_id)
