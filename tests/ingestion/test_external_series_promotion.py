from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import pytest

from peanottsmor.agent.contracts import (
    AgentBudget,
    AgentResumeState,
    AnalysisPlan,
    DeliverableSpec,
    PlanAgentAction,
    PlannedStep,
    ToolAgentAction,
)
from peanottsmor.agent.loop import run_agent
from peanottsmor.agent.runtime import ToolRuntime
from peanottsmor.catalog import load_catalog
from peanottsmor.catalog.acquired import ACQUIRED_POINTER_RELATIVE, active_acquired_paths
from peanottsmor.catalog.loader import CatalogError
from peanottsmor.catalog.session import SESSIONS_RELATIVE, clear_session, session_scope
from peanottsmor.contracts import ExecutionStatus, MeasureType, UserDecision
from peanottsmor.evidence import ArtifactStore
from peanottsmor.lakehouse import (
    bind_series,
    build_schema_snapshot,
    build_series_table,
    issue_schema_capability,
    promote_external_monthly_series,
)
from peanottsmor.lakehouse.datasets import load_datasets
from peanottsmor.tools import IngestSeriesRequest, run_ingest_series
from peanottsmor.web.fetch import FetchedResource, SafeFetcher, TransportResponse
from peanottsmor.web.monthly_series import (
    MonthlySeriesExtractionRequest,
    MonthlySeriesFetch,
    extract_monthly_series,
)
from peanottsmor.web.parsers import parse_csv
from peanottsmor.web.search import UnavailableSearchBackend

from tests.support.agent import ScriptedPlanner

SESSION_ID = "s_fixture_session"
SESSION_POINTER = SESSIONS_RELATIVE / SESSION_ID / "catalog" / "current.json"


@pytest.fixture
def session(tmp_path: Path):
    """External data may only land in an active session (Goal.md §3)."""

    with session_scope(tmp_path, SESSION_ID) as scope:
        yield scope


def _base_repo(root: Path) -> None:
    (root / "config" / "catalog").mkdir(parents=True)
    (root / "config" / "catalog" / "sources.json").write_text(
        json.dumps(
            {
                "schema_version": "1.0",
                "sources": [
                    {
                        "source_id": "web",
                        "labels": [],
                        "name_tr": "Onaylı dış kaynak",
                        "domain": "core",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    (root / "data" / "catalog").mkdir(parents=True)
    (root / "data" / "handoff" / "day1").mkdir(parents=True)
    (root / "data" / "catalog" / "registries.json").write_text(
        json.dumps(
            {
                "schema_version": "1.0",
                "registries": [
                    {
                        "label": "base",
                        "path": "data/handoff/day1/series_registry.csv",
                        "default_trust": "verified",
                        "required": True,
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    (root / "data" / "handoff" / "day1" / "series_registry.csv").write_text(
        "series_id,source,official_series_code,series_name,target_frequency,unit,"
        "stock_or_flow,aggregation_rule,status,start_date,end_date,trust,source_url,notes\n"
        "web.base.series,web,base,Base Series,monthly,birim,index,as_is,ready,"
        "2024-01,2024-02,verified,https://fixture.test/base,\n",
        encoding="utf-8",
    )
    (root / "data" / "catalog" / "series_aliases.csv").write_text(
        "series_id,alias\nweb.base.series,base series\n", encoding="utf-8"
    )
    (root / "data" / "base.csv").write_text(
        "period_end,value\n2024-01-31,1\n2024-02-29,2\n", encoding="utf-8"
    )
    (root / "data" / "catalog" / "datasets.csv").write_text(
        "dataset_id,relative_path,kind,period_encoding,period_columns,period_grain,"
        "entity_column,aggregate_entities\n"
        "base,data/base.csv,series,iso_date,period_end,monthly,,\n",
        encoding="utf-8",
    )
    (root / "data" / "catalog" / "series_bindings.csv").write_text(
        "series_id,dataset_id,column,recompute_dataset_id,recompute_column,notes\n"
        "web.base.series,base,value,,,\n",
        encoding="utf-8",
    )
    load_datasets.cache_clear()


def _fetch(
    *,
    url: str = "https://fixture.test/housing.csv",
    name: str = "Konut Kredisi Stoku",
    values: tuple[float, float] = (10.0, 12.0),
) -> MonthlySeriesFetch:
    content = (
        f"Donem,Deger\n2024-01,{values[0]}\n2024-02,{values[1]}\n"
    ).encode("utf-8")
    digest = hashlib.sha256(content).hexdigest()
    parsed = parse_csv(content)
    request = MonthlySeriesExtractionRequest(
        url=url,
        series_name=name,
        period_label="Dönem",
        value_label="Değer",
        unit="Milyon TL",
        measure_type=MeasureType.STOCK,
    )
    series = extract_monthly_series(
        parsed,
        request,
        source_url=url,
        source_sha256=digest,
        media_type="text/csv",
        extraction_method="csv_cells",
    )
    fetched = FetchedResource(
        requested_url=url,
        final_url=url,
        media_type="text/csv",
        content=content,
        sha256=digest,
        fetched_at=datetime(2026, 9, 21, tzinfo=UTC),
        redirect_chain=(),
    )
    return MonthlySeriesFetch(fetched=fetched, parsed=parsed, series=series)


@dataclass
class _SeriesTransport:
    body: bytes
    calls: int = 0

    def get(self, url: str, **kwargs: object) -> TransportResponse:
        del url, kwargs
        self.calls += 1
        return TransportResponse(
            status=200,
            headers={"content-type": "text/csv"},
            body=self.body,
        )


def _ingest_request(url: str) -> IngestSeriesRequest:
    return IngestSeriesRequest(
        url=url,
        series_name="Konut Kredisi Stoku",
        period_label="Dönem",
        value_label="Değer",
        unit="Milyon TL",
        measure_type=MeasureType.STOCK,
        expected_content_hint="text",
    )


def test_public_ingest_waits_for_control_plane_approval_before_fetch(
    tmp_path: Path, session
) -> None:
    _base_repo(tmp_path)
    url = "https://fixture.test/series.csv?token=TOPSECRET"
    transport = _SeriesTransport(b"Donem,Deger\n2024-01,10\n2024-02,12\n")
    call = run_ingest_series(
        _ingest_request(url),
        repo_root=tmp_path,
        fetcher=SafeFetcher(
            transport=transport,
            test_allowed_urls=frozenset({url}),
        ),
    )

    assert call.result.status is ExecutionStatus.WAITING
    assert call.result.error_code == "approval_required"
    assert call.approval_request is not None
    assert call.approval_request.impact_details["writes_catalog"] is False
    assert call.approval_request.impact_details["writes_session"] is True
    assert "geçici alanına" in call.approval_request.summary_tr
    assert "kalıcı" not in call.approval_request.summary_tr
    assert transport.calls == 0
    assert not (tmp_path / ACQUIRED_POINTER_RELATIVE).exists()
    assert "TOPSECRET" not in call.result.model_dump_json()
    assert "TOPSECRET" not in call.approval_request.model_dump_json()
    assert "approved" not in IngestSeriesRequest.model_json_schema()["properties"]


def test_public_ingest_runs_fetch_to_session_catalog_after_approval(
    tmp_path: Path, session
) -> None:
    _base_repo(tmp_path)
    url = "https://fixture.test/series.csv?token=TOPSECRET"
    transport = _SeriesTransport(b"Donem,Deger\n2024-01,10\n2024-02,12\n")
    call = run_ingest_series(
        _ingest_request(url),
        repo_root=tmp_path,
        fetcher=SafeFetcher(
            transport=transport,
            test_allowed_urls=frozenset({url}),
        ),
        approved=True,
    )

    assert call.result.status is ExecutionStatus.OK
    assert call.promotion is not None
    assert call.result.summary["series_id"] == call.promotion.series_id
    assert call.result.summary["row_count"] == 2
    assert transport.calls == 1
    assert call.promotion.series_id in {item.series_id for item in load_catalog(tmp_path)}
    # The core lakehouse is untouched: no core acquired bundle, no core Bronze.
    assert not (tmp_path / ACQUIRED_POINTER_RELATIVE).exists()
    assert not (tmp_path / "data" / "raw").exists()
    assert call.promotion.bronze.raw_path.is_relative_to(session.root)
    assert "TOPSECRET" not in call.result.model_dump_json()
    assert "TOPSECRET" not in call.promotion.bronze.manifest_path.read_text(encoding="utf-8")


def test_public_ingest_keeps_schema_mismatch_out_of_catalog(tmp_path: Path, session) -> None:
    _base_repo(tmp_path)
    url = "https://fixture.test/series.csv"
    transport = _SeriesTransport(b"Tarih,Tutar\n2024-01,10\n2024-02,12\n")
    call = run_ingest_series(
        _ingest_request(url),
        repo_root=tmp_path,
        fetcher=SafeFetcher(
            transport=transport,
            test_allowed_urls=frozenset({url}),
        ),
        approved=True,
    )

    assert call.result.status is ExecutionStatus.INCONCLUSIVE
    assert call.result.error_code == "extraction_schema_mismatch"
    assert call.fetched is None
    assert call.promotion is None
    assert transport.calls == 1
    assert not (tmp_path / ACQUIRED_POINTER_RELATIVE).exists()
    assert not (tmp_path / SESSION_POINTER).exists()


def _agent_ingestion_actions(url: str) -> list[object]:
    series_id = "web.fixture_test.konut_kredisi_stoku"
    column = "web_fixture_test_konut_kredisi_stoku"
    plan = AnalysisPlan(
        question_summary_tr="URL'deki aylık seriyi kaydet ve aylık farkını hesapla",
        deliverables=(
            DeliverableSpec(
                id="kayit",
                description_tr="Katalog kaydı",
                kind="evidence",
            ),
            DeliverableSpec(
                id="tablo",
                description_tr="Aylık seri tablosu",
                kind="table",
            ),
            DeliverableSpec(
                id="fark",
                description_tr="Aylık fark",
                kind="table",
            ),
        ),
        steps=(
            PlannedStep(
                id="edin",
                tool="ingest_series",
                purpose_tr="Seriyi lakehouse'a kaydet",
                outputs_for=("kayit",),
            ),
            PlannedStep(
                id="oku",
                tool="lakehouse",
                purpose_tr="Yeni seriyi tabloya getir",
                outputs_for=("tablo",),
            ),
            PlannedStep(
                id="hesapla",
                tool="compute",
                purpose_tr="Aylık farkı hesapla",
                outputs_for=("fark",),
            ),
        ),
    )
    return [
        PlanAgentAction(thought_tr="Önce edinip sonra hesaplayacağım", goal_tr="Plan", plan=plan),
        ToolAgentAction(
            action="ingest_series",
            thought_tr="Kullanıcının verdiği kaynağı kaydediyorum",
            goal_tr="Kalite kapısından geçmiş katalog serisi",
            planned_step_id="edin",
            outputs_for=("kayit",),
            arguments=_ingest_request(url).model_dump(mode="json"),
        ),
        ToolAgentAction(
            action="lakehouse",
            thought_tr="Yeni kaydı aynı çalıştırmada okuyorum",
            goal_tr="İki aylık tablo",
            planned_step_id="oku",
            outputs_for=("tablo",),
            arguments={
                "series_ids": [series_id],
                "start_month": "2024-01",
                "end_month": "2024-02",
            },
        ),
        ToolAgentAction(
            action="compute",
            thought_tr="Serinin aylık farkını hesaplıyorum",
            goal_tr="Doğrulanmış fark sütunu",
            planned_step_id="hesapla",
            outputs_for=("fark",),
            arguments={"operation": "delta", "column": column},
        ),
    ]


def _agent_runtime(tmp_path: Path, transport: _SeriesTransport, url: str) -> ToolRuntime:
    return ToolRuntime(
        repo_root=tmp_path,
        artifact_store=ArtifactStore(
            tmp_path,
            artifact_root=tmp_path / "artifacts",
            temp_root=tmp_path / "artifact-tmp",
        ),
        catalog=load_catalog(tmp_path),
        fetcher=SafeFetcher(
            transport=transport,
            test_allowed_urls=frozenset({url}),
        ),
        search_backend=UnavailableSearchBackend(),
        ocr_engine=None,
        candidate_store=None,
    )


def test_agent_parks_then_resumes_same_step_and_reads_new_catalog(
    tmp_path: Path, session
) -> None:
    _base_repo(tmp_path)
    url = "https://fixture.test/series.csv"
    transport = _SeriesTransport(b"Donem,Deger\n2024-01,10\n2024-02,12\n")
    planner = ScriptedPlanner(_agent_ingestion_actions(url), auto_plan=False)
    runtime = _agent_runtime(tmp_path, transport, url)

    waiting = run_agent(
        "Bu URL'deki konut kredisi serisini al ve aylık farkını hesapla",
        planner=planner,
        runtime=runtime,
        budget=AgentBudget(),
        run_id="agent_ingest_resume",
    )
    assert waiting.answer.status is ExecutionStatus.WAITING
    assert waiting.pending_approval is not None
    assert waiting.resume_state is not None
    assert transport.calls == 0
    assert waiting.resume_state.budget.tool_calls == 0

    restored = AgentResumeState.model_validate(
        waiting.resume_state.model_dump(mode="json")
    )
    completed = run_agent(
        "resume sırasında bu metin kullanılmamalı",
        planner=planner,
        runtime=runtime,
        resume=restored,
        approval_decision=UserDecision.APPROVE,
    )
    assert completed.answer.status is ExecutionStatus.OK, completed.answer.answer_tr
    assert completed.answer.run_id == "agent_ingest_resume"
    assert transport.calls == 1
    assert [item.action for item in completed.transcript] == [
        "plan",
        "ingest_series",
        "ingest_series",
        "lakehouse",
        "compute",
        "answer",
    ]
    assert completed.transcript[2].status is ExecutionStatus.OK
    assert completed.transcript[3].status is ExecutionStatus.OK
    assert not (tmp_path / ACQUIRED_POINTER_RELATIVE).exists()


def test_resume_preserves_table_refs_from_before_ingestion_approval(
    tmp_path: Path, session
) -> None:
    _base_repo(tmp_path)
    base_sha = hashlib.sha256((tmp_path / "data" / "base.csv").read_bytes()).hexdigest()
    (tmp_path / "data" / "CHECKSUMS.sha256").write_text(
        f"{base_sha}  data/base.csv\n", encoding="utf-8"
    )
    url = "https://fixture.test/series.csv"
    transport = _SeriesTransport(b"Donem,Deger\n2024-01,10\n2024-02,12\n")
    actions = [
        ToolAgentAction(
            action="lakehouse",
            thought_tr="Mevcut seriyi okuyorum",
            goal_tr="Önceki tablo",
            planned_step_id="read_base",
            outputs_for=("base_table",),
            arguments={
                "series_ids": ["web.base.series"],
                "start_month": "2024-01",
                "end_month": "2024-02",
            },
        ),
        ToolAgentAction(
            action="ingest_series",
            thought_tr="Yeni seriyi kaydediyorum",
            goal_tr="Yeni katalog kaydı",
            planned_step_id="ingest",
            outputs_for=("catalog",),
            arguments=_ingest_request(url).model_dump(mode="json"),
        ),
        ToolAgentAction(
            action="sql",
            thought_tr="Onay öncesi tabloyu sayıyorum",
            goal_tr="İki satırın sayımı",
            planned_step_id="count_base",
            outputs_for=("base_count",),
            arguments={"inputs": ["t1"], "query": "SELECT COUNT(*) AS n FROM t1"},
        ),
    ]
    planner = ScriptedPlanner(actions)
    runtime = _agent_runtime(tmp_path, transport, url)
    waiting = run_agent(
        "Mevcut seriyi oku, bu URL'deki seriyi kaydet, önceki tabloyu say",
        planner=planner,
        runtime=runtime,
        run_id="agent_ingest_prior_table",
    )
    assert waiting.answer.status is ExecutionStatus.WAITING
    assert waiting.resume_state is not None
    assert waiting.transcript[1].table_ref == "t1", (
        waiting.transcript[1].status,
        waiting.transcript[1].error_code,
        waiting.transcript[1].summary,
    )

    restored = AgentResumeState.model_validate(waiting.resume_state.model_dump(mode="json"))
    assert restored.closed_step_ids == ("read_base",)
    assert restored.table_refs["t1"].artifact_id == waiting.transcript[1].artifact_ids[0]
    assert restored.next_table_ref_n == 2
    completed = run_agent(
        "ignored",
        planner=planner,
        runtime=runtime,
        resume=restored,
        approval_decision=UserDecision.APPROVE,
    )
    sql_observations = [item for item in completed.transcript if item.action == "sql"]
    assert len(sql_observations) == 1
    assert sql_observations[0].status is ExecutionStatus.OK, sql_observations[0].error_code
    assert "read_base" in planner.calls[-1]["closed_step_ids"]


def test_agent_rejection_stops_without_fetch_or_catalog_write(tmp_path: Path, session) -> None:
    _base_repo(tmp_path)
    url = "https://fixture.test/series.csv"
    transport = _SeriesTransport(b"Donem,Deger\n2024-01,10\n2024-02,12\n")
    planner = ScriptedPlanner(_agent_ingestion_actions(url), auto_plan=False)
    runtime = _agent_runtime(tmp_path, transport, url)
    waiting = run_agent(
        "Bu URL'deki seriyi al",
        planner=planner,
        runtime=runtime,
        run_id="agent_ingest_reject",
    )

    rejected = run_agent(
        "ignored",
        planner=planner,
        runtime=runtime,
        resume=waiting.resume_state,
        approval_decision=UserDecision.REJECT,
    )
    assert rejected.answer.status is ExecutionStatus.INCONCLUSIVE
    assert rejected.answer.error_code == "user_declined"
    assert transport.calls == 0
    assert not (tmp_path / ACQUIRED_POINTER_RELATIVE).exists()
    assert not (tmp_path / SESSION_POINTER).exists()


def test_promotion_publishes_medallion_and_atomically_readable_catalog(
    tmp_path: Path, session
) -> None:
    _base_repo(tmp_path)
    result = promote_external_monthly_series(tmp_path, _fetch())

    assert result.bronze.raw_path.read_bytes().startswith(b"Donem,Deger")
    assert (result.silver.directory / "quality.json").is_file()
    assert (result.silver.directory / "CHECKSUMS.sha256").is_file()
    assert result.silver.directory.is_relative_to(session.root)
    assert (tmp_path / SESSION_POINTER).is_file()
    assert not (tmp_path / ACQUIRED_POINTER_RELATIVE).exists()
    assert active_acquired_paths(tmp_path) == {}
    assert len(active_acquired_paths(tmp_path, session.catalog_relative)) == 4

    catalog = load_catalog(tmp_path)
    registered = next(item for item in catalog if item.series_id == result.series_id)
    assert registered.trust.value == "inferred"
    bound = bind_series((result.series_id,), catalog=catalog, repo_root=tmp_path)
    assert bound[0].source_column == "value"
    table = build_series_table(
        (result.series_id,),
        catalog=catalog,
        repo_root=tmp_path,
        start_period="2024-01",
        end_period="2024-02",
    )
    assert [row[bound[0].name] for row in table.rows] == [10.0, 12.0]
    snapshot = build_schema_snapshot(
        tmp_path,
        result.dataset_id,
        catalog_revision=result.series_meta.catalog_revision,
    )
    assert snapshot.quality_status == "pass"
    assert issue_schema_capability(snapshot).dataset_id == result.dataset_id

    repeated = promote_external_monthly_series(tmp_path, _fetch())
    assert repeated.series_id == result.series_id
    assert repeated.silver.observations_sha256 == result.silver.observations_sha256


def test_same_series_with_different_snapshot_is_not_silently_repointed(
    tmp_path: Path, session
) -> None:
    _base_repo(tmp_path)
    first = promote_external_monthly_series(tmp_path, _fetch())
    pointer_before = (tmp_path / SESSION_POINTER).read_bytes()

    with pytest.raises(CatalogError):
        promote_external_monthly_series(tmp_path, _fetch(values=(20.0, 22.0)))

    assert (tmp_path / SESSION_POINTER).read_bytes() == pointer_before
    catalog = load_catalog(tmp_path)
    table = build_series_table(
        (first.series_id,),
        catalog=catalog,
        repo_root=tmp_path,
        start_period="2024-01",
        end_period="2024-02",
    )
    assert [row[next(iter(row.keys() - {"period"}))] for row in table.rows] == [10.0, 12.0]


def test_pointer_publication_failure_keeps_previous_bundle_visible(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, session
) -> None:
    _base_repo(tmp_path)
    first = promote_external_monthly_series(tmp_path, _fetch())
    pointer_before = (tmp_path / SESSION_POINTER).read_bytes()

    from peanottsmor.catalog import registration

    def fail_replace(_source: Path, _target: Path) -> None:
        raise OSError("injected pointer failure")

    monkeypatch.setattr(registration, "_replace_pointer", fail_replace)
    with pytest.raises(OSError, match="injected pointer failure"):
        promote_external_monthly_series(
            tmp_path,
            _fetch(
                url="https://fixture.test/second.csv",
                name="İkinci Seri",
                values=(30.0, 31.0),
            ),
        )

    assert (tmp_path / SESSION_POINTER).read_bytes() == pointer_before
    ids = {item.series_id for item in load_catalog(tmp_path)}
    assert first.series_id in ids
    assert "web.fixture_test.ikinci_seri" not in ids


def test_promotion_without_a_session_refuses_and_writes_nothing(tmp_path: Path) -> None:
    _base_repo(tmp_path)
    from peanottsmor.lakehouse import LakehouseError

    with pytest.raises(LakehouseError) as excinfo:
        promote_external_monthly_series(tmp_path, _fetch())
    assert excinfo.value.error_code == "session_required"
    assert not (tmp_path / "data" / "raw").exists()
    assert not (tmp_path / ACQUIRED_POINTER_RELATIVE).exists()


def test_a_session_series_is_invisible_outside_its_session_and_gone_after_clear(
    tmp_path: Path,
) -> None:
    _base_repo(tmp_path)
    with session_scope(tmp_path, SESSION_ID):
        result = promote_external_monthly_series(tmp_path, _fetch())
        assert result.series_id in {item.series_id for item in load_catalog(tmp_path)}

    # Outside the session, and inside another one, only the core is visible.
    assert result.series_id not in {item.series_id for item in load_catalog(tmp_path)}
    with session_scope(tmp_path, "s_other_session"):
        assert result.series_id not in {item.series_id for item in load_catalog(tmp_path)}

    assert clear_session(tmp_path, SESSION_ID) is True
    assert not (tmp_path / SESSIONS_RELATIVE / SESSION_ID).exists()
    with session_scope(tmp_path, SESSION_ID):
        assert result.series_id not in {item.series_id for item in load_catalog(tmp_path)}


def _daily_fetch(frequency: str = "daily") -> MonthlySeriesFetch:
    url = "https://fixture.test/bist.csv"
    content = "Tarih,Kapanis\n02.01.2024,7700\n03.01.2024,7750\n04.01.2024,7800\n".encode("utf-8")
    digest = hashlib.sha256(content).hexdigest()
    parsed = parse_csv(content)
    request = MonthlySeriesExtractionRequest(
        url=url,
        series_name="BIST 100 Kapanış",
        period_label="Tarih",
        value_label="Kapanış",
        unit="endeks",
        measure_type=MeasureType.INDEX,
        frequency=frequency,
    )
    series = extract_monthly_series(
        parsed, request, source_url=url, source_sha256=digest,
        media_type="text/csv", extraction_method="csv_cells",
    )
    fetched = FetchedResource(
        requested_url=url, final_url=url, media_type="text/csv", content=content,
        sha256=digest, fetched_at=datetime(2026, 9, 21, tzinfo=UTC), redirect_chain=(),
    )
    return MonthlySeriesFetch(fetched=fetched, parsed=parsed, series=series)


def test_a_daily_series_keeps_its_dates_and_native_frequency(tmp_path: Path, session) -> None:
    _base_repo(tmp_path)
    fetch = _daily_fetch()
    assert [item.period for item in fetch.series.observations] == [
        "2024-01-02", "2024-01-03", "2024-01-04",
    ]

    result = promote_external_monthly_series(tmp_path, fetch)

    assert result.series_meta.frequency.value == "daily"
    assert result.series_meta.aggregation_rule == "mean"


def test_a_slashed_date_is_never_guessed() -> None:
    from peanottsmor.web.errors import WebError

    content = b"Tarih,Kapanis\n01/02/2024,1\n01/03/2024,2\n"
    request = MonthlySeriesExtractionRequest(
        url="https://fixture.test/x.csv", series_name="Belirsiz tarih", period_label="Tarih",
        value_label="Kapanış", unit="endeks", measure_type=MeasureType.INDEX, frequency="daily",
    )
    with pytest.raises(WebError):
        extract_monthly_series(
            parse_csv(content), request, source_url="https://fixture.test/x.csv",
            source_sha256="0" * 64, media_type="text/csv", extraction_method="csv_cells",
        )


def test_a_daily_request_needs_one_date_column() -> None:
    with pytest.raises(ValueError):
        MonthlySeriesExtractionRequest(
            url="https://fixture.test/x.csv", series_name="Seri", period_label="Yıl|Ay",
            value_label="Değer", unit="birim", measure_type=MeasureType.STOCK, frequency="daily",
        )
