"""Deterministic answer composition: the plan and its verified claims become
one Turkish narrative, not a bare, numbered list of the operator sentences
that happened to produce it.

The model never writes this text -- `AnswerAgentAction` carries none of its
own (`agent/contracts.py`: "Modelin serbest metni doğrulanmamış sayı
taşıyamaz"). Before this module, `CompletionGate` joined `unique_claims` in
the order steps happened to run, one line per operator call
("faiz farkı sütunu eklendi...", "bakiye yüzde değişimi sütunu eklendi...").
That answers "what did the tool do", never "what did the question ask" -- a
question asking how many months a condition held in gets, at best, a boolean
column's own name repeated back with no count in the answer text.

This module changes only *how the same verified material is arranged*:

1. A table-scope sentence -- period, row count, series count -- read from the
   last successful table-fetching step's own `summary`. No claim states this
   fact today (`lakehouse` renders no claim at all, per `test_agent_answer_gate.py`),
   so it is the one addition that is not simply a reordering.
2. Each deliverable's own already-rendered, independently verified sentence
   (`evidence/tool_claims.py`'s renderers), in the plan's declared order
   rather than execution order.

No arithmetic happens here. Every number in the output is one an earlier
step's own claim renderer already produced from `VerifiedValue`s that passed
`verification/`'s independent recomputation; this module only decides the
order and the joining, never the content.
"""

from __future__ import annotations

from ..contracts import ExecutionStatus
from .contracts import AgentObservation, AnalysisPlan, VerifiedClaimRef

_START_KEYS = ("start_period", "start_month")
_END_KEYS = ("end_period", "end_month")


def _first_present(summary: dict[str, object], keys: tuple[str, ...]) -> object | None:
    for key in keys:
        if summary.get(key):
            return summary[key]
    return None


_GRAIN_TR = {
    "daily": "günlük",
    "weekly": "haftalık",
    "monthly": "aylık",
    "quarterly": "çeyreklik",
    "yearly": "yıllık",
}


def _table_scope_tr(observations: list[AgentObservation]) -> str | None:
    """One sentence naming the table's scope: period, row count, series count.

    Read from the last successful step whose `summary` carries these fields
    -- in practice `lakehouse`, the only step that fetches a table's full
    window. `lakehouse` renders no claim of its own (there is no arithmetic
    to verify), so this is the one place these facts can come from at all;
    without it, an answer about "60 months" could never actually say 60.
    """

    for observation in reversed(observations):
        if observation.status is not ExecutionStatus.OK:
            continue
        summary = observation.summary
        start = _first_present(summary, _START_KEYS)
        end = _first_present(summary, _END_KEYS)
        rows = summary.get("row_count")
        if not (start and end and isinstance(rows, int) and not isinstance(rows, bool)):
            continue
        # The table's own grain; a summary without one predates weekly and
        # daily tables and was monthly.
        grain = summary.get("grain")
        frequency = _GRAIN_TR.get(grain, "aylık") if isinstance(grain, str) or grain is None else ""
        rows_tr = f"{rows} {frequency} satır" if frequency else f"{rows} satır"
        sentence = f"{start}–{end} arası {rows_tr} tek tabloda toplandı"
        series_count = summary.get("series_count")
        if isinstance(series_count, int) and not isinstance(series_count, bool):
            sentence += f" ({series_count} seri)"
        return sentence + "."
    return None


def compose_answer_tr(
    plan: AnalysisPlan | None,
    observations: list[AgentObservation],
    unique_claims: tuple[VerifiedClaimRef, ...],
) -> str:
    """The verified narrative for an OK run, or the partial one for an
    incomplete run's claims-so-far -- `completion.py` appends the stop reason
    to the latter itself.

    Ordered by the plan's own deliverable order, not by which step happened
    to run first: a plan that lists "tablo, faiz farkı, bakiye değişimi,
    koşul" reads back in that order regardless of any `revise_plan` detour
    that ran steps out of sequence in between.
    """

    claim_by_deliverable: dict[str, VerifiedClaimRef] = {}
    ordered_texts: list[str] = []
    seen_texts: set[str] = set()

    for claim in unique_claims:
        claim_by_deliverable.setdefault(claim.deliverable_id, claim)

    def _add(text: str) -> None:
        if text and text not in seen_texts:
            seen_texts.add(text)
            ordered_texts.append(text)

    table_scope = _table_scope_tr(observations)
    if table_scope:
        _add(table_scope)

    if plan is not None:
        for deliverable in plan.deliverables:
            claim = claim_by_deliverable.get(deliverable.id)
            if claim is not None:
                _add(claim.answer_tr)

    # Any claim whose deliverable the plan does not (or no longer) list is
    # still real, verified material and must never be dropped silently.
    for claim in unique_claims:
        _add(claim.answer_tr)

    return "\n".join(ordered_texts)
