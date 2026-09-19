"""Phase guard: which actions may run when, and when a run may finish.

Two rules live here and nowhere else:

1. An action existing is not the same as it being usable. `allowed_actions` is
   checked in Python before dispatch, so a model that asks for `run_recipe`
   during grounding is refused rather than obeyed.
2. Completion is a runtime decision. `completion_blockers` returns the reasons a
   run may not finish; an empty list is the only way to reach synthesis. A model
   saying "done" is not an input to this function.
"""

from __future__ import annotations

from ..contracts import (
    TERMINAL_PHASES,
    ActionName,
    AnalysisRunState,
    AssertionStatus,
    Phase,
)
from ..contracts.evidence import AnalysisAssertion, Finding

#: Public tools and internal orchestrator actions allowed in each phase.
ALLOWED_ACTIONS: dict[Phase, frozenset[ActionName]] = {
    Phase.CLASSIFY: frozenset(),
    Phase.SERIES_GROUNDING: frozenset({"resolve_series", "lakehouse", "web_search"}),
    Phase.METHOD_GROUNDING: frozenset({"resolve_series", "inspect_artifact"}),
    Phase.PLAN_VALIDATION: frozenset(),
    # `apply_operator` is here and nowhere else. An operator produces a derived
    # number, and `SERIES_GROUNDING` is exploration -- deriving there would make
    # an unplanned column citable by a later step, the same failure the
    # lakehouse write guard prevents one layer down.
    Phase.RECIPE_EXECUTION: frozenset(
        {
            "run_recipe",
            "apply_operator",
            "anomaly",
            "causality",
            "change_detection",
            "lakehouse",
            "web_url",
            # Agentic loop (src/peanottsmor/agent/): the model reaches these two
            # from the same phase a plan already executes recipes in, rather
            # than through a new phase. `compute` is the public name for
            # `apply_operator` reached this way; `web_search` was previously
            # unreachable outside SERIES_GROUNDING, but the loop treats it as
            # ordinary evidence-gathering during execution, not grounding.
            "compute",
            "web_search",
        }
    ),
    Phase.RESULT_VERIFICATION: frozenset({"verify", "inspect_artifact"}),
    Phase.EVIDENCE_BINDING: frozenset({"inspect_artifact"}),
    Phase.SYNTHESIS: frozenset({"build_chart", "inspect_artifact"}),
    # Nothing may run while the user is being asked, while a remediation is
    # being planned in code, or once the run has stopped.
    Phase.WAITING_FOR_USER: frozenset(),
    Phase.APPLY_REMEDIATION: frozenset(),
    Phase.COMPLETED: frozenset(),
    Phase.INCONCLUSIVE: frozenset(),
}

#: The analysis spine, kept for documentation and for asserting the happy path.
PHASE_ORDER: tuple[Phase, ...] = (
    Phase.CLASSIFY,
    Phase.SERIES_GROUNDING,
    Phase.METHOD_GROUNDING,
    Phase.PLAN_VALIDATION,
    Phase.RECIPE_EXECUTION,
    Phase.RESULT_VERIFICATION,
    Phase.EVIDENCE_BINDING,
    Phase.SYNTHESIS,
)

#: Every move a run may make. This is the single source of truth: a phase pair
#: absent from this table is refused, so new routes are added deliberately here
#: rather than by relaxing a comparison. Clarification returns to the phase that
#: asked, and verification may route to one registered remediation, so the graph
#: is no longer a straight line.
ALLOWED_TRANSITIONS: dict[Phase, frozenset[Phase]] = {
    Phase.CLASSIFY: frozenset(
        {Phase.SERIES_GROUNDING, Phase.WAITING_FOR_USER, Phase.INCONCLUSIVE}
    ),
    Phase.SERIES_GROUNDING: frozenset(
        {Phase.METHOD_GROUNDING, Phase.WAITING_FOR_USER, Phase.INCONCLUSIVE}
    ),
    Phase.METHOD_GROUNDING: frozenset(
        {Phase.PLAN_VALIDATION, Phase.WAITING_FOR_USER, Phase.INCONCLUSIVE}
    ),
    Phase.PLAN_VALIDATION: frozenset(
        {Phase.RECIPE_EXECUTION, Phase.WAITING_FOR_USER, Phase.INCONCLUSIVE}
    ),
    Phase.RECIPE_EXECUTION: frozenset({Phase.RESULT_VERIFICATION, Phase.INCONCLUSIVE}),
    Phase.RESULT_VERIFICATION: frozenset(
        {
            Phase.EVIDENCE_BINDING,
            Phase.RECIPE_EXECUTION,
            Phase.APPLY_REMEDIATION,
            Phase.WAITING_FOR_USER,
            Phase.INCONCLUSIVE,
        }
    ),
    Phase.APPLY_REMEDIATION: frozenset({Phase.PLAN_VALIDATION, Phase.INCONCLUSIVE}),
    Phase.EVIDENCE_BINDING: frozenset({Phase.SYNTHESIS, Phase.INCONCLUSIVE}),
    Phase.SYNTHESIS: frozenset({Phase.COMPLETED, Phase.INCONCLUSIVE}),
    # A paused run resumes in the phase that asked the question; the engine
    # supplies that phase, so every re-entry point is listed explicitly.
    Phase.WAITING_FOR_USER: frozenset(
        {
            Phase.CLASSIFY,
            Phase.SERIES_GROUNDING,
            Phase.METHOD_GROUNDING,
            Phase.PLAN_VALIDATION,
            Phase.RESULT_VERIFICATION,
            Phase.INCONCLUSIVE,
        }
    ),
    Phase.COMPLETED: frozenset(),
    Phase.INCONCLUSIVE: frozenset(),
}


class PhaseViolation(RuntimeError):
    """Raised when a dispatch or transition breaks the protocol."""


def is_action_allowed(phase: Phase, action_name: ActionName) -> bool:
    """Return whether an internal action or public tool may run in `phase`."""
    return action_name in ALLOWED_ACTIONS[phase]


def require_action_allowed(phase: Phase, action_name: ActionName) -> None:
    """Raise unless `action_name` is permitted in `phase`."""
    if not is_action_allowed(phase, action_name):
        raise PhaseViolation(
            f"{action_name!r} aksiyonu {phase.value!r} fazında kullanılamaz"
        )


def is_transition_allowed(current: Phase, target: Phase) -> bool:
    """Return whether `current -> target` is a declared move."""
    return target in ALLOWED_TRANSITIONS[current]


def require_valid_transition(current: Phase, target: Phase) -> None:
    """Raise unless `current -> target` appears in `ALLOWED_TRANSITIONS`.

    A finished run makes no further moves, so a terminal phase is reported on its
    own rather than as a generic invalid edge.
    """
    if current in TERMINAL_PHASES:
        raise PhaseViolation(
            f"{current.value!r} sonlanmış bir fazdır; yeni geçiş yapılamaz"
        )
    if not is_transition_allowed(current, target):
        raise PhaseViolation(
            f"Geçersiz faz geçişi: {current.value!r} -> {target.value!r}"
        )


def completion_blockers(
    state: AnalysisRunState,
    findings: list[Finding],
    assertions: list[AnalysisAssertion],
) -> list[str]:
    """Return why this run may NOT be reported as completed.

    An empty list means every invariant holds. Any other result must surface to
    the user as `inconclusive`, `clarification_required` or `degraded` — never as
    a confident answer.
    """
    blockers: list[str] = []

    if state.plan is None:
        blockers.append("Doğrulanmış bir analiz planı yok")
    elif state.plan.clarification_needed:
        blockers.append("Plan kullanıcıya sorulacak açık bir soru içeriyor")

    if not state.catalog_revision:
        blockers.append("Katalog sürümü sabitlenmemiş")
    if not state.snapshot_ids:
        blockers.append("Hangi veri snapshot'ının kullanıldığı kayıtlı değil")
    if not findings:
        blockers.append("Hiçbir bulgu üretilmedi")

    for requirement_id in state.requirement_ids:
        covered = any(
            claim.requirement_id == requirement_id
            for finding in findings
            for claim in finding.claims
        )
        if not covered:
            blockers.append(f"{requirement_id} gereksinimi için bağlanmış iddia yok")

    for assertion in assertions:
        if assertion.status is AssertionStatus.FAILED:
            blockers.append(f"{assertion.check_name} kontrolü başarısız")

    for finding in findings:
        if not finding.evidence.series_ids and not finding.evidence.source_refs:
            blockers.append(f"{finding.finding_id} bulgusu hiçbir kaynağa bağlı değil")
        known = {value.value_id for value in finding.verified_values}
        for claim in finding.claims:
            unknown = [ref for ref in claim.verified_value_ids if ref not in known]
            if unknown:
                blockers.append(
                    f"{claim.claim_id} iddiası doğrulanmamış değere atıf yapıyor: {unknown}"
                )

    return blockers
