"""Deliverable status: the one place that decides whether a plan's deliverable
is verified, still pending, or failed.

Two callers must agree on this, not compute it independently. `loop.py` used
to track its own notion of "done" from `action.satisfies` on any `OK` step,
while `CompletionGate.evaluate` recomputed a stricter one from the
deliverable's acceptance (matching the produced column against
`acceptance.output_column`). A run whose every step returned OK could still
end with the model calling `action="answer"`, the loop accepting that at face
value, and the gate then discovering -- only after the run had already
finished -- that a deliverable's `output_column` did not match what the last
`revise_plan` actually produced. The run reported `data_limitation` ("the data
I'd need is missing") for a table that had every value in it; the real defect
was an acceptance field the model forgot to update. Both callers now read the
same status from here, so the loop can refuse to end on an `answer` the gate
would reject, and give the model a turn to fix the acceptance instead.
"""

from __future__ import annotations

from ..contracts import ArtifactRef, ExecutionStatus
from .contracts import AgentObservation, AnalysisPlan, VerifiedClaimRef

DeliverableStatus = str  # "pending" | "verified" | "failed" | "unavailable"


def compute_deliverable_statuses(
    plan: AnalysisPlan | None,
    observations: list[AgentObservation],
    claims: list[VerifiedClaimRef],
    published_tables: dict[str, ArtifactRef],
    documents: list[ArtifactRef],
) -> dict[str, DeliverableStatus]:
    """`deliverable_id -> "pending" | "verified" | "failed" | "unavailable"`.

    A `column`/`flag` deliverable is `verified` only when some `OK` observation
    actually produced (or names) the exact column its `acceptance.output_column`
    states -- not merely because a step claiming to satisfy it ran and
    succeeded. That distinction is what a revision that renames the produced
    column without updating `acceptance` gets caught on.
    """

    if plan is None:
        return {}

    claims_by_deliv: dict[str, list[VerifiedClaimRef]] = {}
    for claim in claims:
        claims_by_deliv.setdefault(claim.deliverable_id, []).append(claim)

    statuses: dict[str, DeliverableStatus] = {}
    for deliv in plan.deliverables:
        col_verified = True
        if deliv.acceptance.kind in ("column", "flag"):
            target_col = getattr(deliv.acceptance, "output_column", None)
            if target_col:
                found_col = False
                for o in observations:
                    if o.status is ExecutionStatus.OK:
                        if (
                            o.summary.get("output_column") == target_col
                            or o.summary.get("new_column") == target_col
                        ):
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
                statuses[deliv.id] = "failed"
            else:
                statuses[deliv.id] = "verified"
        else:
            steps_for_deliv = [s for s in plan.steps if deliv.id in s.satisfies]
            ran_obs = [
                obs
                for obs in observations
                if obs.planned_step_id in {s.id for s in steps_for_deliv}
            ]
            if not ran_obs:
                statuses[deliv.id] = "pending"
            elif any(o.status is ExecutionStatus.OK for o in ran_obs):
                if deliv.acceptance.kind in ("column", "flag"):
                    if col_verified and published_tables:
                        statuses[deliv.id] = "verified"
                    else:
                        statuses[deliv.id] = "failed"
                elif deliv.acceptance.kind == "table" and published_tables:
                    statuses[deliv.id] = "verified"
                elif deliv.acceptance.kind == "evidence" and (
                    documents or any(o.sources for o in ran_obs)
                ):
                    statuses[deliv.id] = "verified"
                else:
                    statuses[deliv.id] = "verified"
            elif any(o.error_code in ("data_limitation", "missing_context") for o in ran_obs):
                statuses[deliv.id] = "unavailable"
            elif any(o.status in (ExecutionStatus.ERROR, ExecutionStatus.INVALID) for o in ran_obs):
                statuses[deliv.id] = "failed"
            else:
                statuses[deliv.id] = "pending"
    return statuses
