"""Single model decision, single script execution, no semantic retry loop."""

from __future__ import annotations

import uuid
from pathlib import Path

from pydantic import ValidationError

from ..contracts import (
    AnswerResponse,
    ExecuteSelection,
    ExecutionStatus,
    QuestionRequest,
    UnsupportedSelection,
)
from ..evidence import ArtifactStore, ArtifactStoreError, LoadedArtifact
from ..llm import Selector, SelectorError
from ..scripts.registry import RegistryError, ScriptRegistry
from ..scripts.spec import ExecutionContext, ScriptExecutionError
from ..validation import DatasetValidationError


def _error_response(
    run_id: str,
    *,
    status: ExecutionStatus,
    error_code: str,
    answer_tr: str,
) -> AnswerResponse:
    return AnswerResponse(
        run_id=run_id,
        status=status,
        error_code=error_code,
        answer_tr=answer_tr,
    )


def _active_metadata(active: LoadedArtifact | None) -> dict[str, object] | None:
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


def answer_question(
    request: QuestionRequest,
    *,
    selector: Selector,
    registry: ScriptRegistry,
    artifact_store: ArtifactStore,
    repo_root: Path,
    run_id: str | None = None,
) -> AnswerResponse:
    """Run one selector decision and at most one registered recipe."""

    identity = run_id or f"run_{uuid.uuid4().hex}"
    try:
        active = (
            artifact_store.load(request.active_artifact)
            if request.active_artifact is not None
            else None
        )
        outcome = selector.select(
            request, registry.descriptors(), _active_metadata(active)
        )
    except SelectorError as exc:
        status = (
            ExecutionStatus.ERROR
            if exc.error_code == "selector_unavailable"
            else ExecutionStatus.INVALID
        )
        return _error_response(
            identity,
            status=status,
            error_code=exc.error_code,
            answer_tr="Soru için geçerli bir script seçilemedi.",
        )
    except ArtifactStoreError as exc:
        return _error_response(
            identity,
            status=ExecutionStatus.INVALID,
            error_code=exc.error_code,
            answer_tr="Aktif tablo bulunamadı veya doğrulanamadı.",
        )

    if isinstance(outcome.decision, UnsupportedSelection):
        code = (
            "missing_context"
            if outcome.decision.reason_code == "missing_context"
            else "unsupported_question"
        )
        message = (
            "Bu işlem için önce Q01 ile oluşturulmuş aktif tablo gerekiyor."
            if code == "missing_context"
            else "Bu soru mevcut iki MVP scripti tarafından desteklenmiyor."
        )
        return _error_response(
            identity,
            status=ExecutionStatus.INVALID,
            error_code=code,
            answer_tr=message,
        )

    selection = outcome.decision
    if not isinstance(selection, ExecuteSelection):
        return _error_response(
            identity,
            status=ExecutionStatus.INVALID,
            error_code="selection_invalid",
            answer_tr="Modelin seçim çıktısı tanınmadı.",
        )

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
        if outcome.warnings_tr:
            result = payload.result.model_copy(
                update={
                    "warnings_tr": [
                        *payload.result.warnings_tr,
                        *outcome.warnings_tr,
                    ]
                }
            )
            payload = payload.model_copy(update={"result": result})
        return artifact_store.publish(
            run_id=identity,
            selection=selection,
            payload=payload,
            parent=request.active_artifact if registered.spec.requires_active_artifact else None,
        )
    except RegistryError:
        return _error_response(
            identity,
            status=ExecutionStatus.INVALID,
            error_code="script_not_registered",
            answer_tr="Seçilen script kayıtlı değil.",
        )
    except ValidationError:
        return _error_response(
            identity,
            status=ExecutionStatus.INVALID,
            error_code="arguments_invalid",
            answer_tr="Seçilen script parametreleri geçerli değil.",
        )
    except (DatasetValidationError, ScriptExecutionError, ArtifactStoreError) as exc:
        status = (
            ExecutionStatus.ERROR
            if exc.error_code in {"data_precondition_failed", "execution_failed"}
            else ExecutionStatus.INVALID
        )
        return _error_response(
            identity,
            status=status,
            error_code=exc.error_code,
            answer_tr=str(exc),
        )
    except Exception:
        return _error_response(
            identity,
            status=ExecutionStatus.ERROR,
            error_code="execution_failed",
            answer_tr="Script çalıştırılırken beklenmeyen bir hata oluştu.",
        )
