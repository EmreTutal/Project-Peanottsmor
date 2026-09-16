"""Minimal Streamlit surface for the Q01 -> Q02 demo."""

from __future__ import annotations

import hashlib
import json
import uuid
from collections.abc import MutableMapping

import polars as pl

from peanottsmor.config import Settings, SettingsError
from peanottsmor.contracts import (
    ActiveArtifactRef,
    AnswerResponse,
    ClarificationAnswer,
    ClarificationView,
    ExecutionStatus,
    QuestionRequest,
)
from peanottsmor.evidence import ArtifactStore
from peanottsmor.llm import MiaSelector
from peanottsmor.orchestration import answer_clarification, answer_question
from peanottsmor.orchestration.langgraph_adapter import DATABASE_RELATIVE_PATH
from peanottsmor.orchestration.trace import TraceUnavailable, build_run_trace
from peanottsmor.scripts.registry import build_registry
from peanottsmor.ui.trace_view import trace_lines


EXAMPLE_Q01 = (
    "2021 Ocak-2025 Aralık arasındaki 60 ay için Türkiye'deki toplam "
    "konut kredisi bakiyesini ve konut kredisi faiz oranını aylık göster."
)
EXAMPLE_Q02 = "Bu tabloyu 2024 Haziran fiyatlarıyla reel hale getir."


def _session_id(session_state: MutableMapping[str, object]) -> str:
    """One id per browser session, so the run history belongs to somebody."""
    if "session_id" not in session_state:
        session_state["session_id"] = f"session_{uuid.uuid4().hex}"
    return str(session_state["session_id"])


def _command_id(question: str, active_data: dict | None, session_id: str) -> str:
    """Derive the command from what was asked, so a double submit runs once.

    Two clicks on the same question against the same table are the same command:
    the second one is answered from the first run instead of spending another
    model call and publishing a second artifact version.
    """
    payload = json.dumps(
        {"session": session_id, "question": question.strip(), "active": active_data},
        ensure_ascii=False,
        sort_keys=True,
    )
    return f"cmd_{hashlib.sha256(payload.encode('utf-8')).hexdigest()[:32]}"


def _clarification_command_id(
    clarification_id: str, choice_id: str, session_id: str, revision: int
) -> str:
    payload = f"{session_id}:{revision}:{clarification_id}:{choice_id}"
    return f"cmd_{hashlib.sha256(payload.encode('utf-8')).hexdigest()[:32]}"


def _render_trace(repo_root, table_ref) -> None:
    """Show how the answer was produced, straight from the run's own record.

    Read failures are reported rather than hidden: a missing trace says
    something about the run, and silently showing nothing would suggest the
    answer simply had no history.
    """

    import streamlit as st

    try:
        trace = build_run_trace(
            artifact_store=ArtifactStore(repo_root),
            artifact=ActiveArtifactRef(
                artifact_id=table_ref.artifact_id, version=table_ref.version
            ),
            database_path=repo_root / DATABASE_RELATIVE_PATH,
        )
    except TraceUnavailable as exc:
        # The exception already names what could not be read.
        st.caption(str(exc))
        return
    with st.expander("Bu cevap nasıl üretildi"):
        for line in trace_lines(trace):
            st.caption(line)


def _render_debug_panel() -> None:
    """Show what this build can actually answer, marked plainly as debug.

    The recipe list is read from the registry rather than written out here. A
    hand-kept list would keep claiming a question is answerable after its recipe
    was renamed or removed, which is the opposite of what a debug panel is for.
    """

    import streamlit as st

    # A regular container styled as a side panel has no Streamlit sidebar
    # toggle or separately remembered collapse state.
    side = st.container(key="debug_side_panel")
    side.error("🐞 DEBUG MODU — bu panel geliştirme içindir, demo akışının parçası değildir.")
    side.markdown("### Yanıtlanabilen sorular")
    side.caption(
        "Aynısını veya benzer bir ifadesini yazabilirsiniz. Bunların dışındaki "
        "sorular script çalıştırılmadan reddedilir."
    )
    side.markdown(f"**1.** {EXAMPLE_Q01}")
    side.markdown(f"**2.** {EXAMPLE_Q02}")
    side.caption("2. soru için önce 1. sorunun tablosu üretilmiş olmalıdır.")

    side.markdown("### Kayıtlı recipe'ler")
    for spec in build_registry().descriptors():
        ref = spec.script_ref
        needs = " · aktif tablo gerekir" if spec.requires_active_artifact else ""
        side.markdown(f"- `{ref.script_id}@{ref.version}`{needs}")

    side.markdown("### Oturum")
    side.caption(f"session_id: `{_session_id(st.session_state)}`")
    side.caption(f"revision: `{st.session_state.get('session_revision')}`")
    active = st.session_state.get("active_artifact")
    side.caption(
        f"aktif tablo: `{active['artifact_id']} v{active['version']}`"
        if active
        else "aktif tablo: yok"
    )


def main() -> None:
    import streamlit as st

    debug_open = bool(st.session_state.get("debug_panel", False))
    st.set_page_config(
        page_title="peanøttsmør",
        layout="wide",
        initial_sidebar_state="collapsed",
    )
    st.markdown(
        "<style>"
        '[data-testid="stSidebar"], '
        '[data-testid="stSidebarCollapseButton"], '
        '[data-testid="stSidebarCollapsedControl"], '
        '[data-testid="collapsedControl"] { display: none !important; }'
        '.st-key-debug_side_panel {'
        'position: fixed; top: 0; bottom: 0; left: 0; '
        'width: min(300px, 40vw); height: 100dvh; overflow-y: auto; '
        'padding: 4.75rem 1.25rem 1.25rem; z-index: 100; '
        'background: var(--secondary-background-color, #262730); '
        'border-right: 1px solid rgba(128, 128, 128, 0.2);'
        '}'
        '[data-testid="stMain"] {'
        f'margin-left: {"min(300px, 40vw)" if debug_open else "0"}; '
        f'width: {"calc(100% - min(300px, 40vw))" if debug_open else "100%"}; '
        'min-width: 0; }'
        "</style>",
        unsafe_allow_html=True,
    )
    st.title("peanøttsmør")

    try:
        settings = Settings.from_env()
        selector = MiaSelector(settings)
    except SettingsError as exc:
        st.error(str(exc))
        return

    session_id = _session_id(st.session_state)
    session_revision = int(st.session_state.setdefault("session_revision", 0))

    pending_data = st.session_state.get("pending_clarification")
    if pending_data:
        pending = ClarificationView.model_validate(pending_data)
        st.warning(pending.question_tr)
        columns = st.columns(len(pending.choices))
        selected = next(
            (
                choice
                for column, choice in zip(columns, pending.choices)
                if column.button(choice.label_tr, key=f"clarify_{choice.choice_id}")
            ),
            None,
        )
        if selected is None:
            st.caption("Hesap, seçiminiz gelene kadar duraklatıldı.")
            return
        with st.spinner("Netleştirme kaydediliyor..."):
            resumed = answer_clarification(
                ClarificationAnswer(
                    clarification_id=pending.clarification_id,
                    resume_token=pending.resume_token,
                    selected_choice_id=selected.choice_id,
                ),
                run_id=str(st.session_state["pending_run_id"]),
                session_id=session_id,
                command_id=_clarification_command_id(
                    pending.clarification_id,
                    selected.choice_id,
                    session_id,
                    session_revision,
                ),
                repo_root=settings.repo_root,
                expected_revision=session_revision,
            )
        if resumed.session_revision is not None:
            st.session_state["session_revision"] = resumed.session_revision
        if resumed.error_code != "clarification_invalid":
            st.session_state.pop("pending_clarification", None)
            st.session_state.pop("pending_run_id", None)
        if resumed.status is ExecutionStatus.OK:
            st.success(resumed.answer_tr)
        else:
            _render_refusal(st, resumed)
        return

    with st.form("ask", clear_on_submit=False):
        question = st.text_input(
            "Sorunuz",
            placeholder="Sorunuzu Türkçe yazın...",
            label_visibility="collapsed",
        )
        submitted = st.form_submit_button("Sor", type="primary")
    if st.button("🐞 Debug: yanıtlanabilen sorular", key="toggle_debug_panel"):
        opened = not st.session_state.get("debug_panel", False)
        st.session_state["debug_panel"] = opened
        st.rerun()
    if st.session_state.get("debug_panel"):
        _render_debug_panel()

    active_data = st.session_state.get("active_artifact")
    if active_data:
        st.info(
            f"Aktif tablo: {active_data['artifact_id']} v{active_data['version']} "
            "— devam soruları bu tabloyu kullanır."
        )
        # Q02 continues the active table, so a fresh first question needs it cleared.
        if st.button("Yeni tablo başlat"):
            st.session_state.pop("active_artifact", None)
            active_data = None
    else:
        st.info("Aktif tablo yok. Devam soruları için önce bir tablo üretin.")

    if not submitted or not question.strip():
        _render_stored_answer(settings)
        return

    active = ActiveArtifactRef.model_validate(active_data) if active_data else None
    with st.spinner("MIA recipe seçiyor ve hesap çalışıyor..."):
        answer = answer_question(
            QuestionRequest(question_tr=question, active_artifact=active),
            selector=selector,
            registry=build_registry(),
            artifact_store=ArtifactStore(settings.repo_root),
            repo_root=settings.repo_root,
            session_id=session_id,
            command_id=_command_id(question, active_data, session_id),
            expected_revision=session_revision,
        )

    if answer.session_revision is not None:
        st.session_state["session_revision"] = answer.session_revision
    if answer.clarification is not None:
        st.session_state["pending_clarification"] = answer.clarification.model_dump(
            mode="json"
        )
        st.session_state["pending_run_id"] = answer.run_id
        st.rerun()

    st.session_state["last_answer"] = answer.model_dump(mode="json")
    produced = next((item for item in answer.artifacts if item.kind == "table"), None)
    if produced is not None:
        st.session_state["active_artifact"] = {
            "artifact_id": produced.artifact_id,
            "version": produced.version,
        }

    _render_answer(settings, answer)


def _render_stored_answer(settings) -> None:
    """Redraw the last answer, so any other button press does not erase it.

    Streamlit reruns the whole script on every interaction. Drawing the result
    only inside the submitting run meant that opening the debug panel — or
    clearing the active table — wiped the answer off the page and left the
    reader with no way back except reloading.
    """

    import streamlit as st

    stored = st.session_state.get("last_answer")
    if stored is None:
        return
    if st.button("Yeni soru", key="clear_last_answer"):
        st.session_state.pop("last_answer", None)
        st.rerun()
    _render_answer(settings, AnswerResponse.model_validate(stored))


def _render_refusal(st, answer) -> None:
    """Draw a run that produced no claim.

    Two things deliberately do not happen here. The error code is not printed:
    it routes the graph and it names nothing the reader can act on. And the box
    is only red when the fault is ours -- `error` means something broke, while
    a refusal we made on purpose is information, and dressing it as a failure
    tells the reader to retry when the honest message is that we stopped.
    """

    if answer.status is ExecutionStatus.ERROR:
        st.error(answer.answer_tr)
    else:
        st.info(answer.answer_tr)
    with st.expander("Teknik ayrıntı"):
        st.caption(f"Durum: `{answer.status.value}` · Kod: `{answer.error_code}`")


def _render_answer(settings, answer: AnswerResponse) -> None:
    """Draw one answer: verdict, warnings, trace, table, charts, sources."""

    import streamlit as st

    if answer.selected_script is not None:
        ref = answer.selected_script
        st.caption(f"Seçilen script: `{ref.script_id}@{ref.version}`")
    if answer.status is ExecutionStatus.INCONCLUSIVE and answer.error_code is None:
        # An analytics tool that ran and found nothing defensible: a verified
        # finding with its own artifact and evidence, shown as information and
        # then drawn in full, table and all.
        st.info(answer.answer_tr)
    elif answer.status is not ExecutionStatus.OK:
        _render_refusal(st, answer)
        return
    else:
        st.success(answer.answer_tr)
    for warning in answer.warnings_tr:
        st.warning(warning)

    table_ref = next((item for item in answer.artifacts if item.kind == "table"), None)
    if table_ref is None:
        st.error("Sonuç tablosu üretilmedi.")
        return
    _render_trace(settings.repo_root, table_ref)

    frame = pl.read_csv(settings.repo_root / table_ref.relative_path)
    st.dataframe(frame, use_container_width=True)

    credit_columns = [
        column
        for column in frame.columns
        if column.startswith("housing_loans_") and column.endswith("_try_million")
    ]
    if credit_columns:
        st.subheader("Konut kredisi — milyon TL")
        if len(credit_columns) > 1:
            st.caption(
                "Nominal seri enflasyonla birlikte yükselir; reel seri aynı "
                "dönemin fiyatlarıyla ifade edildiği için gerçek hacmi gösterir."
            )
        st.line_chart(frame.select("month_start", *credit_columns), x="month_start")
    if "housing_loan_rate_percent" in frame.columns:
        st.subheader("Konut kredisi faizi — yüzde")
        st.caption("Faiz farklı birimde olduğu için ayrı eksende gösterilir.")
        st.line_chart(
            frame.select("month_start", "housing_loan_rate_percent"), x="month_start"
        )

    st.subheader("Kaynaklar")
    for source in answer.sources:
        st.write(source)


# `streamlit run` executes this file as __main__; without the call the page stays blank.
if __name__ == "__main__":
    main()
