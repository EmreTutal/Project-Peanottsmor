"""Deliverable status: the one place that decides whether a plan's deliverable
is verified, still pending, or failed.

Two callers must agree on this, not compute it independently. `loop.py`,
`completion.py` and the answer-time check in `loop.py`'s `AnswerAgentAction`
handling all read the same status from here.

A deliverable is judged only from the real artifact its own bound step(s)
(the steps whose `outputs_for` name it) actually produced -- never from
"some step somewhere ran OK", "some other table happens to exist", or a
column name the model promised in the plan. Section 4.1/P01 item 4 of
`Goal_Uygulama_Plani.md` drops the old acceptance object (hash, predicate
AST, expected `output_column`) entirely: there is nothing left to keep in
sync, and nothing else's artifact can stand in for this deliverable's own.
"""

from __future__ import annotations

from ..contracts import ExecutionStatus
from .contracts import AgentObservation, AnalysisPlan, VerifiedClaimRef

DeliverableStatus = str  # "pending" | "verified" | "failed" | "unavailable"

_UNAVAILABLE_ERROR_CODES = frozenset({"data_limitation", "missing_context", "no_matching_data"})


def produced_real_output(observation: AgentObservation, kind: str) -> bool:
    """Did this one `OK` observation actually produce the kind of artifact a
    deliverable of `kind` needs -- not merely finish without error.

    `loop.py` also uses this to decide whether a step is complete: an
    exploratory call (inspecting a document, reading one page of it) leaves
    its step open for the call that produces the deliverable.
    """

    if kind in ("summary", "analysis"):
        # A document merely being fetched (`artifact_ids`) is not a computed
        # or verified number/finding -- only a step whose tool rendered its
        # own verified sentence counts (`contracts.py`'s `verified_answer_tr`).
        return bool(observation.verified_answer_tr)
    if kind == "evidence":
        return bool(observation.sources) or bool(observation.artifact_ids)
    # "table", "chart", "report" (chart/report have no producer yet).
    return bool(observation.artifact_ids)


def compute_deliverable_statuses(
    plan: AnalysisPlan | None,
    observations: list[AgentObservation],
    claims: list[VerifiedClaimRef] = (),
) -> dict[str, DeliverableStatus]:
    """`deliverable_id -> "pending" | "verified" | "failed" | "unavailable"`."""

    if plan is None:
        return {}

    steps_by_deliverable: dict[str, set[str]] = {}
    for step in plan.steps:
        for deliv_id in step.outputs_for:
            steps_by_deliverable.setdefault(deliv_id, set()).add(step.id)

    statuses: dict[str, DeliverableStatus] = {}
    for deliv in plan.deliverables:
        step_ids = steps_by_deliverable.get(deliv.id, set())
        bound_obs = [o for o in observations if o.planned_step_id in step_ids]

        if not bound_obs:
            statuses[deliv.id] = "pending"
            continue

        ok_obs = [o for o in bound_obs if o.status is ExecutionStatus.OK]
        verified_obs = [
            o
            for o in bound_obs
            if o.status is ExecutionStatus.OK
            or (
                o.status is ExecutionStatus.INCONCLUSIVE
                and o.verified_answer_tr is not None
            )
        ]
        if any(produced_real_output(o, deliv.kind) for o in verified_obs):
            statuses[deliv.id] = "verified"
        elif any(o.error_code in _UNAVAILABLE_ERROR_CODES for o in bound_obs):
            statuses[deliv.id] = "unavailable"
        elif ok_obs or any(
            o.status in (ExecutionStatus.ERROR, ExecutionStatus.INVALID) for o in bound_obs
        ):
            # Either it ran OK but produced nothing this deliverable's kind
            # needs, or it errored/was rejected outright -- both are a
            # genuine execution failure, not an absent series.
            statuses[deliv.id] = "failed"
        else:
            statuses[deliv.id] = "pending"
    return statuses
