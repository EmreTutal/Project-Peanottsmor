"""Deterministic validation of an AnalysisPlan and its execution steps.

Guarantees:
- Unique deliverable and step IDs (also checked by AnalysisPlan).
- Every required deliverable is named by at least one step's `outputs_for`.
- `outputs_for` references valid deliverables; may be empty (a discovery /
  preparation step is not forced to invent a deliverable it does not serve).
- A tool may only be assigned to satisfy a deliverable kind it can produce.
- First data step produces a table (lakehouse/web_url) if no active table exists.
- Analytical tools (causality, change_detection, anomaly) cannot be included
  unless an `analysis` deliverable is declared.
- Runtime step validation checks tool matching and exact `outputs_for` match.

Execution itself is strictly sequential -- one step at a time, chosen by the
model turn by turn -- so there is no dependency graph here to validate.
A tool that needs an active table simply refuses at execution time
(`executor.py`) until one exists; that is the real, load-bearing check, and
this module does not duplicate it as a plan-time guess about ordering.
"""

from __future__ import annotations

from .catalogue import TOOL_CAPABILITIES
from .contracts import (
    AnalysisPlan,
    DeliverableSpec,
    ToolActionName,
    ToolAgentAction,
)

TABLE_PRODUCING_TOOLS: frozenset[ToolActionName] = frozenset({"lakehouse", "web_url", "compute"})


class PlanValidationError(RuntimeError):
    def __init__(self, error_code: str, message_tr: str) -> None:
        super().__init__(message_tr)
        self.error_code = error_code
        self.message_tr = message_tr


def validate_analysis_plan(
    plan: AnalysisPlan,
    *,
    has_active_table: bool = False,
) -> tuple[bool, str | None]:
    """Deterministically check if an AnalysisPlan is valid.

    Returns (True, None) if valid, or (False, error_message_tr) if invalid.
    """
    deliverable_map: dict[str, DeliverableSpec] = {d.id: d for d in plan.deliverables}

    # 1. outputs_for references and coverage of required deliverables.
    # Empty outputs_for is valid (a discovery/preparation step).
    satisfied_deliverables: set[str] = set()
    for step in plan.steps:
        for deliv_id in step.outputs_for:
            if deliv_id not in deliverable_map:
                return False, f"Adım {step.id!r} tanımsız bir teslimi işaret ediyor: {deliv_id!r}."
            deliv = deliverable_map[deliv_id]
            if step.tool in TOOL_CAPABILITIES:
                allowed_produces = TOOL_CAPABILITIES[step.tool].produces
                if deliv.kind not in allowed_produces:
                    return (
                        False,
                        f"Adım {step.id!r} ({step.tool!r}) {deliv.kind!r} türünde teslim üretemez ({deliv_id!r}). "
                        f"Desteklenen teslim türleri: {sorted(allowed_produces)}.",
                    )
            satisfied_deliverables.add(deliv_id)

    for deliv in plan.deliverables:
        if deliv.required and deliv.id not in satisfied_deliverables:
            return (
                False,
                f"Zorunlu teslim {deliv.id!r} ({deliv.description_tr}) hiçbir adım tarafından karşılanmıyor.",
            )

    # 2. Analytical tools require a matching `analysis` deliverable -- a
    # question that only wants a table/column/flag does not get anomaly /
    # change_detection / causality as unrequested enrichment.
    has_analysis_deliverable = any(d.kind == "analysis" for d in plan.deliverables)
    if not has_analysis_deliverable:
        for step in plan.steps:
            if step.tool in ("causality", "change_detection", "anomaly"):
                return (
                    False,
                    f"Soru yalnızca tablo/özet istediği için {step.tool!r} "
                    "aracı ek zenginleştirme olarak eklenemez.",
                )

    # 3. Data dependency verification if no active table exists.
    if not has_active_table:
        data_steps = [s for s in plan.steps if s.tool in ("lakehouse", "web_url")]
        if not data_steps:
            return (
                False,
                "Aktif tablo yokken planın en az bir veri getirme adımı "
                "(lakehouse veya web_url) olmalıdır.",
            )

    return True, None


def validate_plan_step(
    action: ToolAgentAction,
    plan: AnalysisPlan,
    completed_step_ids: set[str],
    verified_deliverables: set[str],
) -> tuple[bool, str | None]:
    """Validate one ToolAgentAction against the current AnalysisPlan.

    Returns (True, None) if valid to execute, or (False, error_message_tr).
    """
    step_map = {step.id: step for step in plan.steps}

    # 1. Step must be in plan
    if action.planned_step_id not in step_map:
        return (
            False,
            f"planned_step_id {action.planned_step_id!r} mevcut planda bulunmuyor.",
        )

    # 2. Step must not already be completed
    if action.planned_step_id in completed_step_ids:
        return (
            False,
            f"planned_step_id {action.planned_step_id!r} daha önce tamamlanmış bir adımdır.",
        )

    planned_step = step_map[action.planned_step_id]

    # 3. Action must match planned tool
    if action.action != planned_step.tool:
        return (
            False,
            f"Aksiyon adı {action.action!r}, planlanan araç {planned_step.tool!r} ile eşleşmiyor.",
        )

    # 4. outputs_for must match exactly and be producible by the action
    if set(action.outputs_for) != set(planned_step.outputs_for):
        return (
            False,
            f"Aksiyonun bildirdiği teslimler ({action.outputs_for}) planlanan teslimlerle "
            f"({planned_step.outputs_for}) birebir eşleşmiyor.",
        )

    deliverable_map = {d.id: d for d in plan.deliverables}
    for deliv_id in action.outputs_for:
        if deliv_id in deliverable_map and action.action in TOOL_CAPABILITIES:
            deliv = deliverable_map[deliv_id]
            allowed_produces = TOOL_CAPABILITIES[action.action].produces
            if deliv.kind not in allowed_produces:
                return (
                    False,
                    f"Aksiyon {action.action!r}, {deliv.kind!r} türünde teslim üretemez ({deliv_id!r}). "
                    f"Desteklenen teslim türleri: {sorted(allowed_produces)}.",
                )

    return True, None
