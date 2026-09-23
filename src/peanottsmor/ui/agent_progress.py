"""Turn one `AgentProgressEvent` into the agent UI's live status line
shows. Split from `app.py` so the label mapping -- the part worth getting
right and easy to get wrong -- can be tested without importing Streamlit.
"""

from __future__ import annotations

from peanottsmor.agent.contracts import AgentProgressEvent, ObservationActionName
from peanottsmor.contracts import ExecutionStatus

#: One label per action, shown while that action is running. Deliberately
#: covers every `ObservationActionName` (every model-facing `AgentActionName`
#: plus `"parse_error"`, the label a turn gets when the model's reply never
#: became a valid action at all) -- `test_agent_progress.py` fails loudly if
#: a new action is added here without a label.
ACTION_LABELS_TR: dict[ObservationActionName, str] = {
    "lakehouse": "Lakehouse'tan veri çekiyor…",
    "web_search": "Web'de arıyor…",
    "web_url": "Bağlantıyı okuyor…",
    "ingest_series": "Yeni seriyi lakehouse'a alıyor…",
    "compute": "Hesaplıyor…",
    "anomaly": "Sıra dışı ayları arıyor…",
    "change_detection": "Kırılma noktası arıyor…",
    "causality": "Gecikmeli ilişkiye bakıyor…",
    "catalog": "Veri kataloğunda arıyor…",
    "sql": "Sorguyu çalıştırıyor…",
    "document": "Belgeyi inceliyor…",
    "correlation": "Korelasyonu hesaplıyor…",
    "visualize": "Grafiği hazırlıyor…",
    "describe": "Sütunu özetliyor…",
    "upload": "Yüklenen dosyayı hazırlıyor…",
    "plan": "Analiz planını hazırlıyor…",
    "revise_plan": "Analiz planını güncelliyor…",
    "answer": "Cevabı yazıyor…",
    "stop": "Cevaplayamadığını bildiriyor…",
    "reply": "Cevap yazıyor…",
    "parse_error": "Model çıktısı okunamadı…",
}

PLANNING_LABEL_TR = "Düşünüyor…"

_STATUS_ICON: dict[ExecutionStatus, str] = {
    ExecutionStatus.OK: "✅",
    ExecutionStatus.INCONCLUSIVE: "⚠️",
    ExecutionStatus.INVALID: "⚠️",
    ExecutionStatus.WAITING: "⏸️",
    ExecutionStatus.ERROR: "⚠️",
}


def status_label(event: AgentProgressEvent) -> str:
    """The live one-line label for the status block's title, for this event."""

    if event.stage == "planning":
        return f"{PLANNING_LABEL_TR} ({event.step_index}. tur)"
    if event.stage == "done":
        if event.status is ExecutionStatus.WAITING:
            return "Onay bekliyor"
        if event.status in (None, ExecutionStatus.OK):
            return "Tamamlandı"
        if event.status is ExecutionStatus.INCONCLUSIVE:
            return "Tam cevap üretilemedi"
        return "Tamamlanamadı"
    if event.action is None:
        return PLANNING_LABEL_TR
    return ACTION_LABELS_TR[event.action]


def step_line_tr(event: AgentProgressEvent) -> str | None:
    """One finished step's permanent line, or `None` while it is still running.

    Only rendered once `status` is set (the action has actually finished);
    the in-flight `acting` event with no status yet only updates the block's
    live title, not its accumulated step history.
    """

    if event.status is None or event.action is None:
        return None
    icon = _STATUS_ICON.get(event.status, "•")
    label = ACTION_LABELS_TR[event.action].rstrip("…")
    line = f"{event.step_index} {icon} {label}"
    if event.detail_tr:
        line += f" — {event.detail_tr}"
    return line


def render_progress_block(st, container, event: AgentProgressEvent) -> None:
    """Update one Streamlit `st.status(...)` container for one event.

    `container` is the object `st.status()` returned; this function only
    calls `.update()` and writes into it, so the caller owns the block's
    lifetime (open at the run's first event, closed after the last).
    """

    container.update(label=status_label(event))
    line = step_line_tr(event)
    if line is not None:
        container.write(line)
        if event.thought_tr:
            container.caption(f"“{event.thought_tr}”")
    if event.stage == "done":
        # INCONCLUSIVE is a deliberate outcome -- the agent declined to report
        # what it could not verify, and the answer below says why -- so it
        # closes without the red error state; its label still says it was not
        # a full answer. Red is kept for a real fault (ERROR, INVALID).
        state = (
            "complete"
            if event.status
            in (None, ExecutionStatus.OK, ExecutionStatus.WAITING, ExecutionStatus.INCONCLUSIVE)
            else "error"
        )
        container.update(state=state)
