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

from ..contracts import ExecutionStatus
from .answer_composition import compose_answer_tr
from .narration import AnswerNarrator, narrate_or_fallback
from .deliverables import compute_deliverable_statuses
from .refusal import explain_refusal
from .search_trail import search_trail_tr
from .series_provenance import selection_note_tr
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
        budget: AgentBudget,
        fallback_error_code: str | None = None,
        reason_code: str | None = None,
    ) -> CompletionGateOutcome:
        # 1. Determine status of each deliverable -- shared with `loop.py`, so
        # an `answer` action and the gate that judges it agree on what
        # "verified" means (`deliverables.py` says why this must be one place).
        deliverable_statuses = compute_deliverable_statuses(plan, observations, claims)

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
            refusal_msg = explain_refusal(err)
            trail = search_trail_tr(observations)
            if err == "missing_context" and trail and _catalog_was_ambiguous(observations):
                # The planner is told to stop with `missing_context` when the
                # choice between catalog candidates is the user's. The fixed
                # `missing_context` text says "no table yet" -- measured live
                # on a follow-up that had one -- so the candidate question
                # stands alone.
                answer_tr = trail
            else:
                answer_tr = _with_search_trail(refusal_msg, observations)
            return CompletionGateOutcome(
                status=ExecutionStatus.INCONCLUSIVE,
                error_code=err,
                answer_tr=answer_tr,
                warnings_tr=tuple(warning for warning in warnings_tr if warning != refusal_msg),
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
        # A pure-table plan (no compute/analysis deliverable) never produces
        # a `VerifiedClaimRef` -- claims exist only for a step whose tool
        # rendered its own verified sentence -- so requiring one here would
        # make "fetch a table, answer" structurally unable to finish OK.
        # `deliverable_statuses` already requires the bound step's own real
        # artifact (`deliverables.py`), which is the actual grounding.
        can_be_ok = (
            action == "answer"
            and plan is not None
            and all(
                deliverable_statuses.get(d.id) == "verified"
                for d in plan.deliverables
                if d.required
            )
        )

        if can_be_ok:
            verified_text = compose_answer_tr(plan, observations, tuple(unique_claims))
            # An evidence-only plan can verify that a source/artifact exists
            # without producing anything that can safely be said to the user.
            # Returning OK with an empty answer is therefore a false success:
            # the requested value or comparison may never have been extracted.
            has_verified_output_artifact = any(
                deliverable_statuses.get(deliverable.id) == "verified"
                and deliverable.kind in {"table", "chart", "report"}
                for deliverable in plan.deliverables
                if deliverable.required
            )
            if not verified_text.strip() and not has_verified_output_artifact:
                return self._format_incomplete(
                    status=ExecutionStatus.INCONCLUSIVE,
                    error_code="deliverable_not_verified",
                    plan=plan,
                    observations=observations,
                    unique_claims=unique_claims,
                    warnings_tr=warnings_tr,
                    deliverable_statuses=deliverable_statuses,
                )
            answer_tr = _with_selection_note(self._narrate(verified_text), observations)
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
            joined_claims = _with_selection_note(
                self._narrate(compose_answer_tr(plan, observations, tuple(unique_claims))),
                observations,
            )
            answer_tr = (
                f"{joined_claims}\n"
                f"(Çalışma tamamlanamadı; yukarıdakiler o ana kadar doğrulanmış kısmi sonuçlardır. "
                f"Durma nedeni: {refusal_msg})"
            )
        elif status is ExecutionStatus.ERROR or error_code in _MODEL_UNAVAILABLE_CODES:
            # A verification failure is about what was computed, and a model
            # that did not answer in time is about the provider; neither is
            # about where the data was looked for. Measured live: a timeout
            # ended with "birden fazla aday çıktı, seçimi size bırakıyorum",
            # sending the reader to pick a series the run never got to use.
            answer_tr = refusal_msg
        else:
            answer_tr = _with_search_trail(refusal_msg, observations)

        return CompletionGateOutcome(
            status=status,
            error_code=error_code,
            answer_tr=answer_tr,
            # The stop reason is already the answer; repeating it as a
            # warning reads as a second, separate problem.
            warnings_tr=tuple(warning for warning in warnings_tr if warning != refusal_msg),
            verified_claims=tuple(unique_claims),
            deliverable_statuses=deliverable_statuses,
        )


def _with_selection_note(answer_tr: str, observations: list[AgentObservation]) -> str:
    """The answer, followed by which series were chosen and how (T04.4).

    Appended after narration, like a refusal reason: the narrator may rephrase
    verified text, but it must not be able to drop the sentence that says a
    series was picked rather than matched.
    """

    note = selection_note_tr(observations)
    return f"{answer_tr}\n\n{note}" if note else answer_tr


#: Stops caused by the planner model not answering, not by the data.
_MODEL_UNAVAILABLE_CODES = frozenset({"planner_timeout", "planner_unavailable"})


def _catalog_was_ambiguous(observations: list[AgentObservation]) -> bool:
    return any(
        obs.action == "catalog" and obs.summary.get("verdict") == "ambiguous"
        for obs in observations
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
    # A refused plan has no planned step; it is recovered once a later plan
    # or revision was accepted. Kept, its explanation ("no step ran because
    # the plan failed its rules") contradicts the steps that did run.
    last_accepted_plan = max(
        (
            observation.step_index
            for observation in observations
            if observation.action in ("plan", "revise_plan")
            and observation.status is ExecutionStatus.OK
        ),
        default=-1,
    )
    # An unreadable planner reply has no planned step either; the next
    # successful turn shows the planner recovered. Kept, "no readable next
    # action" sits under an answer whose every deliverable was verified.
    last_ok_step = max(
        (
            observation.step_index
            for observation in observations
            if observation.status is ExecutionStatus.OK
        ),
        default=-1,
    )
    warnings: list[str] = []
    for observation in observations:
        if omit_recovered and (
            _is_recovered(observation, last_success_by_step)
            or (
                observation.action in ("plan", "revise_plan")
                and observation.step_index < last_accepted_plan
            )
            or (
                observation.action == "parse_error"
                and observation.step_index < last_ok_step
            )
        ):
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

    "failed" from `compute_deliverable_statuses` now means one thing only: the
    deliverable's own bound step ran and either errored/was rejected, or ran
    `OK` without producing the kind of real artifact that deliverable needs.
    There is no more acceptance object a revision can silently desync from
    (`deliverables.py`), so there is no longer a separate
    "ran fine but the wrong column" code to distinguish here.
    """

    ids = {d.id for d in missing}
    if all(statuses.get(deliverable_id) == "pending" for deliverable_id in ids):
        return "deliverable_pending"
    if any(
        obs.error_code in ("data_limitation", "missing_context", "no_matching_data")
        for obs in observations
    ) or any(statuses.get(deliverable_id) == "unavailable" for deliverable_id in ids):
        return "data_limitation"
    if any(statuses.get(deliverable_id) == "failed" for deliverable_id in ids):
        return "execution_failed"
    return "deliverable_not_verified"
