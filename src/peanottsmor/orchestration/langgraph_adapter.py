"""LangGraph runtime bootstrap and the orchestrator graph.

Checkpoint deserialization must be configured before importing LangGraph
checkpoint modules, so the invariant is enforced at module import rather than
exposed as an optional user setting.

LangGraph itself is imported lazily, inside the functions that need it. It ships
in the `orchestration` extra, and importing it at module level would make a base
install fail at `import peanottsmor.orchestration`.

The graph is deliberately thin. It owns routing, phases and the checkpoint; the
work is done by the functions in `execution`, which is the only executor. Two things never enter the checkpoint: the raw question
(only its hash) and the loaded table — `_RunCarrier` holds those in memory for
the duration of the call.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import uuid
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any, Callable, NamedTuple

from ..contracts import (
    ActiveArtifactRef,
    AnswerResponse,
    ArtifactRef,
    CatalogStatus,
    ClarificationAnswer,
    ClarificationOption,
    ClarificationView,
    ExecuteSelection,
    ExecutionStatus,
    Frequency,
    MeasureType,
    Phase,
    QuestionRequest,
    RecipePayload,
    ScriptRef,
    StepLifecycleState,
    execution_fingerprint,
    tool_execution_fingerprint,
)
from ..catalog import (
    AcquiredSeriesRegistration,
    CatalogError,
    SourceRoute,
    best_source_routes,
    compute_catalog_revision,
    load_catalog,
    load_source_routes,
    register_acquired_series,
    resolve_series,
    unverified_matches,
)
from ..evidence import (
    ArtifactStore, LoadedArtifact, UnsafeSynthesis, add_required_caveats,
    render_verified_payload,
)
from ..lakehouse import (
    DecisionKind,
    LakehouseError,
    UserDecision,
    evaluate_approval,
    fetch_date_format,
    freshness_context,
    format_fetch_window,
    get_source_adapter,
    load_source_config,
    load_bindings,
    load_datasets,
)
from ..llm import Selector, selection_output_schema
from ..scripts.registry import ScriptRegistry, build_registry
from ..tools.acquire import (
    TOOL_NAME as ACQUIRE_SOURCE_SERIES_TOOL_NAME,
    AcquireToolRequest,
    run_acquire_source_series,
)
from ..scripts.spec import RegisteredWorkflow
from .concurrency import (
    ConcurrencyLimitExceeded,
    GlobalConcurrencyGuard,
    IdentityRateLimiter,
    RateLimitExceeded,
)
from .context import compile_selection_context
from .constraints import extract_reference_month, reference_month_error_code
from .engine import (
    CompiledPlan,
    PlanCompilationError,
    compile_plan,
    compile_typed_plan,
    completion_outcome,
    dispatch_recorded_tool_step,
    next_graph_node_after_step,
    recipe_step_for_payload,
)
from .graph_state import (
    ArtifactPointer,
    OrchestratorGraphState,
    PendingClarificationPointer,
    RunStateModel,
    ScriptPointer,
    advance,
    from_graph_state,
    to_graph_state,
)
from .refusal import explain_refusal
from .execution import (
    RunFailure,
    active_metadata,
    active_months,
    execute_recipe,
    failure_response,
    load_active_artifact,
    publish_recipe_payload,
    publish_verified_limitation,
    run_selection,
)
from .state_store import OrchestratorStateStore, RevisionConflict
from ..verification import VerifierRegistryError, verify_recipe_payload


STRICT_MSGPACK_ENV = "LANGGRAPH_STRICT_MSGPACK"


def configure_langgraph_runtime() -> None:
    """Force strict checkpoint deserialization for every orchestration path."""

    os.environ[STRICT_MSGPACK_ENV] = "true"


configure_langgraph_runtime()


#: Where the checkpointer and the two domain tables share one local file.
DATABASE_RELATIVE_PATH = Path("runtime") / "state" / "orchestrator.sqlite3"

#: Process-wide defaults (GUVENLIK_GUARDRAIL_PLANI.md section 8) -- shared
#: across every `answer_question` call in this process so the limits mean
#: something; a caller (tests, mainly) can still inject its own instance to
#: keep runs isolated.
_DEFAULT_RATE_LIMITER = IdentityRateLimiter()
_DEFAULT_CONCURRENCY_GUARD = GlobalConcurrencyGuard()

#: Plan compilation names its own refusal reasons. Only the wording moved out
#: to `refusal.py`; this table stays because one compiler reason routes to a
#: different code than it raises -- a plan that wants an active artifact is, to
#: the asker, the same situation as a selection that wanted one.
_PLAN_FAILURE_CODES: dict[str, str] = {
    "missing_active_artifact": "missing_context",
}


@dataclass(frozen=True)
class RunDependencies:
    """Everything a run needs that the checkpoint must not hold."""

    request: QuestionRequest
    selector: Selector
    registry: ScriptRegistry
    artifact_store: ArtifactStore
    repo_root: Path


@dataclass
class _RunCarrier:
    """In-memory values that travel between nodes but never reach disk.

    The loaded table is too large for a checkpoint and the answer repeats the
    user's own wording; both are rebuilt from the artifact store when a finished
    run is inspected later.
    """

    active: LoadedArtifact | None = None
    selection: ExecuteSelection | None = None
    warnings_tr: tuple[str, ...] = ()
    answer: AnswerResponse | None = None
    payload: RecipePayload | None = None
    plan: CompiledPlan | None = None
    requested_reference_month: str | None = None
    failure: RunFailure | None = None
    spent_fingerprints: list[str] = field(default_factory=list)
    pending_acquisition: SourceRoute | None = None
    acquisition_miss_query: str | None = None
    #: Set when the selection is a bounded workflow (Faz 2). Each of its steps
    #: is verified and published as it runs; these hold what they produced.
    workflow: RegisteredWorkflow | None = None
    workflow_tables: dict[str, ActiveArtifactRef] = field(default_factory=dict)
    workflow_answers: list[tuple[str, AnswerResponse]] = field(default_factory=list)
    step_outputs: dict[str, dict[str, object]] = field(default_factory=dict)
    published_artifacts: list[ArtifactRef] = field(default_factory=list)
    #: A question for the user, with its one-time resume token. Only the token's
    #: hash reaches the checkpoint; the token itself leaves in the response.
    clarification: ClarificationView | None = None


#: T23 C+: an external series is admitted only on the user's own confirmation.
#: The model proposes the labels, unit and measure type; this gate shows the
#: proposal and waits, so the proposal can never approve itself.
EXTERNAL_SERIES_SCRIPT_ID = "onboard_external_monthly_series"
#: Every script that fetches a user-described external series waits for the
#: user's confirmation first (Faz 3 adds the append-to-active-table form).
CONFIRMATION_SCRIPT_IDS = frozenset(
    {EXTERNAL_SERIES_SCRIPT_ID, "append_external_series_to_active_table"}
)
#: What a run falls back to when no recipe matched the question but a source
#: route did: show the series that was fetched. Named, not versioned, here.
_FALLBACK_ACQUIRED_SERIES_RECIPE = "build_registered_series_table"
EXTERNAL_CONFIRM_ID = "confirm_external_series"
#: A resumed run never calls the model again, and only its active table is read
#: downstream; this stands in for the question text the checkpoint never held.
_RESUMED_QUESTION_TR = "Onaylanan dış seri önerisi"


def _acquisition_confirmation_question(arguments: dict[str, object]) -> str:
    """What a registered source is about to be asked for, in the user's terms."""

    codes = arguments.get("series_codes", ())
    codes_tr = (
        ", ".join(str(code) for code in codes)
        if isinstance(codes, (list, tuple))
        else str(codes)
    )
    lines = [
        "Bu dış kaynaktan veri çekme işlemini onaylıyor musunuz?",
        f"Kaynak: {arguments.get('source_id')}",
        f"Veri kümesi: {arguments.get('dataset_id')}",
        f"Seri kodları: {codes_tr}",
        f"Başlangıç: {arguments.get('start_date')}",
        f"Bitiş: {arguments.get('end_date')}",
    ]
    if arguments.get("unit"):
        lines.append(f"Birim: {arguments.get('unit')}")
    return "\n".join(lines)


def _external_confirmation_question(arguments: dict[str, object]) -> str:
    lines = [
        "Bu dış seriyi aşağıdaki anlamlarla tabloya alayım mı?",
        f"Kaynak: {arguments.get('url')}",
        f"Seri: {arguments.get('series_name')}",
        f"Dönem etiketi: {arguments.get('period_label')}",
        f"Değer etiketi: {arguments.get('value_label')}",
        f"Birim: {arguments.get('unit')}",
        f"Ölçü türü: {arguments.get('measure_type')}",
    ]
    comparisons = arguments.get("comparison_series_queries") or ()
    if comparisons:
        lines.append("Karşılaştırma serileri: " + ", ".join(map(str, comparisons)))
    policy = arguments.get("alignment_policy")
    if policy:
        # Shown before anything is fetched: an intersection may drop months of
        # the active table, and the user approves that here, not afterwards.
        lines.append(
            "Aktif tabloya eklenecek; hizalama: "
            + (
                "ortak dönem (tablo ortak aylara kırpılabilir)"
                if policy == "intersection"
                else "tam kapsam (seri tablonun bütün aylarını kapsamalı)"
            )
        )
    return "\n".join(lines)


class _NoSelector:
    """A confirmed proposal resumes past selection; the model is not asked again."""

    def select(self, request, descriptors, active_metadata):
        raise AssertionError("onaylanan öneri yeniden model seçimine gitmemeli")


def question_sha256(question_tr: str) -> str:
    return hashlib.sha256(question_tr.encode("utf-8")).hexdigest()


def _model_name(selector: Selector) -> str:
    """Name the model for the context manifest, without requiring a real one."""
    settings = getattr(selector, "settings", None)
    return str(getattr(settings, "mia_model", "unknown"))


def _input_identities(request: QuestionRequest) -> tuple[str, ...]:
    """Identify the inputs a step reads, for the execution fingerprint.

    An artifact version is immutable — `vNNNN` directories are written once and
    never edited — so the reference identifies its bytes as precisely as a hash
    of them would.
    """
    active = request.active_artifact
    if active is None:
        return ()
    return (f"{active.artifact_id}@v{active.version:04d}",)


def _resolve_as_of(as_of_date: date | str | None) -> date:
    """The date this run judges staleness against."""

    if as_of_date is None:
        return date.today()
    return date.fromisoformat(as_of_date) if isinstance(as_of_date, str) else as_of_date


def _resume_as_of(paused: RunStateModel) -> date:
    """The reference date the paused run started with.

    A run that waited overnight for a confirmation still answers the question it
    was asked, so its staleness verdicts keep the date they were measured
    against. Only a run whose checkpoint predates this field falls back to today.
    """

    return _resolve_as_of(paused.as_of_date)


def _spent_acquisitions(state: RunStateModel, carrier: "_RunCarrier") -> frozenset[str]:
    """Every external acquisition this run has already spent, across its pauses.

    The carrier holds what this invocation spent; the checkpoint holds what the
    invocations before the user was asked spent. Reading the carrier alone makes
    the budget reset at every clarification, which is exactly the path an
    acquisition takes on its way to running twice.
    """

    return frozenset((*(state.spent_acquisitions or ()), *carrier.spent_fingerprints))


def _stop(state: RunStateModel, failure: RunFailure) -> OrchestratorGraphState:
    """End a run at the phase it reached, carrying the reason code."""
    return to_graph_state(
        advance(state, Phase.INCONCLUSIVE, error_code=failure.error_code)
    )


class _GraphNodes(NamedTuple):
    """The node callables one run is wired from, named rather than positional."""

    select_recipe: Callable[[OrchestratorGraphState], OrchestratorGraphState]
    validate_plan: Callable[[OrchestratorGraphState], OrchestratorGraphState]
    execute_step: Callable[[OrchestratorGraphState], OrchestratorGraphState]
    finish: Callable[[OrchestratorGraphState], OrchestratorGraphState]
    acquire_data: Callable[[OrchestratorGraphState], OrchestratorGraphState]


def _build_nodes(deps: RunDependencies, carrier: _RunCarrier) -> _GraphNodes:
    """Create the node callables, closed over the run's dependencies."""

    def select_recipe(state: OrchestratorGraphState) -> OrchestratorGraphState:
        current = from_graph_state(state)
        try:
            carrier.active = load_active_artifact(deps.request, deps.artifact_store)
            outcome = run_selection(
                deps.request,
                selector=deps.selector,
                registry=deps.registry,
                active=carrier.active,
            )
        except RunFailure as failure:
            if failure.error_code in {"unsupported_question", "selection_invalid"}:
                routes = best_source_routes(deps.repo_root, deps.request.question_tr)
                if not routes and unverified_matches(
                    deps.repo_root, deps.request.question_tr
                ):
                    failure = RunFailure(
                        status=ExecutionStatus.INVALID,
                        error_code="source_route_unverified",
                        answer_tr=explain_refusal("source_route_unverified"),
                    )
                    carrier.failure = failure
                    return _stop(current, failure)
                if routes:
                    if len(routes) > 1:
                        question = (
                            f"Sorunuz için birden fazla dış veri kaynağı eşleşti. "
                            "Lütfen edinmek istediğiniz seriyi seçin:"
                        )
                        choices = tuple(
                            ClarificationOption(
                                choice_id=r.route_id,
                                label_tr=f"{r.source_id.upper()}: {r.series_name}",
                            )
                            for r in routes[:4]
                        )
                        resume_token = f"resume_{secrets.token_urlsafe(32)}"
                        carrier.clarification = ClarificationView(
                            clarification_id="clarify_source_route",
                            question_tr=question,
                            reason_code="unclear_measure",
                            choices=choices,
                            resume_token=resume_token,
                        )
                        grounded = advance(current, Phase.SERIES_GROUNDING)
                        return to_graph_state(
                            advance(
                                grounded,
                                Phase.WAITING_FOR_USER,
                                pending_clarification=PendingClarificationPointer(
                                    clarification_id="clarify_source_route",
                                    reason_code="unclear_measure",
                                    question_tr=question,
                                    choice_ids=tuple(c.choice_id for c in choices),
                                    resume_token_sha256=hashlib.sha256(
                                        resume_token.encode("utf-8")
                                    ).hexdigest(),
                                ),
                            )
                        )
                    route = routes[0]
                    fingerprint = (
                        f"acquire:{route.source_id}:{route.dataset_id}:{','.join(route.series_codes)}"
                    )
                    if fingerprint in _spent_acquisitions(current, carrier):
                        failure = RunFailure(
                            status=ExecutionStatus.INVALID,
                            error_code="acquisition_budget_exhausted",
                            answer_tr=explain_refusal("acquisition_budget_exhausted"),
                        )
                        carrier.failure = failure
                        return _stop(current, failure)

                    carrier.pending_acquisition = route
                    carrier.acquisition_miss_query = deps.request.question_tr
                    # Not a model decision: the question matched no recipe, but
                    # a route claims the phrase, so the run falls back to showing
                    # the series it is about to fetch. The ref comes from the
                    # registry so the fallback cannot outlive the script.
                    carrier.selection = ExecuteSelection(
                        decision="execute",
                        script_ref=deps.registry.resolve_ref(
                            _FALLBACK_ACQUIRED_SERIES_RECIPE
                        ),
                        arguments={
                            "series_queries": [route.series_name],
                            "start_month": route.fetch_start_month,
                            "end_month": route.fetch_end_month,
                        },
                    )
                    grounded = advance(current, Phase.SERIES_GROUNDING)
                    grounded = advance(grounded, Phase.DATA_ACQUISITION)
                    return to_graph_state(grounded)

            carrier.failure = failure
            return _stop(current, failure)

        carrier.selection = outcome.decision
        carrier.warnings_tr = tuple(outcome.warnings_tr)
        if outcome.decision.script_ref.script_id == "deflate_housing_credit":
            metadata = active_metadata(carrier.active) or {}
            extraction = extract_reference_month(
                deps.request.question_tr,
                active_artifact_end_month=(
                    str(metadata["end_month"]) if metadata.get("end_month") else None
                ),
            )
            mismatch = reference_month_error_code(
                extraction, outcome.decision.arguments.get("base_month")
            )
            if mismatch:
                failure = RunFailure(
                    status=ExecutionStatus.INVALID,
                    error_code=mismatch,
                    answer_tr=(
                        "Referans ayı tek bir ay olarak netleştirmeden hesap yapılamaz."
                        if extraction.status in {"unresolved", "multiple"}
                        else "Modelin referans ayı, sorudaki açık kısıtla uyuşmuyor."
                    ),
                )
                carrier.failure = failure
                return _stop(current, failure)
            carrier.requested_reference_month = extraction.month
            if (
                extraction.month is not None
                and carrier.active is not None
                and extraction.month
                not in set(active_months(carrier.active))
            ):
                failure = RunFailure(
                    status=ExecutionStatus.INVALID,
                    error_code="data_out_of_range",
                    answer_tr="İstenen referans ayı aktif tablonun kapsamında değil.",
                )
                carrier.failure = failure
                return _stop(current, failure)
        metadata = active_metadata(carrier.active)
        compiled = compile_selection_context(
            run_id=current.run_id,
            node_name="select_recipe",
            model=_model_name(deps.selector),
            question_tr=deps.request.question_tr,
            recipe_descriptors=tuple(
                spec.model_dump(mode="json") for spec in deps.registry.selectable()
            ),
            output_schema=selection_output_schema(
                has_active_context=metadata is not None
            ),
            active_metadata=metadata,
            state_revision=current.domain_revision,
        )
        # One selector decision settles classification and both grounding
        # phases: the chosen recipe names the series and the method it uses.
        grounded = advance(current, Phase.SERIES_GROUNDING)

        # Check series grounding for any series queries in arguments
        series_queries: list[str] = []
        raw_sq = outcome.decision.arguments.get("series_queries")
        if raw_sq:
            if isinstance(raw_sq, (list, tuple)):
                series_queries.extend(str(q) for q in raw_sq)
            elif isinstance(raw_sq, str):
                series_queries.append(raw_sq)
        raw_cq = outcome.decision.arguments.get("comparison_series_queries")
        if raw_cq:
            if isinstance(raw_cq, (list, tuple)):
                series_queries.extend(str(q) for q in raw_cq)
            elif isinstance(raw_cq, str):
                series_queries.append(raw_cq)
        raw_q = outcome.decision.arguments.get("query")
        if raw_q and isinstance(raw_q, str):
            series_queries.append(raw_q)

        catalog = load_catalog(deps.repo_root)
        unresolved: list[tuple[str, Any]] = []
        for sq in series_queries:
            res = resolve_series(sq, catalog=catalog)
            if res.verdict != "exact":
                unresolved.append((sq, res))

        if unresolved:
            miss_query, miss_res = unresolved[0]
            routes = best_source_routes(deps.repo_root, miss_query)
            if not routes:
                if unverified_matches(deps.repo_root, miss_query):
                    failure = RunFailure(
                        status=ExecutionStatus.INVALID,
                        error_code="source_route_unverified",
                        answer_tr=explain_refusal("source_route_unverified"),
                    )
                    carrier.failure = failure
                    return _stop(grounded, failure)
                if miss_res.verdict == "blocked":
                    failure = RunFailure(
                        status=ExecutionStatus.INVALID,
                        error_code="series_not_ready",
                        answer_tr=explain_refusal("series_not_ready", miss_res.reason_tr),
                    )
                else:
                    failure = RunFailure(
                        status=ExecutionStatus.INVALID,
                        error_code="source_not_mapped",
                        answer_tr=explain_refusal("source_not_mapped"),
                    )
                carrier.failure = failure
                return _stop(grounded, failure)

            if len(routes) > 1:
                question = (
                    f"'{miss_query}' ifadesi için birden fazla dış veri kaynağı eşleşti. "
                    "Lütfen edinmek istediğiniz seriyi seçin:"
                )
                choices = tuple(
                    ClarificationOption(
                        choice_id=r.route_id,
                        label_tr=f"{r.source_id.upper()}: {r.series_name} ({r.target_series_id})",
                    )
                    for r in routes[:4]
                )
                resume_token = f"resume_{secrets.token_urlsafe(32)}"
                carrier.clarification = ClarificationView(
                    clarification_id="clarify_source_route",
                    question_tr=question,
                    reason_code="unclear_measure",
                    choices=choices,
                    resume_token=resume_token,
                )
                return to_graph_state(
                    advance(
                        grounded,
                        Phase.WAITING_FOR_USER,
                        pending_clarification=PendingClarificationPointer(
                            clarification_id="clarify_source_route",
                            reason_code="unclear_measure",
                            question_tr=question,
                            choice_ids=tuple(c.choice_id for c in choices),
                            resume_token_sha256=hashlib.sha256(
                                resume_token.encode("utf-8")
                            ).hexdigest(),
                        ),
                    )
                )

            route = routes[0]
            fingerprint = (
                f"acquire:{route.source_id}:{route.dataset_id}:{','.join(route.series_codes)}"
            )
            if fingerprint in _spent_acquisitions(grounded, carrier):
                failure = RunFailure(
                    status=ExecutionStatus.INVALID,
                    error_code="acquisition_budget_exhausted",
                    answer_tr=explain_refusal("acquisition_budget_exhausted"),
                )
                carrier.failure = failure
                return _stop(grounded, failure)

            carrier.pending_acquisition = route
            carrier.acquisition_miss_query = miss_query
            grounded = advance(grounded, Phase.DATA_ACQUISITION)
            return to_graph_state(grounded)

        grounded = advance(
            grounded,
            Phase.METHOD_GROUNDING,
            context_package_id=compiled.manifest.context_package_id,
            selection=ScriptPointer(
                script_id=outcome.decision.script_ref.script_id,
                version=outcome.decision.script_ref.version,
            ),
            arguments=dict(outcome.decision.arguments),
            input_artifact=(
                ArtifactPointer(
                    artifact_id=deps.request.active_artifact.artifact_id,
                    version=deps.request.active_artifact.version,
                )
                if deps.request.active_artifact is not None
                else None
            ),
        )
        if outcome.decision.script_ref.script_id in CONFIRMATION_SCRIPT_IDS:
            return _ask_external_confirmation(
                grounded, outcome.decision, deps.registry, carrier
            )
        return to_graph_state(grounded)

    def validate_plan(state: OrchestratorGraphState) -> OrchestratorGraphState:
        current = from_graph_state(state)
        selection = carrier.selection
        assert selection is not None  # routing guarantees a selection exists
        workflow = deps.registry.lookup_workflow(selection.script_ref)
        try:
            if workflow is not None:
                plan = _compile_workflow(current.run_id, workflow, selection)
                carrier.workflow = workflow
            else:
                plan = compile_plan(
                    run_id=current.run_id,
                    script_ref=selection.script_ref,
                    arguments=dict(selection.arguments),
                    has_active_artifact=carrier.active is not None,
                )
        except PlanCompilationError as exc:
            error_code = _PLAN_FAILURE_CODES.get(exc.reason_code, exc.reason_code)
            failure = RunFailure(
                status=ExecutionStatus.INVALID,
                error_code=error_code,
                answer_tr=explain_refusal(error_code, str(exc)),
            )
            carrier.failure = failure
            return _stop(current, failure)

        carrier.plan = plan
        return to_graph_state(
            advance(
                current,
                Phase.PLAN_VALIDATION,
                plan_version=plan.plan_version,
                step_id=plan.steps[0].step_id,
            )
        )

    def execute_step(state: OrchestratorGraphState) -> OrchestratorGraphState:
        current_model = from_graph_state(state)
        current = (
            current_model
            if current_model.phase == Phase.RECIPE_EXECUTION
            else advance(current_model, Phase.RECIPE_EXECUTION)
        )
        selection = carrier.selection
        plan = carrier.plan
        assert selection is not None and plan is not None
        completed = list(current.completed_step_ids or [])
        step = plan.next_step(tuple(completed))
        if step is None:
            return to_graph_state(current)

        try:
            if step.step_kind == "tool":
                recorded = dispatch_recorded_tool_step(
                    step, prior_outputs=carrier.step_outputs
                )
                fingerprint = tool_execution_fingerprint(
                    step.tool_name,
                    dict(recorded["arguments"]),
                    tuple(recorded["input_pointer_hashes"]),
                )
                if fingerprint in carrier.spent_fingerprints:
                    raise RunFailure(
                        status=ExecutionStatus.ERROR,
                        error_code="execution_failed",
                        answer_tr=explain_refusal("execution_failed"),
                    )
                carrier.spent_fingerprints.append(fingerprint)
                carrier.step_outputs[step.step_id] = {
                    step.output_key: recorded["output_pointer"]
                }
                completed.append(step.step_id)
                pointer_updates: dict[str, object] = {
                    "execution_fingerprint": fingerprint,
                    "step_id": step.step_id,
                    "completed_step_ids": completed,
                    "last_tool_name": step.tool_name,
                }
                if step.output_key == "candidate_id":
                    pointer_updates["candidate_set_id"] = recorded["output_pointer"]
                return to_graph_state(current.model_copy(update=pointer_updates))

            if carrier.workflow is not None:
                return run_workflow_step(current, plan, step, completed)
            recipe_selection = selection
            if selection.script_ref != step.script_ref:
                recipe_selection = ExecuteSelection(
                    decision="execute",
                    script_ref=step.script_ref,
                    arguments=dict(step.arguments),
                )
            fingerprint = execution_fingerprint(
                recipe_selection.script_ref,
                dict(recipe_selection.arguments),
                _input_identities(deps.request),
            )
            if fingerprint in carrier.spent_fingerprints:
                raise RunFailure(
                    status=ExecutionStatus.ERROR,
                    error_code="execution_failed",
                    answer_tr=explain_refusal("execution_failed"),
                )
            payload = execute_recipe(
                run_id=current.run_id,
                selection=recipe_selection,
                warnings_tr=carrier.warnings_tr,
                request=deps.request,
                active=carrier.active,
                registry=deps.registry,
                repo_root=deps.repo_root,
            )
        except PlanCompilationError as exc:
            error_code = (
                "execution_failed"
                if exc.reason_code == "unregistered_tool"
                else exc.reason_code
            )
            failure = RunFailure(
                status=ExecutionStatus.ERROR
                if error_code == "execution_failed"
                else ExecutionStatus.INVALID,
                error_code=error_code,
                answer_tr=explain_refusal(error_code, str(exc)),
            )
            carrier.failure = failure
            return _stop(current, failure)
        except RunFailure as failure:
            carrier.failure = failure
            return _stop(current, failure)

        carrier.spent_fingerprints.append(fingerprint)
        carrier.payload = payload
        carrier.step_outputs[step.step_id] = {
            step.output_key: f"{current.run_id}:{step.step_id}"
        }
        completed.append(step.step_id)
        return to_graph_state(
            current.model_copy(
                update={
                    "execution_fingerprint": fingerprint,
                    "step_id": step.step_id,
                    "completed_step_ids": completed,
                }
            )
        )

    def run_workflow_step(current, plan, step, completed) -> OrchestratorGraphState:
        """One bounded-workflow step: execute, verify, publish, hand on.

        Unlike a single-recipe run, nothing waits for `finish`: a step's result
        becomes the next step's input, so it must be verified and immutable
        before anything reads it. A step that does not verify is not published,
        and the run stops there -- no later step and no final answer.
        """

        workflow = carrier.workflow
        assert workflow is not None
        try:
            step_active_ref = None
            for binding in step.input_bindings:
                if binding.target_argument != WORKFLOW_ACTIVE_BINDING:
                    raise PlanCompilationError(
                        "invalid_input_binding",
                        f"{step.step_id!r} iş akışında yalnız aktif tabloya bağlanabilir",
                    )
                step_active_ref = carrier.workflow_tables.get(binding.source_step_id)
                if step_active_ref is None:
                    raise RunFailure(
                        status=ExecutionStatus.ERROR,
                        error_code="execution_failed",
                        answer_tr=explain_refusal("execution_failed"),
                    )
            request = QuestionRequest(
                question_tr=deps.request.question_tr, active_artifact=step_active_ref
            )
            step_active = load_active_artifact(request, deps.artifact_store)
            step_selection = ExecuteSelection(
                decision="execute",
                script_ref=step.script_ref,
                arguments=dict(step.arguments),
            )
            fingerprint = execution_fingerprint(
                step.script_ref, dict(step.arguments), _input_identities(request)
            )
            if fingerprint in carrier.spent_fingerprints:
                raise RunFailure(
                    status=ExecutionStatus.ERROR,
                    error_code="execution_failed",
                    answer_tr=explain_refusal("execution_failed"),
                )
            payload = execute_recipe(
                run_id=current.run_id,
                selection=step_selection,
                warnings_tr=(),
                request=request,
                active=step_active,
                registry=deps.registry,
                repo_root=deps.repo_root,
            )
            index = [item.step_id for item in plan.steps].index(step.step_id)
            record = {
                "workflow": (
                    f"{workflow.spec.script_ref.script_id}@{workflow.spec.script_ref.version}"
                ),
                "step_id": step.step_id,
                "step_index": index + 1,
                "step_count": len(plan.steps),
                "previous_steps": [
                    {
                        "step_id": step_id,
                        "artifact_id": carrier.workflow_tables[step_id].artifact_id,
                        "version": carrier.workflow_tables[step_id].version,
                        "answer_tr": answer.answer_tr,
                    }
                    for step_id, answer in carrier.workflow_answers
                ],
            }
            payload = add_required_caveats(
                payload.model_copy(
                    update={
                        "evidence": {
                            **payload.evidence,
                            "workflow": record,
                            "lifecycle_state": StepLifecycleState.RUNNING.value,
                            "lifecycle_events": [
                                StepLifecycleState.PLANNED.value,
                                StepLifecycleState.RUNNING.value,
                            ],
                        }
                    }
                )
            )
            report = verify_recipe_payload(
                run_id=current.run_id,
                script_ref=step.script_ref,
                arguments=dict(step.arguments),
                payload=payload,
                verifier_ids=step.verifier_ids,
                requirement_ids=step.satisfies_requirement_ids,
                parent_rows=(
                    tuple(dict(row) for row in step_active.rows)
                    if step_active is not None
                    else None
                ),
                repo_root=deps.repo_root,
            )
            if completion_outcome(report) != "verified_answer":
                raise RunFailure(
                    status=ExecutionStatus.INCONCLUSIVE,
                    error_code=(
                        report.verified_limitation_code
                        or (report.blocking_failure_codes or ["workflow_step_unverified"])[0]
                    ),
                    answer_tr=(
                        f"İş akışının {index + 1}. adımı ({step.script_ref.script_id}) "
                        "bağımsız doğrulamayı geçmedi; bu adım ve sonraki adımlar "
                        "yayımlanmadı."
                    ),
                )
            verified = render_verified_payload(payload, report)
            verified = verified.model_copy(
                update={
                    "evidence": {
                        **verified.evidence,
                        "lifecycle_state": StepLifecycleState.PUBLISHED.value,
                        "lifecycle_events": [
                            StepLifecycleState.PLANNED.value,
                            StepLifecycleState.RUNNING.value,
                            StepLifecycleState.VERIFIED.value,
                            StepLifecycleState.PUBLISHED.value,
                        ],
                    }
                }
            )
            if index == len(plan.steps) - 1:
                sentences = [answer.answer_tr for _, answer in carrier.workflow_answers]
                sentences.append(verified.answer_tr)
                verified = verified.model_copy(
                    update={
                        "answer_tr": (
                            f"{len(plan.steps)} adımlı iş akışı tamamlandı; her adım "
                            "doğrulanıp ayrı bir tablo sürümü olarak yayımlandı.\n"
                            + "\n".join(
                                f"{number}. {sentence}"
                                for number, sentence in enumerate(sentences, start=1)
                            )
                        )
                    }
                )
            last = index == len(plan.steps) - 1
            answer = publish_recipe_payload(
                run_id=current.run_id,
                selection=step_selection,
                payload=verified,
                request=request,
                registry=deps.registry,
                artifact_store=deps.artifact_store,
                # Every step before this one verified and published, and this one
                # just did: the workflow completed. Its finding's strength stays
                # in the evidence grade (e.g. an `inconclusive` "no unusual
                # month"), so a run that worked is not reported as one that failed.
                answer_status=ExecutionStatus.OK if last else None,
            )
        except PlanCompilationError as exc:
            failure = RunFailure(
                status=ExecutionStatus.INVALID,
                error_code=exc.reason_code,
                answer_tr=explain_refusal(exc.reason_code, str(exc)),
            )
            carrier.failure = failure
            return _stop(current, failure)
        except (VerifierRegistryError, UnsafeSynthesis) as exc:
            failure = RunFailure(
                status=ExecutionStatus.INCONCLUSIVE,
                error_code="claim_rendering_blocked",
                answer_tr=explain_refusal("claim_rendering_blocked", str(exc)),
            )
            carrier.failure = failure
            return _stop(current, failure)
        except RunFailure as failure:
            carrier.failure = failure
            return _stop(current, failure)

        table = next((ref for ref in answer.artifacts if ref.kind == "table"), None)
        if table is None:
            failure = RunFailure(
                status=ExecutionStatus.ERROR,
                error_code="execution_failed",
                answer_tr=explain_refusal("execution_failed"),
            )
            carrier.failure = failure
            return _stop(current, failure)
        carrier.spent_fingerprints.append(fingerprint)
        carrier.workflow_tables[step.step_id] = ActiveArtifactRef(
            artifact_id=table.artifact_id, version=table.version
        )
        carrier.workflow_answers.append((step.step_id, answer))
        carrier.published_artifacts.append(table)
        carrier.step_outputs[step.step_id] = {
            step.output_key: f"{table.artifact_id}@v{table.version:04d}"
        }
        completed.append(step.step_id)
        return to_graph_state(
            current.model_copy(
                update={
                    "execution_fingerprint": fingerprint,
                    "step_id": step.step_id,
                    "completed_step_ids": completed,
                }
            )
        )

    def finish(state: OrchestratorGraphState) -> OrchestratorGraphState:
        current = advance(from_graph_state(state), Phase.RESULT_VERIFICATION)
        if carrier.workflow is not None:
            # Every step was verified and published as it ran; the last step's
            # published answer is the run's answer and its table the product.
            _, answer = carrier.workflow_answers[-1]
            carrier.answer = answer
            table = next((ref for ref in answer.artifacts if ref.kind == "table"), None)
            current = advance(current, Phase.EVIDENCE_BINDING)
            current = advance(current, Phase.SYNTHESIS)
            return to_graph_state(
                advance(
                    current,
                    Phase.COMPLETED,
                    produced_artifact=(
                        ArtifactPointer(artifact_id=table.artifact_id, version=table.version)
                        if table is not None
                        else None
                    ),
                )
            )
        selection, payload, plan = carrier.selection, carrier.payload, carrier.plan
        assert selection is not None and payload is not None and plan is not None
        step = recipe_step_for_payload(plan)
        try:
            payload = add_required_caveats(payload)
            report = verify_recipe_payload(
                run_id=current.run_id,
                script_ref=step.script_ref,
                arguments=dict(
                    selection.arguments
                    if selection.script_ref == step.script_ref
                    else step.arguments
                ),
                payload=payload,
                verifier_ids=step.verifier_ids,
                requirement_ids=step.satisfies_requirement_ids,
                parent_rows=(
                    tuple(dict(row) for row in carrier.active.rows)
                    if carrier.active is not None
                    else None
                ),
                requested_reference_month=carrier.requested_reference_month,
                repo_root=deps.repo_root,
            )
        except (VerifierRegistryError, UnsafeSynthesis) as exc:
            failure = RunFailure(
                status=ExecutionStatus.ERROR,
                error_code="verifier_not_registered",
                answer_tr=explain_refusal("verifier_not_registered", str(exc)),
            )
            carrier.failure = failure
            return _stop(current, failure)

        current = current.model_copy(
            update={"verification_report_id": report.report_id}
        )
        outcome = completion_outcome(report)
        if outcome == "verified_limitation":
            limitation_code = report.verified_limitation_code or "data_limitation"
            try:
                answer = publish_verified_limitation(
                    run_id=current.run_id,
                    selection=selection,
                    payload=payload,
                    limitation_code=limitation_code,
                    request=deps.request,
                    registry=deps.registry,
                    artifact_store=deps.artifact_store,
                    extra_artifacts=tuple(carrier.published_artifacts),
                )
            except RunFailure:
                answer = AnswerResponse(
                    run_id=current.run_id,
                    status=ExecutionStatus.INCONCLUSIVE,
                    selected_script=selection.script_ref,
                    answer_tr=explain_refusal(limitation_code),
                    artifacts=list(carrier.published_artifacts),
                    sources=list(payload.result.sources),
                    warnings_tr=list(payload.result.warnings_tr),
                    error_code=limitation_code,
                )
            carrier.answer = answer
            carrier.published_artifacts = list(answer.artifacts)
            table = next((ref for ref in answer.artifacts if ref.kind == "table"), None)
            produced = (
                ArtifactPointer(artifact_id=table.artifact_id, version=table.version)
                if table is not None
                else current.document_artifact
            )
            return to_graph_state(
                advance(
                    current,
                    Phase.INCONCLUSIVE,
                    error_code=limitation_code,
                    produced_artifact=produced,
                )
            )
        if outcome == "unverified_failure" or not report.safe_to_synthesize:
            failure = RunFailure(
                status=ExecutionStatus.INCONCLUSIVE,
                error_code=report.blocking_failure_codes[0],
                answer_tr="Sonuç bağımsız doğrulama kontrollerini geçmedi; yayımlanmadı.",
            )
            carrier.failure = failure
            return _stop(current, failure)

        current = advance(current, Phase.EVIDENCE_BINDING)
        try:
            verified_payload = render_verified_payload(payload, report)
        except UnsafeSynthesis as exc:
            failure = RunFailure(
                status=ExecutionStatus.INCONCLUSIVE,
                error_code="claim_rendering_blocked",
                answer_tr=explain_refusal("claim_rendering_blocked", str(exc)),
            )
            carrier.failure = failure
            return _stop(current, failure)
        current = advance(current, Phase.SYNTHESIS)
        try:
            answer = publish_recipe_payload(
                run_id=current.run_id,
                selection=selection,
                payload=verified_payload,
                request=deps.request,
                registry=deps.registry,
                artifact_store=deps.artifact_store,
            )
        except RunFailure as failure:
            carrier.failure = failure
            return _stop(current, failure)
        carrier.answer = answer
        table = next((ref for ref in answer.artifacts if ref.kind == "table"), None)
        current = advance(
            current,
            Phase.COMPLETED,
            produced_artifact=(
                ArtifactPointer(artifact_id=table.artifact_id, version=table.version)
                if table is not None
                else None
            ),
        )
        return to_graph_state(current)

    def acquire_data(state: OrchestratorGraphState) -> OrchestratorGraphState:
        current = from_graph_state(state)
        route = carrier.pending_acquisition
        if route is None:
            failure = RunFailure(
                status=ExecutionStatus.INVALID,
                error_code="acquisition_unavailable",
                answer_tr=explain_refusal("acquisition_unavailable"),
            )
            carrier.failure = failure
            return _stop(current, failure)

        fingerprint = (
            f"acquire:{route.source_id}:{route.dataset_id}:{','.join(route.series_codes)}"
        )
        if fingerprint in _spent_acquisitions(current, carrier):
            failure = RunFailure(
                status=ExecutionStatus.INVALID,
                error_code="acquisition_budget_exhausted",
                answer_tr=explain_refusal("acquisition_budget_exhausted"),
            )
            carrier.failure = failure
            return _stop(current, failure)

        # Check adapter & confirmation policy
        try:
            adapter = get_source_adapter(route.source_id, repo_root=deps.repo_root)
        except LakehouseError as exc:
            failure = RunFailure(
                status=ExecutionStatus.INVALID,
                error_code="acquisition_unavailable",
                answer_tr=explain_refusal("acquisition_unavailable", str(exc)),
            )
            carrier.failure = failure
            return _stop(current, failure)

        # How this source spells a date is the source's own business, declared
        # beside the rest of its policy. Asking the user to confirm one window
        # and then fetching another is the failure this single computation
        # exists to prevent, so the proposal and the request share it.
        confirmed_arguments = current.arguments or {}
        try:
            source_cfg = load_source_config(deps.repo_root, route.source_id)
            window_start, window_end = format_fetch_window(
                route.fetch_start_month,
                route.fetch_end_month,
                fetch_date_format(source_cfg, route.source_id),
                route.source_id,
            )
        except LakehouseError as exc:
            failure = RunFailure(
                status=ExecutionStatus.ERROR,
                error_code=exc.error_code,
                answer_tr=explain_refusal(exc.error_code, str(exc)),
            )
            carrier.failure = failure
            return _stop(current, failure)
        start_date = str(confirmed_arguments.get("start_date") or window_start)
        end_date = str(confirmed_arguments.get("end_date") or window_end)

        is_confirmed = bool(
            (current.confirmed_facts or {}).get("acquisition_confirmed")
        )
        if adapter.policy.require_confirmation and not is_confirmed:
            return _ask_acquisition_confirmation(
                current,
                {
                    "source_id": route.source_id,
                    "dataset_id": route.dataset_id,
                    "series_codes": list(route.series_codes),
                    "start_date": start_date,
                    "end_date": end_date,
                    "unit": route.unit,
                },
                carrier,
            )

        carrier.spent_fingerprints.append(fingerprint)
        spent_after = [*(current.spent_acquisitions or []), fingerprint]

        # Through the public tool, not around it. The boundary is what turns a
        # library error into a typed refusal, caps what the run can see of the
        # result and records the call; a direct call to `acquire_series` would
        # fetch from the outside world with none of that on the record.
        call = run_acquire_source_series(
            AcquireToolRequest(
                source_id=route.source_id,
                dataset_id=route.dataset_id,
                series_id=route.target_series_id,
                series_codes=route.series_codes,
                start_date=start_date,
                end_date=end_date,
                unit=route.unit,
                frequency=route.target_frequency,
                confirmed=True,
            ),
            repo_root=deps.repo_root,
        )
        if call.result.status is not ExecutionStatus.OK or call.acquisition_result is None:
            error_code = call.result.error_code or "acquisition_unavailable"
            failure = RunFailure(
                status=call.result.status,
                error_code=error_code,
                answer_tr=explain_refusal(error_code),
            )
            carrier.failure = failure
            return _stop(current, failure)
        acq_result = call.acquisition_result

        # The address the bytes came from, as recorded by the fetch. There is no
        # fallback: a plausible-looking source URL that nobody fetched from is
        # provenance invented to satisfy a check, which is worse than the check
        # failing.
        reg_input = AcquiredSeriesRegistration(
            series_id=route.target_series_id,
            source=route.source_id,
            official_series_code=route.series_codes[0] if route.series_codes else "",
            series_name=route.series_name,
            target_frequency=route.target_frequency,
            unit=route.unit,
            stock_or_flow=route.stock_or_flow,
            source_url=acq_result.bronze_ref.request_url,
            aliases=route.aliases,
        )
        try:
            reg_meta = register_acquired_series(
                deps.repo_root,
                acq_result,
                registration=reg_input,
            )
        except (LakehouseError, CatalogError) as exc:
            failure = RunFailure(
                status=ExecutionStatus.ERROR,
                error_code="execution_failed",
                answer_tr=explain_refusal("execution_failed", str(exc)),
            )
            carrier.failure = failure
            return _stop(current, failure)

        if hasattr(load_datasets, "cache_clear"):
            load_datasets.cache_clear()
        catalog_revision = compute_catalog_revision(deps.repo_root)

        updated_catalog = load_catalog(deps.repo_root)
        miss_query = carrier.acquisition_miss_query or route.series_name
        resolved = resolve_series(miss_query, catalog=updated_catalog)
        if resolved.verdict != "exact":
            resolved = resolve_series(route.target_series_id, catalog=updated_catalog)
            if resolved.verdict != "exact":
                failure = RunFailure(
                    status=ExecutionStatus.INVALID,
                    error_code="series_not_registered",
                    answer_tr=explain_refusal("series_not_registered"),
                )
                carrier.failure = failure
                return _stop(current, failure)

        resolved_series_id = resolved.series_id or route.target_series_id
        cov_start = reg_meta.coverage_start or "2021-01"
        cov_end = reg_meta.coverage_end or "2026-06"
        if carrier.selection is None:
            carrier.selection = ExecuteSelection(
                decision="execute",
                script_ref=deps.registry.resolve_ref(
                    _FALLBACK_ACQUIRED_SERIES_RECIPE
                ),
                arguments={
                    "series_queries": [resolved_series_id],
                    "start_month": cov_start,
                    "end_month": cov_end,
                },
            )
        else:
            args = dict(carrier.selection.arguments)
            if "series_queries" in args and isinstance(args["series_queries"], list):
                match_set = {
                    miss_query,
                    route.series_name,
                    route.target_series_id,
                    *route.tokens,
                    *route.aliases,
                }
                args["series_queries"] = [
                    resolved_series_id if q in match_set else q
                    for q in args["series_queries"]
                ]
            if "start_month" in args and (
                not args["start_month"] or args["start_month"] < cov_start
            ):
                args["start_month"] = cov_start
            if "end_month" in args and (
                not args["end_month"] or args["end_month"] > cov_end
            ):
                args["end_month"] = cov_end
            carrier.selection = ExecuteSelection(
                decision="execute",
                script_ref=carrier.selection.script_ref,
                arguments=args,
            )

        grounded = advance(
            current,
            Phase.METHOD_GROUNDING,
            catalog_revision=catalog_revision,
            spent_acquisitions=spent_after,
            last_tool_name=ACQUIRE_SOURCE_SERIES_TOOL_NAME,
            selection=ScriptPointer(
                script_id=carrier.selection.script_ref.script_id,
                version=carrier.selection.script_ref.version,
            ),
            arguments=dict(carrier.selection.arguments),
        )
        return to_graph_state(grounded)

    return _GraphNodes(
        select_recipe, validate_plan, execute_step, finish, acquire_data
    )


#: The only input binding a bounded-workflow recipe step accepts: the previous
#: step's published table becomes this step's active artifact.
WORKFLOW_ACTIVE_BINDING = "active_artifact"


def _compile_workflow(
    run_id: str, workflow: RegisteredWorkflow, selection: ExecuteSelection
) -> CompiledPlan:
    """Turn a selected workflow into its code-owned steps, or refuse.

    The model's arguments reach only the workflow's closed parameter model;
    the steps come from `build_steps`, never from the model.
    """

    try:
        params = workflow.params_model.model_validate(dict(selection.arguments))
    except ValueError as exc:
        raise PlanCompilationError("arguments_invalid", str(exc)) from exc
    return compile_typed_plan(
        run_id=run_id,
        steps=workflow.build_steps(params),
        requirement_ids=workflow.requirement_ids,
    )


def _ask_external_confirmation(
    grounded: RunStateModel,
    decision: ExecuteSelection,
    registry: ScriptRegistry,
    carrier: _RunCarrier,
) -> OrchestratorGraphState:
    """Pause before fetching and show the model's proposal to the user.

    The proposal is validated first, so the user is never asked to approve
    parameters the recipe would refuse anyway. Whatever the model said about
    `confirmed` is dropped here; only the user's answer can set it.
    """

    proposal = {
        key: value for key, value in decision.arguments.items() if key != "confirmed"
    }
    try:
        registry.lookup(decision.script_ref).params_model.model_validate(proposal)
    except ValueError:
        failure = RunFailure(
            status=ExecutionStatus.INVALID,
            error_code="arguments_invalid",
            answer_tr=explain_refusal("arguments_invalid"),
        )
        carrier.failure = failure
        return _stop(grounded, failure)

    # Evaluate risky operation with Lakehouse approval policy
    approval = evaluate_approval(
        DecisionKind.EXTERNAL_FETCH,
        impact_details={"target_url": proposal.get("url"), **proposal},
    )
    if approval is None:
        raise RuntimeError("External fetch approval policy unexpectedly auto-allowed")

    resume_token = f"resume_{secrets.token_urlsafe(32)}"
    question = (
        f"{approval.title_tr}\n{approval.summary_tr}\n\n"
        + _external_confirmation_question(proposal)
    )
    carrier.clarification = ClarificationView(
        clarification_id=EXTERNAL_CONFIRM_ID,
        question_tr=question,
        reason_code="unclear_measure",
        choices=approval.options,
        resume_token=resume_token,
    )
    return to_graph_state(
        advance(
            grounded,
            Phase.WAITING_FOR_USER,
            selection=ScriptPointer(
                script_id=decision.script_ref.script_id,
                version=decision.script_ref.version,
            ),
            arguments=proposal,
            pending_clarification=PendingClarificationPointer(
                clarification_id=EXTERNAL_CONFIRM_ID,
                reason_code="unclear_measure",
                question_tr=question,
                choice_ids=tuple(
                    choice.choice_id for choice in approval.options
                ),
                resume_token_sha256=hashlib.sha256(
                    resume_token.encode("utf-8")
                ).hexdigest(),
            ),
        )
    )


def _ask_acquisition_confirmation(
    state: RunStateModel,
    arguments: dict[str, object],
    carrier: "_RunCarrier",
) -> OrchestratorGraphState:
    """Pause for the user before a registered source is fetched from.

    The twin of `_ask_external_confirmation`, kept separate because the thing
    being confirmed is different in kind. That one confirms a recipe, so its
    arguments are validated by the recipe's params model and recorded in
    `selection`. This one confirms a tool call against a source, so it is
    validated by the tool's request model and recorded in `acquisition_request`.
    Folding them together is what made a source id masquerade as a script id.
    """

    proposal = {key: value for key, value in arguments.items() if key != "confirmed"}
    try:
        AcquireToolRequest.model_validate(proposal)
    except ValueError:
        failure = RunFailure(
            status=ExecutionStatus.INVALID,
            error_code="arguments_invalid",
            answer_tr=explain_refusal("arguments_invalid"),
        )
        carrier.failure = failure
        return _stop(state, failure)

    approval = evaluate_approval(
        DecisionKind.EXTERNAL_FETCH,
        impact_details={
            "target_url": "source:{0}/{1}".format(
                proposal.get("source_id"), proposal.get("dataset_id")
            ),
            **proposal,
        },
    )
    if approval is None:
        raise RuntimeError("External fetch approval policy unexpectedly auto-allowed")

    resume_token = "resume_" + secrets.token_urlsafe(32)
    question = (
        approval.title_tr
        + chr(10)
        + approval.summary_tr
        + chr(10) * 2
        + _acquisition_confirmation_question(proposal)
    )
    carrier.clarification = ClarificationView(
        clarification_id=EXTERNAL_CONFIRM_ID,
        question_tr=question,
        reason_code="unclear_measure",
        choices=approval.options,
        resume_token=resume_token,
    )
    return to_graph_state(
        advance(
            state,
            Phase.WAITING_FOR_USER,
            acquisition_request=proposal,
            pending_clarification=PendingClarificationPointer(
                clarification_id=EXTERNAL_CONFIRM_ID,
                reason_code="unclear_measure",
                question_tr=question,
                choice_ids=tuple(choice.choice_id for choice in approval.options),
                resume_token_sha256=hashlib.sha256(
                    resume_token.encode("utf-8")
                ).hexdigest(),
            ),
        )
    )


def _still_running(state: OrchestratorGraphState) -> bool:
    return state.get("phase") not in {
        Phase.INCONCLUSIVE.value,
        Phase.COMPLETED.value,
        Phase.WAITING_FOR_USER.value,
    }


def build_orchestrator_graph(
    deps: RunDependencies,
    carrier: _RunCarrier,
    checkpointer,
    *,
    entry: str = "select_recipe",
):
    """Wire the five nodes. Any node may stop the run; none may skip a phase.

    `entry` is `validate_plan` when a confirmed proposal resumes;
    `entry` is `acquire_data` when a confirmed acquisition resumes.
    """

    from langgraph.graph import END, START, StateGraph

    nodes = _build_nodes(deps, carrier)

    builder = StateGraph(OrchestratorGraphState)
    builder.add_node("select_recipe", nodes.select_recipe)
    builder.add_node("acquire_data", nodes.acquire_data)
    builder.add_node("validate_plan", nodes.validate_plan)
    builder.add_node("execute_step", nodes.execute_step)
    builder.add_node("finish", nodes.finish)

    builder.add_edge(START, entry)

    def route_after_select(state: OrchestratorGraphState) -> str:
        if not _still_running(state):
            return END
        if state.get("phase") == Phase.DATA_ACQUISITION.value:
            return "acquire_data"
        return "validate_plan"

    def route_after_acquire(state: OrchestratorGraphState) -> str:
        if not _still_running(state):
            return END
        return "validate_plan"

    builder.add_conditional_edges(
        "select_recipe",
        route_after_select,
        {"acquire_data": "acquire_data", "validate_plan": "validate_plan", END: END},
    )
    builder.add_conditional_edges(
        "acquire_data",
        route_after_acquire,
        {"validate_plan": "validate_plan", END: END},
    )
    builder.add_conditional_edges(
        "validate_plan",
        lambda state: "execute_step" if _still_running(state) else END,
        {"execute_step": "execute_step", END: END},
    )

    def route_after_execute(state: OrchestratorGraphState) -> str:
        if not _still_running(state):
            return END
        plan = carrier.plan
        if plan is None:
            return "finish"
        completed = tuple(state.get("completed_step_ids") or [])
        nxt = next_graph_node_after_step(
            plan, completed, still_running=True
        )
        return END if nxt == "end" else nxt

    builder.add_conditional_edges(
        "execute_step",
        route_after_execute,
        {"execute_step": "execute_step", "finish": "finish", END: END},
    )
    builder.add_edge("finish", END)
    return builder.compile(checkpointer=checkpointer)


def _published_answer(
    artifact_store: ArtifactStore, pointer: ArtifactPointer
) -> AnswerResponse:
    """Read a finished run's answer back from its immutable artifact version.

    The path comes from the store rather than from `repo_root`: the store is the
    one that knows where artifacts live, and tests point it elsewhere.
    """
    result_path = (
        artifact_store.root
        / pointer.artifact_id
        / f"v{pointer.version:04d}"
        / "result.json"
    )
    return AnswerResponse.model_validate(
        json.loads(result_path.read_text(encoding="utf-8"))
    )


Q20_CLARIFICATION_ID = "clarify_q20_entity"
Q20_QUESTION_TR = "BIST 100'ü mü, URL'deki XTUMY endeksini mi kullanalım?"
Q20_CHOICES = (
    ClarificationOption(choice_id="bist100", label_tr="BIST 100"),
    ClarificationOption(choice_id="xtumy", label_tr="URL'deki XTUMY"),
)


def _is_q20_entity_conflict(question_tr: str) -> bool:
    """Detect the pinned BIST 100/XTUMY conflict without fetching the URL."""

    lowered = question_tr.casefold()
    return bool(
        re.search(r"\bbist\s*100\b", lowered)
        and re.search(r"(?:/|\b)xtumy\b", lowered)
    )


def _q20_answer(
    *, run_id: str, entity: str, session_revision: int | None
) -> AnswerResponse:
    label = "BIST 100" if entity == "bist100" else "XTUMY"
    return AnswerResponse(
        run_id=run_id,
        status=ExecutionStatus.INCONCLUSIVE,
        answer_tr=(
            f"{label} seçimi kaydedildi. Soru ile bağlantıdaki endeks farklıydı, "
            "bu yüzden hangisini kastettiğinizi size sordum. Seçtiğiniz endeks "
            "için kayıtlı bir veri hattım olmadığından hesap yapmadım; iki "
            "endeksten birini diğerinin yerine kullanmak, sorduğunuz sorunun "
            "cevabı olmazdı."
        ),
        sources=["https://www.borsaistanbul.com/endeks/xtumy"],
        error_code="data_limitation",
        session_revision=session_revision,
    )


def _build_q20_graph(checkpointer):
    """Build the no-script clarification graph proven by the W-1 spike."""

    from langgraph.graph import END, START, StateGraph
    from langgraph.types import interrupt

    def await_clarification(
        state: OrchestratorGraphState,
    ) -> OrchestratorGraphState:
        current = from_graph_state(state)
        pending = current.pending_clarification
        if pending is None:
            raise ValueError("Bekleyen netleştirme bulunamadı")
        raw = interrupt(
            {
                "clarification_id": pending.clarification_id,
                "reason_code": pending.reason_code,
                "question_tr": pending.question_tr,
                "choice_ids": list(pending.choice_ids),
            }
        )
        answer = ClarificationAnswer.model_validate(raw)
        if answer.clarification_id != pending.clarification_id:
            raise ValueError("Netleştirme kimliği bekleyen soruyla uyuşmuyor")
        if answer.selected_choice_id not in pending.choice_ids:
            raise ValueError("Netleştirme seçeneği kayıtlı değil")
        token_hash = hashlib.sha256(answer.resume_token.encode("utf-8")).hexdigest()
        if not secrets.compare_digest(token_hash, pending.resume_token_sha256):
            raise ValueError("Netleştirme devam anahtarı geçerli değil")
        return to_graph_state(
            advance(
                current,
                Phase.INCONCLUSIVE,
                pending_clarification=None,
                confirmed_facts={"entity": answer.selected_choice_id},
                error_code="data_limitation",
            )
        )

    builder = StateGraph(OrchestratorGraphState)
    builder.add_node("await_clarification", await_clarification)
    builder.add_edge(START, "await_clarification")
    builder.add_edge("await_clarification", END)
    return builder.compile(checkpointer=checkpointer)


def _start_q20_clarification(
    *,
    identity: str,
    session: str,
    command: str,
    hashed_question: str,
    reservation: Any,
    store: OrchestratorStateStore,
    database: Path,
) -> AnswerResponse:
    from langgraph.checkpoint.sqlite import SqliteSaver

    # ``token_urlsafe`` may legally begin with ``-``.  The token is also used
    # by the restart/CLI path, where a leading dash is parsed as another
    # command-line option instead of the value of ``--resume-token``.  A fixed
    # alphanumeric prefix keeps the capability opaque while making every
    # generated token safe to transport through that boundary.
    resume_token = f"resume_{secrets.token_urlsafe(32)}"
    before = store.read_session(session)
    pending = PendingClarificationPointer(
        clarification_id=Q20_CLARIFICATION_ID,
        reason_code="conflicting_entity",
        question_tr=Q20_QUESTION_TR,
        choice_ids=tuple(choice.choice_id for choice in Q20_CHOICES),
        resume_token_sha256=hashlib.sha256(resume_token.encode("utf-8")).hexdigest(),
    )
    initial = RunStateModel(
        run_id=identity,
        session_id=session,
        command_id=command,
        domain_revision=reservation.session_revision,
        phase=Phase.WAITING_FOR_USER,
        question_sha256=hashed_question,
        pending_clarification=pending,
        input_artifact=(
            ArtifactPointer.model_validate(before.active_artifact)
            if before.active_artifact else None
        ),
    )
    try:
        with SqliteSaver.from_conn_string(str(database)) as saver:
            graph = _build_q20_graph(saver)
            graph.invoke(
                to_graph_state(initial),
                config={"configurable": {"thread_id": identity}},
            )
        updated = store.apply_command(
            command,
            active_artifact=before.active_artifact,
            pending_run_id=identity,
            last_run_id=before.last_run_id,
        )
    except Exception:
        store.fail_command(command)
        raise
    return AnswerResponse(
        run_id=identity,
        status=ExecutionStatus.INCONCLUSIVE,
        answer_tr=Q20_QUESTION_TR,
        warnings_tr=["Herhangi bir script çalıştırılmadan önce endeks çelişkisi çözümlenmeli."],
        error_code="clarification_required",
        session_revision=updated.revision,
        clarification=ClarificationView(
            clarification_id=Q20_CLARIFICATION_ID,
            question_tr=Q20_QUESTION_TR,
            reason_code="conflicting_entity",
            choices=Q20_CHOICES,
            resume_token=resume_token,
        ),
    )


def _replay(
    artifact_store: ArtifactStore, database: Path, reservation: Any
) -> AnswerResponse:
    """Answer a resubmitted command from the run it already produced."""
    if reservation.status != "applied":
        raise RunFailure(
            status=ExecutionStatus.INVALID,
            error_code="duplicate_command",
            answer_tr="Bu istek zaten gönderildi; sonucu bekleniyor.",
        )

    from langgraph.checkpoint.sqlite import SqliteSaver

    with SqliteSaver.from_conn_string(str(database)) as saver:
        snapshot = saver.get({"configurable": {"thread_id": reservation.run_id}})
    state = from_graph_state(snapshot["channel_values"]) if snapshot else None
    if state is None:
        raise RunFailure(
            status=ExecutionStatus.INVALID,
            error_code="duplicate_command",
            answer_tr="Bu isteğin kayıtlı sonucu okunamadı.",
        )
    if state.produced_artifact is None:
        entity = (state.confirmed_facts or {}).get("entity")
        if state.error_code == "data_limitation" and isinstance(entity, str):
            return _q20_answer(
                run_id=state.run_id,
                entity=entity,
                session_revision=reservation.applied_revision,
            )
        raise RunFailure(
            status=ExecutionStatus.INCONCLUSIVE,
            error_code="clarification_already_pending",
            answer_tr="Bu istek için bir netleştirme cevabı bekleniyor.",
        )
    answer = _published_answer(artifact_store, state.produced_artifact)
    return answer.model_copy(update={"session_revision": reservation.applied_revision})


def answer_question(
    request: QuestionRequest,
    *,
    selector: Selector,
    registry: ScriptRegistry,
    artifact_store: ArtifactStore,
    repo_root: Path,
    run_id: str | None = None,
    session_id: str | None = None,
    command_id: str | None = None,
    expected_revision: int | None = None,
    database_path: Path | None = None,
    rate_limiter: IdentityRateLimiter | None = None,
    concurrency_guard: GlobalConcurrencyGuard | None = None,
    as_of_date: date | str | None = None,
) -> AnswerResponse:
    """Run one question through the graph, under a once-only command.

    The command is reserved before any work starts and closed afterwards, so a
    double submit answers from the first run and a stale screen is refused
    rather than allowed to overwrite a newer table.
    """

    from langgraph.checkpoint.sqlite import SqliteSaver

    identity = run_id or f"run_{uuid.uuid4().hex}"
    session = session_id or f"session_{uuid.uuid4().hex}"
    # Without a caller-supplied id the run is its own command: retrying the same
    # run id is a resubmission, a fresh one is a new question.
    command = command_id or identity

    # `repo_root` locates the datasets the recipes read; the state database is
    # separable so a test can keep its checkpoints out of the working tree.
    database = database_path or repo_root / DATABASE_RELATIVE_PATH
    store = OrchestratorStateStore(database)
    store.initialise()

    hashed_question = question_sha256(request.question_tr)
    payload_hash = hashlib.sha256(
        json.dumps(
            {
                "question_sha256": hashed_question,
                "active_artifact": (
                    request.active_artifact.model_dump(mode="json")
                    if request.active_artifact is not None
                    else None
                ),
            },
            sort_keys=True,
        ).encode("utf-8")
    ).hexdigest()

    try:
        reservation = store.reserve_command(
            command_id=command,
            session_id=session,
            run_id=identity,
            event_type="ask_question",
            payload_hash=payload_hash,
            expected_revision=expected_revision,
        )
    except RevisionConflict as conflict:
        return failure_response(
            identity,
            RunFailure(
                status=ExecutionStatus.INVALID,
                error_code=conflict.error_code,
                answer_tr="Ekrandaki tablo güncelliğini yitirdi; sayfayı yenileyin.",
            ),
            session_revision=conflict.actual,
        )

    if reservation.is_replay:
        try:
            return _replay(artifact_store, database, reservation)
        except RunFailure as failure:
            return failure_response(
                reservation.run_id,
                failure,
                session_revision=reservation.applied_revision,
            )

    if _is_q20_entity_conflict(request.question_tr):
        return _start_q20_clarification(
            identity=identity,
            session=session,
            command=command,
            hashed_question=hashed_question,
            reservation=reservation,
            store=store,
            database=database,
        )

    # GUVENLIK_GUARDRAIL_PLANI.md section 8: a rejected request must not start
    # inference. Checked here, after the replay/Q20 shortcuts (neither is new
    # work) and before anything expensive -- a replay or a stale-screen
    # refusal above never touches either budget.
    limiter = rate_limiter or _DEFAULT_RATE_LIMITER
    guard = concurrency_guard or _DEFAULT_CONCURRENCY_GUARD
    try:
        limiter.check_and_record(session)
        guard.acquire()
    except (RateLimitExceeded, ConcurrencyLimitExceeded):
        store.fail_command(command)
        return failure_response(
            identity,
            RunFailure(
                status=ExecutionStatus.INVALID,
                error_code="rate_limited",
                answer_tr=explain_refusal("rate_limited"),
            ),
            session_revision=reservation.session_revision,
        )

    deps = RunDependencies(
        request=request,
        selector=selector,
        registry=registry,
        artifact_store=artifact_store,
        repo_root=repo_root,
    )
    carrier = _RunCarrier()
    # Today, decided here and written down, rather than asked of the clock
    # wherever a dataset happens to be read. Every staleness verdict in this run
    # is measured against this one date, and a replay reads it back.
    run_as_of = _resolve_as_of(as_of_date)
    initial = RunStateModel(
        run_id=identity,
        session_id=session,
        command_id=command,
        domain_revision=reservation.session_revision,
        phase=Phase.CLASSIFY,
        question_sha256=hashed_question,
        as_of_date=run_as_of.isoformat(),
    )

    try:
        with SqliteSaver.from_conn_string(str(database)) as saver:
            graph = build_orchestrator_graph(deps, carrier, saver)
            with freshness_context(run_as_of):
                graph.invoke(
                    to_graph_state(initial),
                    config={"configurable": {"thread_id": identity}},
                )
    except Exception:
        store.fail_command(command)
        raise
    finally:
        guard.release()

    if carrier.clarification is not None:
        before = store.read_session(session)
        try:
            updated = store.apply_command(
                command,
                active_artifact=before.active_artifact,
                pending_run_id=identity,
                last_run_id=before.last_run_id,
            )
        except Exception:
            store.fail_command(command)
            raise
        return AnswerResponse(
            run_id=identity,
            status=ExecutionStatus.INCONCLUSIVE,
            selected_script=carrier.selection.script_ref if carrier.selection else None,
            answer_tr=carrier.clarification.question_tr,
            warnings_tr=[
                "Dış kaynaktan veri, önerilen anlamlar onaylanmadan alınmaz."
            ],
            error_code="clarification_required",
            session_revision=updated.revision,
            clarification=carrier.clarification,
        )

    return _close_run(
        store,
        command=command,
        run_id=identity,
        carrier=carrier,
        previous_active=(
            {
                "artifact_id": deps.request.active_artifact.artifact_id,
                "version": deps.request.active_artifact.version,
            }
            if deps.request.active_artifact is not None
            else None
        ),
        failure_revision=reservation.session_revision,
    )


def _pause_response(
    store: OrchestratorStateStore,
    *,
    command: str,
    run_id: str,
    carrier: "_RunCarrier",
    previous_active: dict[str, object] | None,
) -> AnswerResponse:
    """Answer a run that stopped to ask the user something.

    A resumed run may stop again: settling which source to use does not
    authorise fetching from it. Both resume paths go through here so a second
    pause is a question rather than the unfinished run `_close_run` would
    otherwise report as a defect.
    """

    assert carrier.clarification is not None
    try:
        updated = store.apply_command(
            command,
            active_artifact=previous_active,
            pending_run_id=run_id,
            last_run_id=None,
        )
    except Exception:
        store.fail_command(command)
        raise
    return AnswerResponse(
        run_id=run_id,
        status=ExecutionStatus.INCONCLUSIVE,
        selected_script=carrier.selection.script_ref if carrier.selection else None,
        answer_tr=carrier.clarification.question_tr,
        warnings_tr=["Dış kaynaktan veri, önerilen anlamlar onaylanmadan alınmaz."],
        error_code="clarification_required",
        session_revision=updated.revision,
        clarification=carrier.clarification,
    )


def _close_run(
    store: OrchestratorStateStore,
    *,
    command: str,
    run_id: str,
    carrier: _RunCarrier,
    previous_active: dict[str, object] | None,
    failure_revision: int | None,
) -> AnswerResponse:
    """Record a finished run on the session and answer with its revision."""

    if carrier.answer is None:
        store.fail_command(command)
        failure = carrier.failure or RunFailure(
            status=ExecutionStatus.ERROR,
            error_code="execution_failed",
            answer_tr="Script çalıştırılırken beklenmeyen bir hata oluştu.",
        )
        return failure_response(run_id, failure, session_revision=failure_revision)

    produced = next(
        (ref for ref in carrier.answer.artifacts if ref.kind == "table"), None
    )
    if produced is not None and carrier.answer.error_code is None:
        active = {"artifact_id": produced.artifact_id, "version": produced.version}
    else:
        active = previous_active
    updated_session = store.apply_command(
        command,
        active_artifact=active,
        pending_run_id=None,
        last_run_id=run_id,
    )
    return carrier.answer.model_copy(
        update={"session_revision": updated_session.revision}
    )


def _clarification_rejection(
    answer: ClarificationAnswer, *, database: Path, run_id: str
) -> str | None:
    """Return why this answer may not be accepted, or `None` if it may.

    Reads the pending question straight from the checkpoint rather than
    trusting anything the caller supplied alongside the answer.
    """

    from langgraph.checkpoint.sqlite import SqliteSaver

    with SqliteSaver.from_conn_string(str(database)) as saver:
        snapshot = saver.get({"configurable": {"thread_id": run_id}})
    # An interrupted checkpoint also carries LangGraph's own channels, so the
    # strict state model is given only the fields it declares.
    stored = snapshot["channel_values"] if snapshot else {}
    state = {
        key: value for key, value in stored.items() if key in RunStateModel.model_fields
    }
    pending = from_graph_state(state).pending_clarification if state else None
    if pending is None:
        return "Bekleyen netleştirme bulunamadı"
    if answer.clarification_id != pending.clarification_id:
        return "Netleştirme kimliği bekleyen soruyla uyuşmuyor"
    selected = {"confirm": "approve", "cancel": "reject"}.get(
        answer.selected_choice_id, answer.selected_choice_id
    )
    if selected not in pending.choice_ids:
        return "Netleştirme seçeneği kayıtlı değil"
    token_hash = hashlib.sha256(answer.resume_token.encode("utf-8")).hexdigest()
    if not secrets.compare_digest(token_hash, pending.resume_token_sha256):
        return "Netleştirme devam anahtarı geçerli değil"
    return None


def answer_clarification(
    answer: ClarificationAnswer,
    *,
    run_id: str,
    session_id: str,
    command_id: str,
    repo_root: Path,
    expected_revision: int | None = None,
    database_path: Path | None = None,
    registry: ScriptRegistry | None = None,
    artifact_store: ArtifactStore | None = None,
) -> AnswerResponse:
    """Resume one pending clarification without another model call.

    Q20 ends in a stated data limitation whatever is chosen. The T23 external
    series confirmation runs the proposed recipe on "confirm" and nothing on
    "cancel"; `registry` and `artifact_store` are only used by that branch.
    """

    from langgraph.checkpoint.sqlite import SqliteSaver
    from langgraph.types import Command

    database = database_path or repo_root / DATABASE_RELATIVE_PATH
    store = OrchestratorStateStore(database)
    store.initialise()
    payload_hash = hashlib.sha256(
        json.dumps(
            answer.model_dump(mode="json"),
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()
    try:
        reservation = store.reserve_command(
            command_id=command_id,
            session_id=session_id,
            run_id=run_id,
            event_type="answer_clarification",
            payload_hash=payload_hash,
            expected_revision=expected_revision,
        )
    except RevisionConflict as conflict:
        return failure_response(
            run_id,
            RunFailure(
                status=ExecutionStatus.INVALID,
                error_code=conflict.error_code,
                answer_tr="Netleştirme eski bir oturum sürümüne ait; sayfayı yenileyin.",
            ),
            session_revision=conflict.actual,
        )

    if reservation.is_replay:
        with SqliteSaver.from_conn_string(str(database)) as saver:
            snapshot = saver.get({"configurable": {"thread_id": reservation.run_id}})
        state = from_graph_state(snapshot["channel_values"]) if snapshot else None
        entity = (state.confirmed_facts or {}).get("entity") if state else None
        if isinstance(entity, str) and state.error_code == "data_limitation":
            return _q20_answer(
                run_id=reservation.run_id,
                entity=entity,
                session_revision=reservation.applied_revision,
            )
        if state is not None and state.produced_artifact is not None:
            return _published_answer(
                artifact_store or ArtifactStore(repo_root), state.produced_artifact
            ).model_copy(update={"session_revision": reservation.applied_revision})
        return failure_response(
            reservation.run_id,
            RunFailure(
                status=ExecutionStatus.INVALID,
                error_code="duplicate_command",
                answer_tr="Bu netleştirme cevabı zaten gönderildi.",
            ),
            session_revision=reservation.applied_revision,
        )

    current_session = store.read_session(session_id)
    if current_session.pending_run_id != run_id:
        store.fail_command(command_id)
        return failure_response(
            run_id,
            RunFailure(
                status=ExecutionStatus.INVALID,
                error_code="clarification_not_pending",
                answer_tr="Bu oturumda cevap bekleyen netleştirme bulunamadı.",
            ),
            session_revision=current_session.revision,
        )

    # Check the capability before touching the graph. A resume value that
    # reaches LangGraph is persisted with the task even when the node then
    # rejects it, and the next resume replays that stored value instead of the
    # new one — so one mistyped token would make the question unanswerable for
    # good. Validating here keeps a bad answer out of the checkpoint entirely;
    # the node keeps its own checks as a second line of defence.
    rejection = _clarification_rejection(answer, database=database, run_id=run_id)
    if rejection is not None:
        store.fail_command(command_id)
        return failure_response(
            run_id,
            RunFailure(
                status=ExecutionStatus.INVALID,
                error_code="clarification_invalid",
                answer_tr=rejection,
            ),
            session_revision=current_session.revision,
        )

    if answer.clarification_id == EXTERNAL_CONFIRM_ID:
        return _resume_external_confirmation(
            answer,
            run_id=run_id,
            command_id=command_id,
            repo_root=repo_root,
            database=database,
            store=store,
            previous_active=current_session.active_artifact,
            failure_revision=current_session.revision,
            registry=registry or build_registry(),
            artifact_store=artifact_store or ArtifactStore(repo_root),
        )

    if answer.clarification_id == "clarify_source_route":
        return _resume_source_route_clarification(
            answer,
            run_id=run_id,
            command_id=command_id,
            repo_root=repo_root,
            database=database,
            store=store,
            previous_active=current_session.active_artifact,
            failure_revision=current_session.revision,
            registry=registry or build_registry(),
            artifact_store=artifact_store or ArtifactStore(repo_root),
        )

    try:
        with SqliteSaver.from_conn_string(str(database)) as saver:
            graph = _build_q20_graph(saver)
            final_raw = graph.invoke(
                Command(resume=answer.model_dump(mode="json")),
                config={"configurable": {"thread_id": run_id}},
            )
        final = from_graph_state(final_raw)
        entity = (final.confirmed_facts or {}).get("entity")
        if final.error_code != "data_limitation" or not isinstance(entity, str):
            raise ValueError("Netleştirme terminal veri sınırı durumuna ulaşmadı")
    except ValueError as exc:
        store.fail_command(command_id)
        return failure_response(
            run_id,
            RunFailure(
                status=ExecutionStatus.INVALID,
                error_code="clarification_invalid",
                answer_tr=explain_refusal("clarification_invalid", str(exc)),
            ),
            session_revision=current_session.revision,
        )
    except Exception:
        store.fail_command(command_id)
        raise

    try:
        updated = store.apply_command(
            command_id,
            active_artifact=current_session.active_artifact,
            pending_run_id=None,
            last_run_id=run_id,
        )
    except RevisionConflict as conflict:
        store.fail_command(command_id)
        return failure_response(
            run_id,
            RunFailure(
                status=ExecutionStatus.INVALID,
                error_code=conflict.error_code,
                answer_tr="Netleştirme sırasında oturum değişti; sayfayı yenileyin.",
            ),
            session_revision=conflict.actual,
        )
    return _q20_answer(
        run_id=run_id, entity=entity, session_revision=updated.revision
    )


def _build_decline_graph(checkpointer):
    """Close a declined proposal in the checkpoint without running anything."""

    from langgraph.graph import END, START, StateGraph

    def decline(state: OrchestratorGraphState) -> OrchestratorGraphState:
        return to_graph_state(
            advance(
                from_graph_state(state),
                Phase.INCONCLUSIVE,
                pending_clarification=None,
                confirmed_facts={"external_series_confirmed": False},
                error_code="user_declined",
            )
        )

    builder = StateGraph(OrchestratorGraphState)
    builder.add_node("decline", decline)
    builder.add_edge(START, "decline")
    builder.add_edge("decline", END)
    return builder.compile(checkpointer=checkpointer)


def _resume_external_confirmation(
    answer: ClarificationAnswer,
    *,
    run_id: str,
    command_id: str,
    repo_root: Path,
    database: Path,
    store: OrchestratorStateStore,
    previous_active: dict[str, object] | None,
    failure_revision: int,
    registry: ScriptRegistry,
    artifact_store: ArtifactStore,
) -> AnswerResponse:
    """Run the paused proposal on "confirm"; close it untouched on "cancel".

    The proposal comes from the checkpoint, never from the caller, so the
    answer can approve exactly what was shown and nothing else.
    """

    from langgraph.checkpoint.sqlite import SqliteSaver

    config = {"configurable": {"thread_id": run_id}}
    with SqliteSaver.from_conn_string(str(database)) as saver:
        snapshot = saver.get(config)
    stored = snapshot["channel_values"] if snapshot else {}
    paused = from_graph_state(
        {key: value for key, value in stored.items() if key in RunStateModel.model_fields}
    )

    decision = answer.selected_choice_id
    if decision not in (
        "confirm",
        UserDecision.APPROVE.value,
        UserDecision.EDIT.value,
        UserDecision.RESPOND.value,
    ):
        try:
            with SqliteSaver.from_conn_string(str(database)) as saver:
                _build_decline_graph(saver).invoke(to_graph_state(paused), config=config)
            updated = store.apply_command(
                command_id,
                active_artifact=previous_active,
                pending_run_id=None,
                last_run_id=run_id,
            )
        except Exception:
            store.fail_command(command_id)
            raise
        return AnswerResponse(
            run_id=run_id,
            status=ExecutionStatus.INCONCLUSIVE,
            answer_tr="Öneri onaylanmadı; dış kaynaktan veri alınmadı.",
            error_code="user_declined",
            session_revision=updated.revision,
        )

    # Which of the two gates paused this run is read off the checkpoint, not
    # guessed from an identifier: an acquisition records its request, a recipe
    # proposal records its selection.
    is_acquisition = paused.acquisition_request is not None
    assert is_acquisition or paused.selection is not None
    revised_arguments = dict(
        paused.acquisition_request if is_acquisition else (paused.arguments or {})
    )
    if decision in (UserDecision.EDIT.value, UserDecision.RESPOND.value):
        edits = (answer.payload or {}).get("arguments")
        if not isinstance(edits, dict) or not edits:
            store.fail_command(command_id)
            return failure_response(
                run_id,
                RunFailure(
                    status=ExecutionStatus.INVALID,
                    error_code="clarification_invalid",
                    answer_tr="Düzenleme/yanıt seçeneği doğrulanabilir arguments payload'u gerektirir.",
                ),
                session_revision=failure_revision,
            )
        revised_arguments.update(edits)
        revised_arguments.pop("confirmed", None)
        try:
            if is_acquisition:
                AcquireToolRequest.model_validate(revised_arguments)
            else:
                registry.lookup(
                    ScriptRef(
                        script_id=paused.selection.script_id,
                        version=paused.selection.version,
                    )
                ).params_model.model_validate(revised_arguments)
        except (KeyError, ValueError) as exc:
            store.fail_command(command_id)
            return failure_response(
                run_id,
                RunFailure(
                    status=ExecutionStatus.INVALID,
                    error_code="arguments_invalid",
                    answer_tr=explain_refusal("arguments_invalid", str(exc)),
                ),
                session_revision=failure_revision,
            )
    confirmed_arguments = {**revised_arguments, "confirmed": True}
    request = QuestionRequest(
        question_tr=_RESUMED_QUESTION_TR,
        active_artifact=(
            ActiveArtifactRef(
                artifact_id=paused.input_artifact.artifact_id,
                version=paused.input_artifact.version,
            )
            if paused.input_artifact is not None
            else None
        ),
    )
    # An acquisition pause keeps its own request; the selection it will come
    # back to is the recipe recorded before the pause, with the arguments that
    # recipe was chosen with. A recipe proposal instead resumes with exactly
    # what the user approved.
    carrier = _RunCarrier(
        selection=(
            ExecuteSelection(
                decision="execute",
                script_ref=ScriptRef(
                    script_id=paused.selection.script_id,
                    version=paused.selection.version,
                ),
                arguments=(
                    dict(paused.arguments or {})
                    if is_acquisition
                    else confirmed_arguments
                ),
            )
            if paused.selection is not None
            else None
        )
    )
    deps = RunDependencies(
        request=request,
        selector=_NoSelector(),
        registry=registry,
        artifact_store=artifact_store,
        repo_root=repo_root,
    )
    try:
        carrier.active = load_active_artifact(request, artifact_store)
        if is_acquisition:
            src_id = str(confirmed_arguments.get("source_id", ""))
            ds_id = str(confirmed_arguments.get("dataset_id", ""))
            routes = load_source_routes(repo_root)
            matched = next(
                (r for r in routes if r.source_id == src_id and r.dataset_id == ds_id),
                None,
            )
            if matched is None:
                matched = SourceRoute(
                    route_id=f"{src_id}_{ds_id}",
                    tokens=(),
                    source_id=src_id,
                    dataset_id=ds_id,
                    series_codes=tuple(confirmed_arguments.get("series_codes", ())),
                    target_series_id=str(confirmed_arguments.get("series_id", f"{src_id}.{ds_id}.series")),
                    series_name=str(confirmed_arguments.get("series_name", f"{src_id}.{ds_id}")),
                    unit=str(confirmed_arguments.get("unit", "unit")),
                )
            carrier.pending_acquisition = matched
            carrier.acquisition_miss_query = matched.series_name
            resumed = advance(
                paused,
                Phase.DATA_ACQUISITION,
                pending_clarification=None,
                acquisition_request=confirmed_arguments,
                confirmed_facts={"acquisition_confirmed": True},
            )
            entry = "acquire_data"
        else:
            resumed = advance(
                paused,
                Phase.METHOD_GROUNDING,
                pending_clarification=None,
                arguments=confirmed_arguments,
                confirmed_facts={"external_series_confirmed": True},
            )
            entry = "validate_plan"
        with SqliteSaver.from_conn_string(str(database)) as saver:
            with freshness_context(_resume_as_of(paused)):
                build_orchestrator_graph(
                    deps, carrier, saver, entry=entry
                ).invoke(to_graph_state(resumed), config=config)
    except RunFailure as failure:
        store.fail_command(command_id)
        return failure_response(run_id, failure, session_revision=failure_revision)
    except Exception:
        store.fail_command(command_id)
        raise
    if carrier.clarification is not None:
        return _pause_response(
            store,
            command=command_id,
            run_id=run_id,
            carrier=carrier,
            previous_active=previous_active,
        )
    return _close_run(
        store,
        command=command_id,
        run_id=run_id,
        carrier=carrier,
        previous_active=previous_active,
        failure_revision=failure_revision,
    )


def _resume_source_route_clarification(
    answer: ClarificationAnswer,
    *,
    run_id: str,
    command_id: str,
    repo_root: Path,
    database: Path,
    store: OrchestratorStateStore,
    previous_active: dict[str, object] | None,
    failure_revision: int,
    registry: ScriptRegistry,
    artifact_store: ArtifactStore,
) -> AnswerResponse:
    from langgraph.checkpoint.sqlite import SqliteSaver

    config = {"configurable": {"thread_id": run_id}}
    with SqliteSaver.from_conn_string(str(database)) as saver:
        snapshot = saver.get(config)
    stored = snapshot["channel_values"] if snapshot else {}
    paused = from_graph_state(
        {key: value for key, value in stored.items() if key in RunStateModel.model_fields}
    )

    route_id = answer.selected_choice_id
    routes = load_source_routes(repo_root)
    chosen_route = next((r for r in routes if r.route_id == route_id), None)
    if chosen_route is None:
        store.fail_command(command_id)
        return failure_response(
            run_id,
            RunFailure(
                status=ExecutionStatus.INVALID,
                error_code="clarification_invalid",
                answer_tr="Seçilen dış veri kaynağı rotası bulunamadı.",
            ),
            session_revision=failure_revision,
        )

    carrier = _RunCarrier(
        pending_acquisition=chosen_route,
        acquisition_miss_query=chosen_route.series_name,
        selection=ExecuteSelection(
            decision="execute",
            script_ref=registry.resolve_ref(_FALLBACK_ACQUIRED_SERIES_RECIPE),
            arguments={
                "series_queries": [chosen_route.series_name],
                "start_month": chosen_route.fetch_start_month,
                "end_month": chosen_route.fetch_end_month,
            },
        ),
    )
    request = QuestionRequest(question_tr=_RESUMED_QUESTION_TR)
    deps = RunDependencies(
        request=request,
        selector=_NoSelector(),
        registry=registry,
        artifact_store=artifact_store,
        repo_root=repo_root,
    )
    try:
        resumed = advance(
            paused,
            Phase.DATA_ACQUISITION,
            pending_clarification=None,
            confirmed_facts={"chosen_route_id": route_id},
        )
        with SqliteSaver.from_conn_string(str(database)) as saver:
            with freshness_context(_resume_as_of(paused)):
                build_orchestrator_graph(
                    deps, carrier, saver, entry="acquire_data"
                ).invoke(to_graph_state(resumed), config=config)
    except RunFailure as failure:
        store.fail_command(command_id)
        return failure_response(run_id, failure, session_revision=failure_revision)
    except Exception:
        store.fail_command(command_id)
        raise
    if carrier.clarification is not None:
        return _pause_response(
            store,
            command=command_id,
            run_id=run_id,
            carrier=carrier,
            previous_active=previous_active,
        )
    return _close_run(
        store,
        command=command_id,
        run_id=run_id,
        carrier=carrier,
        previous_active=previous_active,
        failure_revision=failure_revision,
    )
