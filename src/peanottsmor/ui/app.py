"""Streamlit surface for the plan-first agentic analytics runtime."""

from __future__ import annotations

import hashlib
import json
import os
import time
import uuid
from functools import lru_cache
from pathlib import Path

import polars as pl

from peanottsmor.agent import (
    AgentProgressEvent,
    AgentResumeState,
    MiaAgentPlanner,
    build_tool_runtime,
    load_agent_budget,
    run_agent,
)
from peanottsmor.agent.contracts import AgentConversationState
from peanottsmor.agent.loop import advance_conversation_state
from peanottsmor.agent.narration import AnswerNarrator, narrator_from_settings
from peanottsmor.agent.runtime import start_tool_warm_up
from peanottsmor.catalog import load_catalog
from peanottsmor.catalog.labels import catalog_label_index, column_label, unit_label
from peanottsmor.catalog.session import (
    clear_session,
    new_session_id,
    session_scope,
    sweep_expired_sessions,
)
from peanottsmor.config import Settings, SettingsError
from peanottsmor.contracts import (
    ActiveArtifactRef,
    AnswerResponse,
    ApprovalRequest,
    ArtifactRef,
    ExecutionStatus,
    UserDecision,
)
from peanottsmor.evidence.dashboard import build_dashboard_html, dashboard_entries
from peanottsmor.tools.upload import (
    ACCEPTED_EXTENSIONS,
    MAX_UPLOAD_BYTES,
    MAX_UPLOADS_PER_SESSION,
    UploadError,
    ingest_upload,
)
from peanottsmor.tools.visualize import VEGA_LITE_MEDIA_TYPE
from peanottsmor.ui.agent_progress import PLANNING_LABEL_TR, render_progress_block
from peanottsmor.ui.answer_origin import answer_box_html, answer_origins, split_answer


QUESTION_WIDGET_KEY = "agent_question_input"
PENDING_INGESTION_KEY = "agent_pending_ingestion"
#: One browser session = one temporary data area (`catalog/session.py`).
SESSION_ID_KEY = "agent_session_id"
CONVERSATION_KEY = "agent_conversation"
#: Finished turns shown above the question box, oldest first.
HISTORY_KEY = "agent_history"
#: Earlier turns rendered in full; older ones are summarised in one line each.
_HISTORY_RENDERED = 4
_SESSION_SWEEP_INTERVAL_SECONDS = 60 * 60
_LAST_SESSION_SWEEP: dict[str, float] = {}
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
    # Stored names are what sql and the verifiers address; a person reads the
    # catalog's words. Only the displayed frame is relabelled.
    labels = _display_labels(settings, frame.columns)
    st.dataframe(_relabel(frame, labels), use_container_width=True)

    period = next((name for name in ("period", "month_start") if name in frame.columns), None)
    numeric = [
        name
        for name, dtype in frame.schema.items()
        if name != period and dtype.is_numeric()
    ]
    if not (period and numeric):
        return
    # The run drew its own chart of this table; a second, automatic one
    # below it only repeats the same lines.
    if any(item.kind == "chart" for item in answer.artifacts):
        return

    # A stock in TRY million and a rate in percent on one shared axis makes
    # the rate line read as flat. Group by the column's own recorded unit
    # (falling back to one shared chart when no evidence file is found, e.g.
    # an older artifact) so each scale gets its own chart instead.
    units = _column_units(path)
    if units:
        # A series added to the table later (extend_active) has no unit in
        # the table's evidence; the catalog still knows it.
        index = _label_index(str(settings.repo_root))
        for name in numeric:
            if name not in units and name in index and index[name].unit:
                units[name] = str(index[name].unit)
    if not units:
        chart = _relabel(frame.select([period, *numeric]), labels).to_pandas().set_index(labels[period])
        st.line_chart(chart, use_container_width=True)
        return

    groups: dict[str, list[str]] = {}
    for name in numeric:
        groups.setdefault(units.get(name, "diğer"), []).append(name)
    for unit, columns in groups.items():
        st.caption(f"Birim: {unit_label(unit) if unit != 'diğer' else unit}")
        chart = _relabel(frame.select([period, *columns]), labels).to_pandas().set_index(labels[period])
        st.line_chart(chart, use_container_width=True)


def _relabel(frame, labels: dict[str, str]):
    names = {old: new for old, new in labels.items() if old != new and old in frame.columns}
    return frame.rename(names) if names else frame


def _display_labels(settings: Settings, columns: list[str]) -> dict[str, str]:
    """Stored column -> readable label, unique so no two columns merge."""

    index = _label_index(str(settings.repo_root))
    labels: dict[str, str] = {}
    for column in columns:
        label = column_label(column, index) if index else column
        while label in labels.values():
            label = f"{label} "
        labels[column] = label
    return labels


@lru_cache(maxsize=2)
def _label_index(repo_root: str):
    try:
        return catalog_label_index(load_catalog(Path(repo_root)))
    except Exception:  # noqa: BLE001 - a label is presentation, never a reason to fail
        return {}


def _render_transcript(st, transcript: list[dict[str, object]]) -> None:
    # A conversational reply has no plan to show: its one `reply` step listed
    # under "Plan ve araç adımları" is exactly the machinery a greeting hides.
    if not transcript or all(item.get("action") == "reply" for item in transcript):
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

    # A chart published as a Vega-Lite spec is drawn interactively; its SVG
    # twin (same table version) is then only in the downloadable report.
    interactive = {
        artifact.parent
        for artifact in answer.artifacts
        if artifact.kind == "chart" and artifact.media_type == VEGA_LITE_MEDIA_TYPE
    }
    # A follow-up that reuses the previous turn's table lists the same
    # artifact again, and both turns are on the page: the run id keeps the
    # two download buttons' keys apart.
    for artifact in answer.artifacts:
        path = _contained_artifact_path(settings.repo_root, artifact.relative_path)
        if path is None or not path.is_file():
            continue
        if artifact.kind == "chart" and artifact.media_type == VEGA_LITE_MEDIA_TYPE:
            st.vega_lite_chart(json.loads(path.read_text(encoding="utf-8")), use_container_width=True)
            continue
        if artifact.kind == "chart" and artifact.parent in interactive:
            continue
        if artifact.kind == "table":
            st.download_button(
                "CSV indir",
                data=path.read_bytes(),
                file_name=f"{artifact.artifact_id}_v{artifact.version}.csv",
                mime="text/csv",
                key=f"download-table-{answer.run_id}-{artifact.artifact_id}-{artifact.version}",
            )
        elif artifact.kind == "chart":
            st.image(path.read_bytes(), caption="Araç tarafından üretilen grafik")
        elif artifact.kind == "report":
            st.download_button(
                "HTML raporu indir",
                data=path.read_bytes(),
                file_name=f"{artifact.artifact_id}_v{artifact.version}.html",
                mime="text/html",
                key=f"download-report-{answer.run_id}-{artifact.artifact_id}-{artifact.version}",
            )
def _render_assistant_message(st, text: str) -> None:
    with st.chat_message("assistant", avatar="🥜"):
        st.markdown(text)


def _render_answer(
    st, settings: Settings, answer: AnswerResponse, transcript: list[dict[str, object]] = ()
) -> None:
    # A reply and a refusal are both the assistant talking, not a system
    # alert: rendered as a chat message, never as a coloured status box.
    if answer.conversational:
        _render_assistant_message(st, answer.answer_tr)
        return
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
        _render_assistant_message(st, primary)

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
        label = "Kaynak ve kanıt" if answer.sources or answer.artifacts else "Teknik ayrıntı"
        with st.expander(label, expanded=False):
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


def _session_id(st) -> str:
    session_id = st.session_state.get(SESSION_ID_KEY)
    if not session_id:
        session_id = new_session_id()
        st.session_state[SESSION_ID_KEY] = session_id
    return str(session_id)


def _conversation(st) -> AgentConversationState:
    raw = st.session_state.get(CONVERSATION_KEY)
    if raw:
        return AgentConversationState.model_validate(raw)
    return AgentConversationState(conversation_id=_session_id(st))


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
            try:
                # The same session area, OCR engine and store a run uses: the
                # run reads the upload from there, and "Yeni analiz" deletes it
                # with the rest of the session's data.
                with session_scope(settings.repo_root, _session_id(st)):
                    runtime = build_tool_runtime(settings, run_id=upload_run_id)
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
                # The next question starts on the uploaded CSV.
                st.session_state[CONVERSATION_KEY] = _conversation(st).model_copy(
                    update={
                        "active_artifact": ActiveArtifactRef(
                            artifact_id=result.table.artifact_id, version=result.table.version
                        )
                    }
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
                _clear_analysis(st, settings)
                st.rerun()


def _sweep_expired_sessions_periodically(
    st, settings: Settings, *, now_monotonic: float | None = None
) -> None:
    """Recheck abandoned tabs hourly while a long-lived Streamlit process runs."""

    root = str(settings.repo_root.resolve())
    now = time.monotonic() if now_monotonic is None else now_monotonic
    previous = _LAST_SESSION_SWEEP.get(root)
    if previous is not None and now - previous < _SESSION_SWEEP_INTERVAL_SECONDS:
        return
    sweep_expired_sessions(settings.repo_root, keep=frozenset({_session_id(st)}))
    _LAST_SESSION_SWEEP[root] = now


def _clear_analysis(st, settings: Settings) -> None:
    """"Yeni analiz": forget the conversation and delete its temporary data."""

    session_id = st.session_state.get(SESSION_ID_KEY)
    if session_id:
        clear_session(settings.repo_root, str(session_id))
    for key in (
        SESSION_ID_KEY,
        CONVERSATION_KEY,
        HISTORY_KEY,
        "agent_active_artifact",
        "agent_last_result",
        PENDING_INGESTION_KEY,
        QUESTION_WIDGET_KEY,
        UPLOADS_KEY,
    ):
        st.session_state.pop(key, None)


def _run_with_progress(
    st,
    *,
    question: str,
    planner: MiaAgentPlanner,
    runtime,
    run_id: str | None = None,
    active: ActiveArtifactRef | None = None,
    resume: AgentResumeState | None = None,
    approval_decision: UserDecision | None = None,
    narrator: AnswerNarrator | None = None,
    conversation: AgentConversationState | None = None,
):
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
            budget=None if resume is not None else load_agent_budget(runtime.repo_root),
            run_id=run_id,
            on_progress=on_progress,
            initial_active_artifact=active,
            resume=resume,
            approval_decision=approval_decision,
            narrator=narrator,
            conversation=conversation,
            initial_documents=_uploaded_documents(st.session_state),
        )
    finally:
        if not reached_done:
            status.update(state="error")
    if result.answer.conversational:
        # Nothing was planned or computed; the reply below is the whole answer.
        status.update(label="Cevap hazır", state="complete", expanded=False)
    return result


def _store_agent_result(st, result, question: str) -> list[dict[str, object]]:
    transcript = [item.model_dump(mode="json") for item in result.transcript]
    st.session_state["agent_last_result"] = {
        "answer": result.answer.model_dump(mode="json"),
        "transcript": transcript,
    }
    if result.pending_approval is not None and result.resume_state is not None:
        st.session_state[PENDING_INGESTION_KEY] = {
            "approval": result.pending_approval.model_dump(mode="json"),
            "resume": result.resume_state.model_dump(mode="json"),
        }
        return transcript
    st.session_state.pop(PENDING_INGESTION_KEY, None)
    conversation = advance_conversation_state(
        _conversation(st), result, question_tr=question
    )
    st.session_state[CONVERSATION_KEY] = conversation.model_dump(mode="json")
    history = list(st.session_state.get(HISTORY_KEY) or [])
    history.append(
        {
            "question": question,
            "answer": result.answer.model_dump(mode="json"),
            "transcript": transcript,
        }
    )
    st.session_state[HISTORY_KEY] = history
    return transcript


def _render_history(st, settings: Settings) -> None:
    """Earlier turns of this session, newest first, below the question box.

    The box and the running turn stay at the top of the page: with the
    history above them, a follow-up's progress started off-screen and the
    page looked frozen on the previous answer.
    """

    history = list(st.session_state.get(HISTORY_KEY) or [])
    older, recent = history[:-_HISTORY_RENDERED], history[-_HISTORY_RENDERED:]
    for item in reversed(recent):
        with st.chat_message("user"):
            st.markdown(str(item["question"]))
        _render_answer(
            st, settings, AnswerResponse.model_validate(item["answer"]), list(item["transcript"])
        )
        _render_transcript(st, list(item["transcript"]))
    if older:
        with st.expander(f"Önceki {len(older)} soru", expanded=False):
            for item in reversed(older):
                st.markdown(f"- {item['question']}")


def _run_turn(
    st,
    settings: Settings,
    *,
    question: str,
    resume: AgentResumeState | None = None,
    approval_decision: UserDecision | None = None,
) -> None:
    """Run one question inside this browser session's temporary data area."""

    conversation = _conversation(st)
    with session_scope(settings.repo_root, _session_id(st)):
        run_id = resume.run_id if resume is not None else f"agent_ui_{uuid.uuid4().hex}"
        runtime = build_tool_runtime(settings, run_id=run_id)
        with st.chat_message("user"):
            st.markdown(question)
        result = _run_with_progress(
            st,
            question=question,
            planner=MiaAgentPlanner(settings),
            runtime=runtime,
            run_id=None if resume is not None else run_id,
            resume=resume,
            approval_decision=approval_decision,
            narrator=narrator_from_settings(settings),
            conversation=conversation,
        )
    transcript = _store_agent_result(st, result, question)
    _render_answer(st, settings, result.answer, transcript)
    _render_transcript(st, transcript)


def _render_agent(st, settings: Settings) -> None:
    _sweep_expired_sessions_periodically(st, settings)
    conversation = _conversation(st)
    if st.session_state.get(HISTORY_KEY) or conversation.active_artifact is not None:
        columns = st.columns([5, 1])
        if conversation.active_artifact is not None:
            active = conversation.active_artifact
            columns[0].caption(
                f"Aktif çalışma tablosu: `{active.artifact_id}` · sürüm `{active.version}` · "
                f"bu oturumdaki soru sayısı: {len(st.session_state.get(HISTORY_KEY) or [])}"
            )
        if columns[1].button("Yeni analiz", use_container_width=True):
            _clear_analysis(st, settings)
            st.rerun()
        history = list(st.session_state.get(HISTORY_KEY) or [])
        if history:
            st.download_button(
                "Oturum panosunu indir (HTML)",
                data=build_dashboard_html(settings.repo_root, dashboard_entries(history)),
                file_name="oturum_panosu.html",
                mime="text/html",
                key=f"dashboard-{len(history)}",
            )

    pending_raw = st.session_state.get(PENDING_INGESTION_KEY)
    if pending_raw:
        _render_history(st, settings)
        approval = ApprovalRequest.model_validate(pending_raw["approval"])
        resume = AgentResumeState.model_validate(pending_raw["resume"])
        st.info(f"{approval.title_tr}\n\n{approval.summary_tr}")
        decision_columns = st.columns(2)
        approved = decision_columns[0].button(
            "Onayla ve devam et", type="primary", use_container_width=True
        )
        rejected = decision_columns[1].button(
            "Reddet ve durdur", use_container_width=True
        )
        if not approved and not rejected:
            stored = st.session_state.get("agent_last_result")
            if stored:
                _render_transcript(st, list(stored["transcript"]))
            return
        _run_turn(
            st,
            settings,
            question=resume.question_tr,
            resume=resume,
            approval_decision=UserDecision.APPROVE if approved else UserDecision.REJECT,
        )
        return

    with st.form("agent_ask", clear_on_submit=False):
        question = st.text_area(
            "Sorunuz",
            placeholder=(
                "Veriyi, dönemi ve istediğiniz çıktıyı doğal dille yazın… "
                "Devam sorularında önceki sonuçlara 'bu tablo', 'bu dönemler' diye atıf yapabilirsiniz."
            ),
            key=QUESTION_WIDGET_KEY,
            height=110,
        )
        submitted = st.form_submit_button("Analizi çalıştır", type="primary")

    # The new turn is drawn between the box and the history, where the user
    # is looking when they press the button.
    current_turn = st.container()
    _render_history(st, settings)
    if not submitted or not question.strip():
        return
    with current_turn:
        _run_turn(st, settings, question=question)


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
        "Kendimi şanslı hissediyorum"
    )

    try:
        _bridge_streamlit_secrets_into_env(st)
        settings = Settings.from_env()
        settings.require_mia_key()
    except SettingsError as exc:
        st.error(str(exc))
        return

    # The first question otherwise pays for every cold cache (catalog, search
    # index, analytics worker imports): 25-35 s measured, before the model starts.
    start_tool_warm_up(settings)
    _render_uploads(st, settings)
    _render_agent(st, settings)


if __name__ == "__main__":
    main()
