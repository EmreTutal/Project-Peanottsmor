"""Minimal Streamlit surface for the Q01 -> Q02 demo."""

from __future__ import annotations

import hashlib
import json
import uuid
from collections.abc import MutableMapping
from pathlib import Path

import polars as pl

from peanottsmor.config import Settings, SettingsError
from peanottsmor.contracts import (
    ActiveArtifactRef,
    AnswerResponse,
    ArtifactRef,
    ClarificationAnswer,
    ClarificationView,
    ExecutionStatus,
    QuestionRequest,
)
from peanottsmor.evidence import ArtifactStore
from peanottsmor.llm import build_default_selector
from peanottsmor.orchestration import answer_clarification, answer_question
from peanottsmor.orchestration.langgraph_adapter import DATABASE_RELATIVE_PATH
from peanottsmor.orchestration.trace import (
    TraceUnavailable,
    build_run_trace,
    redact_recorded_url,
)
from peanottsmor.scripts.registry import build_registry
from peanottsmor.ui.trace_view import (
    ABSENT_TR,
    medallion_lines,
    workflow_lines,
    workflow_status,
)


#: The canonical Q01-Q21 set and the committed record of what each one does.
#: Both are read at render time instead of being restated here: a question list
#: copied into the UI goes on claiming a question is answerable long after the
#: acceptance record says otherwise, and the panel exists to say what is true now.
CANONICAL_QUESTIONS_PATH = Path("tests/fixtures/agent_questions_v1.json")
CAPABILITY_MATRIX_PATH = Path("config/capabilities.v1.json")

#: Marks come from the matrix status, not from a judgement made here.
STATUS_MARKS: dict[str, tuple[str, str]] = {
    "supported": ("✅", "çalışıyor"),
    "guardrail": ("❓", "hesap değil, netleştirme veya veri sınırı döner"),
    "blocked": ("⛔", "aktivasyon kapısı henüz geçmedi; destekleniyor denmez"),
    "unsupported": ("⛔", "kapsam dışı"),
}

#: The question box, so a picked question can be written into it before the rerun.
QUESTION_WIDGET_KEY = "question_input"

class CanonicalQuestionsUnavailable(Exception):
    """The canonical list could not be read; the message names what is missing."""


def _canonical_questions(repo_root: Path) -> tuple[str, list[dict[str, object]]]:
    """Read the 21 questions and pair each with its recorded acceptance status.

    A question the matrix does not mention is still listed, with no mark: the
    two files are maintained separately, and quietly dropping a question would
    hide exactly the drift worth seeing.
    """

    def _read(relative: Path) -> dict:
        path = repo_root / relative
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except OSError as exc:
            raise CanonicalQuestionsUnavailable(f"{relative} okunamadı: {exc}") from exc
        except ValueError as exc:
            raise CanonicalQuestionsUnavailable(f"{relative} bozuk: {exc}") from exc

    suite = _read(CANONICAL_QUESTIONS_PATH)
    matrix = _read(CAPABILITY_MATRIX_PATH)
    try:
        cases = suite["cases"]
        as_of = str(matrix["as_of"])
        statuses = {entry["id"]: entry["status"] for entry in matrix["questions"]}
    except (KeyError, TypeError) as exc:
        raise CanonicalQuestionsUnavailable(
            f"Kanonik soru kaydının beklenen alanı yok: {exc}"
        ) from exc

    listed = [
        {
            "id": case["id"],
            "title": case["title"],
            "question_tr": case["question_tr"],
            "depends_on": case.get("depends_on"),
            "tool_families": tuple(case.get("tool_families", ())),
            "status": statuses.get(case["id"]),
        }
        for case in cases
    ]
    return as_of, listed


def verified_table_ref(answer: AnswerResponse) -> ArtifactRef | None:
    """Active-table candidate: a published table from a verified OK result only."""

    if answer.status is not ExecutionStatus.OK:
        return None
    return next((item for item in answer.artifacts if item.kind == "table"), None)


def display_table_ref(answer: AnswerResponse) -> ArtifactRef | None:
    """Table shown on the page. Document artifacts never qualify."""

    return next((item for item in answer.artifacts if item.kind == "table"), None)


def should_update_active_table(answer: AnswerResponse) -> bool:
    return verified_table_ref(answer) is not None


def _script_id(answer: AnswerResponse) -> str | None:
    if answer.selected_script is None:
        return None
    return answer.selected_script.script_id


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


#: Verification/grade words mapped to `st.badge`'s fixed color set (T12-D004).
#: Anything not listed here (an unrecognised or future grade/status word)
#: falls back to "gray" rather than guessing -- an unstyled-but-visible badge
#: beats a silently dropped one.
_GRADE_BADGE_COLOR = {
    "descriptive": "blue",
    "weak_association": "orange",
    "causal_claim_not_identified": "orange",
    "inconclusive": "orange",
    "not_testable": "gray",
}
_CHECK_STATUS_BADGE = {
    "passed": ("green", "✓"),
    "failed": ("red", "✗"),
}


def _render_trace_panel(st, trace, *, framed: bool = True) -> None:
    """Show how the answer was produced, straight from the run's own record.

    Structured badges/groups (T12-D004) instead of a flat caption list, but
    the same rule as before still holds: every value quotes the record
    directly, nothing here is computed, rounded or rephrased.

    `framed=False` drops the expander for callers that already gave the panel
    a place of its own -- a tab does not need a second lid on it.
    """

    with (st.expander("Bu cevap nasıl üretildi") if framed else st.container()):
        header = st.columns([3, 2, 2])
        header[0].caption(f"Koşu: `{trace.run_id}`")
        if trace.checks:
            total = len(trace.checks)
            passed = trace.passed_check_count
            header[1].badge(
                f"{passed}/{total} doğrulama",
                color="green" if passed == total else "orange",
            )
        else:
            header[1].badge("Doğrulama yok", color="gray")
        workflow = workflow_status(trace)
        if workflow is not None:
            # Two axes, two badges: the run completed (green), and its finding
            # carries its own grade, shown neutral rather than as a warning.
            completion, finding = workflow
            st.badge(completion, color="green" if "tamamlandı" in completion else "orange")
            header[2].badge(finding, color="gray")
        elif trace.grade:
            header[2].badge(trace.grade, color=_GRADE_BADGE_COLOR.get(trace.grade, "gray"))

        if trace.phases:
            st.caption(" → ".join(f"`{phase}`" for phase in trace.phases))

        identity = [f"Tablo: `{trace.artifact_id}` v{trace.artifact_version}"]
        if trace.parent_version is not None:
            identity[-1] += f" (v{trace.parent_version} sürümünden türetildi)"
        if trace.script_id and trace.script_version:
            identity.append(f"Script: `{trace.script_id}@{trace.script_version}`")
        if trace.step_id:
            identity.append(f"Adım: `{trace.step_id}`")
        if trace.context_package_id:
            identity.append(f"Context paketi: `{trace.context_package_id}`")
        identity.append(f"Veri seti sha256: `{trace.dataset_sha256 or ABSENT_TR}`")
        st.caption("  \n".join(identity))

        # The data layers the answer's numbers came through, quoted from the
        # Gold/Silver manifests of each cited snapshot (medallion slice, Faz 1).
        for lineage in trace.medallion:
            layers = medallion_lines(lineage)
            st.markdown(f"**{layers[0]}**")
            st.code("\n".join(layers[1:]), language=None)

        # One question, several verified steps: each step is its own artifact
        # version, and this lists the chain the shown version sits on (Faz 2).
        chain = workflow_lines(trace)
        if chain:
            st.markdown(f"**{chain[0]}**")
            st.code("\n".join(chain[1:]), language=None)

        web_fields = [
            ("Fetch zamanı", trace.fetched_at),
            ("Yöntem", trace.extraction_method),
            ("OCR modeli", trace.ocr_model),
            ("Belge sha256", trace.document_sha256),
            ("Parser", trace.parser_version),
            ("Extractor", trace.extractor_version),
            ("Araç", trace.last_tool_name),
            ("Arama backend", trace.search_backend_id),
        ]
        web_lines = [f"{label}: `{value}`" for label, value in web_fields if value]
        if trace.elapsed_ms is not None:
            web_lines.append(f"Süre: `{trace.elapsed_ms} ms`")
        if web_lines:
            st.caption("  \n".join(web_lines))

        for check in trace.checks:
            color, icon = _CHECK_STATUS_BADGE.get(check.status, ("gray", "·"))
            st.caption(f"{icon} `{check.verifier_id}`: {check.status}")

        if trace.renderer_version:
            st.caption(f"Renderer: `{trace.renderer_version}`")
        for source in trace.sources:
            st.caption(f"Kaynak: {source}")


def _render_trace(repo_root, table_ref) -> None:
    """Load a run's trace and hand it to `_render_trace_panel`.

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
    _render_trace_panel(st, trace)


def _question_button_label(question: dict[str, object]) -> str:
    """Put the full question first and keep its concept as trailing context."""

    mark, _ = STATUS_MARKS.get(str(question["status"]), ("·", "kayıtta yok"))
    return (
        f"{mark} {question['id']} — {question['question_tr']} "
        f"({question['title']})"
    )


def _render_question_button(side, question: dict[str, object]) -> None:
    """Draw one canonical question, its trailing concept, and what it needs.

    The click writes the question into `pending_question` rather than into the
    input itself. Streamlit refuses to let a widget's own key be assigned after
    the widget has been created, and the panel is drawn below the form -- so the
    text is parked here and moved into the box at the top of the next run.
    """

    import streamlit as st

    status = question["status"]
    _, note = STATUS_MARKS.get(str(status), ("·", "kayıtta yok"))
    identifier = str(question["id"])
    if side.button(
        _question_button_label(question),
        key=f"ask_{identifier}",
        # `use_container_width` is deprecated in the pinned Streamlit and warns
        # on every render; the surrounding calls still use it, this one does not.
        width="stretch",
    ):
        st.session_state["pending_question"] = question["question_tr"]
        st.rerun()
    needs = [note]
    depends_on = question["depends_on"]
    if depends_on:
        needs.append(f"önce {depends_on} tablosu")
    tools = [tool for tool in question["tool_families"] if tool != "lakehouse"]
    if tools:
        needs.append("araç: " + ", ".join(tools))
    side.caption(" · ".join(needs))


def _published_versions(repo_root: Path, artifact_id: str) -> tuple[int, ...]:
    """Every version published under one table id, oldest first.

    Read off the store rather than remembered in the session: a version exists
    because it was written, and a list kept in session state would disagree
    with the disk the moment a run failed after publishing.
    """

    directory = ArtifactStore(repo_root).root / artifact_id
    try:
        children = list(directory.glob("v[0-9][0-9][0-9][0-9]"))
    except OSError:
        return ()
    return tuple(
        sorted(
            int(child.name[1:])
            for child in children
            if child.is_dir() and child.name[1:].isdigit()
        )
    )


def _render_version_picker(st, settings, active_data: dict) -> None:
    """Let the reader point the next question at an earlier version.

    Without this the active table only ever moves forward, so a published
    version could be cited but never returned to -- and the store's ability to
    branch from one would have no way of being asked for.
    """

    versions = _published_versions(settings.repo_root, active_data["artifact_id"])
    if len(versions) < 2:
        return
    current = int(active_data["version"])
    chosen = st.selectbox(
        "Devam soruları hangi sürümü kullansın?",
        versions,
        index=versions.index(current) if current in versions else len(versions) - 1,
        format_func=lambda value: f"v{value}",
    )
    st.caption(
        "Eski bir sürümü seçmek onu değiştirmez; sonraki soru o sürümden "
        "dallanır ve sonucunu yeni bir sürüm olarak yayımlar."
    )
    if int(chosen) != current:
        st.session_state["active_artifact"] = {
            "artifact_id": active_data["artifact_id"],
            "version": int(chosen),
        }
        st.rerun()


def _render_debug_panel(settings) -> None:
    """Show what this build can actually answer, marked plainly as debug.

    Neither list here is written by hand. The recipes come from the registry and
    the questions from the canonical suite and the acceptance matrix, because a
    restated list keeps claiming a question is answerable after its recipe was
    renamed or its acceptance gate reopened -- the opposite of what a debug panel
    is for.
    """

    import streamlit as st

    # A regular container styled as a side panel has no Streamlit sidebar
    # toggle or separately remembered collapse state.
    side = st.container(key="debug_side_panel")
    side.error("🐞 DEBUG MODU — bu panel geliştirme içindir, demo akışının parçası değildir.")
    side.markdown("### Kanonik sorular")
    try:
        as_of, questions = _canonical_questions(settings.repo_root)
    except CanonicalQuestionsUnavailable as exc:
        # The list is the panel's whole point, so a read failure is reported
        # rather than drawn as an empty section.
        side.warning(str(exc))
    else:
        side.caption(
            f"Q01-Q21, `{CANONICAL_QUESTIONS_PATH.name}` sırasıyla. İşaretler "
            f"`{CAPABILITY_MATRIX_PATH.name}` kaydından okundu ({as_of}); kayıt "
            "son koşumdan eski olabilir. ⛔ işaretli sorular destekleniyor diye "
            "gösterilmez. Bir soruya basmak onu soru kutusuna yazar, göndermez."
        )
        for question in questions:
            _render_question_button(side, question)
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
    # Everything injected here is static, hardcoded CSS: layout rules (unchanged
    # from before), plus the locked dark "finance-terminal" theme's font imports,
    # color tokens, and a CSS-only decorative pattern. None of it is built from
    # fetched or remote content.
    st.markdown(
        "<style>"
        # Google Fonts: a distinctive display face for headings/chrome and a
        # monospace face for numbers/code-like values, per T12-D001's researched
        # typography rule (bold, non-default pairing beats the generic
        # Inter/Roboto/system-sans look). Chart-internal typography stays in the
        # dataviz skill's disciplined system-sans -- a separate, narrower concern.
        "@import url('https://fonts.googleapis.com/css2?"
        "family=Space+Grotesk:wght@400;500;700&"
        "family=JetBrains+Mono:wght@400;600&display=swap');"
        ":root {"
        # Fixed dark palette tokens shared with the chart series below.
        "--ptm-page: #0d0d0d;"
        "--ptm-surface: #1a1a19;"
        "--ptm-ink: #ffffff;"
        "--ptm-ink-muted: #c3c2b7;"
        "--ptm-accent: #3987e5;"
        "--ptm-good: #0ca30c;"
        "--ptm-warning: #fab219;"
        "--ptm-serious: #ec835a;"
        "--ptm-critical: #d03b3b;"
        "--ptm-font-display: 'Space Grotesk', system-ui, sans-serif;"
        "--ptm-font-mono: 'JetBrains Mono', ui-monospace, monospace;"
        "}"
        '[data-testid="stAppViewContainer"], [data-testid="stMain"] {'
        # Flat page plane. The decorative mesh that used to sit here was
        # dropped 20 Sept: it competed with the charts and read as noise
        # behind the tables.
        "background-color: var(--ptm-page);"
        "}"
        # Charts now carry our own Altair theme and are handed to Streamlit
        # with `theme=None`, so the Vega tooltip no longer inherits
        # Streamlit's dark styling and has to be dressed here.
        "#vg-tooltip-element {"
        "background: var(--ptm-surface) !important; color: var(--ptm-ink) !important;"
        "border: 1px solid rgba(255,255,255,0.12) !important; border-radius: 6px;"
        "font-family: var(--ptm-font-mono) !important; font-size: 12px;"
        "box-shadow: 0 6px 20px rgba(0,0,0,0.45);"
        "}"
        "#vg-tooltip-element td.key { color: var(--ptm-ink-muted) !important; }"
        "#vg-tooltip-element td.value { color: var(--ptm-ink) !important; }"
        "h1, h2, h3, .stApp [data-testid=\"stMarkdownContainer\"] h1, "
        "button[kind], button[data-testid=\"stBaseButton-primary\"] {"
        "font-family: var(--ptm-font-display) !important; letter-spacing: 0.01em;"
        "}"
        '[data-testid="stMetricValue"], code, [data-testid="stDataFrame"] {'
        "font-family: var(--ptm-font-mono) !important;"
        "}"
        '[data-testid="stSidebar"], '
        '[data-testid="stSidebarCollapseButton"], '
        '[data-testid="stSidebarCollapsedControl"], '
        '[data-testid="collapsedControl"] { display: none !important; }'
        '.st-key-debug_side_panel {'
        'position: fixed; top: 0; bottom: 0; left: 0; '
        'width: min(300px, 40vw); height: 100dvh; overflow-y: auto; '
        'padding: 4.75rem 1.25rem 1.25rem; z-index: 100; '
        # A tint rather than a theme colour: the secondary-background variable is
        # not resolved at this scope, so the dark fallback was being painted
        # under the light theme's dark text and the panel could not be read.
        'background: rgba(128, 128, 128, 0.12); '
        'border-right: 1px solid rgba(128, 128, 128, 0.2);'
        '}'
        '[data-testid="stMain"] {'
        f'margin-left: {"min(300px, 40vw)" if debug_open else "0"}; '
        f'width: {"calc(100% - min(300px, 40vw))" if debug_open else "100%"}; '
        'min-width: 0; }'
        "</style>",
        unsafe_allow_html=True,  # layout CSS only; fetched HTML never reaches here
    )
    st.title("peanøttsmør")

    try:
        settings = Settings.from_env()
        selector = build_default_selector(settings)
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
        # A confirmed external series publishes a table like any other answer;
        # it becomes the active table and is drawn by the stored-answer path.
        produced = verified_table_ref(resumed)
        if produced is not None:
            st.session_state["last_answer"] = resumed.model_dump(mode="json")
            st.session_state["active_artifact"] = {
                "artifact_id": produced.artifact_id,
                "version": produced.version,
            }
            st.rerun()
        if resumed.status is ExecutionStatus.OK:
            st.success(resumed.answer_tr)
        else:
            _render_refusal(st, resumed)
            _render_evidence_card(st, resumed, None)
        return

    # A question picked in the debug panel was parked for this run; the box has
    # not been created yet, which is the only moment its key can be assigned.
    picked = st.session_state.pop("pending_question", None)
    if picked is not None:
        st.session_state[QUESTION_WIDGET_KEY] = picked

    with st.form("ask", clear_on_submit=False):
        question = st.text_input(
            "Sorunuz",
            placeholder="Sorunuzu Türkçe yazın...",
            label_visibility="collapsed",
            key=QUESTION_WIDGET_KEY,
        )
        submitted = st.form_submit_button("Sor", type="primary")
    if st.button("🐞 Debug: yanıtlanabilen sorular", key="toggle_debug_panel"):
        opened = not st.session_state.get("debug_panel", False)
        st.session_state["debug_panel"] = opened
        st.rerun()
    if st.session_state.get("debug_panel"):
        _render_debug_panel(settings)

    active_data = st.session_state.get("active_artifact")
    if active_data:
        st.info(
            f"Aktif tablo: {active_data['artifact_id']} v{active_data['version']} "
            "— devam soruları bu tabloyu kullanır."
        )
        _render_version_picker(st, settings, active_data)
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
    produced = verified_table_ref(answer)
    if produced is not None:
        st.session_state["active_artifact"] = {
            "artifact_id": produced.artifact_id,
            "version": produced.version,
        }
        # The active-table banner and the version picker were drawn near the top
        # of this run, before the new version existed, so they describe the
        # table as it was a moment ago. Rerunning redraws them against what was
        # just published; the answer itself is not lost, because the stored-
        # answer path below draws it from `last_answer`.
        st.rerun()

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

    Two things deliberately do not happen here. The error code is not printed
    in the main box: it routes the graph and it names nothing the reader can
    act on. And the box is only red when the fault is ours -- `error` means
    something broke, while a refusal we made on purpose is information.
    """

    if answer.status is ExecutionStatus.ERROR:
        st.error(answer.answer_tr)
    else:
        st.info(answer.answer_tr)
    with st.expander("Teknik ayrıntı"):
        st.caption(f"Durum: `{answer.status.value}` · Kod: `{answer.error_code}`")


def _render_source_link(st, source: str) -> None:
    redacted = redact_recorded_url(source)
    if redacted.startswith(("https://", "http://")):
        st.link_button(redacted, redacted)
    else:
        st.caption(redacted)


def _render_evidence_card(st, answer: AnswerResponse, trace, *, heading: bool = True) -> None:
    if heading:
        st.subheader("Kaynak ve kanıt")
    script = _script_id(answer)
    if script == "extract_bddk_monthly_web":
        st.caption(
            "Ay sonu stok bakiyesi okundu. Yeni kullandırım (akım) sayısı üretilmedi."
        )
    elif script == "analyze_bist_gold_web":
        st.caption(
            "Birimler tablodadır (kg, TL/USD/EUR, TL/gr). Hücreler belge hash'i ve "
            "sayfa konumlarıyla kayıtlıdır. Nedensellik iddiası yoktur."
        )
    elif script == "reconcile_ocr_credit_web":
        if answer.error_code == "source_reconciliation_failed":
            st.caption(
                "Görsel ve lakehouse gözlemleri duruyor; türetilmiş yüzde yayımlanmadı."
            )
        else:
            st.caption("Eşleşen gözlemler için yüzde değişim bağımsız doğrulandı.")
    elif script is None and answer.clarification is None and answer.error_code == "data_limitation":
        st.caption("Netleştirme fetch'ten önce yapıldı; endeks serisi indirilmedi.")

    if trace is not None:
        if trace.checks or trace.grade:
            badges = st.columns([1, 1, 4])
            if trace.checks:
                total = len(trace.checks)
                passed = trace.passed_check_count
                badges[0].badge(
                    f"{passed}/{total} doğrulama",
                    color="green" if passed == total else "orange",
                )
            if trace.grade:
                badges[1].badge(
                    trace.grade, color=_GRADE_BADGE_COLOR.get(trace.grade, "gray")
                )
        if trace.fetched_at:
            st.caption(f"Fetch zamanı: {trace.fetched_at}")
        if trace.extraction_method:
            st.caption(f"Yöntem: {trace.extraction_method}")
        if trace.ocr_model:
            st.caption(f"OCR: {trace.ocr_model}")
        kinds = ", ".join(item.kind for item in answer.artifacts) or "yok"
        st.caption(f"Artifact türleri: {kinds}")
    else:
        kinds = ", ".join(item.kind for item in answer.artifacts) or "yok"
        st.caption(f"Artifact türleri: {kinds}")
        if answer.error_code:
            st.caption(f"Sınırlama kodu teknik ayrıntıda: `{answer.error_code}`")

    for source in answer.sources:
        _render_source_link(st, source)
    if not answer.sources:
        st.caption("Kayıtlı kaynak URL'si yok.")


#: Row keys a table may carry, mirroring
#: `src/peanottsmor/analytics/recipes/_common.py::ROW_KEYS` -- kept as a local
#: copy rather than an import because that module works on row-dict tuples,
#: not the polars.DataFrame the UI already has in hand; this is the same rule,
#: not a second independent guess at it.
_MONTH_KEYS = ("month_start", "period")

#: Fixed dark-mode categorical slots, assigned by a column's position and never
#: reassigned when the column set changes.
_CHART_SERIES_COLORS = (
    "#3987e5",  # blue
    "#d95926",  # orange
    "#199e70",  # aqua
    "#c98500",  # yellow
    "#d55181",  # magenta
    "#008300",  # green
    "#9085e9",  # violet
    "#e66767",  # red
)
_REGIME_PREFIX = "regime_"
_ANOMALY_SCORE_PREFIX = "anomaly_score_"
_ANOMALY_FLAG_PREFIX = "anomaly_"
#: The status-critical color, reserved for anomaly markers -- never reused as a
#: chart-series color, per the skill's "status colors are reserved" rule.
_ANOMALY_MARK_COLOR = "#d03b3b"
#: Pixel height of each generic chart -- shared by `.properties(height=...)`
#: and the regime band's explicit `y2`, so the band always spans the full
#: chart regardless of the line's own data-driven y-scale.
_GENERIC_CHART_HEIGHT_PX = 220
#: Vertical room the chart title and the month labels take outside the
#: plotting area, added on top of the plot height when the chart is handed to
#: Streamlit so the plot itself keeps the height the regime band assumes.
_CHART_CHROME_PX = 70

#: Readable Turkish headings for the columns our recipes publish. A label is
#: presentation only: the raw column name travels with it in every table
#: header's help text, so nobody has to trust this map to read the numbers.
_COLUMN_LABELS = {
    "month_start": "Ay",
    "period": "Dönem",
    "housing_loans_total_try_million": "Konut kredisi stoku (milyon TL)",
    "housing_loans_nominal_try_million": "Konut kredisi — nominal (milyon TL)",
    "housing_loans_real_try_million": "Konut kredisi — reel (milyon TL)",
    "housing_loan_rate_percent": "Konut kredisi faizi (%)",
    "housing_credit_delta_try_million": "Kredi aylık değişim (milyon TL)",
    "housing_credit_change_percent": "Kredi aylık değişim (%)",
    "housing_rate_delta_percentage_point": "Faiz aylık değişim (puan)",
    "rate_decreased": "Faiz düştü",
    "rate_down_credit_not_increased": "Faiz düştü, kredi artmadı",
    "percent_change": "Yüzde değişim (%)",
}

#: Unit suffixes our recipes attach to a column name, longest first so
#: `_percentage_point` is never read as `_percent`.
_UNIT_SUFFIXES = (
    ("_percentage_point", "puan"),
    ("_try_million", "milyon TL"),
    ("_percent", "%"),
    ("_try", "TL"),
    ("_usd", "USD"),
    ("_eur", "EUR"),
    ("_kg", "kg"),
)

#: Derived-column prefixes, score before flag: `anomaly_score_x` also starts
#: with `anomaly_`.
_DERIVED_PREFIX_LABELS = (
    (_ANOMALY_SCORE_PREFIX, "Anomali skoru"),
    (_ANOMALY_FLAG_PREFIX, "Anomali"),
    (_REGIME_PREFIX, "Rejim"),
)

#: How many columns get a headline metric card above the tabs.
_MAX_HEADLINE_METRICS = 3

#: Chart-internal typography stays in the disciplined system sans of the
#: dataviz skill -- the page's display face is page chrome, not chart chrome.
_CHART_FONT = "system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif"
_CHART_THEME_NAME = "peanottsmor_dark"


def _column_label(column: str) -> str:
    """A human heading for a published column, unit included where the name
    encodes one. Unknown columns degrade to their own name, never to a guess
    about what they mean."""

    known = _COLUMN_LABELS.get(column)
    if known is not None:
        return known
    for prefix, heading in _DERIVED_PREFIX_LABELS:
        if column.startswith(prefix):
            return f"{heading} — {_column_label(column[len(prefix):])}"
    for suffix, unit in _UNIT_SUFFIXES:
        if column.endswith(suffix):
            stem = column[: -len(suffix)].replace("_", " ").strip()
            return f"{stem} ({unit})" if stem else unit
    return column.replace("_", " ")


def _tr_number(value: float, decimals: int) -> str:
    """Turkish digit grouping: thousands with `.`, decimals with `,`."""

    grouped = f"{value:,.{decimals}f}"
    return grouped.replace(",", "\x00").replace(".", ",").replace("\x00", ".")


def _metric_text(column: str, value: float) -> str:
    if column.endswith("_try_million"):
        return _tr_number(value, 0 if abs(value) >= 1000 else 2)
    if column.endswith("_percentage_point"):
        return _tr_number(value, 2)
    if column.endswith("_percent"):
        return "%" + _tr_number(value, 2)
    return _tr_number(value, 2)


def _headline_columns(frame) -> list[str]:
    month_key = _month_key(frame)
    return [
        column
        for column in frame.columns
        if column != month_key
        and frame.schema[column].is_numeric()
        and not column.startswith((_REGIME_PREFIX, _ANOMALY_FLAG_PREFIX))
    ][:_MAX_HEADLINE_METRICS]


def _render_headline_metrics(st, frame) -> None:
    """The published table's own last observation, per leading column.

    Quoted, never computed. The value is the last non-null cell and the
    sparkline is that column's published series; no change, growth or ratio
    figure is derived here. A number no verifier ever saw must not sit next
    to the ones that were checked -- deriving one for the card would put an
    unverified claim in the most prominent spot on the page.
    """

    columns = _headline_columns(frame)
    if not columns:
        return
    month_key = _month_key(frame)
    slots = st.columns(len(columns))
    for slot, column in zip(slots, columns):
        series = frame.get_column(column).drop_nulls()
        if series.is_empty():
            continue
        observed = series.to_list()
        help_text = f"Sütun: `{column}`"
        if month_key is not None:
            months = (
                frame.filter(pl.col(column).is_not_null()).get_column(month_key).to_list()
            )
            if months:
                help_text = f"Son gözlem: {str(months[-1])[:7]} · `{column}`"
        slot.metric(
            _column_label(column),
            _metric_text(column, observed[-1]),
            help=help_text,
            border=True,
            chart_data=observed,
            chart_type="area",
        )


def _table_display_frame(frame):
    """Display-only casts. Values are never rounded or recomputed here: the
    month key is trimmed to its `YYYY-MM` prefix and an integer anomaly flag
    becomes a bool so the table can show a checkbox instead of `1`."""

    month_key = _month_key(frame)
    casts = []
    if month_key is not None and frame.schema[month_key] == pl.Utf8:
        casts.append(pl.col(month_key).str.slice(0, 7).alias(month_key))
    for column in frame.columns:
        if (
            column.startswith(_ANOMALY_FLAG_PREFIX)
            and not column.startswith(_ANOMALY_SCORE_PREFIX)
            and frame.schema[column].is_integer()
        ):
            casts.append(pl.col(column).cast(pl.Boolean).alias(column))
    return frame.with_columns(casts) if casts else frame


def _table_column_config(st, frame) -> dict:
    """Turkish headings and number formatting for the verified table.

    Formatting is display-side only -- `format="localized"` asks the browser
    to group digits, it does not round the published value.
    """

    config: dict[str, object] = {}
    for column in frame.columns:
        label = _column_label(column)
        help_text = f"Sütun: `{column}`"
        dtype = frame.schema[column]
        if dtype == pl.Boolean:
            config[column] = st.column_config.CheckboxColumn(label, help=help_text)
        elif dtype.is_numeric():
            config[column] = st.column_config.NumberColumn(
                label, help=help_text, format="localized"
            )
        else:
            config[column] = st.column_config.TextColumn(label, help=help_text)
    return config


def _rgba(hex_color: str, alpha: float) -> str:
    red, green, blue = (int(hex_color[index : index + 2], 16) for index in (1, 3, 5))
    return f"rgba({red},{green},{blue},{alpha})"


def _enable_chart_theme(alt) -> None:
    """Register and enable the one chart theme, then hand charts to Streamlit
    with `theme=None` so this is what actually paints.

    Registration runs per render because Streamlit re-executes this module on
    every rerun; registering the same name overwrites rather than accumulates.
    """

    @alt.theme.register(_CHART_THEME_NAME, enable=True)
    def _peanottsmor_dark():  # pragma: no cover - a declaration, not logic
        return {
            "config": {
                "background": "transparent",
                "font": _CHART_FONT,
                "view": {"stroke": None},
                "title": {
                    "color": "#ffffff",
                    "fontSize": 13,
                    "fontWeight": 600,
                    "anchor": "start",
                    "offset": 10,
                },
                "axis": {
                    "labelColor": "#c3c2b7",
                    "titleColor": "#c3c2b7",
                    "labelFontSize": 11,
                    "titleFontSize": 11,
                    "titleFontWeight": 400,
                    "domain": False,
                    "ticks": False,
                    "labelPadding": 8,
                    "labelOverlap": "greedy",
                },
                "axisX": {"grid": False, "labelAngle": 0},
                "axisY": {
                    "grid": True,
                    "gridColor": "rgba(255,255,255,0.07)",
                    "gridDash": [2, 4],
                    "tickCount": 5,
                },
                "legend": {
                    "labelColor": "#c3c2b7",
                    "titleColor": "#c3c2b7",
                    "labelFontSize": 11,
                    "orient": "top",
                    "direction": "horizontal",
                    "symbolType": "stroke",
                    "symbolStrokeWidth": 3,
                    "offset": 6,
                },
                "line": {
                    "strokeWidth": 2,
                    "interpolate": "monotone",
                    "strokeCap": "round",
                    "strokeJoin": "round",
                },
                "area": {"interpolate": "monotone", "line": False},
                "rect": {"stroke": None},
                "range": {"category": list(_CHART_SERIES_COLORS)},
            }
        }


def _month_axis(alt, month_key):
    """Month axis shared by every chart: `2021-01-01` reads as `2021-01`."""

    return alt.X(
        f"{month_key}:O",
        title=None,
        axis=alt.Axis(labelExpr="slice(datum.label, 0, 7)"),
    )


def _multi_series_chart(alt, chart_frame, month_key, columns):
    """One chart, several comparable series -- used where the columns share a
    unit (the Q01/Q02 credit pair), so a single y-axis is honest."""

    long = chart_frame.melt(
        id_vars=[month_key],
        value_vars=list(columns),
        var_name="series",
        value_name="value",
    )
    long["series"] = long["series"].map(_column_label)
    return (
        alt.Chart(long)
        .mark_line()
        .encode(
            x=_month_axis(alt, month_key),
            y=alt.Y("value:Q", title=None),
            color=alt.Color(
                "series:N",
                title=None,
                scale=alt.Scale(range=list(_CHART_SERIES_COLORS)),
            ),
            tooltip=[
                alt.Tooltip(f"{month_key}:O", title="Ay"),
                alt.Tooltip("series:N", title="Seri"),
                alt.Tooltip("value:Q", title="Değer", format=",.2f"),
            ],
        )
        .properties(height=_GENERIC_CHART_HEIGHT_PX)
    )


def _month_key(frame) -> str | None:
    """The month column of this table, or None if it has neither known key."""
    for key in _MONTH_KEYS:
        if key in frame.columns:
            return key
    return None


def _render_generic_chart(st, frame) -> bool:
    """Chart every numeric column against the table's month key (T12).

    Returns whether anything was drawn, so the tab that holds the charts can
    say why it is empty instead of showing a blank panel.

    Q01/Q02 keep their original two-chart look unchanged (special-cased
    first); every other numeric column -- including ones a table keyed by
    `period` carries, and the `regime_*`/`anomaly_*`/`anomaly_score_*`
    columns the analytics tools add -- gets a generic layered Altair chart.
    The layout is deterministic and independent of historical design notes.
    """

    import altair as alt

    _enable_chart_theme(alt)

    month_key = _month_key(frame)
    if month_key is None:
        return False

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
        st.altair_chart(
            _multi_series_chart(
                alt,
                frame.select(month_key, *credit_columns).to_pandas(),
                month_key,
                credit_columns,
            ),
            theme=None,
            width="stretch",
            height=_GENERIC_CHART_HEIGHT_PX + _CHART_CHROME_PX,
        )
    if "housing_loan_rate_percent" in frame.columns:
        st.subheader("Konut kredisi faizi — yüzde")
        st.caption("Faiz farklı birimde olduğu için ayrı eksende gösterilir.")
        st.altair_chart(
            _multi_series_chart(
                alt,
                frame.select(month_key, "housing_loan_rate_percent").to_pandas(),
                month_key,
                ["housing_loan_rate_percent"],
            ),
            theme=None,
            width="stretch",
            height=_GENERIC_CHART_HEIGHT_PX + _CHART_CHROME_PX,
        )

    handled = {month_key, *credit_columns, "housing_loan_rate_percent"}
    handled |= {
        column
        for column in frame.columns
        if column.startswith(_REGIME_PREFIX)
        or column.startswith(_ANOMALY_FLAG_PREFIX)  # also matches anomaly_score_*
    }
    base_columns = [
        column
        for column in frame.columns
        if column not in handled and frame.schema[column].is_numeric()
    ]
    if not base_columns:
        return bool(credit_columns) or "housing_loan_rate_percent" in frame.columns

    st.subheader("Genel görünüm")
    for index, column in enumerate(base_columns):
        color = _CHART_SERIES_COLORS[index % len(_CHART_SERIES_COLORS)]
        regime_col = f"{_REGIME_PREFIX}{column}"
        flag_col = f"{_ANOMALY_FLAG_PREFIX}{column}"
        score_col = f"{_ANOMALY_SCORE_PREFIX}{column}"
        has_regime = regime_col in frame.columns
        has_flag = flag_col in frame.columns
        has_score = score_col in frame.columns

        select_columns = [month_key, column]
        if has_regime:
            select_columns.append(regime_col)
        if has_flag:
            select_columns.append(flag_col)
        if has_score:
            select_columns.append(score_col)
        chart_frame = frame.select(select_columns).to_pandas()

        # The regime rect is built and layered separately from everything
        # else in this chart -- verified live 2026-09-18 (browser console:
        # "Cannot project a selection on encoding channel 'y', which has no
        # field"): the hover selection param below gets projected onto every
        # layer of a *flat* `alt.layer(...)` call, and a value-encoded (not
        # field-encoded) y on the rect makes that projection fail, silently
        # dropping the rect mark entirely (no exception, no Streamlit error).
        # Nesting the selection-bearing layers inside their own `alt.layer`
        # keeps the projection scoped to them.
        rect_layer = None
        if has_regime:
            rect_layer = (
                alt.Chart(chart_frame)
                .mark_rect(opacity=0.12)
                .encode(
                    x=alt.X(f"{month_key}:O", title=None),
                    y=alt.value(0),
                    y2=alt.value(_GENERIC_CHART_HEIGHT_PX),
                    color=alt.Color(
                        f"{regime_col}:N", legend=None,
                        scale=alt.Scale(scheme="tableau10"),
                    ),
                )
            )

        label = _column_label(column)
        line = (
            alt.Chart(chart_frame)
            .mark_line(color=color, strokeWidth=2)
            .encode(
                x=_month_axis(alt, month_key),
                y=alt.Y(f"{column}:Q", title=None),
            )
        )
        data_layers = []
        # A filled area reads the level faster than a bare line, but only
        # where the baseline means something: a series that crosses zero
        # (a delta or a percent change) would get an area hanging off an
        # arbitrary edge, so those stay lines.
        series_min = chart_frame[column].min()
        if series_min is not None and series_min >= 0:
            data_layers.append(
                line.mark_area(
                    # `stack=False`: a single-series area has nothing to stack,
                    # and the stacked form makes Vega derive `<column>_start` /
                    # `_end` fields that warn on every null month in the console.
                    color=alt.Gradient(
                        gradient="linear",
                        x1=1,
                        x2=1,
                        y1=1,
                        y2=0,
                        stops=[
                            alt.GradientStop(color=_rgba(color, 0.0), offset=0),
                            alt.GradientStop(color=_rgba(color, 0.32), offset=1),
                        ],
                    )
                ).encode(y=alt.Y(f"{column}:Q", title=None, stack=False))
            )
        data_layers.append(line)
        tooltip_fields = [
            alt.Tooltip(f"{month_key}:O", title="Ay"),
            alt.Tooltip(f"{column}:Q", title=label, format=",.2f"),
        ]
        if has_score:
            tooltip_fields.append(
                alt.Tooltip(f"{score_col}:Q", title="Anomali skoru", format=",.3f")
            )

        if not has_regime:
            # A `nearest=True` point selection needs a geometric nearest-mark
            # test across the chart -- layered with the regime rect (whose y
            # is a pixel value, not a field), Vega-Lite cannot project that
            # test onto it and silently refuses to paint the rect at all
            # (browser console: "Cannot project a selection on encoding
            # channel 'y', which has no field"; no Python/Streamlit error).
            # Skipping the hover/tooltip layer for exactly the columns that
            # carry a regime band is the accepted trade-off -- verified live
            # 2026-09-18 by toggling this on/off and watching the rect
            # appear/disappear with it.
            hover = alt.selection_point(
                name=f"hover_{index}",
                fields=[month_key], nearest=True, on="pointerover", empty=False,
            )
            data_layers.append(
                alt.Chart(chart_frame)
                .mark_rule(color="rgba(255,255,255,0.28)", strokeDash=[3, 3])
                .encode(
                    x=_month_axis(alt, month_key),
                    # Hidden-unless-hovered rather than filtered to the hovered
                    # row: a filtered layer starts with an empty dataset and
                    # Vega warns about an infinite extent on every first paint.
                    opacity=alt.condition(hover, alt.value(1), alt.value(0)),
                )
            )
            data_layers.append(
                line.mark_point(size=70, filled=True, color=color)
                .encode(
                    tooltip=tooltip_fields,
                    opacity=alt.condition(hover, alt.value(1), alt.value(0)),
                )
                .add_params(hover)
            )

        if has_flag:
            # `flag_col` round-trips through the artifact CSV as an int
            # (0/1), not a bool -- pandas' `.loc[...]` does not treat a
            # non-bool Series as a boolean mask, it does label-based
            # selection instead, silently picking whatever rows sit at
            # index labels 0/1 rather than the actually-flagged rows (no
            # exception; verified live 2026-09-18 against a real `anomaly`
            # run). The explicit `.astype(bool)` is what makes this a mask.
            flagged = chart_frame.loc[chart_frame[flag_col].fillna(False).astype(bool)]
            if not flagged.empty:
                data_layers.append(
                    alt.Chart(flagged)
                    .mark_point(
                        shape="triangle-up", size=90,
                        color=_ANOMALY_MARK_COLOR, filled=True,
                    )
                    .encode(
                        x=_month_axis(alt, month_key),
                        y=alt.Y(f"{column}:Q", title=None),
                        tooltip=tooltip_fields,
                    )
                )

        data_group = alt.layer(*data_layers)
        if not has_regime:
            # `.interactive()` (pan/zoom) is safe here. Layered with the
            # regime rect's nested structure, it instead makes Vega-Lite
            # register the named `hover` selection's signal twice --
            # `Duplicate signal name: "hover_N_tuple"`, a hard JS error that
            # aborts the whole chart embed, not just the rect (verified
            # live 2026-09-18 by removing it and watching the rect and the
            # error both disappear together). Losing pan/zoom on the charts
            # that carry a regime band is the accepted trade-off -- T12's
            # acceptance criterion is the band being visible, not zoomable.
            data_group = data_group.interactive()
        layered = (
            alt.layer(rect_layer, data_group) if rect_layer is not None else data_group
        ).properties(height=_GENERIC_CHART_HEIGHT_PX, title=label)
        if has_regime:
            # The regime band's pixel-value y/y2 must not be unified with the
            # line's data-scaled y, or the same projection failure above
            # recurs at the scale-resolution stage.
            layered = layered.resolve_scale(y="independent")
        # `theme=None`: Streamlit's own chart theme would override the one
        # registered above, which is where our palette and typography live.
        # The explicit height is what keeps the regime band honest: left to
        # size itself, Streamlit fits the whole drawing -- title and axis
        # included -- into the view height the band's pixel `y2` assumes, so
        # the band spilled below the axis. `_CHART_CHROME_PX` is the room the
        # title and the month labels need outside the plotting area.
        st.altair_chart(
            layered,
            theme=None,
            width="stretch",
            height=_GENERIC_CHART_HEIGHT_PX + _CHART_CHROME_PX,
        )
    return True


def _render_unit_captions(st, frame, answer: AnswerResponse) -> None:
    script = _script_id(answer)
    unit_columns = [column for column in frame.columns if column.endswith("_unit")]
    if unit_columns:
        seen: list[str] = []
        for column in unit_columns:
            for value in frame.get_column(column).to_list():
                if value is None:
                    continue
                text = str(value)
                if text and text not in seen:
                    seen.append(text)
        if seen:
            st.caption("Birimler: " + ", ".join(seen))
    if script == "analyze_bist_gold_web":
        st.caption("Karşılaştırma yön tutarlılığıdır; nedensellik kanıtı değildir.")
    if script == "reconcile_ocr_credit_web" and "percent_change" in frame.columns:
        values = frame.get_column("percent_change").to_list()
        if all(value is None or value == "" for value in values):
            st.caption("Uyuşmazlık: yüzde değişim türetilmedi; her iki gözlem tabloda.")
        else:
            st.caption("Eşleşme: tablodaki yüzde değişim doğrulanmış değerdir.")


def _resolve_contained_table_path(repo_root: Path, relative_path: str) -> Path | None:
    """Resolve an artifact's `relative_path`, refusing anything outside the
    artifact root.

    `ArtifactRef.relative_path` is an unconstrained `str` -- every current
    producer sets it safely, but nothing in its type stops a `..` segment,
    an absolute path or a symlink target from being read if one ever did
    not. `Path.resolve()` alone does not enforce containment; the resolved
    path must be checked against the root it is supposed to stay inside
    (GUVENLIK_GUARDRAIL_PLANI.md section 9).
    """

    root = (repo_root / "data" / "artifacts").resolve()
    candidate = (repo_root / relative_path).resolve()
    try:
        candidate.relative_to(root)
    except ValueError:
        return None
    return candidate


def _load_trace(repo_root, table_ref):
    try:
        return build_run_trace(
            artifact_store=ArtifactStore(repo_root),
            artifact=ActiveArtifactRef(
                artifact_id=table_ref.artifact_id, version=table_ref.version
            ),
            database_path=repo_root / DATABASE_RELATIVE_PATH,
        )
    except TraceUnavailable as exc:
        return exc


def _render_answer(settings, answer: AnswerResponse) -> None:
    """Draw one answer: verdict, warnings, evidence, optional verified table."""

    import streamlit as st

    if answer.selected_script is not None:
        ref = answer.selected_script
        st.caption(f"Seçilen script: `{ref.script_id}@{ref.version}`")
    if answer.status is ExecutionStatus.INCONCLUSIVE and answer.error_code is None:
        st.info(answer.answer_tr)
    elif answer.status is ExecutionStatus.ERROR:
        _render_refusal(st, answer)
        _render_evidence_card(st, answer, None)
        return
    elif answer.status is not ExecutionStatus.OK:
        _render_refusal(st, answer)
    else:
        st.success(answer.answer_tr)
    for warning in answer.warnings_tr:
        st.warning(warning)

    table_ref = display_table_ref(answer)
    trace = None
    trace_problem = None
    if table_ref is not None:
        loaded = _load_trace(settings.repo_root, table_ref)
        if isinstance(loaded, TraceUnavailable):
            trace_problem = str(loaded)
        else:
            trace = loaded

    # Without a table there is nothing to tab through: the evidence card and
    # the trace are the whole answer, so they stay on the page itself.
    if table_ref is None:
        if trace is not None:
            _render_trace_panel(st, trace)
        elif trace_problem is not None:
            st.caption(trace_problem)
        _render_evidence_card(st, answer, trace)
        if answer.status is ExecutionStatus.OK:
            st.error("Sonuç tablosu üretilmedi.")
        return

    table_path = _resolve_contained_table_path(settings.repo_root, table_ref.relative_path)
    if table_path is None or not table_path.is_file():
        if trace is not None:
            _render_trace_panel(st, trace)
        _render_evidence_card(st, answer, trace)
        st.caption("Yayımlanmış tablo dosyası yok.")
        return
    frame = pl.read_csv(table_path)

    # The headline numbers and the caveats that qualify them sit above the
    # tabs: a unit or a "this is not causality" line must not be one click
    # away from the figure it constrains.
    _render_headline_metrics(st, frame)
    _render_unit_captions(st, frame, answer)

    # Charts first -- the picture is what the demo is read from, and it used
    # to be the last thing on a page that had to be scrolled to reach it.
    chart_tab, table_tab, evidence_tab, trace_tab = st.tabs(
        ["Grafik", "Tablo", "Kaynak ve kanıt", "Nasıl üretildi"]
    )
    with chart_tab:
        if not _render_generic_chart(st, frame):
            st.caption("Bu tablo aylık bir seri taşımıyor; grafik çizilmedi.")
    with table_tab:
        display = _table_display_frame(frame)
        st.dataframe(
            display,
            column_config=_table_column_config(st, display),
            width="stretch",
            hide_index=True,
        )
    with evidence_tab:
        _render_evidence_card(st, answer, trace, heading=False)
    with trace_tab:
        if trace is not None:
            _render_trace_panel(st, trace, framed=False)
        else:
            st.caption(trace_problem or "Bu koşunun izi okunamadı.")


# `streamlit run` executes this file as __main__; without the call the page stays blank.
if __name__ == "__main__":
    main()
