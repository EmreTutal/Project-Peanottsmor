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
    ClarificationAnswer,
    ClarificationView,
    ExecutionStatus,
    QuestionRequest,
)
from peanottsmor.evidence import ArtifactStore
from peanottsmor.llm import MiaSelector
from peanottsmor.orchestration import answer_clarification, answer_question
from peanottsmor.scripts.registry import build_registry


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


def main() -> None:
    import streamlit as st

    st.set_page_config(page_title="peanøttsmør", layout="wide")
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
            st.error(f"{resumed.answer_tr} ({resumed.error_code})")
        return

    with st.form("ask", clear_on_submit=False):
        question = st.text_input(
            "Sorunuz",
            placeholder="Sorunuzu Türkçe yazın...",
            label_visibility="collapsed",
        )
        submitted = st.form_submit_button("Sor", type="primary")
    st.caption(
        "Şu an yanıtlanabilen sorular — aynısını veya benzer bir ifadesini yazabilirsiniz. "
        "Bunların dışındaki sorular script çalıştırılmadan reddedilir."
    )
    st.caption(f"1. {EXAMPLE_Q01}")
    st.caption(f"2. {EXAMPLE_Q02} (önce 1. soru çalıştırılmalıdır)")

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

    if answer.selected_script is not None:
        ref = answer.selected_script
        st.caption(f"Seçilen script: `{ref.script_id}@{ref.version}`")
    if answer.status is not ExecutionStatus.OK:
        st.error(f"{answer.answer_tr} ({answer.error_code})")
        return

    st.success(answer.answer_tr)
    for warning in answer.warnings_tr:
        st.warning(warning)

    table_ref = next((item for item in answer.artifacts if item.kind == "table"), None)
    if table_ref is None:
        st.error("Sonuç tablosu üretilmedi.")
        return
    st.session_state["active_artifact"] = {
        "artifact_id": table_ref.artifact_id,
        "version": table_ref.version,
    }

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
