"""Verified analytics execution shared by the agent's public tools.

Failures travel as `RunFailure`, carrying the exact status and error code the
caller reports.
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
)
from ..evidence import ArtifactStore, ArtifactStoreError, LoadedArtifact
from ..scripts.registry import RegistryError, ScriptRegistry
from ..scripts.spec import ExecutionContext, ScriptExecutionError
from ..validation import DatasetValidationError
from .refusal import explain_refusal

class RunFailure(RuntimeError):
    """A run that cannot continue, with the answer the user will be given."""

    def __init__(
        self, *, status: ExecutionStatus, error_code: str, answer_tr: str
    ) -> None:
        super().__init__(answer_tr)
        self.status = status
        self.error_code = error_code
        self.answer_tr = answer_tr


#: The column that carries the month, by producer: recipes write `month_start`
#: as a date, tools and operators write `period` as `YYYY-MM`. Read in this
#: order so a table that somehow has both is described by the recipe's key.
MONTH_COLUMNS = ("month_start", "period")


def active_months(active: LoadedArtifact) -> list[str]:
    """The `YYYY-MM` of every row, whichever month column the table carries."""
    column = next((name for name in MONTH_COLUMNS if name in active.columns), None)
    if column is None:
        return []
    return [str(row.get(column, ""))[:7] for row in active.rows]


def active_metadata(active: LoadedArtifact | None) -> dict[str, object] | None:
    """Describe the active table for the model: shape and range, not rows.

    A recipe-made table names its producer as `{script_id, version}`, exactly
    as before. A table a tool published has no script and is described as
    `{tool}` instead, so the model cannot mistake it for a recipe's output.
    """
    if active is None:
        return None
    months = active_months(active)
    return {
        "producer": (
            active.producer.model_dump(mode="json")
            if active.producer is not None
            else {"tool": active.tool}
        ),
        "version": active.ref.version,
        "columns": list(active.columns),
        "start_month": months[0] if months else None,
        "end_month": months[-1] if months else None,
    }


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
            active_evidence=active.evidence if active else None,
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
            answer_tr=explain_refusal("script_not_registered"),
        ) from exc
    except ValidationError as exc:
        raise RunFailure(
            status=ExecutionStatus.INVALID,
            error_code="arguments_invalid",
            answer_tr=explain_refusal("arguments_invalid"),
        ) from exc
    except (DatasetValidationError, ScriptExecutionError) as exc:
        raise RunFailure(
            status=(
                ExecutionStatus.ERROR
                if exc.error_code in {"data_precondition_failed", "execution_failed"}
                else ExecutionStatus.INVALID
            ),
            error_code=exc.error_code,
            answer_tr=explain_refusal(exc.error_code, str(exc)),
        ) from exc


def publish_recipe_payload(
    *,
    run_id: str,
    selection: ExecuteSelection,
    payload: RecipePayload,
    request: QuestionRequest,
    registry: ScriptRegistry,
    artifact_store: ArtifactStore,
    answer_status: ExecutionStatus | None = None,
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
            answer_status=answer_status,
        )
    except RegistryError as exc:
        raise RunFailure(
            status=ExecutionStatus.INVALID,
            error_code="script_not_registered",
            answer_tr=explain_refusal("script_not_registered"),
        ) from exc
    except ArtifactStoreError as exc:
        raise RunFailure(
            status=(
                ExecutionStatus.ERROR
                if exc.error_code in {"data_precondition_failed", "execution_failed"}
                else ExecutionStatus.INVALID
            ),
            error_code=exc.error_code,
            answer_tr=explain_refusal(exc.error_code, str(exc)),
        ) from exc
    except Exception as exc:
        raise RunFailure(
            status=ExecutionStatus.ERROR,
            error_code="execution_failed",
            answer_tr=explain_refusal("execution_failed"),
        ) from exc
