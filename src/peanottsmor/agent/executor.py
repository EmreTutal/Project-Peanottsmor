"""Dispatch one validated `ToolAgentAction` to the real tool it names.

Features:
- Semantic fingerprint based on action, arguments, column contents and lineage
  (independent of artifact version number).
- Timeout runner with interruptible process worker for CPU-intensive analytics.
- Step timing measurements (planned_ms, executed_ms, verified_ms, published_ms, total_ms).
- Atomic artifact publication in parent process upon verification.
"""

from __future__ import annotations

import hashlib
import json
import multiprocessing as mp
import os
import threading
import time
from dataclasses import dataclass
from typing import Any

import pyarrow as pa
import sqlglot
from pydantic import ValidationError
from sqlglot import expressions as exp

from ..contracts import (
    ActiveArtifactRef,
    ApprovalRequest,
    ArtifactRef,
    DocumentToolRequest,
    ExecutionStatus,
    WebSearchArgs,
    WebUrlArgs,
)
from ..evidence.artifacts import LoadedArtifact, publish_sql_table
from ..tools import (
    CatalogToolRequest,
    CorrelationToolRequest,
    DescribeToolRequest,
    IngestSeriesRequest,
    LakehouseToolRequest,
    SqlToolRequest,
    VisualizeToolRequest,
    run_document,
    run_catalog,
    run_correlation,
    run_describe,
    run_ingest_series,
    run_lakehouse,
    run_sql,
    run_web_search,
    run_web_url,
    run_visualize,
    split_compute_operations,
)
from ..tools.boundary import invalid_arguments_summary
from ..tools._analytics import ToolInvocation
from ..tools.registry import TOOL_REGISTRY
from .contracts import AgentBudget, AgentObservation, ToolAgentAction
from .runtime import ToolRuntime
from .sql_answer import render_sql_answer_tr
from .sql_bridge import (
    UNCERTAIN_INPUTS_KEY,
    TablePreservationError,
    check_table_preserved,
    check_table_subset,
    loaded_artifact_to_arrow,
    uncertain_source_columns,
)


@dataclass(frozen=True)
class ActionOutcome:
    observation: AgentObservation
    active: LoadedArtifact | None
    published_table: ArtifactRef | None = None
    document: ArtifactRef | None = None
    artifacts: tuple[ArtifactRef, ...] = ()
    approval_request: ApprovalRequest | None = None


def _normalise_optional_null_arguments(action: ToolAgentAction) -> ToolAgentAction:
    """Treat JSON ``null`` as omission only for optional, known tool fields.

    Small planners commonly emit a flat object containing every field shown in
    a tool menu and put ``null`` in the fields they do not intend to use. That
    is semantically the same as omitting an optional field, but Pydantic quite
    correctly rejects ``null`` when the field has a non-null default/enum. A
    live run consequently retried the same harmless placeholder three times
    without reaching the operator.

    Required fields and unknown fields are deliberately untouched: ``null``
    cannot repair a missing required value, and dropping an unknown key would
    weaken the tools' ``extra=\"forbid\"`` boundary. Normalising here also means
    deduplication fingerprints the call that will actually be validated.
    """

    fields = TOOL_REGISTRY[action.action].params_model.model_fields
    arguments = dict(action.arguments)
    for name, value in tuple(arguments.items()):
        field = fields.get(name)
        if value is None and field is not None and not field.is_required():
            arguments.pop(name)
    if arguments == action.arguments:
        return action
    return action.model_copy(update={"arguments": arguments})


def _extract_predicate_columns_from_dict(pred_dict: dict[str, Any]) -> list[str]:
    cols: list[str] = []

    def _walk(node: Any) -> None:
        if not isinstance(node, dict):
            return
        kind = node.get("kind")
        if kind == "column":
            name = node.get("name")
            if name and str(name) not in cols:
                cols.append(str(name))
        elif kind == "comparison":
            _walk(node.get("left"))
            _walk(node.get("right"))
        elif kind in ("all", "any"):
            for item in node.get("items", []):
                _walk(item)
        elif kind == "not":
            _walk(node.get("item"))

    _walk(pred_dict)
    return cols


def _extract_action_input_columns(action: ToolAgentAction) -> list[str]:
    cols: list[str] = []
    operations = action.arguments.get("operations") if action.action == "compute" else None
    if isinstance(operations, (list, tuple)):
        for item in operations:
            if isinstance(item, dict):
                single = action.model_copy(update={"arguments": dict(item)})
                cols.extend(c for c in _extract_action_input_columns(single) if c not in cols)
        return cols
    if action.action == "compute":
        op = action.arguments.get("operation")
        if op == "conditional_flag":
            pred = action.arguments.get("predicate")
            if isinstance(pred, dict):
                cols = _extract_predicate_columns_from_dict(pred)
        else:
            c1 = action.arguments.get("column")
            c2 = action.arguments.get("other_column")
            if c1:
                cols.append(str(c1))
            if c2:
                cols.append(str(c2))
    elif action.action in ("anomaly", "change_detection"):
        c = action.arguments.get("column")
        if c:
            cols.append(str(c))
    elif action.action == "causality":
        c1 = action.arguments.get("cause_column")
        c2 = action.arguments.get("effect_column")
        if c1:
            cols.append(str(c1))
        if c2:
            cols.append(str(c2))
    return cols


def _input_columns_hash(action: ToolAgentAction, active: LoadedArtifact | None) -> str:
    if active is None or not active.rows:
        return ""
    cols = _extract_action_input_columns(action)
    if not cols:
        return ""

    rows_data: list[list[object]] = []
    for r in active.rows:
        rows_data.append([r.get(c) for c in cols])
    encoded = json.dumps(rows_data, sort_keys=True, default=str)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _lineage_hash(action: ToolAgentAction, active: LoadedArtifact | None) -> str:
    if active is None or not active.evidence:
        return ""
    semantics = active.evidence.get("runtime_column_semantics", {})
    cols = _extract_action_input_columns(action)
    relevant_semantics = {c: semantics[c] for c in cols if c in semantics} if cols else {}
    # No input column carries lineage (a `lakehouse` call names series, not
    # columns): the same as no active table, or a repeat issued right after
    # the first call built a table would not be recognised as one.
    if not relevant_semantics:
        return ""
    encoded = json.dumps(relevant_semantics, sort_keys=True, default=str)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _fingerprint(action: ToolAgentAction, active: LoadedArtifact | None) -> str:
    """Identify one attempted call by action name, canonical arguments,
    column contents, and lineage (version-independent)."""
    action = _normalise_optional_null_arguments(action)
    action_name = action.action
    canonical_args = json.dumps(action.arguments, sort_keys=True, ensure_ascii=True, default=str)
    col_hash = _input_columns_hash(action, active)
    lin_hash = _lineage_hash(action, active)
    raw = f"{action_name}|{canonical_args}|{col_hash}|{lin_hash}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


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
    planned_ms: float = 0.0,
    executed_ms: float = 0.0,
    verified_ms: float = 0.0,
    published_ms: float = 0.0,
    total_ms: float = 0.0,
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
        planned_step_id=action.planned_step_id,
        outputs_for=action.outputs_for,
        planned_ms=planned_ms,
        executed_ms=executed_ms,
        verified_ms=verified_ms,
        published_ms=published_ms,
        total_ms=total_ms,
    )


def _repeated_call_outcome(
    action: ToolAgentAction,
    *,
    step_index: int,
    active: LoadedArtifact | None,
    repeat_of_step: int | None = None,
    planned_ms: float = 0.0,
) -> ActionOutcome:
    origin = (
        f"{repeat_of_step}. adımda" if repeat_of_step is not None else "önceden"
    )
    return ActionOutcome(
        observation=_observation(
            action,
            step_index=step_index,
            status=ExecutionStatus.ERROR,
            error_code="execution_failed",
            summary=(
                {"repeat_of_step": repeat_of_step} if repeat_of_step is not None else {}
            ),
            warnings_tr=(
                f"Bu aksiyon aynı argümanlarla aynı tablo üzerinde {origin} zaten "
                "denendi ve çalıştı; aynı çağrı tekrar çalıştırılmadı. Farklı "
                "argümanlarla devam et ya da planın başka bir adımını çalıştır.",
            ),
            planned_ms=planned_ms,
        ),
        active=active,
    )


def _missing_active_table_outcome(
    action: ToolAgentAction,
    *,
    step_index: int,
    planned_ms: float = 0.0,
) -> ActionOutcome:
    return ActionOutcome(
        observation=_observation(
            action,
            step_index=step_index,
            status=ExecutionStatus.INVALID,
            error_code="missing_context",
            warnings_tr=(
                "Bu işlem aktif bir tablo gerektiriyor; önce lakehouse ile bir tablo oluşturulmalı.",
            ),
            planned_ms=planned_ms,
        ),
        active=None,
    )


def _lakehouse_outcome(
    action: ToolAgentAction,
    *,
    step_index: int,
    runtime: ToolRuntime,
    run_id: str,
    active: LoadedArtifact | None = None,
    planned_ms: float = 0.0,
) -> ActionOutcome:
    t_start = time.perf_counter()
    try:
        request = LakehouseToolRequest.model_validate(action.arguments)
    except ValidationError as exc:
        total_ms = (time.perf_counter() - t_start) * 1000.0
        return ActionOutcome(
            observation=_observation(
                action,
                step_index=step_index,
                status=ExecutionStatus.INVALID,
                error_code="arguments_invalid",
                summary=invalid_arguments_summary(exc),
                warnings_tr=("lakehouse parametreleri geçerli değil.",),
                planned_ms=planned_ms,
                total_ms=total_ms,
            ),
            active=None,
        )

    t_exec_start = time.perf_counter()
    call = run_lakehouse(
        request=request,
        catalog=runtime.load_catalog(),
        repo_root=runtime.repo_root,
        run_id=run_id,
        store=runtime.artifact_store,
        # Only an extension continues the active table; a plain lakehouse call
        # starts a new one, exactly as before.
        parent=active.ref if request.extend_active and active is not None else None,
    )
    result = call.result
    executed_ms = (time.perf_counter() - t_exec_start) * 1000.0

    active = None
    published_table = None
    if result.status is ExecutionStatus.OK and call.artifact is not None:
        active = runtime.artifact_store.load(
            ActiveArtifactRef(artifact_id=call.artifact.artifact_id, version=call.artifact.version)
        )
        published_table = call.artifact.table

    total_ms = (time.perf_counter() - t_start) * 1000.0
    return ActionOutcome(
        observation=_observation(
            action,
            step_index=step_index,
            status=result.status,
            summary=result.summary,
            error_code=result.error_code,
            warnings_tr=tuple(result.warnings_tr),
            artifact_ids=tuple(result.artifact_ids),
            sources=tuple(result.sources),
            planned_ms=planned_ms,
            executed_ms=executed_ms,
            published_ms=0.0,
            total_ms=total_ms,
        ),
        active=active,
        published_table=published_table,
    )


def _web_search_outcome(
    action: ToolAgentAction,
    *,
    step_index: int,
    runtime: ToolRuntime,
    budget: AgentBudget,
    run_id: str,
    planned_ms: float = 0.0,
) -> ActionOutcome:
    t_start = time.perf_counter()
    if budget.search_calls >= budget.max_search_calls:
        total_ms = (time.perf_counter() - t_start) * 1000.0
        return ActionOutcome(
            observation=_observation(
                action,
                step_index=step_index,
                status=ExecutionStatus.INVALID,
                error_code="budget_exhausted",
                warnings_tr=("Bu çalıştırmada izin verilen web araması sayısı doldu.",),
                planned_ms=planned_ms,
                total_ms=total_ms,
            ),
            active=None,
        )
    try:
        args = WebSearchArgs.model_validate(action.arguments)
    except ValidationError as exc:
        total_ms = (time.perf_counter() - t_start) * 1000.0
        return ActionOutcome(
            observation=_observation(
                action,
                step_index=step_index,
                status=ExecutionStatus.INVALID,
                error_code="arguments_invalid",
                summary=invalid_arguments_summary(exc),
                warnings_tr=("web_search parametreleri geçerli değil.",),
                planned_ms=planned_ms,
                total_ms=total_ms,
            ),
            active=None,
        )
    budget.search_calls += 1
    t_exec_start = time.perf_counter()
    call = run_web_search(
        args,
        backend=runtime.search_backend,
        store=runtime.candidate_store,
        run_id=run_id,
    )
    result = call.result
    executed_ms = (time.perf_counter() - t_exec_start) * 1000.0

    summary = dict(result.summary)
    if call.candidates:
        summary["candidates"] = [
            {"candidate_id": candidate.candidate_id, "title": candidate.title[:80]}
            for candidate in call.candidates
        ]
    total_ms = (time.perf_counter() - t_start) * 1000.0
    return ActionOutcome(
        observation=_observation(
            action,
            step_index=step_index,
            status=result.status,
            summary=summary,
            error_code=result.error_code,
            warnings_tr=tuple(result.warnings_tr),
            artifact_ids=tuple(result.artifact_ids),
            sources=tuple(result.sources),
            planned_ms=planned_ms,
            executed_ms=executed_ms,
            total_ms=total_ms,
        ),
        active=None,
    )


def _web_url_outcome(
    action: ToolAgentAction,
    *,
    step_index: int,
    runtime: ToolRuntime,
    budget: AgentBudget,
    run_id: str,
    planned_ms: float = 0.0,
) -> ActionOutcome:
    t_start = time.perf_counter()
    if budget.document_fetches >= budget.max_document_fetches:
        total_ms = (time.perf_counter() - t_start) * 1000.0
        return ActionOutcome(
            observation=_observation(
                action,
                step_index=step_index,
                status=ExecutionStatus.INVALID,
                error_code="budget_exhausted",
                warnings_tr=("Bu çalıştırmada izin verilen belge okuma sayısı doldu.",),
                planned_ms=planned_ms,
                total_ms=total_ms,
            ),
            active=None,
        )
    try:
        args = WebUrlArgs.model_validate(action.arguments)
    except ValidationError as exc:
        total_ms = (time.perf_counter() - t_start) * 1000.0
        return ActionOutcome(
            observation=_observation(
                action,
                step_index=step_index,
                status=ExecutionStatus.INVALID,
                error_code="arguments_invalid",
                summary=invalid_arguments_summary(exc),
                warnings_tr=("web_url parametreleri geçerli değil.",),
                planned_ms=planned_ms,
                total_ms=total_ms,
            ),
            active=None,
        )
    budget.document_fetches += 1
    t_exec_start = time.perf_counter()
    call = run_web_url(
        args,
        fetcher=runtime.fetcher,
        store=runtime.artifact_store,
        run_id=run_id,
        search_backend=runtime.search_backend,
        ocr_engine=runtime.ocr_engine,
    )
    result = call.result
    executed_ms = (time.perf_counter() - t_exec_start) * 1000.0
    document = call.artifact.ref if call.artifact is not None else None
    total_ms = (time.perf_counter() - t_start) * 1000.0
    return ActionOutcome(
        observation=_observation(
            action,
            step_index=step_index,
            status=result.status,
            summary=result.summary,
            error_code=result.error_code,
            warnings_tr=tuple(result.warnings_tr),
            artifact_ids=tuple(result.artifact_ids),
            sources=tuple(result.sources),
            planned_ms=planned_ms,
            executed_ms=executed_ms,
            total_ms=total_ms,
        ),
        active=None,
        document=document,
    )


def _catalog_outcome(
    action: ToolAgentAction,
    *,
    step_index: int,
    runtime: ToolRuntime,
    planned_ms: float = 0.0,
) -> ActionOutcome:
    t_start = time.perf_counter()
    try:
        request = CatalogToolRequest.model_validate(action.arguments)
    except ValidationError as exc:
        total_ms = (time.perf_counter() - t_start) * 1000.0
        return ActionOutcome(
            observation=_observation(
                action,
                step_index=step_index,
                status=ExecutionStatus.INVALID,
                error_code="arguments_invalid",
                summary=invalid_arguments_summary(exc),
                warnings_tr=("catalog parametreleri geçerli değil.",),
                planned_ms=planned_ms,
                total_ms=total_ms,
            ),
            active=None,
        )

    t_exec_start = time.perf_counter()
    call = run_catalog(
        request,
        catalog=runtime.load_catalog(),
        repo_root=runtime.repo_root,
        semantic=runtime.semantic_search,
    )
    result = call.result
    executed_ms = (time.perf_counter() - t_exec_start) * 1000.0
    total_ms = (time.perf_counter() - t_start) * 1000.0
    return ActionOutcome(
        observation=_observation(
            action,
            step_index=step_index,
            status=result.status,
            summary=result.summary,
            error_code=result.error_code,
            warnings_tr=tuple(result.warnings_tr),
            # The catalog entries a resolved search bound to: its evidence.
            sources=tuple(result.sources),
            planned_ms=planned_ms,
            executed_ms=executed_ms,
            total_ms=total_ms,
        ),
        active=None,
    )


def _ingest_series_outcome(
    action: ToolAgentAction,
    *,
    step_index: int,
    active: LoadedArtifact | None,
    runtime: ToolRuntime,
    budget: AgentBudget,
    approved_external_fetch: bool,
    planned_ms: float = 0.0,
) -> ActionOutcome:
    """Run the governed ingestion action without letting model JSON approve it."""

    t_start = time.perf_counter()
    try:
        request = IngestSeriesRequest.model_validate(action.arguments)
    except ValidationError as exc:
        total_ms = (time.perf_counter() - t_start) * 1000.0
        return ActionOutcome(
            observation=_observation(
                action,
                step_index=step_index,
                status=ExecutionStatus.INVALID,
                error_code="arguments_invalid",
                summary=invalid_arguments_summary(exc),
                warnings_tr=("ingest_series parametreleri geçerli değil.",),
                planned_ms=planned_ms,
                total_ms=total_ms,
            ),
            active=active,
        )

    if approved_external_fetch:
        if budget.document_fetches >= budget.max_document_fetches:
            total_ms = (time.perf_counter() - t_start) * 1000.0
            return ActionOutcome(
                observation=_observation(
                    action,
                    step_index=step_index,
                    status=ExecutionStatus.INVALID,
                    error_code="budget_exhausted",
                    warnings_tr=("Bu çalıştırmada izin verilen belge edinme sayısı doldu.",),
                    planned_ms=planned_ms,
                    total_ms=total_ms,
                ),
                active=active,
            )
        budget.document_fetches += 1

    t_exec_start = time.perf_counter()
    call = run_ingest_series(
        request,
        repo_root=runtime.repo_root,
        fetcher=runtime.fetcher,
        approved=approved_external_fetch,
        ocr_engine=runtime.ocr_engine,
    )
    executed_ms = (time.perf_counter() - t_exec_start) * 1000.0
    total_ms = (time.perf_counter() - t_start) * 1000.0
    return ActionOutcome(
        observation=_observation(
            action,
            step_index=step_index,
            status=call.result.status,
            summary=call.result.summary,
            error_code=call.result.error_code,
            warnings_tr=tuple(call.result.warnings_tr),
            artifact_ids=tuple(call.result.artifact_ids),
            sources=tuple(call.result.sources),
            planned_ms=planned_ms,
            executed_ms=executed_ms,
            total_ms=total_ms,
        ),
        active=active,
        approval_request=call.approval_request,
    )


def _document_outcome(
    action: ToolAgentAction,
    *,
    step_index: int,
    active: LoadedArtifact | None,
    runtime: ToolRuntime,
    run_id: str,
    document_refs: dict[str, ArtifactRef],
    planned_ms: float = 0.0,
) -> ActionOutcome:
    t_start = time.perf_counter()
    try:
        request = DocumentToolRequest.model_validate(action.arguments)
    except ValidationError as exc:
        total_ms = (time.perf_counter() - t_start) * 1000.0
        return ActionOutcome(
            observation=_observation(
                action, step_index=step_index, status=ExecutionStatus.INVALID,
                error_code="arguments_invalid", summary=invalid_arguments_summary(exc),
                warnings_tr=("document parametreleri geçerli değil.",),
                planned_ms=planned_ms, total_ms=total_ms,
            ),
            active=active,
        )
    document_ref = document_refs.get(request.input_ref)
    if document_ref is None:
        total_ms = (time.perf_counter() - t_start) * 1000.0
        return ActionOutcome(
            observation=_observation(
                action, step_index=step_index, status=ExecutionStatus.INVALID,
                error_code="unknown_document_ref",
                warnings_tr=("Belge ref'i önceki bir web_url gözleminden gelmelidir.",),
                planned_ms=planned_ms, total_ms=total_ms,
            ),
            active=active,
        )
    t_exec_start = time.perf_counter()
    call = run_document(
        request,
        document_ref=document_ref,
        store=runtime.artifact_store,
        run_id=run_id,
        model_extractor=runtime.document_extractor,
    )
    result = call.result
    executed_ms = (time.perf_counter() - t_exec_start) * 1000.0
    new_active = active
    published_table = call.table
    if result.status is ExecutionStatus.OK and published_table is not None:
        new_active = runtime.artifact_store.load(
            ActiveArtifactRef(artifact_id=published_table.artifact_id, version=published_table.version)
        )
    verified_answer_tr = (
        _render_excerpt_tr(result.summary, tuple(result.sources))
        if request.operation == "excerpt" and result.status is ExecutionStatus.OK
        else None
    )
    total_ms = (time.perf_counter() - t_start) * 1000.0
    return ActionOutcome(
        observation=_observation(
            action, step_index=step_index, status=result.status, summary=result.summary,
            error_code=result.error_code, warnings_tr=tuple(result.warnings_tr),
            artifact_ids=tuple(result.artifact_ids), sources=tuple(result.sources),
            verified_answer_tr=verified_answer_tr,
            planned_ms=planned_ms, executed_ms=executed_ms, total_ms=total_ms,
        ),
        active=new_active,
        published_table=published_table,
    )


def _render_excerpt_tr(summary: dict[str, object], sources: tuple[str, ...]) -> str | None:
    """Verbatim source passages, attributed, as the step's verified statement.

    A qualitative sourced answer is exactly this: text that is literally in a
    hash-bound document, with where it came from. Nothing is paraphrased or
    inferred, so it is as verifiable as a SQL result is for a number.
    """

    passages = summary.get("passages")
    if not isinstance(passages, list) or not passages or not sources:
        return None
    lines = [f"Kaynak: {sources[0]}"]
    used = len(lines[0])
    for passage in passages:
        if not isinstance(passage, dict) or not str(passage.get("text") or "").strip():
            continue
        line = f"«{str(passage['text']).strip()}» ({passage.get('locator')})"
        if used + len(line) > MAX_EXCERPT_ANSWER_CHARS and len(lines) > 1:
            break
        lines.append(line)
        used += len(line)
    return "\n".join(lines) if len(lines) > 1 else None


def _correlation_outcome(
    action: ToolAgentAction,
    *,
    step_index: int,
    active: LoadedArtifact | None,
    runtime: ToolRuntime,
    table_refs: dict[str, ActiveArtifactRef],
    planned_ms: float = 0.0,
) -> ActionOutcome:
    t_start = time.perf_counter()
    try:
        request = CorrelationToolRequest.model_validate(action.arguments)
    except ValidationError as exc:
        total_ms = (time.perf_counter() - t_start) * 1000.0
        return ActionOutcome(
            observation=_observation(
                action, step_index=step_index, status=ExecutionStatus.INVALID,
                error_code="arguments_invalid", summary=invalid_arguments_summary(exc),
                warnings_tr=("correlation parametreleri geçerli değil.",),
                planned_ms=planned_ms, total_ms=total_ms,
            ),
            active=active,
        )
    ref = table_refs.get(request.input_ref)
    if ref is None:
        total_ms = (time.perf_counter() - t_start) * 1000.0
        return ActionOutcome(
            observation=_observation(
                action, step_index=step_index, status=ExecutionStatus.INVALID,
                error_code="unknown_table_ref",
                warnings_tr=("Korelasyon yalnız önceki gözlemde gösterilen tabloyu kullanabilir.",),
                planned_ms=planned_ms, total_ms=total_ms,
            ),
            active=active,
        )
    try:
        table = runtime.artifact_store.load(ref)
    except Exception as exc:
        total_ms = (time.perf_counter() - t_start) * 1000.0
        return ActionOutcome(
            observation=_observation(
                action, step_index=step_index, status=ExecutionStatus.ERROR,
                error_code="execution_failed", warnings_tr=(str(exc),),
                planned_ms=planned_ms, total_ms=total_ms,
            ),
            active=active,
        )
    t_exec_start = time.perf_counter()
    call = run_correlation(action.arguments, active=table)
    result = call.result
    executed_ms = (time.perf_counter() - t_exec_start) * 1000.0
    total_ms = (time.perf_counter() - t_start) * 1000.0
    return ActionOutcome(
        observation=_observation(
            action, step_index=step_index, status=result.status, summary=result.summary,
            error_code=result.error_code, warnings_tr=tuple(result.warnings_tr),
            sources=tuple(result.sources), verified_answer_tr=call.answer_tr,
            planned_ms=planned_ms, executed_ms=executed_ms, total_ms=total_ms,
        ),
        active=active,
    )


def _visualize_outcome(
    action: ToolAgentAction,
    *,
    step_index: int,
    active: LoadedArtifact | None,
    runtime: ToolRuntime,
    run_id: str,
    table_refs: dict[str, ActiveArtifactRef],
    planned_ms: float = 0.0,
) -> ActionOutcome:
    t_start = time.perf_counter()
    try:
        request = VisualizeToolRequest.model_validate(action.arguments)
    except ValidationError as exc:
        total_ms = (time.perf_counter() - t_start) * 1000.0
        return ActionOutcome(
            observation=_observation(
                action, step_index=step_index, status=ExecutionStatus.INVALID,
                error_code="arguments_invalid", summary=invalid_arguments_summary(exc),
                warnings_tr=("visualize parametreleri geçerli değil.",),
                planned_ms=planned_ms, total_ms=total_ms,
            ),
            active=active,
        )
    ref = table_refs.get(request.input_ref)
    if ref is None:
        total_ms = (time.perf_counter() - t_start) * 1000.0
        return ActionOutcome(
            observation=_observation(
                action, step_index=step_index, status=ExecutionStatus.INVALID,
                error_code="unknown_table_ref",
                warnings_tr=("Grafik yalnız önceki gözlemde gösterilen tabloyu kullanabilir.",),
                planned_ms=planned_ms, total_ms=total_ms,
            ),
            active=active,
        )
    try:
        table = runtime.artifact_store.load(ref)
    except Exception as exc:
        total_ms = (time.perf_counter() - t_start) * 1000.0
        return ActionOutcome(
            observation=_observation(
                action, step_index=step_index, status=ExecutionStatus.ERROR,
                error_code="execution_failed", warnings_tr=(str(exc),),
                planned_ms=planned_ms, total_ms=total_ms,
            ),
            active=active,
        )
    t_exec_start = time.perf_counter()
    call = run_visualize(
        action.arguments,
        active=table,
        store=runtime.artifact_store,
        run_id=run_id,
        repo_root=runtime.repo_root,
    )
    result = call.result
    executed_ms = (time.perf_counter() - t_exec_start) * 1000.0
    artifacts = tuple(
        item for item in (call.chart, call.spec, call.report) if item is not None
    )
    total_ms = (time.perf_counter() - t_start) * 1000.0
    return ActionOutcome(
        observation=_observation(
            action, step_index=step_index, status=result.status, summary=result.summary,
            error_code=result.error_code, warnings_tr=tuple(result.warnings_tr),
            artifact_ids=tuple(result.artifact_ids), sources=tuple(result.sources),
            planned_ms=planned_ms, executed_ms=executed_ms, total_ms=total_ms,
        ),
        active=active,
        artifacts=artifacts,
    )


#: Rows of a multi-row SQL summary rendered into the answer.
MAX_SQL_ANSWER_ROWS = 24

#: Upper bound on the quoted text one `excerpt` step contributes to an answer.
MAX_EXCERPT_ANSWER_CHARS = 2400


def _value_tr(value: object) -> str:
    """A SQL value as Turkish text: thousands with '.', decimals with ',' (2)."""

    if isinstance(value, bool) or value is None:
        return str(value)
    if isinstance(value, int):
        return f"{value:,}".replace(",", ".")
    if isinstance(value, float):
        if value != value:  # NaN
            return str(value)
        text = f"{value:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")
        return text[:-3] if text.endswith(",00") else text
    return str(value)


def _render_sql_summary_tr(execution) -> str:
    """A deterministic Turkish sentence for a one-off SQL summary/count.

    Not a second verification of the query's arithmetic -- SQL's own
    execution is the computation (`verification/sql.py` recomputes nothing)
    -- only a faithful statement of what it returned, so a `summary`
    deliverable has a real claim to quote instead of a bare row count with
    no values in it.
    """

    if execution.row_count == 0:
        return "Sorgu hiç satır döndürmedi."

    def render(row: dict[str, object]) -> str:
        # A person reads "max value 22.877.011,45", not "max_value=22877011.45407";
        # the exact value stays in the published table.
        return "; ".join(
            f"{col.replace('_', ' ')} {_value_tr(row.get(col))}" for col in execution.columns
        )

    if execution.row_count == 1:
        return f"Sorgu sonucu: {render(execution.rows[0])}."
    # Every row up to a bound: a multi-row result (a month-by-month change,
    # a side-by-side comparison) *is* the answer, and showing only its first
    # row hid it from the person asking.
    shown = execution.rows[:MAX_SQL_ANSWER_ROWS]
    lines = [f"Sorgu {execution.row_count} satır döndürdü:"]
    lines.extend(f"- {render(row)}" for row in shown)
    if execution.row_count > len(shown):
        lines.append(f"(ilk {len(shown)} satır gösterildi)")
    return "\n".join(lines)


def _unordered_limit(query: str) -> int | None:
    """The LIMIT of the outermost SELECT when it has no ORDER BY, else None."""

    try:
        tree = sqlglot.parse_one(query, read="duckdb")
    except Exception:  # noqa: BLE001
        return None
    limit = tree.args.get("limit")
    if limit is None or tree.args.get("order") is not None:
        return None
    literal = limit.expression if hasattr(limit, "expression") else None
    if isinstance(literal, exp.Literal) and str(literal.this).isdigit():
        return int(literal.this)
    return None


def _uncertain_cells_used(
    query: str, loaded_tables: dict[str, LoadedArtifact], execution
) -> dict[str, list[str]]:
    """Input columns with uncertain source cells that this query read.

    Ambiguous cells always taint a column the query reads: an aggregate may
    silently skip them and still return a precise-looking number. A blank
    (missing) source cell taints only a single-row answer that itself carries
    a null: there the requested value is visibly absent, whereas a multi-row
    table shows its gaps row by row (and e.g. a first-row LAG null is not a
    source gap).
    """

    tree = sqlglot.parse_one(query, read="duckdb")
    reads_all = tree.find(exp.Star) is not None
    referenced = {column.name for column in tree.find_all(exp.Column)}
    result_has_null = execution.row_count == 1 and any(
        value is None for value in execution.rows[0].values()
    )
    uncertain: dict[str, list[str]] = {}
    for ref, loaded in loaded_tables.items():
        ambiguous, missing = uncertain_source_columns(loaded)
        used = set(loaded.columns) if reads_all else referenced & set(loaded.columns)
        hits = used & ambiguous
        if result_has_null:
            hits |= used & missing
        if hits:
            uncertain[ref] = sorted(hits)
    return uncertain


def _sql_outcome(
    action: ToolAgentAction,
    *,
    step_index: int,
    active: LoadedArtifact | None,
    runtime: ToolRuntime,
    run_id: str,
    table_refs: dict[str, ActiveArtifactRef],
    planned_ms: float = 0.0,
) -> ActionOutcome:
    t_start = time.perf_counter()
    try:
        request = SqlToolRequest.model_validate(action.arguments)
    except ValidationError as exc:
        total_ms = (time.perf_counter() - t_start) * 1000.0
        return ActionOutcome(
            observation=_observation(
                action,
                step_index=step_index,
                status=ExecutionStatus.INVALID,
                error_code="arguments_invalid",
                summary=invalid_arguments_summary(exc),
                warnings_tr=("sql parametreleri geçerli değil.",),
                planned_ms=planned_ms,
                total_ms=total_ms,
            ),
            active=active,
        )

    unknown_refs = [ref for ref in request.inputs if ref not in table_refs]
    if unknown_refs:
        total_ms = (time.perf_counter() - t_start) * 1000.0
        return ActionOutcome(
            observation=_observation(
                action,
                step_index=step_index,
                status=ExecutionStatus.INVALID,
                error_code="unknown_table_ref",
                warnings_tr=(
                    f"Bilinmeyen tablo ref'i: {', '.join(unknown_refs)}. "
                    "Yalnız önceki bir adımın gözleminde gösterilen table_ref kullanılabilir.",
                ),
                planned_ms=planned_ms,
                total_ms=total_ms,
            ),
            active=active,
        )

    t_exec_start = time.perf_counter()
    try:
        loaded_tables = {
            ref: runtime.artifact_store.load(table_refs[ref]) for ref in request.inputs
        }
        arrow_tables = {
            ref: loaded_artifact_to_arrow(loaded) for ref, loaded in loaded_tables.items()
        }
    except Exception as exc:  # artifact store / conversion failure, not a policy refusal
        total_ms = (time.perf_counter() - t_start) * 1000.0
        return ActionOutcome(
            observation=_observation(
                action,
                step_index=step_index,
                status=ExecutionStatus.ERROR,
                error_code="execution_failed",
                warnings_tr=(str(exc),),
                planned_ms=planned_ms,
                total_ms=total_ms,
            ),
            active=active,
        )

    call = run_sql(
        request,
        tables=arrow_tables,
        input_evidence={ref: loaded.evidence for ref, loaded in loaded_tables.items()},
    )
    result = call.result
    executed_ms = (time.perf_counter() - t_exec_start) * 1000.0

    if result.status is not ExecutionStatus.OK or call.verified is None:
        total_ms = (time.perf_counter() - t_start) * 1000.0
        return ActionOutcome(
            observation=_observation(
                action,
                step_index=step_index,
                status=result.status,
                summary=result.summary,
                error_code=result.error_code,
                warnings_tr=tuple(result.warnings_tr),
                planned_ms=planned_ms,
                executed_ms=executed_ms,
                total_ms=total_ms,
            ),
            active=active,
        )

    execution = call.verified.execution
    if execution.row_count == 0 and not request.preserve_current_table:
        # "Sorgu hiç satır döndürmedi" used to verify as an OK sentence, so a
        # WHERE clause that never matched (a period written as `2024-12`
        # against a table whose month column holds `12`, measured live on
        # the BDDK bulletin export, 2026-09-23) became the final answer with
        # no number in it. An empty result is a filter to correct, not a
        # finding; the columns come back so the next query can be right.
        is_join = sqlglot.parse_one(request.query, read="duckdb").find(exp.Join) is not None
        total_ms = (time.perf_counter() - t_start) * 1000.0
        return ActionOutcome(
            observation=_observation(
                action,
                step_index=step_index,
                status=ExecutionStatus.INCONCLUSIVE,
                error_code="sql_join_no_matches" if is_join else "sql_no_rows",
                summary=result.summary,
                warnings_tr=(
                    (
                        "JOIN hiç eşleşen satır üretmedi. Anahtar sütunların değerlerini "
                        "(ör. dönem biçimi) iki tabloda karşılaştırıp aynı biçime getirin."
                    )
                    if is_join
                    else (
                        "Sorgu hiç satır döndürmedi; bu bir cevap değil, eşleşmeyen bir filtredir. "
                        "Tablonun sütun adlarını ve değer biçimlerini (ör. yıl ve ay ayrı sütunlar, "
                        "'12' vs '2024-12') önce outputs_for=[] ile keşif amaçlı bir SELECT ... LIMIT 5 "
                        "çalıştırıp görün, sonra teslime bağlı sorguda filtreyi düzeltin."
                    ),
                ),
                planned_ms=planned_ms,
                executed_ms=executed_ms,
                total_ms=total_ms,
            ),
            active=active,
        )
    preview_limit = _unordered_limit(request.query)
    if (
        preview_limit is not None
        and preview_limit > 1
        and execution.row_count == preview_limit
        and not request.publishes_table
        and action.outputs_for
    ):
        # `SELECT ... LIMIT 5` with no ORDER BY that returns exactly 5 rows
        # is a look at the table, not an answer to "how much did it grow".
        # Measured live (2026-09-23): such a listing was bound to the summary
        # deliverable and became the final answer with no number in it.
        total_ms = (time.perf_counter() - t_start) * 1000.0
        return ActionOutcome(
            observation=_observation(
                action,
                step_index=step_index,
                status=ExecutionStatus.INCONCLUSIVE,
                error_code="sql_preview_not_answer",
                summary=result.summary,
                warnings_tr=(
                    f"Sorgu ORDER BY olmadan LIMIT {preview_limit} ile kesildi ve tam {preview_limit} "
                    "satır döndürdü: bu bir önizlemedir, cevap değil. Keşif sorgusunu outputs_for=[] ile "
                    "çalıştır; teslime bağlı sorgu sorunun istediği sayıyı (fark, oran, en yüksek/düşük "
                    "ay) doğrudan hesaplamalı, ham satır listelememeli.",
                ),
                planned_ms=planned_ms,
                executed_ms=executed_ms,
                total_ms=total_ms,
            ),
            active=active,
        )
    uncertain_cells = _uncertain_cells_used(request.query, loaded_tables, execution)
    null_columns = (
        [column for column in execution.columns if execution.rows[0].get(column) is None]
        if execution.row_count == 1 and not request.publishes_table
        else []
    )
    if null_columns and not uncertain_cells:
        # A one-row answer is the requested value itself; a null there means
        # it could not be computed (a filter that matched nothing, a missing
        # input), which is not a finding to report as verified.
        total_ms = (time.perf_counter() - t_start) * 1000.0
        return ActionOutcome(
            observation=_observation(
                action,
                step_index=step_index,
                status=ExecutionStatus.INCONCLUSIVE,
                error_code="sql_result_null",
                summary=result.summary,
                warnings_tr=(
                    f"Tek satırlık sonuçta değer hesaplanamadı (NULL): {', '.join(null_columns)}. "
                    "Filtre değerlerinin tablodaki gerçek değerlerle eşleştiğini kontrol edin.",
                ),
                planned_ms=planned_ms,
                executed_ms=executed_ms,
                total_ms=total_ms,
            ),
            active=active,
        )
    new_active = active
    published_table = None
    t_pub_start = time.perf_counter()

    if request.publishes_table:
        if active is None:
            total_ms = (time.perf_counter() - t_start) * 1000.0
            return ActionOutcome(
                observation=_observation(
                    action,
                    step_index=step_index,
                    status=ExecutionStatus.INVALID,
                    error_code="missing_context",
                    warnings_tr=(
                        "preserve_current_table/subset_current_table=true için aktif bir "
                        "tablo gerekiyor.",
                    ),
                    planned_ms=planned_ms,
                    executed_ms=executed_ms,
                    total_ms=total_ms,
                ),
                active=active,
            )
        result_rows = tuple({col: row.get(col) for col in execution.columns} for row in execution.rows)
        result_arrow = pa.table(
            {col: [row.get(col) for row in result_rows] for col in execution.columns}
        )
        # The table the result continues is the active one when it holds, and
        # otherwise one of the query's own inputs. Measured live (2026-09-23):
        # a URL follow-up extracted the TCMB rate page, which made that page's
        # table active, then joined it onto the session's vehicle loan table
        # -- keeping every loan row and column -- and was refused for "losing"
        # the rate page's own date columns.
        check = check_table_subset if request.subset_current_table else check_table_preserved
        parent_table: LoadedArtifact | None = None
        refusal: TablePreservationError | None = None
        for candidate in (
            active,
            *(loaded for loaded in loaded_tables.values() if loaded.ref != active.ref),
        ):
            try:
                check(parent=loaded_artifact_to_arrow(candidate), result=result_arrow)
            except TablePreservationError as exc:
                refusal = refusal or exc
                continue
            parent_table = candidate
            break
        if parent_table is None:
            assert refusal is not None
            exc = refusal
            total_ms = (time.perf_counter() - t_start) * 1000.0
            return ActionOutcome(
                observation=_observation(
                    action,
                    step_index=step_index,
                    status=ExecutionStatus.INVALID,
                    error_code=exc.error_code,
                    warnings_tr=(str(exc),),
                    planned_ms=planned_ms,
                    executed_ms=executed_ms,
                    total_ms=total_ms,
                ),
                active=active,
            )

        try:
            metadata = publish_sql_table(
                runtime.artifact_store,
                run_id=run_id,
                columns=execution.columns,
                rows=result_rows,
                query=request.query,
                input_refs=request.inputs,
                parent=parent_table.ref,
                inherited_evidence=(
                    {**(parent_table.evidence or {}), UNCERTAIN_INPUTS_KEY: uncertain_cells}
                    if uncertain_cells
                    else parent_table.evidence
                ),
            )
        except Exception as exc:
            total_ms = (time.perf_counter() - t_start) * 1000.0
            return ActionOutcome(
                observation=_observation(
                    action,
                    step_index=step_index,
                    status=ExecutionStatus.ERROR,
                    error_code="artifact_publish_timeout",
                    warnings_tr=(f"Artifact yayını başarısız oldu: {exc}",),
                    planned_ms=planned_ms,
                    executed_ms=executed_ms,
                    total_ms=total_ms,
                ),
                active=active,
            )
        new_active = runtime.artifact_store.load(metadata.active_ref)
        published_table = metadata.table

    verified_answer_tr = (
        None
        if request.publishes_table or uncertain_cells
        else render_sql_answer_tr(execution, query=request.query, catalog=runtime.catalog)
    )
    published_ms = (time.perf_counter() - t_pub_start) * 1000.0
    total_ms = (time.perf_counter() - t_start) * 1000.0
    return ActionOutcome(
        observation=_observation(
            action,
            step_index=step_index,
            status=ExecutionStatus.INCONCLUSIVE if uncertain_cells else ExecutionStatus.OK,
            error_code="uncertain_source_cells" if uncertain_cells else None,
            summary=(
                {**result.summary, "uncertain_source_columns": uncertain_cells}
                if uncertain_cells
                else result.summary
            ),
            warnings_tr=(
                (
                    "Sorgu, belgeden belirsiz veya boş okunmuş hücreler içeren sütunları "
                    "kullandı; sonuç kesin bir bulgu olarak sunulamaz.",
                )
                if uncertain_cells
                else ()
            ),
            artifact_ids=(published_table.artifact_id,) if published_table else (),
            verified_answer_tr=verified_answer_tr,
            planned_ms=planned_ms,
            executed_ms=executed_ms,
            published_ms=published_ms,
            total_ms=total_ms,
        ),
        active=new_active,
        published_table=published_table,
    )


def _describe_outcome(
    action: ToolAgentAction,
    *,
    step_index: int,
    active: LoadedArtifact | None,
    runtime: ToolRuntime,
    table_refs: dict[str, ActiveArtifactRef],
    planned_ms: float = 0.0,
) -> ActionOutcome:
    """Read-only, like `correlation`: names a published table by its short ref,
    publishes nothing and leaves the active table where it was."""

    t_start = time.perf_counter()

    def refused(status: ExecutionStatus, error_code: str, warning: str, summary=None) -> ActionOutcome:
        return ActionOutcome(
            observation=_observation(
                action, step_index=step_index, status=status, error_code=error_code,
                summary=summary, warnings_tr=(warning,), planned_ms=planned_ms,
                total_ms=(time.perf_counter() - t_start) * 1000.0,
            ),
            active=active,
        )

    try:
        request = DescribeToolRequest.model_validate(action.arguments)
    except ValidationError as exc:
        return refused(
            ExecutionStatus.INVALID, "arguments_invalid",
            "describe parametreleri geçerli değil.", invalid_arguments_summary(exc),
        )
    ref = table_refs.get(request.input_ref)
    if ref is None:
        return refused(
            ExecutionStatus.INVALID, "unknown_table_ref",
            "Özet yalnız önceki gözlemde gösterilen tabloyu kullanabilir.",
        )
    try:
        table = runtime.artifact_store.load(ref)
    except Exception as exc:
        return refused(ExecutionStatus.ERROR, "execution_failed", str(exc))

    t_exec_start = time.perf_counter()
    call = run_describe(action.arguments, active=table)
    result = call.result
    executed_ms = (time.perf_counter() - t_exec_start) * 1000.0
    return ActionOutcome(
        observation=_observation(
            action, step_index=step_index, status=result.status, summary=result.summary,
            error_code=result.error_code, warnings_tr=tuple(result.warnings_tr),
            sources=tuple(result.sources), verified_answer_tr=call.answer_tr,
            planned_ms=planned_ms, executed_ms=executed_ms,
            total_ms=(time.perf_counter() - t_start) * 1000.0,
        ),
        active=active,
    )


def _compute_batch_outcome(
    action: ToolAgentAction,
    *,
    step_index: int,
    active: LoadedArtifact,
    runtime: ToolRuntime,
    run_id: str,
    budget: AgentBudget,
    planned_ms: float = 0.0,
) -> ActionOutcome:
    """`compute` with an `operations` list: one model turn, N verified versions.

    Nothing about a single operation changes. Each item goes through
    `_analytics_outcome` exactly as a lone `compute` call would -- its own
    worker, its own verifiers, its own immutable version whose parent is the
    version before it -- so lineage (`parent_table_sha256`, one added column
    per version, carried `runtime_column_semantics`) is what it always was.
    Only the planner turns between the operations are saved.

    All or nothing towards the agent: when operation k is refused, the active
    table stays the one the step started from, so a corrected retry of the
    whole step cannot trip over columns a half-applied list left behind. The
    versions already written are unreferenced branches; the store allows those.
    """

    t_start = time.perf_counter()
    try:
        operations = split_compute_operations(action.arguments)
    except ValidationError as exc:
        return ActionOutcome(
            observation=_observation(
                action, step_index=step_index, status=ExecutionStatus.INVALID,
                error_code="arguments_invalid", summary=invalid_arguments_summary(exc),
                warnings_tr=("compute operations listesi geçerli değil.",),
                planned_ms=planned_ms, total_ms=(time.perf_counter() - t_start) * 1000.0,
            ),
            active=active,
        )

    current = active
    published_table: ArtifactRef | None = None
    sentences: list[str] = []
    steps: list[dict[str, object]] = []
    warnings: list[str] = []
    artifact_ids: list[str] = []
    sources: list[str] = []
    executed_ms = verified_ms = published_ms = 0.0

    for position, arguments in enumerate(operations, start=1):
        single = action.model_copy(update={"arguments": arguments})
        outcome = _analytics_outcome(
            single, step_index=step_index, active=current, runtime=runtime,
            run_id=run_id, budget=budget, planned_ms=planned_ms,
        )
        observation = outcome.observation
        if observation.status is not ExecutionStatus.OK or outcome.published_table is None:
            summary = {
                **observation.summary,
                "failed_operation_index": position,
                "failed_operation": arguments.get("operation"),
                "operations_total": len(operations),
                "applied": False,
            }
            return ActionOutcome(
                observation=observation.model_copy(
                    update={
                        "summary": summary,
                        "warnings_tr": (
                            f"operations listesindeki {position}. işlem "
                            f"({arguments.get('operation')}) başarısız oldu; listedeki hiçbir "
                            "işlem uygulanmadı, tablo adım öncesindeki hâlinde.",
                            *observation.warnings_tr,
                        ),
                        "total_ms": (time.perf_counter() - t_start) * 1000.0,
                    }
                ),
                active=active,
            )
        added = [name for name in outcome.active.columns if name not in current.columns]
        steps.append({"operation": arguments.get("operation"), "columns_added": added})
        current = outcome.active
        published_table = outcome.published_table
        if observation.verified_answer_tr:
            sentences.append(observation.verified_answer_tr)
        warnings.extend(w for w in observation.warnings_tr if w not in warnings)
        artifact_ids.extend(a for a in observation.artifact_ids if a not in artifact_ids)
        sources.extend(s for s in observation.sources if s not in sources)
        executed_ms += observation.executed_ms
        verified_ms += observation.verified_ms
        published_ms += observation.published_ms

    return ActionOutcome(
        observation=_observation(
            action,
            step_index=step_index,
            status=ExecutionStatus.OK,
            summary={
                "operations": steps,
                "columns_added": [name for step in steps for name in step["columns_added"]],
                "versions_published": len(steps),
                "table_version": published_table.version if published_table else None,
                "rows": len(current.rows),
            },
            warnings_tr=tuple(warnings),
            artifact_ids=tuple(artifact_ids),
            sources=tuple(sources),
            verified_answer_tr=" ".join(sentences) or None,
            planned_ms=planned_ms,
            executed_ms=executed_ms,
            verified_ms=verified_ms,
            published_ms=published_ms,
            total_ms=(time.perf_counter() - t_start) * 1000.0,
        ),
        active=current,
        published_table=published_table,
    )


def _session_id(runtime: ToolRuntime) -> str | None:
    """The session a spawned worker must re-enter: the runtime's, else the caller's."""

    if runtime.session_id:
        return runtime.session_id
    from ..catalog.session import active_session

    scope = active_session(runtime.repo_root)
    return scope.session_id if scope is not None else None


def _execute_job(runner, arguments, repo_root, active, run_id, session_id=None):
    """Run one analytics job; `(True, call)` or `(False, exception)`, never raises."""

    try:
        # A spawned process starts with no context: the conversation's session
        # layer (`catalog/session.py`) is re-entered explicitly, per job.
        from contextlib import nullcontext

        from ..catalog.session import session_scope

        scope = session_scope(repo_root, session_id) if session_id else nullcontext()
        with scope:
            call = runner(
                arguments,
                repo_root=repo_root,
                active=active,
                run_id=run_id,
                store=None,  # Do not publish in worker
            )
        return True, call
    except Exception as exc:
        return False, exc


def _send_result(pipe, result) -> None:
    try:
        pipe.send(result)
    except Exception as exc:  # e.g. a result that cannot be pickled
        pipe.send((False, exc))


def _worker_exec(pipe, runner, arguments, repo_root, active, run_id, session_id=None):
    """A cold, single-use worker: one job, then exit (the kill-switch path)."""

    try:
        _send_result(pipe, _execute_job(runner, arguments, repo_root, active, run_id, session_id))
    finally:
        try:
            pipe.close()
        except Exception:
            pass


#: A spawned worker spends ~10 s starting: importing the tool stack
#: (statsmodels alone ~4 s) and reading the 63k-series catalog every
#: verification needs. One warm worker is kept and reused: it runs jobs one
#: after another and goes back to the idle slot after each result. It is
#: never reused after a timeout, a crash or a lost result -- those terminate
#: it exactly as before -- and a busy worker is never waited for.
#: `PEANOTTSMOR_ANALYTICS_REUSE=0` makes every worker single-use again
#: (TICKET-PERF-001); `PEANOTTSMOR_ANALYTICS_STANDBY=0` restores a cold spawn
#: per call.
STANDBY_ENV = "PEANOTTSMOR_ANALYTICS_STANDBY"
REUSE_ENV = "PEANOTTSMOR_ANALYTICS_REUSE"
#: Bounds whatever a long-lived worker might accumulate; one start is ~10 s.
_MAX_JOBS_PER_WORKER = 50


@dataclass
class _WorkerHandle:
    process: Any
    conn: Any  # parent end of the worker's pipe
    jobs: int = 0
    reusable: bool = True  # False for a cold `_worker_exec`


_idle_lock = threading.Lock()
_idle: _WorkerHandle | None = None


def _standby_enabled() -> bool:
    return os.getenv(STANDBY_ENV, "1") != "0"


def _reuse_enabled() -> bool:
    return os.getenv(REUSE_ENV, "1") != "0"


def _catalog_fingerprint() -> tuple[tuple[str, int, int], ...]:
    """The files the verifiers' catalog is read from, by modification time and size."""

    from ..catalog.loader import MANIFEST_RELATIVE, registry_sources
    from ..verification.series import _REPO_ROOT

    paths = (_REPO_ROOT / MANIFEST_RELATIVE, *(path for path, _, _ in registry_sources(_REPO_ROOT)))
    return tuple(
        (str(path), stat.st_mtime_ns, stat.st_size) for path in paths for stat in (path.stat(),)
    )


def _worker_loop(pipe) -> None:
    """Import the tool stack and read the catalog, then run jobs until told to stop.

    Before each job the catalog's files are checked: if they changed since the
    catalog was read, the cache is dropped and the job reads them again, as a
    cold worker would. `None` (or a closed pipe) ends the loop.
    """

    from .. import tools  # noqa: F401 - the import is the point
    from ..catalog import load_catalog
    from ..verification.series import default_catalog

    try:
        fingerprint = _catalog_fingerprint()
        default_catalog()
    except Exception:  # noqa: BLE001 - the job then loads it itself, as before
        fingerprint = None
    while True:
        try:
            job = pipe.recv()
        except (EOFError, OSError):
            return  # the parent went away
        if job is None:
            return
        try:
            current = _catalog_fingerprint()
        except Exception:  # noqa: BLE001
            current = None
        if current is None or current != fingerprint:
            load_catalog.cache_clear()
        fingerprint = current
        _send_result(pipe, _execute_job(*job))


def _discard_worker(process, conn) -> None:
    try:
        conn.close()
    except Exception:
        pass
    if process.is_alive():
        process.terminate()
    process.join(timeout=1.0)


def _spawn_loop_worker() -> _WorkerHandle:
    ctx = mp.get_context("spawn")
    parent_conn, child_conn = ctx.Pipe()
    # Daemon: it can never outlive this process. No analytics tool starts
    # child processes of its own, which a daemon would not be allowed to.
    process = ctx.Process(target=_worker_loop, args=(child_conn,), daemon=True)
    process.start()
    child_conn.close()
    return _WorkerHandle(process, parent_conn)


def prime_analytics_standby() -> None:
    """Start a warm worker now unless one is already idle."""

    global _idle
    if not _standby_enabled():
        return
    with _idle_lock:
        if _idle is not None and _idle.process.is_alive():
            return
        _idle = _spawn_loop_worker()


def _start_worker(job: tuple[Any, ...]) -> _WorkerHandle:
    """Hand `job` to the idle warm worker, else start a worker for it."""

    global _idle
    if not _standby_enabled():
        ctx = mp.get_context("spawn")
        parent_conn, child_conn = ctx.Pipe()
        process = ctx.Process(target=_worker_exec, args=(child_conn, *job))
        process.start()
        child_conn.close()
        return _WorkerHandle(process, parent_conn, reusable=False)
    with _idle_lock:
        taken, _idle = _idle, None
    handle = None
    if taken is not None:
        try:
            if not taken.process.is_alive():
                raise BrokenPipeError
            taken.conn.send(job)
            handle = taken
        except (OSError, ValueError):
            _discard_worker(taken.process, taken.conn)
    if handle is None:
        handle = _spawn_loop_worker()
        handle.conn.send(job)
    handle.jobs += 1
    if not _reuse_enabled():
        prime_analytics_standby()  # single-use: the next one warms up meanwhile
    return handle


def _release_worker(handle: _WorkerHandle, *, healthy: bool) -> None:
    """After a result: keep a healthy worker idle for the next job, else retire it."""

    global _idle
    keep = (
        healthy
        and handle.reusable
        and _reuse_enabled()
        and _standby_enabled()
        and handle.jobs < _MAX_JOBS_PER_WORKER
        and handle.process.is_alive()
    )
    if keep:
        with _idle_lock:
            if _idle is None:
                _idle = handle
                return
    if handle.reusable and handle.process.is_alive():
        try:
            handle.conn.send(None)
        except Exception:
            pass
    try:
        handle.conn.close()
    except Exception:
        pass
    handle.process.join(timeout=1.0)
    if handle.process.is_alive():
        handle.process.terminate()
        handle.process.join(timeout=1.0)
    prime_analytics_standby()


def _analytics_outcome(
    action: ToolAgentAction,
    *,
    step_index: int,
    active: LoadedArtifact,
    runtime: ToolRuntime,
    run_id: str,
    budget: AgentBudget,
    planned_ms: float = 0.0,
) -> ActionOutcome:
    t_start = time.perf_counter()
    timeout_sec = min(budget.max_tool_runtime_seconds, budget.remaining_time())
    if timeout_sec <= 0:
        total_ms = (time.perf_counter() - t_start) * 1000.0
        return ActionOutcome(
            observation=_observation(
                action,
                step_index=step_index,
                status=ExecutionStatus.ERROR,
                error_code="timeout",
                warnings_tr=("Çalışma süresi bütçesi doldu.",),
                planned_ms=planned_ms,
                total_ms=total_ms,
            ),
            active=active,
        )

    runner = TOOL_REGISTRY[action.action].handler

    worker = _start_worker(
        (runner, action.arguments, runtime.repo_root, active, run_id, _session_id(runtime))
    )
    p, parent_conn = worker.process, worker.conn

    t_deadline = time.monotonic() + timeout_sec
    has_data = False
    while time.monotonic() < t_deadline:
        rem = max(0.01, t_deadline - time.monotonic())
        if parent_conn.poll(min(0.2, rem)):
            has_data = True
            break
        if not p.is_alive():
            if parent_conn.poll(0.05):
                has_data = True
            break

    if not has_data:
        is_timeout = time.monotonic() >= t_deadline
        if p.is_alive():
            p.terminate()
            p.join(timeout=1.0)
            if p.is_alive():
                p.kill()
                p.join()
        else:
            p.join(timeout=0.2)
        try:
            parent_conn.close()
        except Exception:
            pass
        prime_analytics_standby()  # a replacement warms up for the next step
        total_ms = (time.perf_counter() - t_start) * 1000.0
        if is_timeout:
            return ActionOutcome(
                observation=_observation(
                    action,
                    step_index=step_index,
                    status=ExecutionStatus.ERROR,
                    error_code="timeout",
                    warnings_tr=(
                        f"Analitik araç ({action.action}) çalışma süresi sınırını ({timeout_sec:.1f}s) "
                        "aştı ve sonlandırıldı.",
                    ),
                    planned_ms=planned_ms,
                    executed_ms=total_ms,
                    total_ms=total_ms,
                ),
                active=active,
            )
        else:
            return ActionOutcome(
                observation=_observation(
                    action,
                    step_index=step_index,
                    status=ExecutionStatus.ERROR,
                    error_code="execution_failed",
                    warnings_tr=(
                        f"Analitik araç ({action.action}) worker süreci erken çöktü (exit code: {p.exitcode}).",
                    ),
                    planned_ms=planned_ms,
                    executed_ms=total_ms,
                    total_ms=total_ms,
                ),
                active=active,
            )

    healthy = True
    try:
        success, call = parent_conn.recv()
    except Exception as exc:
        success = False
        call = exc
        healthy = False
    _release_worker(worker, healthy=healthy)

    t_exec_end = time.perf_counter()
    executed_ms = (t_exec_end - t_start) * 1000.0

    if not success or isinstance(call, Exception):
        total_ms = (time.perf_counter() - t_start) * 1000.0
        return ActionOutcome(
            observation=_observation(
                action,
                step_index=step_index,
                status=ExecutionStatus.ERROR,
                error_code="execution_failed",
                warnings_tr=(str(call),),
                planned_ms=planned_ms,
                executed_ms=executed_ms,
                total_ms=total_ms,
            ),
            active=active,
        )

    result = call.result
    new_active = active
    published_table = None
    verified_answer_tr = None

    t_pub_start = time.perf_counter()
    # A verified analytical null finding (for example, no anomaly crossed the
    # registered threshold) is intentionally INCONCLUSIVE at the method level,
    # but it is still a checked answer to "is there one?". `call.payload`
    # exists only after all independent verifiers and the safe renderer pass,
    # so publish that evidence just like a positive finding. An ordinary
    # inconclusive/refused call has no payload and still publishes nothing.
    if (
        result.status in (ExecutionStatus.OK, ExecutionStatus.INCONCLUSIVE)
        and call.payload is not None
    ):
        try:
            answer = runtime.artifact_store.publish_analysis(
                run_id=run_id,
                invocation=ToolInvocation(
                    tool_name=action.action,
                    arguments=dict(action.arguments),
                ),
                payload=call.payload,
                parent=active.ref,
            )
            table = next((ref for ref in answer.artifacts if ref.kind == "table"), None)
            if table is not None:
                new_active = runtime.artifact_store.load(
                    ActiveArtifactRef(artifact_id=table.artifact_id, version=table.version)
                )
                published_table = table
            verified_answer_tr = answer.answer_tr
            artifact_ids = tuple(dict.fromkeys(item.artifact_id for item in answer.artifacts))
        except Exception as exc:
            total_ms = (time.perf_counter() - t_start) * 1000.0
            return ActionOutcome(
                observation=_observation(
                    action,
                    step_index=step_index,
                    status=ExecutionStatus.ERROR,
                    error_code="artifact_publish_timeout",
                    warnings_tr=(f"Artifact yayını başarısız oldu: {exc}",),
                    planned_ms=planned_ms,
                    executed_ms=executed_ms,
                    total_ms=total_ms,
                ),
                active=active,
            )
    else:
        artifact_ids = tuple(result.artifact_ids)

    verified_ms = getattr(call, "verified_ms", 0.0)
    published_ms = (time.perf_counter() - t_pub_start) * 1000.0
    total_ms = (time.perf_counter() - t_start) * 1000.0

    return ActionOutcome(
        observation=_observation(
            action,
            step_index=step_index,
            status=result.status,
            summary=result.summary,
            error_code=result.error_code,
            warnings_tr=tuple(result.warnings_tr),
            artifact_ids=artifact_ids,
            sources=tuple(result.sources),
            verified_answer_tr=verified_answer_tr,
            planned_ms=planned_ms,
            executed_ms=executed_ms,
            verified_ms=verified_ms,
            published_ms=published_ms,
            total_ms=total_ms,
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
    planned_ms: float = 0.0,
    table_refs: dict[str, ActiveArtifactRef] | None = None,
    document_refs: dict[str, ArtifactRef] | None = None,
    approved_external_fetch: bool = False,
) -> ActionOutcome:
    """Run one action for real, or refuse it inside an observation."""
    action = _normalise_optional_null_arguments(action)
    fingerprint = _fingerprint(action, active)
    if fingerprint in budget.spent_fingerprints:
        return _repeated_call_outcome(
            action,
            step_index=step_index,
            active=active,
            repeat_of_step=budget.spent_fingerprint_steps.get(fingerprint),
            planned_ms=planned_ms,
        )

    outcome = _dispatch(
        action,
        step_index=step_index,
        active=active,
        runtime=runtime,
        budget=budget,
        run_id=run_id,
        planned_ms=planned_ms,
        table_refs=table_refs or {},
        document_refs=document_refs or {},
        approved_external_fetch=approved_external_fetch,
    )
    # A call rejected purely on its own arguments never ran -- its
    # fingerprint must stay free so a corrected retry of the same step is
    # not mistaken for a genuine repeat. Measured live: a `compute` call
    # sent an operator-specific field to the wrong operator, was refused
    # with `arguments_invalid`, and the very next (corrected) attempt was
    # then blocked as "already tried" by this same bookkeeping.
    if (
        outcome.observation.error_code != "arguments_invalid"
        and outcome.observation.status is not ExecutionStatus.WAITING
    ):
        budget.spent_fingerprints = (*budget.spent_fingerprints, fingerprint)
        budget.spent_fingerprint_steps = {
            **budget.spent_fingerprint_steps,
            fingerprint: step_index,
        }
        budget.tool_calls += 1
    return outcome


def _dispatch(
    action: ToolAgentAction,
    *,
    step_index: int,
    active: LoadedArtifact | None,
    runtime: ToolRuntime,
    budget: AgentBudget,
    run_id: str,
    planned_ms: float,
    table_refs: dict[str, ActiveArtifactRef],
    document_refs: dict[str, ArtifactRef],
    approved_external_fetch: bool = False,
) -> ActionOutcome:
    if action.action == "lakehouse":
        return _lakehouse_outcome(
            action, step_index=step_index, runtime=runtime, run_id=run_id, active=active,
            planned_ms=planned_ms,
        )
    if action.action == "ingest_series":
        return _ingest_series_outcome(
            action,
            step_index=step_index,
            active=active,
            runtime=runtime,
            budget=budget,
            approved_external_fetch=approved_external_fetch,
            planned_ms=planned_ms,
        )
    if action.action == "web_search":
        return _web_search_outcome(
            action, step_index=step_index, runtime=runtime, budget=budget, run_id=run_id, planned_ms=planned_ms
        )
    if action.action == "web_url":
        return _web_url_outcome(
            action, step_index=step_index, runtime=runtime, budget=budget, run_id=run_id, planned_ms=planned_ms
        )
    if action.action == "catalog":
        return _catalog_outcome(
            action, step_index=step_index, runtime=runtime, planned_ms=planned_ms
        )
    if action.action == "document":
        return _document_outcome(
            action, step_index=step_index, active=active, runtime=runtime, run_id=run_id,
            document_refs=document_refs, planned_ms=planned_ms,
        )
    if action.action == "correlation":
        return _correlation_outcome(
            action, step_index=step_index, active=active, runtime=runtime,
            table_refs=table_refs, planned_ms=planned_ms,
        )
    if action.action == "describe":
        return _describe_outcome(
            action, step_index=step_index, active=active, runtime=runtime,
            table_refs=table_refs, planned_ms=planned_ms,
        )
    if action.action == "visualize":
        return _visualize_outcome(
            action, step_index=step_index, active=active, runtime=runtime, run_id=run_id,
            table_refs=table_refs, planned_ms=planned_ms,
        )
    if action.action == "sql":
        return _sql_outcome(
            action,
            step_index=step_index,
            active=active,
            runtime=runtime,
            run_id=run_id,
            table_refs=table_refs,
            planned_ms=planned_ms,
        )

    # compute / anomaly / change_detection / causality: require active table
    if active is None:
        return _missing_active_table_outcome(action, step_index=step_index, planned_ms=planned_ms)

    if action.action == "compute" and action.arguments.get("operations") is not None:
        return _compute_batch_outcome(
            action,
            step_index=step_index,
            active=active,
            runtime=runtime,
            run_id=run_id,
            budget=budget,
            planned_ms=planned_ms,
        )

    return _analytics_outcome(
        action,
        step_index=step_index,
        active=active,
        runtime=runtime,
        run_id=run_id,
        budget=budget,
        planned_ms=planned_ms,
    )
