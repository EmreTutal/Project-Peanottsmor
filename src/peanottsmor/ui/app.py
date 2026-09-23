"""Streamlit surface for the plan-first agentic analytics runtime."""

from __future__ import annotations

import hashlib
import json
import os
import uuid
from pathlib import Path

import polars as pl

from peanottsmor.agent import (
    AgentProgressEvent,
    MiaAgentPlanner,
    build_tool_runtime,
    load_agent_budget,
    run_agent,
)
from peanottsmor.agent.catalogue import ready_series_catalogue
from peanottsmor.config import Settings, SettingsError
from peanottsmor.contracts import ActiveArtifactRef, AnswerResponse, ArtifactRef, ExecutionStatus
from peanottsmor.tools.upload import (
    ACCEPTED_EXTENSIONS,
    MAX_UPLOAD_BYTES,
    MAX_UPLOADS_PER_SESSION,
    UploadError,
    ingest_upload,
)
from peanottsmor.ui.agent_progress import PLANNING_LABEL_TR, render_progress_block
from peanottsmor.ui.answer_origin import answer_box_html, answer_origins, split_answer


QUESTION_WIDGET_KEY = "agent_question_input"
_SECRET_ENV_KEYS = ("MIA_API_KEY", "EVDS_API_KEY", "WEB_CA_BUNDLE")

def _bridge_streamlit_secrets_into_env(st) -> None:
    """Expose deployment secrets to the environment-backed settings loader."""

    try:
        secrets = st.secrets
    except Exception:
        return
    for key in _SECRET_ENV_KEYS:
        if key in os.environ:
            continue
        try:
            value = secrets[key]
        except (KeyError, FileNotFoundError):
            continue
        if isinstance(value, str) and value:
            os.environ[key] = value


def _active_ref(session_state) -> ActiveArtifactRef | None:
    raw = session_state.get("agent_active_artifact")
    return ActiveArtifactRef.model_validate(raw) if raw else None


def _latest_table_ref(answer: AnswerResponse) -> ActiveArtifactRef | None:
    """The table to hand a follow-up question, or `None` if this run
    published none worth trusting.

    Gated on `ERROR` (a verification/lineage integrity failure), not on the
    whole run's status: an `INCONCLUSIVE` run -- the budget ran out, or a
    later deliverable never got verified -- can still have published a table
    from its earlier, successfully verified steps, and `Acilis_Konusmasi.md`
    explicitly wants a follow-up question to keep working on that same table
    ("Soruların aynı pencere ve çalışma bağlamı içinde birbirini takip
    edebilmesi beklenmektedir"). Requiring `OK` used to mean an otherwise
    sound table was thrown away -- and its "Aktif çalışma tablosu" caption
    with it -- for any reason at all short of a clean finish.
    """

    if answer.status is ExecutionStatus.ERROR:
        return None
    table = next((item for item in reversed(answer.artifacts) if item.kind == "table"), None)
    if table is None:
        return None
    return ActiveArtifactRef(artifact_id=table.artifact_id, version=table.version)


def _contained_artifact_path(repo_root: Path, relative_path: str) -> Path | None:
    candidate = (repo_root / relative_path).resolve()
    try:
        candidate.relative_to(repo_root.resolve())
    except ValueError:
        return None
    return candidate


def _column_units(table_path: Path) -> dict[str, str]:
    """`{column: unit}`, read from the table version's own `evidence.json`.

    Every published table version carries its columns' `runtime_column_semantics`
    next to it (`analytics/compute.py`), so this is the same unit each
    `compute` step already checked before deriving a column -- not a guess
    made from the CSV alone.
    """

    evidence_path = table_path.with_name("evidence.json")
    if not evidence_path.is_file():
        return {}
    try:
        payload = json.loads(evidence_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    semantics = payload.get("runtime_column_semantics")
    if not isinstance(semantics, dict):
        return {}
    return {
        str(column): str(info["unit"])
        for column, info in semantics.items()
        if isinstance(info, dict) and info.get("unit")
    }


def _render_table(st, settings: Settings, answer: AnswerResponse) -> None:
    table = next((item for item in reversed(answer.artifacts) if item.kind == "table"), None)
    if table is None:
        return
    path = _contained_artifact_path(settings.repo_root, table.relative_path)
    if path is None or not path.is_file():
        st.warning("Yayımlanan tablo dosyası bulunamadı.")
        return

    frame = pl.read_csv(path)
    st.dataframe(frame, use_container_width=True)

    period = next((name for name in ("period", "month_start") if name in frame.columns), None)
    numeric = [
        name
        for name, dtype in frame.schema.items()
        if name != period and dtype.is_numeric()
    ]
    if not (period and numeric):
        return

    # A stock in TRY million and a rate in percent on one shared axis makes
    # the rate line read as flat. Group by the column's own recorded unit
    # (falling back to one shared chart when no evidence file is found, e.g.
    # an older artifact) so each scale gets its own chart instead.
    units = _column_units(path)
    if not units:
        chart = frame.select([period, *numeric]).to_pandas().set_index(period)
        st.line_chart(chart, use_container_width=True)
        return

    groups: dict[str, list[str]] = {}
    for name in numeric:
        groups.setdefault(units.get(name, "diğer"), []).append(name)
    for unit, columns in groups.items():
        st.caption(f"Birim: {unit}")
        chart = frame.select([period, *columns]).to_pandas().set_index(period)
        st.line_chart(chart, use_container_width=True)


def _render_transcript(st, transcript: list[dict[str, object]]) -> None:
    if not transcript:
        return
    with st.expander("Plan ve araç adımları", expanded=False):
        for observation in transcript:
            status = str(observation.get("status", ""))
            icon = "✅" if status == ExecutionStatus.OK.value else "⚠️"
            action = observation.get("action", "adım")
            index = observation.get("step_index", "?")
            st.markdown(f"**{index} {icon} `{action}`**")
            if observation.get("thought_tr"):
                st.caption(str(observation["thought_tr"]))
            if observation.get("error_code"):
                st.caption(f"Kod: `{observation['error_code']}`")
            summary = observation.get("summary")
            if isinstance(summary, dict) and summary:
                st.json(summary, expanded=False)


def _render_downloads_and_presentations(st, settings: Settings, answer: AnswerResponse) -> None:
    """Offer immutable CSV/report downloads and show tool-produced SVG safely."""

    for artifact in answer.artifacts:
        path = _contained_artifact_path(settings.repo_root, artifact.relative_path)
        if path is None or not path.is_file():
            continue
        if artifact.kind == "table":
            st.download_button(
                "CSV indir",
                data=path.read_bytes(),
                file_name=f"{artifact.artifact_id}_v{artifact.version}.csv",
                mime="text/csv",
                key=f"download-table-{artifact.artifact_id}-{artifact.version}",
            )
        elif artifact.kind == "chart":
            st.image(path.read_bytes(), caption="Araç tarafından üretilen grafik")
        elif artifact.kind == "report":
            st.download_button(
                "HTML raporu indir",
                data=path.read_bytes(),
                file_name=f"{artifact.artifact_id}_v{artifact.version}.html",
                mime="text/html",
                key=f"download-report-{artifact.artifact_id}-{artifact.version}",
            )


def _render_answer(
    st, settings: Settings, answer: AnswerResponse, transcript: list[dict[str, object]] = ()
) -> None:
    # The answer to the question first, on its own; scope lines, row
    # listings, tables, charts and downloads follow under their own heading.
    primary, rest = split_answer(answer.answer_tr, list(transcript))
    if answer.status is ExecutionStatus.OK:
        # Green, blue or orange by where the data came from (catalog, web,
        # uploaded file), with one small icon per origin in the corner.
        origins = answer_origins(answer.sources, list(transcript))
        st.markdown(answer_box_html(primary, origins), unsafe_allow_html=True)
    elif answer.status is ExecutionStatus.ERROR:
        st.error(primary)
    else:
        st.info(primary)

    for warning in answer.warnings_tr:
        st.warning(warning)

    has_table = any(item.kind == "table" for item in answer.artifacts)
    has_presentation = any(item.kind in ("chart", "report") for item in answer.artifacts)
    if rest or has_table or has_presentation:
        st.divider()
        st.markdown("##### Ayrıntılar")
        if rest:
            with st.expander("Ara sonuçlar ve kapsam", expanded=False):
                st.markdown(rest)
        _render_table(st, settings, answer)
        _render_downloads_and_presentations(st, settings, answer)

    if answer.sources or answer.artifacts or answer.error_code:
        with st.expander("Kaynak ve kanıt", expanded=False):
            if answer.error_code:
                st.caption(f"Durum: `{answer.status.value}` · Kod: `{answer.error_code}`")
            for source in answer.sources:
                if source.startswith(("https://", "http://")):
                    st.link_button(source, source)
                else:
                    st.caption(source)
            for artifact in answer.artifacts:
                st.caption(
                    f"{artifact.kind}: `{artifact.relative_path}` · "
                    f"`{artifact.sha256[:12]}…`"
                )


def _clear_analysis(st) -> None:
    st.session_state.pop("agent_active_artifact", None)
    st.session_state.pop("agent_last_result", None)
    st.session_state.pop(QUESTION_WIDGET_KEY, None)


UPLOADS_KEY = "agent_uploads"


def _uploaded_documents(session_state) -> list[ArtifactRef]:
    return [
        ArtifactRef.model_validate(item["document"])
        for item in session_state.get(UPLOADS_KEY, [])
    ]


def _render_uploads(st, settings: Settings) -> None:
    """Sidebar: files the user hands the agent before asking.

    Each file is ingested once, when it is dropped (keyed by its hash, so a
    rerun does not re-publish it). A CSV also becomes the active table, so
    the next question starts on it without a model turn.
    """

    uploads: list[dict[str, object]] = st.session_state.setdefault(UPLOADS_KEY, [])
    with st.sidebar:
        st.subheader("Dosya yükle")
        st.caption(
            f"PDF, CSV, XLSX veya görsel; dosya başına en çok {MAX_UPLOAD_BYTES // (1024 * 1024)} MB, "
            f"oturumda en çok {MAX_UPLOADS_PER_SESSION} dosya. CSV doğrudan çalışma tablosu olur; "
            "diğerleri doc1, doc2… olarak belge kalır."
        )
        files = st.file_uploader(
            "Dosyalar",
            type=list(ACCEPTED_EXTENSIONS),
            accept_multiple_files=True,
            label_visibility="collapsed",
        )
        known = {str(item["sha256"]) for item in uploads}
        for file in files or ():
            content = file.getvalue()
            digest = hashlib.sha256(content).hexdigest()
            if digest in known:
                continue
            if len(uploads) >= MAX_UPLOADS_PER_SESSION:
                st.warning("Oturum dosya sınırına ulaşıldı; yeni analiz başlatıp tekrar yükleyin.")
                break
            upload_run_id = f"agent_upload_{uuid.uuid4().hex}"
            # The same OCR engine and store a run uses, so a scanned upload
            # is read exactly as a scanned `web_url` document would be.
            runtime = build_tool_runtime(settings, run_id=upload_run_id)
            try:
                with st.spinner(f"{file.name} hazırlanıyor…"):
                    result = ingest_upload(
                        name=file.name,
                        content=content,
                        store=runtime.artifact_store,
                        run_id=upload_run_id,
                        document_ref_name=f"doc{len(uploads) + 1}",
                        ocr_engine=runtime.ocr_engine,
                    )
            except UploadError as exc:
                st.error(f"{file.name}: {exc.message_tr}")
                continue
            known.add(digest)
            uploads.append(
                {
                    "name": result.name,
                    "sha256": result.sha256,
                    "kind": result.kind,
                    "document": result.document.model_dump(mode="json"),
                    "table": result.table.model_dump(mode="json") if result.table else None,
                    "summary": result.summary,
                    "warnings_tr": list(result.warnings_tr),
                }
            )
            if result.table is not None:
                st.session_state["agent_active_artifact"] = ActiveArtifactRef(
                    artifact_id=result.table.artifact_id, version=result.table.version
                ).model_dump(mode="json")
        if uploads:
            st.markdown("**Yüklenen dosyalar**")
            for index, item in enumerate(uploads, start=1):
                summary = item["summary"]
                bits = [f"`doc{index}` {item['name']}", str(item["kind"])]
                if summary.get("tables"):
                    bits.append(f"{summary['tables']} tablo")
                if summary.get("rows"):
                    bits.append(f"{summary['rows']} satır → aktif tablo")
                if summary.get("page_count") or summary.get("pages"):
                    bits.append(f"{summary.get('page_count') or summary.get('pages')} sayfa")
                st.write(" · ".join(bits))
                for warning in item["warnings_tr"]:
                    st.caption(f"⚠️ {warning}")
            if st.button("Dosyaları kaldır", use_container_width=True):
                st.session_state.pop(UPLOADS_KEY, None)
                _clear_analysis(st)
                st.rerun()


def _render_agent(st, settings: Settings) -> None:
    active = _active_ref(st.session_state)
    if active is not None:
        columns = st.columns([5, 1])
        columns[0].caption(
            f"Aktif çalışma tablosu: `{active.artifact_id}` · sürüm `{active.version}`"
        )
        if columns[1].button("Yeni analiz", use_container_width=True):
            _clear_analysis(st)
            st.rerun()

    with st.form("agent_ask", clear_on_submit=False):
        question = st.text_area(
            "Sorunuz",
            placeholder="Veriyi, dönemi ve istediğiniz çıktıyı doğal dille yazın…",
            key=QUESTION_WIDGET_KEY,
            height=110,
        )
        submitted = st.form_submit_button("Analizi çalıştır", type="primary")

    if not submitted or not question.strip():
        stored = st.session_state.get("agent_last_result")
        if stored:
            _render_answer(
                st, settings, AnswerResponse.model_validate(stored["answer"]), list(stored["transcript"])
            )
            _render_transcript(st, list(stored["transcript"]))
        return

    run_id = f"agent_ui_{uuid.uuid4().hex}"
    runtime = build_tool_runtime(settings, run_id=run_id)
    planner = MiaAgentPlanner(
        settings,
        series_catalogue=ready_series_catalogue(settings.repo_root),
    )
    status = st.status(PLANNING_LABEL_TR, expanded=True)
    reached_done = False

    def on_progress(event: AgentProgressEvent) -> None:
        nonlocal reached_done
        render_progress_block(st, status, event)
        if event.stage == "done":
            reached_done = True

    try:
        result = run_agent(
            question,
            planner=planner,
            runtime=runtime,
            budget=load_agent_budget(settings.repo_root),
            run_id=run_id,
            on_progress=on_progress,
            initial_active_artifact=active,
            initial_documents=_uploaded_documents(st.session_state),
        )
    finally:
        # `run_agent` closes the block on every path it controls (loop.py's
        # `finish()` always emits a `stage="done"` event), but an exception it
        # does not itself catch -- an artifact load failure, a bug in a tool
        # -- would otherwise leave `status` spinning "Düşünüyor..." forever
        # with no answer ever rendered under it. This is a pure safety net
        # for that case, not a second source of truth for the happy path.
        if not reached_done:
            status.update(state="error")
    transcript = [item.model_dump(mode="json") for item in result.transcript]
    st.session_state["agent_last_result"] = {
        "answer": result.answer.model_dump(mode="json"),
        "transcript": transcript,
    }
    produced = _latest_table_ref(result.answer)
    if produced is not None:
        st.session_state["agent_active_artifact"] = produced.model_dump(mode="json")

    _render_answer(st, settings, result.answer, transcript)
    _render_transcript(st, transcript)


def main() -> None:
    import streamlit as st

    st.set_page_config(page_title="peanøttsmør", page_icon="🥜", layout="wide")
    st.markdown(
        """
        <style>
        :root { --ptm-accent: #3987e5; }
        .stApp h1, .stApp h2, .stApp h3 { letter-spacing: -0.02em; }
        [data-testid="stMetricValue"], code { font-variant-numeric: tabular-nums; }
        </style>
        """,
        unsafe_allow_html=True,
    )
    st.title("peanøttsmør")
    st.subheader("Agentic Data Analytics")
    st.caption(
        "Soruyu anlayan, önce plan kuran, gerekli veri ve araçları çalıştıran, "
        "sonuçları doğrulayan ve kanıtlarıyla sunan analitik ajan."
    )

    try:
        _bridge_streamlit_secrets_into_env(st)
        settings = Settings.from_env()
        settings.require_mia_key()
    except SettingsError as exc:
        st.error(str(exc))
        return

    _render_uploads(st, settings)
    _render_agent(st, settings)


if __name__ == "__main__":
    main()
