"""Shared validate-execute-verify-render path for analytics tools."""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel, ConfigDict, ValidationError

from ..analytics.runtime import AnalysisContext
from ..contracts import (
    AnswerResponse,
    ExecutionStatus,
    AnalysisPayload,
    ScriptRef,
    ToolName,
    ToolResult,
    VerificationReport,
    VerifiedValue,
)
from ..evidence import ArtifactStore, LoadedArtifact, UnsafeSynthesis
from ..evidence.claims import ClaimMaterial, render_verified_tool_result
from ..verification import verify_tool_payload
from .boundary import ToolOutcome, call_tool, invalid_arguments_summary
from .native_only import NATIVE_ONLY_ERROR, native_only_refusal, native_only_warning


VERIFICATION_FAILED_STATUS = ExecutionStatus.ERROR
RENDERING_BLOCKED_ERROR_CODE = "claim_rendering_blocked"

ValueExtractor = Callable[
    [object, frozenset[str]],
    tuple[dict[str, int | float | str | bool], dict[str, str]],
]
ClaimRenderer = Callable[[dict[str, VerifiedValue], AnalysisPayload], ClaimMaterial]
AnalysisHandler = Callable[[BaseModel, AnalysisContext], AnalysisPayload]
VerifierSelector = Callable[[AnalysisPayload], frozenset[str]]


class ToolInvocation(BaseModel):
    """Machine-readable record of the public tool call that produced an artifact."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    tool_name: ToolName
    arguments: dict[str, object]


@dataclass(frozen=True)
class AnalyticsCall:
    """The agent envelope plus independently verified in-memory material."""

    result: ToolResult
    payload: AnalysisPayload | None = None
    report: VerificationReport | None = None
    answer: AnswerResponse | None = None
    verified_ms: float = 0.0


def run_analytics_tool(
    tool_name: ToolName,
    arguments: Mapping[str, object],
    *,
    params_model: type[BaseModel],
    handler: AnalysisHandler,
    method_ref: ScriptRef,
    verifier_ids: tuple[str, ...],
    requirement_id: str,
    value_extractor: ValueExtractor,
    renderer: ClaimRenderer,
    repo_root: Path,
    active: LoadedArtifact,
    run_id: str,
    claimable_statuses: frozenset[ExecutionStatus],
    claim_verifier_selector: VerifierSelector | None = None,
    store: ArtifactStore | None = None,
) -> AnalyticsCall:
    """Execute one explicitly wired analytics tool; no selector or registry exists."""

    held: dict[str, object] = {}
    raw_arguments = dict(arguments)

    def boundary_handler() -> ToolOutcome:
        try:
            params = params_model.model_validate(raw_arguments)
        except ValidationError as exc:
            return ToolOutcome(
                status=ExecutionStatus.INVALID,
                error_code="arguments_invalid",
                summary={"error_code": "arguments_invalid", **invalid_arguments_summary(exc)},
                warnings_tr=[f"{tool_name} parametreleri geçerli değil: {exc.error_count()} hata."],
            )

        native_only = native_only_refusal(active, params.model_dump(mode="json"))
        if native_only:
            return ToolOutcome(
                status=ExecutionStatus.INVALID,
                error_code=NATIVE_ONLY_ERROR,
                summary={"native_only_columns": list(native_only)},
                warnings_tr=[native_only_warning(native_only)],
            )

        context = AnalysisContext(
            repo_root=repo_root.resolve(),
            active_artifact=active.ref,
            active_rows=active.rows,
            active_producer=active.producer,
            active_evidence=active.evidence,
        )
        payload = handler(params, context)
        if payload.result.script_ref != method_ref:
            raise RuntimeError("Analytics implementation returned an unexpected method id")

        t_verify = time.perf_counter()
        report = verify_tool_payload(
            run_id=run_id,
            script_ref=method_ref,
            arguments=raw_arguments,
            payload=payload,
            verifier_ids=verifier_ids,
            requirement_ids=(requirement_id,),
            value_extractor=value_extractor,
            parent_rows=tuple(dict(row) for row in active.rows),
            repo_root=repo_root,
        )
        held["verified_ms"] = (time.perf_counter() - t_verify) * 1000.0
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

        required = (
            claim_verifier_selector(payload)
            if claim_verifier_selector is not None
            else frozenset(verifier_ids)
        )
        try:
            rendered = render_verified_tool_result(
                payload,
                report,
                requirement_id=requirement_id,
                required_verifiers=required,
                renderer=renderer,
                claimable_statuses=claimable_statuses,
            )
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
            answer = store.publish_analysis(
                run_id=run_id,
                invocation=ToolInvocation(tool_name=tool_name, arguments=raw_arguments),
                payload=rendered,
                parent=active.ref,
            )
            held["answer"] = answer
            artifact_ids = tuple(dict.fromkeys(item.artifact_id for item in answer.artifacts))

        return ToolOutcome(
            summary=dict(rendered.result.summary),
            artifact_ids=artifact_ids,
            evidence_ids=list(rendered.result.evidence_ids),
            sources=list(rendered.result.sources),
            warnings_tr=list(rendered.result.warnings_tr),
            status=ExecutionStatus(rendered.result.status),
        )

    result = call_tool(tool_name, boundary_handler)
    return AnalyticsCall(
        result=result,
        payload=held.get("payload"),  # type: ignore[arg-type]
        report=held.get("report"),  # type: ignore[arg-type]
        answer=held.get("answer"),  # type: ignore[arg-type]
        verified_ms=float(held.get("verified_ms", 0.0)),
    )
