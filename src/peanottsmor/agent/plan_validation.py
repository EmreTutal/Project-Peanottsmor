"""Deterministic validation of an AnalysisPlan and its execution steps.

Guarantees:
- Unique deliverable and step IDs (also checked by AnalysisPlan).
- Every required deliverable is named by at least one step's `outputs_for`.
- `outputs_for` references valid deliverables; may be empty (a discovery /
  preparation step is not forced to invent a deliverable it does not serve).
- A tool may only be assigned to satisfy a deliverable kind it can produce.
- Without an active table, the plan fetches data at least once (lakehouse,
  web_url or ingest_series). `web_url` publishes a document, never a table;
  a table from it comes from a later `document` extract.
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

from ..tools.registry import TOOL_REGISTRY
from .contracts import (
    AnalysisPlan,
    DeliverableSpec,
    ToolAgentAction,
)


class PlanValidationError(RuntimeError):
    def __init__(self, error_code: str, message_tr: str) -> None:
        super().__init__(message_tr)
        self.error_code = error_code
        self.message_tr = message_tr


def validate_analysis_plan(
    plan: AnalysisPlan,
    *,
    has_active_table: bool = False,
    has_documents: bool = False,
) -> tuple[bool, str | None]:
    """Deterministically check if an AnalysisPlan is valid.

    ``has_documents``: a document the user uploaded is already held, so a
    `document` step counts as the plan's data step.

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
            if step.tool in TOOL_REGISTRY:
                allowed_produces = TOOL_REGISTRY[step.tool].produces
                if deliv.kind not in allowed_produces:
                    return (
                        False,
                        f"Adım {step.id!r} ({step.tool!r}) {deliv.kind!r} türünde teslim üretemez ({deliv_id!r}). "
                        f"Desteklenen teslim türleri: {sorted(allowed_produces)}. "
                        + _producers_hint(deliv.kind),
                    )
            satisfied_deliverables.add(deliv_id)

    for deliv in plan.deliverables:
        if deliv.required and deliv.id not in satisfied_deliverables:
            return (
                False,
                f"Zorunlu teslim {deliv.id!r} ({deliv.description_tr}) hiçbir adım tarafından karşılanmıyor.",
            )

    # 2. An analytical registry entry requires a matching `analysis`
    # deliverable.  This is derived from `produces`, not a second, stale
    # hand-maintained list of analysis tool names.
    has_analysis_deliverable = any(d.kind == "analysis" for d in plan.deliverables)
    if not has_analysis_deliverable:
        for step in plan.steps:
            spec = TOOL_REGISTRY.get(step.tool)
            if spec is not None and "analysis" in spec.produces:
                return (
                    False,
                    f"Soru yalnızca tablo/özet istediği için {step.tool!r} "
                    "aracı ek zenginleştirme olarak eklenemez.",
                )

    # 3. Data dependency verification if no active table exists.
    if not has_active_table:
        data_tools = ("lakehouse", "web_url", "ingest_series") + (
            ("document",) if has_documents else ()
        )
        data_steps = [s for s in plan.steps if s.tool in data_tools]
        if not data_steps:
            return (
                False,
                "Aktif tablo yokken planın en az bir veri getirme adımı "
                + ("(lakehouse, web_url, ingest_series veya yüklenen belge için document) olmalıdır."
                   if has_documents else "(lakehouse, web_url veya ingest_series) olmalıdır."),
            )

    return True, None


def _producers_hint(kind: str) -> str:
    """Which tools can produce `kind` -- so a refusal points to a real step.

    Measured live (G11): told only that `web_url` cannot produce a summary,
    the model downgraded the deliverable to `evidence` instead of adding the
    `document` step that quotes the page, and the answer then had nothing
    verified to say.
    """

    producers = sorted(name for name, spec in TOOL_REGISTRY.items() if kind in spec.produces)
    hint = f"{kind!r} üretebilen araçlar: {producers}."
    if kind == "summary" and "document" in producers:
        hint += (
            " Bir web sayfasından alıntılı özet için web_url'dan sonra document "
            "operation=excerpt adımı ekle; teslimin türünü düşürme."
        )
    return hint


def validate_plan_step(
    action: ToolAgentAction,
    plan: AnalysisPlan,
    closed_step_ids: set[str],
    verified_deliverables: set[str],
) -> tuple[bool, str | None]:
    """Validate one ToolAgentAction against the current AnalysisPlan.

    ``closed_step_ids`` -- steps that already produced their bound
    deliverable(s) -- is the set that actually blocks re-selection. A step
    that ran (maybe more than once, an exploratory read) but produced no
    deliverable yet stays open; only `agent/loop.py`'s `closed_step_ids`
    (not its broader `completed_step_ids`) is ever passed here, so the two
    names must not be confused at any call site.

    Returns (True, None) if valid to execute, or (False, error_message_tr).
    """
    step_map = {step.id: step for step in plan.steps}
    open_for_tool = [
        step.id
        for step in plan.steps
        if step.tool == action.action and step.id not in closed_step_ids
    ]
    # Every refusal below names where this action can go, so a repeat of the
    # same mismatch is never the model's only option.
    hint = (
        f" {action.action!r} için açık adım(lar): {', '.join(open_for_tool)}."
        if open_for_tool
        else f" Planda açık {action.action!r} adımı yok; bu aracı kullanmak için "
        "revise_plan ile yeni bir adım ekle."
    )

    # 1. Step must be in plan
    if action.planned_step_id not in step_map:
        return (
            False,
            f"planned_step_id {action.planned_step_id!r} mevcut planda bulunmuyor." + hint,
        )

    # 2. Step must not already be closed
    if action.planned_step_id in closed_step_ids:
        return (
            False,
            f"planned_step_id {action.planned_step_id!r} daha önce tamamlanmış bir adımdır." + hint,
        )

    planned_step = step_map[action.planned_step_id]

    # 3. Action must match planned tool
    if action.action != planned_step.tool:
        return (
            False,
            f"Aksiyon adı {action.action!r}, planlanan araç {planned_step.tool!r} ile eşleşmiyor."
            + hint,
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
        if deliv_id in deliverable_map and action.action in TOOL_REGISTRY:
            deliv = deliverable_map[deliv_id]
            allowed_produces = TOOL_REGISTRY[action.action].produces
            if deliv.kind not in allowed_produces:
                return (
                    False,
                    f"Aksiyon {action.action!r}, {deliv.kind!r} türünde teslim üretemez ({deliv_id!r}). "
                    f"Desteklenen teslim türleri: {sorted(allowed_produces)}.",
                )
            # 5. A plain `sql` query (preserve_current_table false) returns a
            # verified sentence and publishes no table, so a `table`
            # deliverable bound to it can never verify. Measured live
            # (2026-09-23, uploaded CSV): the model found the right maximum,
            # bound it to kind=table, had every `answer` refused, and the run
            # ended as `execution_failed` -- "a problem on our side" -- with
            # the correct number already on screen. Refusing here costs one
            # turn and names the two ways out.
            if (
                action.action == "sql"
                and deliv.kind == "table"
                and not action.arguments.get("preserve_current_table")
                and not action.arguments.get("subset_current_table")
            ):
                return (
                    False,
                    f"sql adımı preserve_current_table=false iken tablo yayımlamaz, yalnız "
                    f"doğrulanmış bir özet cümlesi döndürür; bu yüzden {deliv_id!r} "
                    "(kind=table) bu sorguyla doğrulanamaz. Ya revise_plan ile bu teslimi "
                    "kind=summary yap, ya da sorgu mevcut tabloya sütun/satır ekliyorsa "
                    "preserve_current_table=true, tablodan sütun/satır çıkarıyorsa "
                    "subset_current_table=true gönder.",
                )

    return True, None
