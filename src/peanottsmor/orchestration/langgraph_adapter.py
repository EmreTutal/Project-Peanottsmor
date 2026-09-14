"""LangGraph runtime bootstrap and the orchestrator graph.

Checkpoint deserialization must be configured before importing LangGraph
checkpoint modules, so the invariant is enforced at module import rather than
exposed as an optional user setting.

LangGraph itself is imported lazily, inside the functions that need it. It ships
in the `orchestration` extra, and importing it at module level would make a base
install fail at `import peanottsmor.orchestration`.

The graph is deliberately thin. It owns routing, phases and the checkpoint; the
work is done by the same functions the single-pass path calls, so there is one
executor and not two. Two things never enter the checkpoint: the raw question
(only its hash) and the loaded table — `_RunCarrier` holds those in memory for
the duration of the call.
"""

from __future__ import annotations

import hashlib
import json
import os
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..contracts import (
    AnswerResponse,
    ExecuteSelection,
    ExecutionStatus,
    Phase,
    QuestionRequest,
    execution_fingerprint,
)
from ..evidence import ArtifactStore, LoadedArtifact
from ..llm import Selector, selection_output_schema
from ..scripts.registry import ScriptRegistry
from .context import compile_selection_context
from .engine import PlanCompilationError, compile_plan
from .graph_state import (
    ArtifactPointer,
    OrchestratorGraphState,
    RunStateModel,
    ScriptPointer,
    advance,
    from_graph_state,
    to_graph_state,
)
from .single_pass import (
    RunFailure,
    active_metadata,
    execute_and_publish,
    failure_response,
    load_active_artifact,
    run_selection,
)
from .state_store import OrchestratorStateStore, RevisionConflict


STRICT_MSGPACK_ENV = "LANGGRAPH_STRICT_MSGPACK"


def configure_langgraph_runtime() -> None:
    """Force strict checkpoint deserialization for every orchestration path."""

    os.environ[STRICT_MSGPACK_ENV] = "true"


configure_langgraph_runtime()


#: Where the checkpointer and the two domain tables share one local file.
DATABASE_RELATIVE_PATH = Path("runtime") / "state" / "orchestrator.sqlite3"

#: Plan compilation refuses in terms the runtime already has answers for; the
#: user-facing wording matches the single-pass path exactly.
_PLAN_FAILURES: dict[str, tuple[str, str]] = {
    "unsupported_question": (
        "unsupported_question",
        "Bu soru mevcut iki MVP scripti tarafından desteklenmiyor.",
    ),
    "script_not_registered": (
        "script_not_registered",
        "Seçilen script kayıtlı değil.",
    ),
    "missing_active_artifact": (
        "missing_context",
        "Bu işlem için önce Q01 ile oluşturulmuş aktif tablo gerekiyor.",
    ),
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
    failure: RunFailure | None = None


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


def _stop(state: RunStateModel, failure: RunFailure) -> OrchestratorGraphState:
    """End a run at the phase it reached, carrying the reason code."""
    return to_graph_state(
        advance(state, Phase.INCONCLUSIVE, error_code=failure.error_code)
    )


def _build_nodes(deps: RunDependencies, carrier: _RunCarrier):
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
            carrier.failure = failure
            return _stop(current, failure)

        carrier.selection = outcome.decision
        carrier.warnings_tr = tuple(outcome.warnings_tr)
        compiled = compile_selection_context(
            run_id=current.run_id,
            node_name="select_recipe",
            model=_model_name(deps.selector),
            question_tr=deps.request.question_tr,
            recipe_descriptors=tuple(
                spec.model_dump(mode="json") for spec in deps.registry.descriptors()
            ),
            output_schema=selection_output_schema(),
            active_metadata=active_metadata(carrier.active),
            state_revision=current.domain_revision,
        )
        # One selector decision settles classification and both grounding
        # phases: the chosen recipe names the series and the method it uses.
        grounded = advance(current, Phase.SERIES_GROUNDING)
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
        return to_graph_state(grounded)

    def validate_plan(state: OrchestratorGraphState) -> OrchestratorGraphState:
        current = from_graph_state(state)
        selection = carrier.selection
        assert selection is not None  # routing guarantees a selection exists
        try:
            plan = compile_plan(
                run_id=current.run_id,
                script_ref=selection.script_ref,
                arguments=dict(selection.arguments),
                has_active_artifact=carrier.active is not None,
            )
        except PlanCompilationError as exc:
            error_code, answer_tr = _PLAN_FAILURES.get(
                exc.reason_code, (exc.reason_code, str(exc))
            )
            failure = RunFailure(
                status=ExecutionStatus.INVALID,
                error_code=error_code,
                answer_tr=answer_tr,
            )
            carrier.failure = failure
            return _stop(current, failure)

        return to_graph_state(
            advance(
                current,
                Phase.PLAN_VALIDATION,
                plan_version=plan.plan_version,
                step_id=plan.steps[0].step_id,
            )
        )

    def execute_step(state: OrchestratorGraphState) -> OrchestratorGraphState:
        current = advance(from_graph_state(state), Phase.RECIPE_EXECUTION)
        selection = carrier.selection
        assert selection is not None
        fingerprint = execution_fingerprint(
            selection.script_ref,
            dict(selection.arguments),
            _input_identities(deps.request),
        )
        try:
            answer = execute_and_publish(
                run_id=current.run_id,
                selection=selection,
                warnings_tr=carrier.warnings_tr,
                request=deps.request,
                active=carrier.active,
                registry=deps.registry,
                artifact_store=deps.artifact_store,
                repo_root=deps.repo_root,
            )
        except RunFailure as failure:
            carrier.failure = failure
            return _stop(current, failure)

        carrier.answer = answer
        table = next((ref for ref in answer.artifacts if ref.kind == "table"), None)
        return to_graph_state(
            current.model_copy(
                update={
                    "execution_fingerprint": fingerprint,
                    "produced_artifact": (
                        ArtifactPointer(
                            artifact_id=table.artifact_id, version=table.version
                        )
                        if table is not None
                        else None
                    ),
                }
            )
        )

    def finish(state: OrchestratorGraphState) -> OrchestratorGraphState:
        # Verification, evidence binding and synthesis are walked as phases here
        # and given real content in W3; the MVP recipes verify themselves.
        current = from_graph_state(state)
        for target in (
            Phase.RESULT_VERIFICATION,
            Phase.EVIDENCE_BINDING,
            Phase.SYNTHESIS,
            Phase.COMPLETED,
        ):
            current = advance(current, target)
        return to_graph_state(current)

    return select_recipe, validate_plan, execute_step, finish


def _still_running(state: OrchestratorGraphState) -> bool:
    return state.get("phase") not in {Phase.INCONCLUSIVE.value, Phase.COMPLETED.value}


def build_orchestrator_graph(
    deps: RunDependencies, carrier: _RunCarrier, checkpointer
):
    """Wire the four nodes. Any node may stop the run; none may skip a phase."""

    from langgraph.graph import END, START, StateGraph

    select_recipe, validate_plan, execute_step, finish = _build_nodes(deps, carrier)

    builder = StateGraph(OrchestratorGraphState)
    builder.add_node("select_recipe", select_recipe)
    builder.add_node("validate_plan", validate_plan)
    builder.add_node("execute_step", execute_step)
    builder.add_node("finish", finish)

    builder.add_edge(START, "select_recipe")
    for source, following in (
        ("select_recipe", "validate_plan"),
        ("validate_plan", "execute_step"),
        ("execute_step", "finish"),
    ):
        builder.add_conditional_edges(
            source,
            lambda state, following=following: (
                following if _still_running(state) else END
            ),
            {following: following, END: END},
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
    if state is None or state.produced_artifact is None:
        raise RunFailure(
            status=ExecutionStatus.INVALID,
            error_code="duplicate_command",
            answer_tr="Bu istek zaten gönderildi ve bir tablo üretmedi.",
        )
    return _published_answer(artifact_store, state.produced_artifact)


def run_question(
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
        )

    if reservation.is_replay:
        try:
            return _replay(artifact_store, database, reservation)
        except RunFailure as failure:
            return failure_response(reservation.run_id, failure)

    deps = RunDependencies(
        request=request,
        selector=selector,
        registry=registry,
        artifact_store=artifact_store,
        repo_root=repo_root,
    )
    carrier = _RunCarrier()
    initial = RunStateModel(
        run_id=identity,
        session_id=session,
        command_id=command,
        domain_revision=reservation.session_revision,
        phase=Phase.CLASSIFY,
        question_sha256=hashed_question,
    )

    try:
        with SqliteSaver.from_conn_string(str(database)) as saver:
            graph = build_orchestrator_graph(deps, carrier, saver)
            graph.invoke(
                to_graph_state(initial),
                config={"configurable": {"thread_id": identity}},
            )
    except Exception:
        store.fail_command(command)
        raise

    if carrier.answer is None:
        store.fail_command(command)
        failure = carrier.failure or RunFailure(
            status=ExecutionStatus.ERROR,
            error_code="execution_failed",
            answer_tr="Script çalıştırılırken beklenmeyen bir hata oluştu.",
        )
        return failure_response(identity, failure)

    produced = next(
        (ref for ref in carrier.answer.artifacts if ref.kind == "table"), None
    )
    store.apply_command(
        command,
        active_artifact=(
            {"artifact_id": produced.artifact_id, "version": produced.version}
            if produced is not None
            else None
        ),
        pending_run_id=None,
        last_run_id=identity,
    )
    return carrier.answer
