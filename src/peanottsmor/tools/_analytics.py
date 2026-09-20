"""The shared core of the three analytics tool handlers.

`anomaly`, `change_detection` and `causality` are public tool names from the
brief; each is served by one registered script (`anomaly@1.0.0`,
`change_point@1.0.0`, `lagged_association@1.0.0`). What a handler adds over
calling the recipe is the boundary and the order the runtime already imposes:
validate the arguments with the recipe's own params model, execute through
`execute_recipe`, verify with the verifiers the plan template binds, compose the
answer from verified values, and only then publish when a store is given. No
step is skipped and no new logic is introduced; a payload that fails
verification never becomes an artifact and never reports `ok`.

Refusals the runtime expresses as `RunFailure` carry their own status, so they
are returned as outcomes rather than routed through the boundary's code table,
which does not classify the analytics codes (`missing_observation`,
`insufficient_data`, ...).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
import time

from pydantic import ValidationError

from ..contracts import (
    AnswerResponse,
    ExecuteSelection,
    ExecutionStatus,
    QuestionRequest,
    RecipePayload,
    ScriptRef,
    ToolName,
    ToolResult,
    VerificationReport,
)
from ..evidence import (
    ArtifactStore,
    LoadedArtifact,
    UnsafeSynthesis,
    add_required_caveats,
    render_verified_payload,
)
from ..orchestration.engine import PLAN_TEMPLATES
from ..orchestration.execution import RunFailure, execute_recipe, publish_recipe_payload
from ..scripts.registry import ScriptRegistry
from ..verification import verify_recipe_payload
from .boundary import ToolOutcome, call_tool, invalid_arguments_summary

#: The status a failed independent verification reports. The recipe ran and
#: its numbers did not survive recomputation: that is a defect to look at, not
#: a bad argument the planner could repair.
VERIFICATION_FAILED_STATUS = ExecutionStatus.ERROR
RENDERING_BLOCKED_ERROR_CODE = "claim_rendering_blocked"


@dataclass(frozen=True)
class AnalyticsCall:
    """The envelope the agent sees, plus what the orchestrator needs to continue.

    `payload` is the verified, rendered result held in memory; `answer` is set
    only when a store was given and the version was published.
    """

    result: ToolResult
    payload: RecipePayload | None = None
    report: VerificationReport | None = None
    answer: AnswerResponse | None = None
    verified_ms: float = 0.0


def run_analytics_script(
    tool_name: ToolName,
    script_ref: ScriptRef,
    arguments: Mapping[str, object],
    *,
    registry: ScriptRegistry,
    repo_root: Path,
    active: LoadedArtifact,
    run_id: str,
    store: ArtifactStore | None = None,
) -> AnalyticsCall:
    """Run one analytics script on the active table, inside the tool envelope."""

    held: dict[str, object] = {}
    selection_arguments = dict(arguments)

    def handler() -> ToolOutcome:
        registered = registry.lookup(script_ref)
        try:
            registered.params_model.model_validate(selection_arguments)
        except ValidationError as exc:
            return ToolOutcome(
                status=ExecutionStatus.INVALID,
                error_code="arguments_invalid",
                summary={"error_code": "arguments_invalid", **invalid_arguments_summary(exc)},
                warnings_tr=[f"{tool_name} parametreleri geçerli değil: {exc.error_count()} hata."],
            )
        selection = ExecuteSelection(
            decision="execute", script_ref=script_ref, arguments=selection_arguments
        )
        request = QuestionRequest(question_tr=f"[{tool_name}]", active_artifact=active.ref)
        try:
            payload = execute_recipe(
                run_id=run_id,
                selection=selection,
                warnings_tr=(),
                request=request,
                active=active,
                registry=registry,
                repo_root=repo_root,
            )
        except RunFailure as failure:
            return ToolOutcome(
                status=failure.status,
                error_code=failure.error_code,
                summary={"error_code": failure.error_code},
                warnings_tr=[failure.answer_tr],
            )

        payload = add_required_caveats(payload)
        template = PLAN_TEMPLATES[script_ref.script_id]
        t_verif_start = time.perf_counter()
        report = verify_recipe_payload(
            run_id=run_id,
            script_ref=script_ref,
            arguments=selection_arguments,
            payload=payload,
            verifier_ids=template.verifier_ids,
            requirement_ids=template.satisfies_requirement_ids,
            parent_rows=tuple(dict(row) for row in active.rows),
            repo_root=repo_root,
        )
        held["verified_ms"] = (time.perf_counter() - t_verif_start) * 1000.0
        held["report"] = report
        if not report.safe_to_synthesize:
            failing = [check for check in report.checks if check.failure_code]
            return ToolOutcome(
                status=VERIFICATION_FAILED_STATUS,
                error_code=report.blocking_failure_codes[0],
                summary={"error_code": report.blocking_failure_codes[0]},
                warnings_tr=[
                    f"{check.verifier_id}: {check.observed}" for check in failing[:3]
                ],
            )
        try:
            rendered = render_verified_payload(payload, report)
        except UnsafeSynthesis as exc:
            return ToolOutcome(
                status=ExecutionStatus.ERROR,
                error_code=RENDERING_BLOCKED_ERROR_CODE,
                summary={"error_code": RENDERING_BLOCKED_ERROR_CODE},
                warnings_tr=[str(exc)],
            )
        held["payload"] = rendered

        artifact_ids: tuple[str, ...] = ()
        if store is not None:
            try:
                answer = publish_recipe_payload(
                    run_id=run_id,
                    selection=selection,
                    payload=rendered,
                    request=request,
                    registry=registry,
                    artifact_store=store,
                )
            except RunFailure as failure:
                return ToolOutcome(
                    status=failure.status,
                    error_code=failure.error_code,
                    summary={"error_code": failure.error_code},
                    warnings_tr=[failure.answer_tr],
                )
            held["answer"] = answer
            artifact_ids = tuple(dict.fromkeys(item.artifact_id for item in answer.artifacts))

        # The script summary is already written to the 1 KB budget; artifact
        # identity travels in `artifact_ids`, not inside it.
        return ToolOutcome(
            summary=dict(rendered.result.summary),
            artifact_ids=artifact_ids,
            evidence_ids=list(rendered.result.evidence_ids),
            sources=list(rendered.result.sources),
            warnings_tr=list(rendered.result.warnings_tr),
            status=ExecutionStatus(rendered.result.status),
        )

    result = call_tool(tool_name, handler)
    return AnalyticsCall(
        result=result,
        payload=held.get("payload"),  # type: ignore[arg-type]
        report=held.get("report"),  # type: ignore[arg-type]
        answer=held.get("answer"),  # type: ignore[arg-type]
        verified_ms=float(held.get("verified_ms", 0.0)),
    )

