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

from collections.abc import Callable
from dataclasses import dataclass

from ..contracts import AnswerResponse, ArtifactRef, ExecutionStatus
from .answer_composition import compose_answer_tr
from .narration import AnswerNarrator, narrate_or_fallback
from .deliverables import compute_deliverable_statuses
from .refusal import explain_refusal
from .search_trail import search_trail_tr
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

    def __init__(
        self,
        *,
        narrator: AnswerNarrator | None = None,
        question_tr: str = "",
    ) -> None:
        # The narrator only rephrases what this gate already verified, and
        # `narrate_or_fallback` swallows every failure, so a run without one
        # behaves exactly as it did before: the deterministic composition.
        self.narrator = narrator
        self.question_tr = question_tr

    def _narrate(self, verified_text: str) -> str:
        return narrate_or_fallback(
            self.narrator,
            question_tr=self.question_tr,
            verified_text=verified_text,
        )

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
        # 1. Determine status of each deliverable -- shared with `loop.py`, so
        # an `answer` action and the gate that judges it agree on what
        # "verified" means (`deliverables.py` says why this must be one place).
        deliverable_statuses = compute_deliverable_statuses(
            plan, observations, claims, published_tables, documents
        )

        # Deduplicate verified claims by claim_id
        unique_claims: list[VerifiedClaimRef] = []
        seen_claim_ids: set[str] = set()
        seen_claim_texts: set[str] = set()
        for c in claims:
            if c.claim_id not in seen_claim_ids and c.answer_tr not in seen_claim_texts:
                seen_claim_ids.add(c.claim_id)
                seen_claim_texts.add(c.answer_tr)
                unique_claims.append(c)

        # Keep only current warnings: a rejected attempt belongs in the full
        # transcript, but once the same planned step later succeeds it is no
        # longer a current warning for the final answer, whether the run ends
        # OK or not (for example, an unsupported transform followed by a valid
        # re-plan of that transform must not still warn about the first try).
        warnings_tr = _collect_warnings(observations, omit_recovered=True)

        # 2. Check if stop action was requested
        if action == "stop":
            err = reason_code or fallback_error_code or "unsupported_question"
            return CompletionGateOutcome(
                status=ExecutionStatus.INCONCLUSIVE,
                error_code=err,
                answer_tr=_with_search_trail(explain_refusal(err), observations),
                warnings_tr=warnings_tr,
                verified_claims=tuple(unique_claims),
                deliverable_statuses=deliverable_statuses,
            )

        # 3. Check for timeout or budget exhaustion. The transcript scan looks
        # only for an *unrecovered* timeout: one whose planned step was not
        # later retried successfully. Scanning unconditionally used to mean a
        # single early tool timeout, retried and fixed two turns later, still
        # forced the whole run to end INCONCLUSIVE/`timeout`.
        is_timeout = (
            action == "timeout"
            or fallback_error_code == "timeout"
            or _first_unrecovered(observations, lambda o: o.error_code == "timeout")
            is not None
        )
        if is_timeout:
            return self._format_incomplete(
                status=ExecutionStatus.INCONCLUSIVE,
                error_code="timeout",
                plan=plan,
                observations=observations,
                unique_claims=unique_claims,
                warnings_tr=warnings_tr,
                deliverable_statuses=deliverable_statuses,
            )

        if action == "budget_exhausted" or fallback_error_code == "budget_exhausted":
            return self._format_incomplete(
                status=ExecutionStatus.INCONCLUSIVE,
                error_code="budget_exhausted",
                plan=plan,
                observations=observations,
                unique_claims=unique_claims,
                warnings_tr=warnings_tr,
                deliverable_statuses=deliverable_statuses,
            )

        # 4. Check for unrecoverable errors (e.g., verification mismatch).
        # Same recovery rule as the timeout check above: a step whose later
        # retry passed verification is not a live defect in the final table.
        verification_error_obs = _first_unrecovered(
            observations,
            lambda o: o.error_code in ("operator_value_mismatch", "operator_lineage_broken"),
        )
        if verification_error_obs:
            return self._format_incomplete(
                status=ExecutionStatus.ERROR,
                error_code=verification_error_obs.error_code,
                plan=plan,
                observations=observations,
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
            answer_tr = self._narrate(
                compose_answer_tr(plan, observations, tuple(unique_claims))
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
            err = _missing_required_error_code(
                missing_required, deliverable_statuses, observations, plan
            )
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
            plan=plan,
            observations=observations,
            unique_claims=unique_claims,
            warnings_tr=warnings_tr,
            deliverable_statuses=deliverable_statuses,
        )

    def _format_incomplete(
        self,
        *,
        status: ExecutionStatus,
        error_code: str,
        plan: AnalysisPlan | None,
        observations: list[AgentObservation],
        unique_claims: list[VerifiedClaimRef],
        warnings_tr: tuple[str, ...],
        deliverable_statuses: dict[str, str],
    ) -> CompletionGateOutcome:
        refusal_msg = explain_refusal(error_code)
        if unique_claims:
            # The partial answer is narrated too, but the stop reason below is
            # appended afterwards: a refusal explanation is a contract string,
            # never something the model may rewrite.
            joined_claims = self._narrate(
                compose_answer_tr(plan, observations, tuple(unique_claims))
            )
            answer_tr = (
                f"{joined_claims}\n"
                f"(Çalışma tamamlanamadı; yukarıdakiler o ana kadar doğrulanmış kısmi sonuçlardır. "
                f"Durma nedeni: {refusal_msg})"
            )
        elif status is ExecutionStatus.ERROR:
            # A verification failure is about what was computed, not about
            # where the data was looked for; the trail would only distract.
            answer_tr = refusal_msg
        else:
            answer_tr = _with_search_trail(refusal_msg, observations)

        return CompletionGateOutcome(
            status=status,
            error_code=error_code,
            answer_tr=answer_tr,
            warnings_tr=warnings_tr,
            verified_claims=tuple(unique_claims),
            deliverable_statuses=deliverable_statuses,
        )


def _with_search_trail(refusal_tr: str, observations: list[AgentObservation]) -> str:
    """The refusal, followed by what this run actually searched, if anything."""

    trail = search_trail_tr(observations)
    return f"{refusal_tr}\n\n{trail}" if trail else refusal_tr


def _last_success_step_index(observations: list[AgentObservation]) -> dict[str, int]:
    return {
        observation.planned_step_id: observation.step_index
        for observation in observations
        if observation.status is ExecutionStatus.OK
        and observation.planned_step_id is not None
    }


def _is_recovered(
    observation: AgentObservation, last_success_by_step: dict[str, int]
) -> bool:
    """True when a later successful observation exists for the same planned
    step -- the one rule "recovery" means everywhere in this module."""

    return (
        observation.planned_step_id is not None
        and last_success_by_step.get(observation.planned_step_id, -1)
        > observation.step_index
    )


def _first_unrecovered(
    observations: list[AgentObservation],
    predicate: Callable[[AgentObservation], bool],
) -> AgentObservation | None:
    """The first observation matching `predicate` whose planned step was not
    later retried successfully, or `None` if every match was recovered.

    Used for the timeout and verification-failure checks: scanning the whole
    transcript unconditionally used to mean one early, fully-recovered hiccup
    -- a tool timeout retried and fixed two turns later -- permanently forced
    the terminal status to INCONCLUSIVE/ERROR even when every deliverable the
    plan needed was later verified.
    """

    last_success_by_step = _last_success_step_index(observations)
    for observation in observations:
        if predicate(observation) and not _is_recovered(observation, last_success_by_step):
            return observation
    return None


def _collect_warnings(
    observations: list[AgentObservation],
    *,
    omit_recovered: bool = False,
) -> tuple[str, ...]:
    """Return user-facing warnings in order, optionally hiding repaired tries.

    Recovery is intentionally strict: a later successful observation must name
    the same planned step. This keeps unrelated or optional-step failures
    visible, while the transcript still retains every failed attempt for audit.

    A non-`OK` observation's own `warnings_tr` is written for the model, not
    the asker: `tools/boundary.py` deliberately puts a refused library's own
    exception text there (internal operator and column names included) so a
    planner reading `summary`/`warnings_tr` can act on the exact rule it hit,
    and a few call sites in `agent/executor.py` do the same with a raw
    exception repr from a crashed subprocess or a failed artifact write. None
    of that is written for a person, so an unrecovered refusal is shown
    through `explain_refusal` instead of verbatim -- the same fixed sentence
    the final answer would give for that code.
    """

    last_success_by_step = _last_success_step_index(observations)
    warnings: list[str] = []
    for observation in observations:
        if omit_recovered and _is_recovered(observation, last_success_by_step):
            continue
        texts = observation.warnings_tr
        if observation.status is not ExecutionStatus.OK and observation.error_code:
            texts = (explain_refusal(observation.error_code),)
        for warning in texts:
            if warning and warning not in warnings:
                warnings.append(warning)
    return tuple(warnings)


#: `missing_required` reasons, most specific first. `data_limitation` is
#: reserved for what it says -- an observation that genuinely reported absent
#: data -- so it stops being the answer for every other way a deliverable can
#: end up unverified.
def _missing_required_error_code(
    missing: list[DeliverableSpec],
    statuses: dict[str, str],
    observations: list[AgentObservation],
    plan: AnalysisPlan | None,
) -> str:
    """The most specific reason a required deliverable is not verified.

    Measured live on Q1 (2026-09-20): every step succeeded, all 60 months
    were in the table, and the run still finished with "the data I'd need is
    missing" -- because a `revise_plan` swapped the operation a step ran
    (`pct_change` for `delta`) without updating the deliverable's
    `acceptance.output_column` to match. That is a plan defect the model can
    fix with another `revise_plan`, not an absent series; naming it
    `acceptance_column_mismatch` instead of `data_limitation` is what makes
    the difference visible to whoever reads the refusal.

    "failed" from `compute_deliverable_statuses` covers two different causes
    that must not share a code: a step that ran `OK` but produced a column
    the acceptance no longer names (a plan defect), and a step that itself
    errored or was rejected (a genuine execution failure). `_ran_ok` tells
    them apart by looking for an actual `OK` observation on the deliverable's
    own step, which `statuses` alone does not preserve.
    """

    steps_by_deliverable: dict[str, set[str]] = {}
    for step in plan.steps if plan else ():
        for deliv_id in step.satisfies:
            steps_by_deliverable.setdefault(deliv_id, set()).add(step.id)

    def _ran_ok(deliverable_id: str) -> bool:
        step_ids = steps_by_deliverable.get(deliverable_id, set())
        return any(
            obs.status is ExecutionStatus.OK and obs.planned_step_id in step_ids
            for obs in observations
        )

    ids = {d.id for d in missing}
    if all(statuses.get(deliverable_id) == "pending" for deliverable_id in ids):
        return "deliverable_pending"
    if any(
        statuses.get(d.id) == "failed"
        and d.acceptance.kind in ("column", "flag")
        and _ran_ok(d.id)
        for d in missing
    ):
        return "acceptance_column_mismatch"
    if any(
        obs.error_code in ("data_limitation", "missing_context", "no_matching_data")
        for obs in observations
    ) or any(statuses.get(deliverable_id) == "unavailable" for deliverable_id in ids):
        return "data_limitation"
    if any(statuses.get(deliverable_id) == "failed" for deliverable_id in ids):
        return "execution_failed"
    return "deliverable_not_verified"
