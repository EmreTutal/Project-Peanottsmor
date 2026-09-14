"""Shared execution helpers and the public answer-question adapter.

The work is split into three steps — load the active table, ask the model to
select a recipe, run it and publish — so that the W2 graph nodes can call the
same code rather than growing a second copy of it. Failures travel as
`RunFailure`, which carries the exact status and error code the caller reports;
mapping them in one place is what keeps the graph path and this path identical.
"""

from __future__ import annotations

from pathlib import Path

from pydantic import ValidationError

from ..contracts import (
    AnswerResponse,
    ExecuteSelection,
    ExecutionStatus,
    QuestionRequest,
    RecipePayload,
    UnsupportedSelection,
)
from ..evidence import ArtifactStore, ArtifactStoreError, LoadedArtifact
from ..llm import Selector, SelectorError
from ..scripts.registry import RegistryError, ScriptRegistry
from ..scripts.spec import ExecutionContext, ScriptExecutionError
from ..validation import DatasetValidationError


class RunFailure(RuntimeError):
    """A run that cannot continue, with the answer the user will be given."""

    def __init__(
        self, *, status: ExecutionStatus, error_code: str, answer_tr: str
    ) -> None:
        super().__init__(answer_tr)
        self.status = status
        self.error_code = error_code
        self.answer_tr = answer_tr


def failure_response(
    run_id: str, failure: RunFailure, *, session_revision: int | None = None
) -> AnswerResponse:
    """Render a failure as the response both the CLI and the graph return."""
    return AnswerResponse(
        run_id=run_id,
        status=failure.status,
        error_code=failure.error_code,
        answer_tr=failure.answer_tr,
        session_revision=session_revision,
    )


def active_metadata(active: LoadedArtifact | None) -> dict[str, object] | None:
    """Describe the active table for the model: shape and range, not rows."""
    if active is None:
        return None
    months = [row.get("month_start", "")[:7] for row in active.rows]
    return {
        "producer": active.producer.model_dump(mode="json"),
        "version": active.ref.version,
        "columns": list(active.columns),
        "start_month": months[0] if months else None,
        "end_month": months[-1] if months else None,
    }


def load_active_artifact(
    request: QuestionRequest, artifact_store: ArtifactStore
) -> LoadedArtifact | None:
    if request.active_artifact is None:
        return None
    try:
        return artifact_store.load(request.active_artifact)
    except ArtifactStoreError as exc:
        raise RunFailure(
            status=ExecutionStatus.INVALID,
            error_code=exc.error_code,
            answer_tr="Aktif tablo bulunamadı veya doğrulanamadı.",
        ) from exc


def run_selection(
    request: QuestionRequest,
    *,
    selector: Selector,
    registry: ScriptRegistry,
    active: LoadedArtifact | None,
):
    """Ask the model for one registered recipe, or fail with a reason code."""
    try:
        outcome = selector.select(
            request, registry.descriptors(), active_metadata(active)
        )
    except SelectorError as exc:
        raise RunFailure(
            status=(
                ExecutionStatus.ERROR
                if exc.error_code == "selector_unavailable"
                else ExecutionStatus.INVALID
            ),
            error_code=exc.error_code,
            answer_tr="Soru için geçerli bir script seçilemedi.",
        ) from exc

    if isinstance(outcome.decision, UnsupportedSelection):
        missing = outcome.decision.reason_code == "missing_context"
        raise RunFailure(
            status=ExecutionStatus.INVALID,
            error_code="missing_context" if missing else "unsupported_question",
            answer_tr=(
                "Bu işlem için önce Q01 ile oluşturulmuş aktif tablo gerekiyor."
                if missing
                else "Bu soru mevcut iki MVP scripti tarafından desteklenmiyor."
            ),
        )

    if not isinstance(outcome.decision, ExecuteSelection):
        raise RunFailure(
            status=ExecutionStatus.INVALID,
            error_code="selection_invalid",
            answer_tr="Modelin seçim çıktısı tanınmadı.",
        )
    return outcome


def execute_recipe(
    *,
    run_id: str,
    selection: ExecuteSelection,
    warnings_tr: list[str] | tuple[str, ...],
    request: QuestionRequest,
    active: LoadedArtifact | None,
    registry: ScriptRegistry,
    repo_root: Path,
) -> RecipePayload:
    """Run one validated recipe but do not publish it yet.

    The graph holds this payload in memory until independent verification has
    passed. This separation prevents a failed result from becoming an active
    artifact merely because the handler returned successfully.
    """
    try:
        registered = registry.lookup(selection.script_ref)
        if registered.spec.requires_active_artifact and active is None:
            raise ScriptExecutionError(
                "missing_context", "Selected recipe requires an active artifact"
            )
        params = registered.params_model.model_validate(selection.arguments)
        context = ExecutionContext(
            repo_root=repo_root.resolve(),
            active_artifact=request.active_artifact,
            active_rows=active.rows if active else None,
            active_producer=active.producer if active else None,
        )
        payload = registered.handler(params, context)
        if warnings_tr:
            result = payload.result.model_copy(
                update={"warnings_tr": [*payload.result.warnings_tr, *warnings_tr]}
            )
            payload = payload.model_copy(update={"result": result})
        return payload
    except RegistryError as exc:
        raise RunFailure(
            status=ExecutionStatus.INVALID,
            error_code="script_not_registered",
            answer_tr="Seçilen script kayıtlı değil.",
        ) from exc
    except ValidationError as exc:
        raise RunFailure(
            status=ExecutionStatus.INVALID,
            error_code="arguments_invalid",
            answer_tr="Seçilen script parametreleri geçerli değil.",
        ) from exc
    except (DatasetValidationError, ScriptExecutionError) as exc:
        raise RunFailure(
            status=(
                ExecutionStatus.ERROR
                if exc.error_code in {"data_precondition_failed", "execution_failed"}
                else ExecutionStatus.INVALID
            ),
            error_code=exc.error_code,
            answer_tr=str(exc),
        ) from exc


def publish_recipe_payload(
    *,
    run_id: str,
    selection: ExecuteSelection,
    payload: RecipePayload,
    request: QuestionRequest,
    registry: ScriptRegistry,
    artifact_store: ArtifactStore,
) -> AnswerResponse:
    """Publish a payload after the caller has authorised synthesis."""

    try:
        registered = registry.lookup(selection.script_ref)
        return artifact_store.publish(
            run_id=run_id,
            selection=selection,
            payload=payload,
            parent=(
                request.active_artifact
                if registered.spec.requires_active_artifact
                else None
            ),
        )
    except RegistryError as exc:
        raise RunFailure(
            status=ExecutionStatus.INVALID,
            error_code="script_not_registered",
            answer_tr="Seçilen script kayıtlı değil.",
        ) from exc
    except ArtifactStoreError as exc:
        raise RunFailure(
            status=(
                ExecutionStatus.ERROR
                if exc.error_code in {"data_precondition_failed", "execution_failed"}
                else ExecutionStatus.INVALID
            ),
            error_code=exc.error_code,
            answer_tr=str(exc),
        ) from exc
    except Exception as exc:
        raise RunFailure(
            status=ExecutionStatus.ERROR,
            error_code="execution_failed",
            answer_tr="Script çalıştırılırken beklenmeyen bir hata oluştu.",
        ) from exc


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
) -> AnswerResponse:
    """Run one question. The public entry point for the CLI and the UI.

    The work happens on the orchestrator graph, which owns phases, checkpointing
    and once-only command handling. This function stays because it is the entry
    point everything else already calls; it is deleted in W4, when the helpers
    above move into the graph nodes.

    The import is local: LangGraph ships in the `orchestration` extra, and
    importing it at module scope would break a base install of the package.
    """

    # Imported here rather than at module scope because the adapter imports the
    # helpers in this module.
    from .langgraph_adapter import run_question

    return run_question(
        request,
        selector=selector,
        registry=registry,
        artifact_store=artifact_store,
        repo_root=repo_root,
        run_id=run_id,
        session_id=session_id,
        command_id=command_id,
        expected_revision=expected_revision,
        database_path=database_path,
    )
