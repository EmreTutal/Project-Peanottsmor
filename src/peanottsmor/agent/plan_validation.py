"""Deterministic validation of an AnalysisPlan and its execution steps.

Guarantees:
- Unique deliverable and step IDs (also checked by AnalysisPlan).
- Step dependency graph is a valid DAG (no cycles, no dangling references).
- Every required deliverable is satisfied by at least one step.
- Satisfies references valid deliverables.
- First data step produces a table (lakehouse) if no active table exists. `web_url`
  publishes a document, never a table, so nothing may depend on it for one.
- Active table tools have data dependencies on a table producer if no active table exists.
- Analytical tools (causality, change_detection, anomaly) cannot be included
  unless an appropriate analysis deliverable is declared.
- Runtime step validation checks tool matching, exact satisfies match,
  and completed dependencies.
"""

from __future__ import annotations

from typing import Iterable

from .catalogue import TOOL_CAPABILITIES
from .contracts import (
    AnalysisAcceptance,
    AnalysisPlan,
    DeliverableSpec,
    PlannedStep,
    ToolActionName,
    ToolAgentAction,
)

TABLE_PRODUCING_TOOLS: frozenset[ToolActionName] = frozenset({"lakehouse", "compute"})
ACTIVE_TABLE_REQUIRING_TOOLS: frozenset[ToolActionName] = frozenset(
    {"compute", "anomaly", "change_detection", "causality"}
)


class PlanValidationError(RuntimeError):
    def __init__(self, error_code: str, message_tr: str) -> None:
        super().__init__(message_tr)
        self.error_code = error_code
        self.message_tr = message_tr


def _detect_cycle(steps: tuple[PlannedStep, ...]) -> str | None:
    """Return an error message if a cycle is found in depends_on graph, else None."""
    step_map = {step.id: step for step in steps}
    visited: dict[str, int] = {}  # 0: unvisited, 1: visiting, 2: visited

    for step in steps:
        visited[step.id] = 0

    cycle_nodes: list[str] = []

    def dfs(node_id: str, path: list[str]) -> bool:
        visited[node_id] = 1
        path.append(node_id)
        step = step_map.get(node_id)
        if step:
            for dep in step.depends_on:
                if dep not in visited:
                    continue
                if visited[dep] == 1:
                    cycle_nodes.extend(path[path.index(dep):] + [dep])
                    return True
                if visited[dep] == 0:
                    if dfs(dep, path):
                        return True
        path.pop()
        visited[node_id] = 2
        return False

    for step in steps:
        if visited[step.id] == 0:
            if dfs(step.id, []):
                cycle_str = " -> ".join(cycle_nodes)
                return f"Planda bağımlılık döngüsü tespit edildi: {cycle_str}"
    return None


def validate_analysis_plan(
    plan: AnalysisPlan,
    *,
    has_active_table: bool = False,
) -> tuple[bool, str | None]:
    """Deterministically check if an AnalysisPlan is valid.

    Returns (True, None) if valid, or (False, error_message_tr) if invalid.
    """
    deliverable_map: dict[str, DeliverableSpec] = {d.id: d for d in plan.deliverables}
    step_map: dict[str, PlannedStep] = {s.id: s for s in plan.steps}

    # 1. Dependency validity
    for step in plan.steps:
        for dep_id in step.depends_on:
            if dep_id == step.id:
                return False, f"Adım {step.id!r} kendisine bağımlı olamaz."
            if dep_id not in step_map:
                return False, f"Adım {step.id!r} bilinmeyen bağımlılık içeriyor: {dep_id!r}."

    # 2. Cycle detection
    cycle_err = _detect_cycle(plan.steps)
    if cycle_err is not None:
        return False, cycle_err

    # 3. Satisfies references and coverage of required deliverables
    satisfied_deliverables: set[str] = set()
    for step in plan.steps:
        if not step.satisfies:
            return False, f"Adım {step.id!r} en az bir teslimi karşılamalıdır (satisfies boş)."
        for deliv_id in step.satisfies:
            if deliv_id not in deliverable_map:
                return False, f"Adım {step.id!r} tanımsız bir teslimi işaret ediyor: {deliv_id!r}."
            deliv = deliverable_map[deliv_id]
            if step.tool in TOOL_CAPABILITIES:
                allowed_produces = TOOL_CAPABILITIES[step.tool].produces
                if deliv.acceptance.kind not in allowed_produces:
                    return (
                        False,
                        f"Adım {step.id!r} ({step.tool!r}) {deliv.acceptance.kind!r} türünde teslim üretemez ({deliv_id!r}). "
                        f"Desteklenen teslim türleri: {sorted(allowed_produces)}.",
                    )
            satisfied_deliverables.add(deliv_id)

    for deliv in plan.deliverables:
        if deliv.required and deliv.id not in satisfied_deliverables:
            return (
                False,
                f"Zorunlu teslim {deliv.id!r} ({deliv.description_tr}) hiçbir adım tarafından karşılanmıyor.",
            )

    # 4. Tool-deliverable compatibility
    analysis_types: set[str] = set()
    for d in plan.deliverables:
        if isinstance(d.acceptance, AnalysisAcceptance):
            analysis_types.add(d.acceptance.analysis_type)

    has_analysis_deliverable = bool(analysis_types)

    for step in plan.steps:
        # Check causality
        if step.tool == "causality":
            if not ("causality" in analysis_types or "relationship" in analysis_types):
                return (
                    False,
                    "Planda ilişki/nedensellik analizi teslimi (causality/relationship) "
                    "bulunmadığı halde causality aracı kullanılamaz.",
                )
            for s_deliv_id in step.satisfies:
                deliv = deliverable_map[s_deliv_id]
                if not (
                    isinstance(deliv.acceptance, AnalysisAcceptance)
                    and deliv.acceptance.analysis_type in ("causality", "relationship")
                ):
                    return (
                        False,
                        f"causality aracı {s_deliv_id!r} teslimini karşılayamaz; "
                        "yalnızca relationship/causality analiz teslimi karşılayabilir.",
                    )

        # Check change_detection
        if step.tool == "change_detection":
            if not ("change_detection" in analysis_types or "change_point" in analysis_types):
                return (
                    False,
                    "Planda kırılma analizi teslimi (change_detection) "
                    "bulunmadığı halde change_detection aracı kullanılamaz.",
                )
            for s_deliv_id in step.satisfies:
                deliv = deliverable_map[s_deliv_id]
                if not (
                    isinstance(deliv.acceptance, AnalysisAcceptance)
                    and deliv.acceptance.analysis_type in ("change_detection", "change_point")
                ):
                    return (
                        False,
                        f"change_detection aracı {s_deliv_id!r} teslimini karşılayamaz; "
                        "yalnızca change_detection analiz teslimi karşılayabilir.",
                    )

        # Check anomaly
        if step.tool == "anomaly":
            if "anomaly" not in analysis_types:
                return (
                    False,
                    "Planda anomali analizi teslimi (anomaly) "
                    "bulunmadığı halde anomaly aracı kullanılamaz.",
                )
            for s_deliv_id in step.satisfies:
                deliv = deliverable_map[s_deliv_id]
                if not (
                    isinstance(deliv.acceptance, AnalysisAcceptance)
                    and deliv.acceptance.analysis_type == "anomaly"
                ):
                    return (
                        False,
                        f"anomaly aracı {s_deliv_id!r} teslimini karşılayamaz; "
                        "yalnızca anomaly analiz teslimi karşılayabilir.",
                    )

    # If only table/column/flag deliverables are present, disallow unrequested analytical tools
    if not has_analysis_deliverable:
        for step in plan.steps:
            if step.tool in ("causality", "change_detection", "anomaly"):
                return (
                    False,
                    f"Soru yalnızca tablo/kolon/işaret istediği için {step.tool!r} "
                    "aracı ek zenginleştirme olarak eklenemez.",
                )

    # 5. Data dependency verification if no active table exists
    if not has_active_table:
        data_steps = [
            s
            for s in plan.steps
            if s.tool in ("lakehouse", "web_url", "ingest_series")
        ]
        if not data_steps:
            return (
                False,
                "Aktif tablo yokken planın en az bir veri getirme adımı "
                "(lakehouse, web_url veya ingest_series) olmalıdır.",
            )

        # Transitive table producers
        table_producing_step_ids: set[str] = set()
        for step in plan.steps:
            if step.tool == "lakehouse":
                table_producing_step_ids.add(step.id)
            elif step.tool == "compute":
                # Compute produces a new table if it depends on a table producer
                if any(dep in table_producing_step_ids for dep in step.depends_on):
                    table_producing_step_ids.add(step.id)

        for step in plan.steps:
            if step.tool in ACTIVE_TABLE_REQUIRING_TOOLS:
                # Must depend directly or transitively on a table producing step
                reachable_producers = [
                    dep for dep in step.depends_on if dep in table_producing_step_ids
                ]
                if not reachable_producers:
                    return (
                        False,
                        f"Aktif tablo yokken {step.tool!r} adımı ({step.id!r}) "
                        "veri üreten bir adıma (lakehouse) bağımlı olmalıdır.",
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

    # 4. Satisfies must match exactly and be producible by action
    if set(action.satisfies) != set(planned_step.satisfies):
        return (
            False,
            f"Aksiyonun bildirdiği teslimler ({action.satisfies}) planlanan teslimlerle "
            f"({planned_step.satisfies}) birebir eşleşmiyor.",
        )

    deliverable_map = {d.id: d for d in plan.deliverables}
    for deliv_id in action.satisfies:
        if deliv_id in deliverable_map and action.action in TOOL_CAPABILITIES:
            deliv = deliverable_map[deliv_id]
            allowed_produces = TOOL_CAPABILITIES[action.action].produces
            if deliv.acceptance.kind not in allowed_produces:
                return (
                    False,
                    f"Aksiyon {action.action!r}, {deliv.acceptance.kind!r} türünde teslim üretemez ({deliv_id!r}). "
                    f"Desteklenen teslim türleri: {sorted(allowed_produces)}.",
                )

    # 5. All depends_on steps must be completed
    for dep_id in planned_step.depends_on:
        if dep_id not in completed_step_ids:
            return (
                False,
                f"Adımın bağımlı olduğu {dep_id!r} adımı henüz tamamlanmadı.",
            )

    return True, None
