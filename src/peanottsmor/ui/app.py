"""Minimal Streamlit surface for the Q01 -> Q02 demo."""

from __future__ import annotations

import polars as pl

from peanottsmor.config import Settings, SettingsError
from peanottsmor.contracts import ActiveArtifactRef, ExecutionStatus, QuestionRequest
from peanottsmor.evidence import ArtifactStore
from peanottsmor.llm import MiaSelector
from peanottsmor.orchestration import answer_question
from peanottsmor.scripts.registry import build_registry


def main() -> None:
    import streamlit as st

    st.set_page_config(page_title="Peanottsmor", layout="wide")
    st.title("BDDK + EVDS finansal analiz")
    st.caption("Her soruda tek recipe seçilir ve hesap Python tarafından yapılır.")

    try:
        settings = Settings.from_env()
        selector = MiaSelector(settings)
    except SettingsError as exc:
        st.error(str(exc))
        return

    question = st.text_area(
        "Sorunuz",
        value=(
            "2021 Ocak-2025 Aralık arasındaki 60 ay için Türkiye'deki toplam "
            "konut kredisi bakiyesini ve konut kredisi faiz oranını aylık göster."
        ),
    )
    if not st.button("Çalıştır", type="primary"):
        return

    active_data = st.session_state.get("active_artifact")
    active = ActiveArtifactRef.model_validate(active_data) if active_data else None
    store = ArtifactStore(settings.repo_root)
    answer = answer_question(
        QuestionRequest(question_tr=question, active_artifact=active),
        selector=selector,
        registry=build_registry(),
        artifact_store=store,
        repo_root=settings.repo_root,
    )
    if answer.status is not ExecutionStatus.OK:
        st.error(f"{answer.answer_tr} ({answer.error_code})")
        return

    st.success(answer.answer_tr)
    for warning in answer.warnings_tr:
        st.warning(warning)
    table_ref = next(item for item in answer.artifacts if item.kind == "table")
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
        st.line_chart(frame.select("month_start", *credit_columns), x="month_start")
    if "housing_loan_rate_percent" in frame.columns:
        st.subheader("Konut kredisi faizi — yüzde")
        st.line_chart(
            frame.select("month_start", "housing_loan_rate_percent"), x="month_start"
        )
    st.subheader("Kaynaklar")
    for source in answer.sources:
        st.write(source)

