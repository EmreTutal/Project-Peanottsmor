"""User-uploaded files: `tools/upload.py` and the loop's `initial_documents`.

Nothing below the planner is mocked: the real sandboxed parser, the real
document publisher, the real `document` tool and a temporary store.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from peanottsmor.agent.contracts import (
    AgentBudget,
    AnalysisPlan,
    AnswerAgentAction,
    DeliverableSpec,
    ExecutionStatus,
    PlanAgentAction,
    PlannedStep,
    ToolAgentAction,
)
from peanottsmor.agent.loop import run_agent
from peanottsmor.agent.plan_validation import validate_analysis_plan
from peanottsmor.contracts import ActiveArtifactRef, SourceLocation
from peanottsmor.tools.document import run_document
from peanottsmor.tools.upload import (
    MAX_UPLOAD_BYTES,
    UploadError,
    detect_media_type,
    ingest_upload,
    safe_name,
    upload_url,
)
from peanottsmor.web.artifacts import load_web_document

from tests.support.agent import ScriptedPlanner, make_runtime

FIXTURES = Path(__file__).parent / "fixtures" / "web"
CSV_TR = "period;kredi;mevduat\n2024-01;100,5;200\n2024-02;110;210\n2024-03;95,25;205\n".encode("utf-8")


# ------------------------------------------------------------------ ingest


def test_csv_upload_becomes_a_document_and_an_active_table(tmp_path: Path) -> None:
    runtime = make_runtime(tmp_path)
    result = ingest_upload(
        name="kredi verisi (2024).csv", content=CSV_TR, store=runtime.artifact_store, run_id="up"
    )

    assert result.media_type == "text/csv" and result.kind == "csv"
    assert result.table is not None
    assert result.summary["rows"] == 3 and result.summary["columns"] == ["period", "kredi", "mevduat"]

    loaded = runtime.artifact_store.load(
        ActiveArtifactRef(artifact_id=result.table.artifact_id, version=result.table.version)
    )
    # Turkish decimal commas were normalised by the same extract a model step runs.
    assert [row["kredi"] for row in loaded.rows] == ["100.5", "110.0", "95.25"]

    document = load_web_document(runtime.artifact_store, result.document)
    assert str(document.source.url) == upload_url(result.sha256, "kredi verisi (2024).csv")
    assert str(document.source.url).startswith("upload://")


@pytest.mark.parametrize(
    ("fixture", "kind", "tables"),
    [
        # The aligned-table parser reads the monthly gold-trading table.
        ("q18_kmp_au_official.pdf", "pdf", 1),
        ("q17_bddk_monthly_stock.xlsx", "excel", 1),
        ("q19_total_credit.png", "image", 0),
    ],
)
def test_pdf_xlsx_and_image_uploads_are_documents_the_document_tool_reads(
    tmp_path: Path, fixture: str, kind: str, tables: int
) -> None:
    runtime = make_runtime(tmp_path)
    result = ingest_upload(
        name=fixture, content=(FIXTURES / fixture).read_bytes(), store=runtime.artifact_store, run_id="up"
    )
    assert result.kind == kind and result.table is None
    assert result.summary["tables"] == tables

    inspected = run_document(
        {"operation": "inspect", "input_ref": "doc1", "section": "tables"},
        document_ref=result.document,
        store=runtime.artifact_store,
        run_id="up",
    )
    assert inspected.result.status is ExecutionStatus.OK
    assert len(inspected.result.summary.get("items", [])) == tables


def test_media_type_comes_from_the_bytes_not_the_name() -> None:
    pdf = (FIXTURES / "q18_kmp_au_official.pdf").read_bytes()
    assert detect_media_type(pdf, "looks_like.csv") == "application/pdf"
    assert detect_media_type(CSV_TR, "no_extension") == "text/csv"
    with pytest.raises(UploadError) as refused:
        detect_media_type(b"MZ\x90\x00 not a document", "report.pdf")
    assert refused.value.error_code == "upload_type_unsupported"
    with pytest.raises(UploadError):
        detect_media_type(b"<html><body>saved page</body></html>", "page.html")


@pytest.mark.parametrize(
    ("name", "content", "error_code"),
    [
        pytest.param("empty.csv", b"", "upload_empty", id="empty"),
        pytest.param("big.csv", b"a,b\n" * (MAX_UPLOAD_BYTES // 4 + 1), "upload_too_large", id="too-large"),
        pytest.param(
            "notlar.txt",
            "Bu bir not dosyası, tablo değil.\nİkinci satırda virgül yok.\nÜçüncüde, bir tane var.\n".encode("utf-8"),
            "upload_type_unsupported",
            id="prose",
        ),
    ],
)
def test_refusals_carry_stable_codes(tmp_path: Path, name: str, content: bytes, error_code: str) -> None:
    runtime = make_runtime(tmp_path)
    with pytest.raises(UploadError) as refused:
        ingest_upload(name=name, content=content, store=runtime.artifact_store, run_id="up")
    assert refused.value.error_code == error_code


def test_safe_name_never_carries_a_path_or_odd_characters() -> None:
    assert safe_name("..\\..\\Masaüstü/kredi verisi (2024).csv") == "kredi_verisi_2024_.csv"
    assert safe_name("/etc/passwd") == "passwd"
    assert safe_name("") == "dosya"
    assert len(safe_name("x" * 300 + ".pdf")) <= 80 and safe_name("x" * 300 + ".pdf").endswith(".pdf")


def test_source_location_accepts_upload_and_refuses_file_scheme() -> None:
    digest = "0" * 64
    from datetime import UTC, datetime

    SourceLocation(url=f"upload://{digest}/a.pdf", sha256=digest, fetched_at=datetime.now(UTC), extraction_method="x")
    with pytest.raises(ValueError):
        SourceLocation(url="file:///C:/secret.pdf", sha256=digest, fetched_at=datetime.now(UTC), extraction_method="x")


# ------------------------------------------------------------------ agent loop


def _plan(kind: str, tool: str) -> PlanAgentAction:
    return PlanAgentAction(
        thought_tr="plan",
        goal_tr="plan",
        plan=AnalysisPlan(
            question_summary_tr="Yüklenen dosya üzerinde çalış",
            deliverables=(DeliverableSpec(id="d1", description_tr="Çıktı", kind=kind),),
            steps=(PlannedStep(id="s1", tool=tool, purpose_tr="Adım", outputs_for=("d1",)),),
        ),
    )


def test_an_uploaded_document_counts_as_the_plan_data_step() -> None:
    plan = _plan("table", "document").plan
    ok, _ = validate_analysis_plan(plan, has_active_table=False, has_documents=False)
    assert not ok
    ok, _ = validate_analysis_plan(plan, has_active_table=False, has_documents=True)
    assert ok


def test_uploaded_xlsx_is_extracted_through_doc1_and_cited_in_the_answer(tmp_path: Path) -> None:
    runtime = make_runtime(tmp_path)
    uploaded = ingest_upload(
        name="bddk.xlsx",
        content=(FIXTURES / "q17_bddk_monthly_stock.xlsx").read_bytes(),
        store=runtime.artifact_store,
        run_id="up",
    )
    actions = [
        _plan("table", "document"),
        ToolAgentAction(
            action="document", thought_tr="Belgeden tabloyu çıkar", goal_tr="Tablo",
            planned_step_id="s1", outputs_for=("d1",),
            arguments={"operation": "extract", "input_ref": "doc1", "target": "aylık stok tablosu", "table_id": "table1"},
        ),
        AnswerAgentAction(thought_tr="tamam", goal_tr="cevap"),
    ]
    result = run_agent(
        "Yüklediğim belgedeki tabloyu çıkar",
        planner=ScriptedPlanner(actions, auto_plan=False),
        runtime=runtime,
        budget=AgentBudget(),
        initial_documents=[uploaded.document],
    )

    assert result.answer.status is ExecutionStatus.OK, result.answer.answer_tr
    assert [obs.action for obs in result.transcript] == ["upload", "plan", "document", "answer"]
    seeded = result.transcript[0]
    assert seeded.document_ref == "doc1" and seeded.summary["kullanici_yukledi"] is True
    assert seeded.summary["dosya_adi"] == "bddk.xlsx"
    assert result.answer.sources == [str(load_web_document(runtime.artifact_store, uploaded.document).source.url)]
    assert any(ref.kind == "table" for ref in result.answer.artifacts)


def test_uploaded_csv_starts_the_run_with_its_table_active(tmp_path: Path) -> None:
    runtime = make_runtime(tmp_path)
    uploaded = ingest_upload(name="kredi.csv", content=CSV_TR, store=runtime.artifact_store, run_id="up")
    assert uploaded.table is not None
    active = ActiveArtifactRef(artifact_id=uploaded.table.artifact_id, version=uploaded.table.version)
    actions = [
        _plan("summary", "sql"),
        ToolAgentAction(
            action="sql", thought_tr="En yüksek kredi", goal_tr="Özet", planned_step_id="s1", outputs_for=("d1",),
            arguments={"inputs": ["t1"], "query": "SELECT period, kredi FROM t1 ORDER BY kredi DESC LIMIT 1"},
        ),
        AnswerAgentAction(thought_tr="tamam", goal_tr="cevap"),
    ]
    result = run_agent(
        "Yüklediğim CSV'de kredi en yüksek hangi ayda?",
        planner=ScriptedPlanner(actions, auto_plan=False),
        runtime=runtime,
        budget=AgentBudget(),
        initial_active_artifact=active,
        initial_documents=[uploaded.document],
    )

    assert result.answer.status is ExecutionStatus.OK, result.answer.answer_tr
    assert "2024-02" in result.answer.answer_tr and "110" in result.answer.answer_tr
    # No model turn was spent fetching or extracting: the run went plan -> sql -> answer.
    assert [obs.action for obs in result.transcript] == ["upload", "plan", "sql", "answer"]


def test_two_uploads_get_doc1_and_doc2_in_order(tmp_path: Path) -> None:
    runtime = make_runtime(tmp_path)
    first = ingest_upload(name="a.xlsx", content=(FIXTURES / "q17_bddk_monthly_stock.xlsx").read_bytes(), store=runtime.artifact_store, run_id="up")
    second = ingest_upload(name="b.pdf", content=(FIXTURES / "q18_kmp_au_official.pdf").read_bytes(), store=runtime.artifact_store, run_id="up")
    actions = [_plan("table", "document"), AnswerAgentAction(thought_tr="t", goal_tr="c")]
    result = run_agent(
        "iki dosya", planner=ScriptedPlanner(actions, auto_plan=False), runtime=runtime,
        budget=AgentBudget(), initial_documents=[first.document, second.document],
    )
    seeded = [obs for obs in result.transcript if obs.action == "upload"]
    assert [obs.document_ref for obs in seeded] == ["doc1", "doc2"]
    assert [obs.summary["dosya_adi"] for obs in seeded] == ["a.xlsx", "b.pdf"]


# ------------------------------------------------ the upload as a named source


def test_question_wording_decides_whether_uploads_are_named() -> None:
    from peanottsmor.agent.loop import question_names_uploads

    assert question_names_uploads("Yüklediğim dosyada kredi en yüksek hangi ayda?")
    assert question_names_uploads("Bu PDF'te Mart hacmi ne kadar?")
    assert question_names_uploads("Excel'deki tabloyu çıkar")
    assert not question_names_uploads("Takipteki krediler en yüksek hangi ayda?")
    assert not question_names_uploads("Tabloyu göster")


def test_an_answer_that_ignores_the_named_upload_is_refused(tmp_path: Path) -> None:
    from peanottsmor.agent.contracts import StopAgentAction
    from tests.support.agent import NPL

    runtime = make_runtime(tmp_path)
    uploaded = ingest_upload(name="kredi.csv", content=CSV_TR, store=runtime.artifact_store, run_id="up")
    active = ActiveArtifactRef(artifact_id=uploaded.table.artifact_id, version=1)
    plan = PlanAgentAction(
        thought_tr="p", goal_tr="p",
        plan=AnalysisPlan(
            question_summary_tr="q",
            deliverables=(DeliverableSpec(id="d1", description_tr="x", kind="summary"),),
            steps=(
                PlannedStep(id="s1", tool="lakehouse", purpose_tr="katalog", outputs_for=()),
                PlannedStep(id="s2", tool="sql", purpose_tr="max", outputs_for=("d1",)),
            ),
        ),
    )
    actions = [
        plan,
        ToolAgentAction(action="lakehouse", thought_tr="x", goal_tr="y", planned_step_id="s1", outputs_for=(),
                        arguments={"series_ids": [NPL], "start_month": "2022-01", "end_month": "2022-12"}),
        ToolAgentAction(action="sql", thought_tr="x", goal_tr="y", planned_step_id="s2", outputs_for=("d1",),
                        arguments={"inputs": ["t2"], "query": "SELECT period, bddk_nonperforming_loans_month_end FROM t2 ORDER BY 2 DESC LIMIT 1"}),
        AnswerAgentAction(thought_tr="t", goal_tr="c"),
        StopAgentAction(thought_tr="dosyada yok", goal_tr="dur", reason_code="no_matching_data"),
    ]
    result = run_agent(
        "Yüklediğim dosyada takipteki krediler en yüksek hangi ayda?",
        planner=ScriptedPlanner(actions, auto_plan=False), runtime=runtime, budget=AgentBudget(),
        initial_active_artifact=active, initial_documents=[uploaded.document],
    )
    refused = next(obs for obs in result.transcript if obs.action == "answer")
    assert refused.status is ExecutionStatus.INVALID
    assert refused.error_code == "requested_source_not_used"
    assert "doc1" in refused.warnings_tr[0]
    # The run ended honestly instead of quoting catalog data as the file's.
    assert result.answer.status is not ExecutionStatus.OK
    assert "775589" not in (result.answer.answer_tr or "")


def test_an_answer_resting_on_the_uploaded_csv_passes(tmp_path: Path) -> None:
    runtime = make_runtime(tmp_path)
    uploaded = ingest_upload(name="kredi.csv", content=CSV_TR, store=runtime.artifact_store, run_id="up")
    active = ActiveArtifactRef(artifact_id=uploaded.table.artifact_id, version=1)
    actions = [
        _plan("summary", "sql"),
        ToolAgentAction(action="sql", thought_tr="x", goal_tr="y", planned_step_id="s1", outputs_for=("d1",),
                        arguments={"inputs": ["t1"], "query": "SELECT period, kredi FROM t1 ORDER BY kredi DESC LIMIT 1"}),
        AnswerAgentAction(thought_tr="t", goal_tr="c"),
    ]
    result = run_agent(
        "Yüklediğim dosyada kredi en yüksek hangi ayda?",
        planner=ScriptedPlanner(actions, auto_plan=False), runtime=runtime, budget=AgentBudget(),
        initial_active_artifact=active, initial_documents=[uploaded.document],
    )
    assert result.answer.status is ExecutionStatus.OK, result.answer.answer_tr
    assert result.answer.sources and result.answer.sources[0].startswith("upload://")


def test_a_question_not_about_the_files_may_use_the_catalog(tmp_path: Path) -> None:
    from tests.support.agent import NPL

    runtime = make_runtime(tmp_path)
    uploaded = ingest_upload(name="kredi.csv", content=CSV_TR, store=runtime.artifact_store, run_id="up")
    actions = [
        ToolAgentAction(action="lakehouse", thought_tr="x", goal_tr="y", planned_step_id="s1", outputs_for=("t",),
                        arguments={"series_ids": [NPL], "start_month": "2022-01", "end_month": "2022-06"}),
    ]
    result = run_agent(
        "Takipteki krediler 2022 ilk yarıda nasıl seyretti?",
        planner=ScriptedPlanner(actions), runtime=runtime, budget=AgentBudget(),
        initial_documents=[uploaded.document],
    )
    assert result.answer.status is ExecutionStatus.OK, result.answer.answer_tr


# ----------------------------------------------------------- answer origin box


def test_answer_origins_and_box_colour() -> None:
    from peanottsmor.ui.answer_origin import answer_box_html, answer_origins, box_origin

    lake = [{"action": "lakehouse", "status": "ok"}]
    upload_url = "upload://" + "0" * 64 + "/a.csv"
    assert answer_origins([], lake) == ("builtin",)
    # A provenance URL cited by an analytics step is not a web origin, and an
    # uploaded file merely present in the session is not an upload origin.
    assert answer_origins(["https://www.bddk.org.tr/x.pdf"], lake + [{"action": "compute", "status": "ok"}]) == ("builtin",)
    assert answer_origins([upload_url], [{"action": "upload", "status": "ok", "sources": [upload_url]}] + lake) == ("builtin",)
    assert answer_origins([], [{"action": "web_url", "status": "ok"}, {"action": "document", "status": "ok"}]) == ("web",)
    assert answer_origins([upload_url], [{"action": "upload", "status": "ok"}, {"action": "sql", "status": "ok"}]) == ("upload",)
    mixed = answer_origins(
        [upload_url],
        lake + [{"action": "web_url", "status": "ok"}, {"action": "document", "status": "ok", "sources": [upload_url]}],
    )
    assert mixed == ("builtin", "web", "upload")
    assert box_origin(mixed) == "upload"

    box = answer_box_html("<b>2024-02</b> & 110", mixed)
    assert "&lt;b&gt;" in box and "&amp;" in box  # text is escaped, never rendered as HTML
    assert box.count("<svg") == 3 and "#ff9f43" in box  # every icon, orange box


def test_a_plain_sql_step_cannot_claim_a_table_deliverable() -> None:
    """Measured live on an uploaded CSV: the right maximum, bound to kind=table,
    could never verify and the run ended as execution_failed."""

    from peanottsmor.agent.plan_validation import validate_plan_step

    plan = _plan("table", "sql").plan
    query = {"inputs": ["t1"], "query": "SELECT donem, kredi FROM t1 ORDER BY kredi DESC LIMIT 1"}
    plain = ToolAgentAction(action="sql", thought_tr="x", goal_tr="y", planned_step_id="s1", outputs_for=("d1",), arguments=query)
    ok, message = validate_plan_step(plain, plan, set(), set())
    assert not ok and "kind=summary" in message and "preserve_current_table=true" in message

    preserving = plain.model_copy(update={"arguments": {**query, "preserve_current_table": True}})
    assert validate_plan_step(preserving, plan, set(), set()) == (True, None)
    summary_plan = _plan("summary", "sql").plan
    assert validate_plan_step(plain, summary_plan, set(), set()) == (True, None)
