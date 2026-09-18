"""Recipe execution: load the table, choose, run, publish.

These are the steps a run takes once a question has been accepted, factored out
so the graph nodes call them rather than growing their own copy. Nothing here
knows about LangGraph, checkpoints or sessions; the adapter supplies those and
decides when each step runs.

Failures travel as `RunFailure`, carrying the exact status and error code the
caller reports. Mapping them in one place is what keeps every entry point
answering a broken run the same way.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from pydantic import ValidationError

from ..analytics.recipes.banking_ratios import RATIO_COLUMN_TRANSFORM_HINTS
from ..contracts import (
    AnswerResponse,
    ArtifactRef,
    ExecuteSelection,
    ExecutionStatus,
    QuestionRequest,
    RecipePayload,
    ScriptRef,
    UnsupportedSelection,
)
from ..evidence import ArtifactStore, ArtifactStoreError, LoadedArtifact
from ..llm import Selector, SelectorError
from ..scripts.registry import RegistryError, ScriptRegistry
from ..scripts.spec import ExecutionContext, ScriptExecutionError
from ..validation import DatasetValidationError
from .refusal import explain_refusal

#: `change_point`'s own script id -- the only recipe `RATIO_COLUMN_TRANSFORM_HINTS`
#: applies to.
_CHANGE_POINT_SCRIPT_ID = "change_point"


def _apply_known_transform_default(script_ref: ScriptRef, params):
    """Fill in a known-correct `transform` a continuation question left unset.

    `change_point` refuses its "auto" default on a column the series registry
    cannot resolve, because guessing a stock/flow transform for an arbitrary
    unknown column is not safe -- see `analytics/column_semantics.py`. Two
    specific derived ratio columns are an exception the recipe layer already
    knows the answer to (`RATIO_COLUMN_TRANSFORM_HINTS`); a natural-language
    continuation question naming one of them has no way to state that itself,
    so it is filled in here rather than left to the model to guess or refuse.

    A no-op for every other script, column or an explicitly-stated transform:
    this never changes behaviour outside the one case it targets.
    """
    if script_ref.script_id != _CHANGE_POINT_SCRIPT_ID:
        return params
    column = getattr(params, "column", None)
    if getattr(params, "transform", None) != "auto":
        return params
    hint = RATIO_COLUMN_TRANSFORM_HINTS.get(column)
    if hint is None:
        return params
    return params.model_copy(update={"transform": hint})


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
            answer_tr=explain_refusal("active_artifact_unavailable"),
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
            answer_tr=explain_refusal(exc.error_code),
        ) from exc

    if isinstance(outcome.decision, UnsupportedSelection):
        missing = outcome.decision.reason_code == "missing_context"
        raise RunFailure(
            status=ExecutionStatus.INVALID,
            error_code="missing_context" if missing else "unsupported_question",
            answer_tr=explain_refusal(
                "missing_context" if missing else "unsupported_question"
            ),
        )

    if not isinstance(outcome.decision, ExecuteSelection):
        raise RunFailure(
            status=ExecutionStatus.INVALID,
            error_code="selection_invalid",
            answer_tr=explain_refusal("selection_invalid"),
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
        params = _apply_known_transform_default(selection.script_ref, params)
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


def publish_verified_limitation(
    *,
    run_id: str,
    selection: ExecuteSelection,
    payload: RecipePayload,
    limitation_code: str,
    request: QuestionRequest,
    registry: ScriptRegistry,
    artifact_store: ArtifactStore,
    extra_artifacts: Sequence[ArtifactRef] = (),
) -> AnswerResponse:
    """Persist sources and existing table/evidence; do not synthesise a claim.

    A verified limitation already read the source and confirmed the bound.
    Publishing the observation table is not the same as publishing a derived
    number the question asked for.
    """

    limitation_result = payload.result.model_copy(
        update={
            "status": ExecutionStatus.INCONCLUSIVE,
            "error_code": limitation_code,
        }
    )
    limitation_payload = payload.model_copy(
        update={
            "answer_tr": explain_refusal(limitation_code),
            "result": limitation_result,
        }
    )
    if limitation_payload.table_rows:
        published = publish_recipe_payload(
            run_id=run_id,
            selection=selection,
            payload=limitation_payload,
            request=request,
            registry=registry,
            artifact_store=artifact_store,
        )
        extras = [item for item in extra_artifacts if item not in published.artifacts]
        if extras:
            return published.model_copy(
                update={"artifacts": [*published.artifacts, *extras]}
            )
        return published
    return AnswerResponse(
        run_id=run_id,
        status=ExecutionStatus.INCONCLUSIVE,
        selected_script=selection.script_ref,
        answer_tr=explain_refusal(limitation_code),
        artifacts=list(extra_artifacts),
        sources=list(payload.result.sources),
        warnings_tr=list(payload.result.warnings_tr),
        error_code=limitation_code,
    )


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
