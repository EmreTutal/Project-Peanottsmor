"""`apply_operator`: the phase-guarded entry to one step of a pipeline.

`materialise.py`'s sibling, and written the same way for the same reason: the
rule about *when* something may run lives in one module, so there is one place a
test can attack and one place a reader can check.

The rule is narrower here than for `lakehouse`. That tool is allowed in two
phases because asking whether a series exists is legitimate exploration.
Deriving is not exploration -- an operator's output is a number that did not
exist before, and a derived column produced during grounding would be a
computation nobody planned, sitting in the same table as the ones they did. So
`ALLOWED_ACTIONS` lists `apply_operator` in `RECIPE_EXECUTION` only, and this
module does not need a second guard for writes the way `materialise.py` does:
the only phase that may run an operator is already the only phase that may
publish.

Refusals travel as `RunFailure`, not as a `ToolResult`. An operator is an
internal script (contract section 1), so it takes the route `run_recipe` takes,
and `execution.py` stays the one place that maps an error code to the answer a
user is given.
"""

from __future__ import annotations

from dataclasses import dataclass

from pydantic import ValidationError

from ..analytics.operators.base import OperatorOutcome
from ..contracts import (
    ActiveArtifactRef,
    DerivedTable,
    ExecutionStatus,
    Phase,
    ScriptRef,
    TableArtifactMetadata,
)
from ..evidence import ArtifactStore, ArtifactStoreError
from ..evidence.artifacts import publish_table
from ..scripts.registry import RegistryError, ScriptRegistry
from ..scripts.spec import ScriptExecutionError
from .execution import RunFailure
from .phases import require_action_allowed
from .refusal import explain_refusal

ACTION_NAME = "apply_operator"

#: The only phase an operator may run in, and therefore the only one it may
#: publish in. Kept as a name so the guard and the docstring cannot drift.
EXECUTION_PHASE = Phase.RECIPE_EXECUTION


@dataclass(frozen=True)
class OperatorCall:
    """What the orchestrator needs to continue the pipeline.

    The table travels in memory even when it was published, because the next
    operator takes a `DerivedTable` rather than an artifact id, and re-reading
    the version just written would make the pipeline depend on the CSV
    round-trip rather than on what the operator computed.
    """

    table: DerivedTable
    warnings_tr: tuple[str, ...] = ()
    artifact: TableArtifactMetadata | None = None


def apply_operator(
    *,
    script_ref: ScriptRef,
    arguments: dict[str, object],
    table: DerivedTable,
    phase: Phase,
    run_id: str,
    registry: ScriptRegistry,
    artifact_store: ArtifactStore | None = None,
    parent: ActiveArtifactRef | None = None,
) -> OperatorCall:
    """Run one registered operator under this phase's rules, and optionally publish.

    A phase violation raises rather than returning a status. Asking to derive
    during grounding is our own protocol error, not a request a planner can
    repair, and routing it through the ordinary failure path would make it look
    like one.
    """

    require_action_allowed(phase, ACTION_NAME)

    try:
        registered = registry.lookup_operator(script_ref)
    except RegistryError as exc:
        raise RunFailure(
            status=ExecutionStatus.INVALID,
            error_code="script_not_registered",
            answer_tr=explain_refusal("script_not_registered"),
        ) from exc

    try:
        params = registered.params_model.model_validate(arguments)
    except ValidationError as exc:
        raise RunFailure(
            status=ExecutionStatus.INVALID,
            error_code="arguments_invalid",
            answer_tr=explain_refusal("arguments_invalid"),
        ) from exc

    try:
        outcome = registered.handler(params, table)
    except ScriptExecutionError as exc:
        raise RunFailure(
            status=(
                ExecutionStatus.ERROR
                if exc.error_code in {"data_precondition_failed", "execution_failed"}
                else ExecutionStatus.INVALID
            ),
            error_code=exc.error_code,
            answer_tr=explain_refusal(exc.error_code, str(exc)),
        ) from exc

    if not isinstance(outcome, OperatorOutcome):  # pragma: no cover - registry bug
        raise RunFailure(
            status=ExecutionStatus.ERROR,
            error_code="execution_failed",
            answer_tr=explain_refusal("execution_failed"),
        )

    if artifact_store is None:
        return OperatorCall(table=outcome.table, warnings_tr=outcome.warnings_tr)

    try:
        metadata = publish_table(
            artifact_store,
            run_id=run_id,
            producer_kind="script",
            producer=f"{script_ref.script_id}@{script_ref.version}",
            table=outcome.table,
            parent=parent,
        )
    except ArtifactStoreError as exc:
        raise RunFailure(
            status=ExecutionStatus.ERROR,
            error_code=exc.error_code,
            answer_tr=explain_refusal("active_artifact_unavailable"),
        ) from exc

    return OperatorCall(
        table=outcome.table, warnings_tr=outcome.warnings_tr, artifact=metadata
    )
