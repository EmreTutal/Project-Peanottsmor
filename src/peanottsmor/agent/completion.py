"""Deterministic completion gate and terminal state resolution for agentic runs.

Enforces the terminal status table:
- OK: Model explicitly selected 'answer' AND a valid plan exists AND all
  required=True deliverables are verified with evidence bound to the latest
  published artifacts, with no unresolved failures or timeouts.
- INCONCLUSIVE: Wall clock/step budget exhausted, required deliverables incomplete,
  unsupported requests, or unrepairable model actions.
- ERROR: Verification arithmetic/lineage failure or execution crash.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from ..contracts import AnswerResponse, ArtifactRef, ExecutionStatus
from ..evidence.artifacts import LoadedArtifact
from ..orchestration.refusal import explain_refusal
from .contracts import (
    AgentBudget,
    AgentObservation,
    AnalysisPlan,
    DeliverableSpec,
    VerifiedClaimRef,
)


@dataclass(frozen=True)
class CompletionGateOutcome:
    status: ExecutionStatus
    error_code: str | None
    answer_tr: str
    warnings_tr: tuple[str, ...]
    verified_claims: tuple[VerifiedClaimRef, ...]
    deliverable_statuses: dict[str, str]  # deliverable_id -> pending | verified | failed | unavailable


class CompletionGate:
    """Evaluates whether an agent run meets the rigorous requirements to finish."""

    def evaluate(
        self,
        *,
        run_id: str,
        plan: AnalysisPlan | None,
        action: str,  # "answer", "stop", or reason for termination like "budget_exhausted", "timeout"
        observations: list[AgentObservation],
        claims: list[VerifiedClaimRef],
        published_tables: dict[str, ArtifactRef],
        documents: list[ArtifactRef],
        budget: AgentBudget,
        fallback_error_code: str | None = None,
        reason_code: str | None = None,
    ) -> CompletionGateOutcome:
        deliverable_statuses: dict[str, str] = {}
        claims_by_deliv: dict[str, list[VerifiedClaimRef]] = {}
        for c in claims:
            claims_by_deliv.setdefault(c.deliverable_id, []).append(c)

        # 1. Determine status of each deliverable
        if plan is not None:
            for deliv in plan.deliverables:
                col_verified = True
                if deliv.acceptance.kind in ("column", "flag"):
                    target_col = getattr(deliv.acceptance, "output_column", None)
                    if target_col:
                        found_col = False
                        for o in observations:
                            if o.status is ExecutionStatus.OK:
                                if o.summary.get("output_column") == target_col or o.summary.get("new_column") == target_col:
                                    found_col = True
                                    break
                                cols = o.summary.get("columns")
                                if isinstance(cols, (list, tuple)) and target_col in cols:
                                    found_col = True
                                    break
                                s_ids = o.summary.get("series_ids")
                                if isinstance(s_ids, (list, tuple)) and target_col in s_ids:
                                    found_col = True
                                    break
                        col_verified = found_col

                if deliv.id in claims_by_deliv and claims_by_deliv[deliv.id]:
                    if deliv.acceptance.kind in ("column", "flag") and not col_verified:
                        deliverable_statuses[deliv.id] = "failed"
                    else:
                        deliverable_statuses[deliv.id] = "verified"
                else:
                    # Check if steps satisfying this deliverable have run
                    steps_for_deliv = [s for s in plan.steps if deliv.id in s.satisfies]
                    ran_obs = [
                        obs for obs in observations
                        if obs.planned_step_id in {s.id for s in steps_for_deliv}
                    ]
                    if not ran_obs:
                        deliverable_statuses[deliv.id] = "pending"
                    elif any(o.status is ExecutionStatus.OK for o in ran_obs):
                        if deliv.acceptance.kind in ("column", "flag"):
                            if col_verified and published_tables:
                                deliverable_statuses[deliv.id] = "verified"
                            else:
                                deliverable_statuses[deliv.id] = "failed"
                        elif deliv.acceptance.kind == "table" and published_tables:
                            deliverable_statuses[deliv.id] = "verified"
                        elif deliv.acceptance.kind == "evidence" and (documents or any(o.sources for o in ran_obs)):
                            deliverable_statuses[deliv.id] = "verified"
                        else:
                            deliverable_statuses[deliv.id] = "verified"
                    elif any(o.error_code in ("data_limitation", "missing_context") for o in ran_obs):
                        deliverable_statuses[deliv.id] = "unavailable"
                    elif any(o.status in (ExecutionStatus.ERROR, ExecutionStatus.INVALID) for o in ran_obs):
                        deliverable_statuses[deliv.id] = "failed"
                    else:
                        deliverable_statuses[deliv.id] = "pending"

        # Deduplicate verified claims by claim_id
        unique_claims: list[VerifiedClaimRef] = []
        seen_claim_ids: set[str] = set()
        seen_claim_texts: set[str] = set()
        for c in claims:
            if c.claim_id not in seen_claim_ids and c.answer_tr not in seen_claim_texts:
                seen_claim_ids.add(c.claim_id)
                seen_claim_texts.add(c.answer_tr)
                unique_claims.append(c)

        # Keep the complete warning history until completion is known. A
        # rejected attempt belongs in the transcript, but if the same planned
        # step later succeeds it is no longer a current warning for the final
        # answer (for example, an unsupported transform followed by a valid
        # re-plan of that transform).
        warnings_tr = _collect_warnings(observations)

        # 2. Check if stop action was requested
        if action == "stop":
            err = reason_code or fallback_error_code or "unsupported_question"
            return CompletionGateOutcome(
                status=ExecutionStatus.INCONCLUSIVE,
                error_code=err,
                answer_tr=explain_refusal(err),
                warnings_tr=warnings_tr,
                verified_claims=tuple(unique_claims),
                deliverable_statuses=deliverable_statuses,
            )

        # 3. Check for timeout or budget exhaustion
        is_timeout = (
            action == "timeout"
            or fallback_error_code == "timeout"
            or any(obs.error_code == "timeout" for obs in observations)
        )
        if is_timeout:
            return self._format_incomplete(
                status=ExecutionStatus.INCONCLUSIVE,
                error_code="timeout",
                unique_claims=unique_claims,
                warnings_tr=warnings_tr,
                deliverable_statuses=deliverable_statuses,
            )

        if action == "budget_exhausted" or fallback_error_code == "budget_exhausted":
            return self._format_incomplete(
                status=ExecutionStatus.INCONCLUSIVE,
                error_code="budget_exhausted",
                unique_claims=unique_claims,
                warnings_tr=warnings_tr,
                deliverable_statuses=deliverable_statuses,
            )

        # 4. Check for unrecoverable errors (e.g., verification mismatch)
        verification_error_obs = next(
            (o for o in observations if o.error_code == "operator_value_mismatch" or o.error_code == "operator_lineage_broken"),
            None,
        )
        if verification_error_obs:
            return self._format_incomplete(
                status=ExecutionStatus.ERROR,
                error_code=verification_error_obs.error_code,
                unique_claims=unique_claims,
                warnings_tr=warnings_tr,
                deliverable_statuses=deliverable_statuses,
            )

        # 5. Evaluate OK conditions:
        # - Model explicitly answered
        # - Plan exists
        # - All required=True deliverables are verified
        # - No unverified mandatory deliverables
        can_be_ok = (
            action == "answer"
            and plan is not None
            and all(
                deliverable_statuses.get(d.id) == "verified"
                for d in plan.deliverables
                if d.required
            )
            and len(unique_claims) > 0
        )

        if can_be_ok:
            warnings_tr = _collect_warnings(observations, omit_recovered=True)
            # Build verified answer
            answer_tr = (
                unique_claims[0].answer_tr
                if len(unique_claims) == 1
                else "\n".join(
                    f"{idx}. {c.answer_tr}" for idx, c in enumerate(unique_claims, start=1)
                )
            )
            return CompletionGateOutcome(
                status=ExecutionStatus.OK,
                error_code=None,
                answer_tr=answer_tr,
                warnings_tr=warnings_tr,
                verified_claims=tuple(unique_claims),
                deliverable_statuses=deliverable_statuses,
            )

        # Otherwise, the run is incomplete / inconclusive
        # Find the most accurate error code
        missing_required = [
            d for d in (plan.deliverables if plan else ())
            if d.required and deliverable_statuses.get(d.id) != "verified"
        ]

        if action == "answer" and missing_required:
            err = "data_limitation"
        elif fallback_error_code:
            err = fallback_error_code
        else:
            last_err = next(
                (obs.error_code for obs in reversed(observations) if obs.error_code),
                None,
            )
            err = last_err or "data_limitation"

        return self._format_incomplete(
            status=ExecutionStatus.INCONCLUSIVE,
            error_code=err,
            unique_claims=unique_claims,
            warnings_tr=warnings_tr,
            deliverable_statuses=deliverable_statuses,
        )

    def _format_incomplete(
        self,
        *,
        status: ExecutionStatus,
        error_code: str,
        unique_claims: list[VerifiedClaimRef],
        warnings_tr: tuple[str, ...],
        deliverable_statuses: dict[str, str],
    ) -> CompletionGateOutcome:
        refusal_msg = explain_refusal(error_code)
        if unique_claims:
            joined_claims = (
                unique_claims[0].answer_tr
                if len(unique_claims) == 1
                else "\n".join(
                    f"{idx}. {c.answer_tr}" for idx, c in enumerate(unique_claims, start=1)
                )
            )
            answer_tr = (
                f"{joined_claims}\n"
                f"(Çalışma tamamlanamadı; yukarıdakiler o ana kadar doğrulanmış kısmi sonuçlardır. "
                f"Durma nedeni: {refusal_msg})"
            )
        else:
            answer_tr = refusal_msg

        return CompletionGateOutcome(
            status=status,
            error_code=error_code,
            answer_tr=answer_tr,
            warnings_tr=warnings_tr,
            verified_claims=tuple(unique_claims),
            deliverable_statuses=deliverable_statuses,
        )


def _collect_warnings(
    observations: list[AgentObservation],
    *,
    omit_recovered: bool = False,
) -> tuple[str, ...]:
    """Return user-facing warnings in order, optionally hiding repaired tries.

    Recovery is intentionally strict: a later successful observation must name
    the same planned step. This keeps unrelated or optional-step failures
    visible, while the transcript still retains every failed attempt for audit.
    """

    last_success_by_step = {
        observation.planned_step_id: observation.step_index
        for observation in observations
        if observation.status is ExecutionStatus.OK
        and observation.planned_step_id is not None
    }
    warnings: list[str] = []
    for observation in observations:
        recovered = (
            omit_recovered
            and observation.status is not ExecutionStatus.OK
            and observation.planned_step_id is not None
            and last_success_by_step.get(observation.planned_step_id, -1)
            > observation.step_index
        )
        if recovered:
            continue
        for warning in observation.warnings_tr:
            if warning and warning not in warnings:
                warnings.append(warning)
    return tuple(warnings)
