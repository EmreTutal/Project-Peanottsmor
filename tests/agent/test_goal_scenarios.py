"""Core Goal_Uygulama_Plani.md acceptance scenarios (bölüm 7), covered with the
real tool chain -- `run_agent` over the actual executor, lakehouse reads,
compute operators, and artifact store, never a stubbed verifier.

This file keeps the cross-boundary acceptance paths together; focused SQL,
web-security, parser, OCR, and UI regressions remain beside their respective
boundaries. Every scenario here still reaches real production handlers and an
artifact store rather than a pre-computed answer.

Runtime decisions in `agent/` never read this file, its fixtures, or any
question text; any evaluation JSON this file's runs are compared against
lives under `runtime/evaluations/`, never inside the plan validation or
completion logic itself.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from peanottsmor.agent.contracts import (
    AgentBudget,
    AnswerAgentAction,
    AnalysisPlan,
    DeliverableSpec,
    ExecutionStatus,
    PlannedStep,
    RevisePlanAgentAction,
    ToolAgentAction,
)
from peanottsmor.agent.loop import run_agent
from peanottsmor.contracts import ActiveArtifactRef
from peanottsmor.web.fetch import SafeFetcher, TransportResponse

from tests.support.agent import (
    NPL,
    NPL_COL,
    TOTAL_CREDIT,
    TOTAL_CREDIT_COL,
    ScriptedPlanner,
    make_runtime,
    synthesize_plan_for_actions,
)

FIXTURES_DIR = Path(__file__).resolve().parents[1] / "fixtures" / "agentic"


def test_g02_g04_fixture_matches_the_documented_oracle() -> None:
    """The fixture this file's future SQL/compute scenarios (P02) will read
    is exactly the table `Goal_Uygulama_Plani.md` bölüm 7 fixes as the
    numeric oracle -- not derived, so it can be compared against, not
    trusted as self-consistent."""

    payload = json.loads((FIXTURES_DIR / "g02_g04_credit_rate_cpi.json").read_text())
    rows = payload["rows"]
    periods = [r["period"] for r in rows]
    assert periods == ["2021-01", "2021-02", "2021-03", "2021-04", "2021-05", "2021-06"]

    rate_diffs = [None if i == 0 else rows[i]["rate"] - rows[i - 1]["rate"] for i in range(len(rows))]
    credit_diffs = [None if i == 0 else rows[i]["credit"] - rows[i - 1]["credit"] for i in range(len(rows))]
    assert rate_diffs == payload["expected"]["rate_diffs"]
    assert credit_diffs == payload["expected"]["credit_diffs"]

    rate_down = sum(1 for d in rate_diffs if d is not None and d < 0)
    credit_not_up = sum(
        1 for dr, dc in zip(rate_diffs, credit_diffs) if dr is not None and dr < 0 and dc is not None and dc <= 0
    )
    assert rate_down == payload["expected"]["rate_down_period_count"]
    assert credit_not_up == payload["expected"]["rate_down_credit_not_up_period_count"]


def test_g01_pure_table_fetch_answers_ok_without_unnecessary_compute(tmp_path: Path) -> None:
    """G01: salt tablo fetch -> kapsam -> answer; gereksiz compute yok.

    A plan whose only deliverable is a fetched table must reach `OK` from
    the real lakehouse tool alone -- no compute/analysis step is required to
    manufacture a claim (Goal_Uygulama_Plani.md P01 item 4)."""

    runtime = make_runtime(tmp_path)
    actions = [
        ToolAgentAction(
            action="lakehouse",
            thought_tr="Kredi tablosunu getiriyorum",
            goal_tr="Ham tablo",
            planned_step_id="step_lakehouse",
            outputs_for=("ham_tablo",),
            arguments={
                "series_ids": [NPL, TOTAL_CREDIT],
                "start_month": "2021-01",
                "end_month": "2021-06",
            },
        ),
    ]
    result = run_agent(
        "kredi ve tahsili gecikmiş alacak tablosunu getir",
        planner=ScriptedPlanner(actions),
        runtime=runtime,
        budget=AgentBudget(),
    )

    assert result.answer.status is ExecutionStatus.OK
    assert result.answer.error_code is None
    # No compute/analysis step ran; the only tool action was the fetch itself.
    tool_actions = [o for o in result.transcript if o.action not in ("plan", "answer")]
    assert [o.action for o in tool_actions] == ["lakehouse"]
    table_refs = [a for a in result.answer.artifacts if a.kind == "table"]
    assert len(table_refs) == 1


def test_g09_early_answer_with_missing_required_deliverable_is_not_accepted(tmp_path: Path) -> None:
    """G09: eksik zorunlu teslimle erken answer kabul edilmez.

    A model that calls `answer` before a required deliverable's own step has
    run does not end the run there -- the premature `answer` is refused with
    the missing deliverable named, and the run only reaches `OK` once that
    step actually executes."""

    runtime = make_runtime(tmp_path)
    actions = [
        ToolAgentAction(
            action="lakehouse",
            thought_tr="Tabloyu getiriyorum",
            goal_tr="Ham tablo",
            planned_step_id="step_lakehouse",
            outputs_for=("ham_tablo",),
            arguments={"series_ids": [NPL, TOTAL_CREDIT], "start_month": "2021-01", "end_month": "2021-12"},
        ),
        # Premature: the ratio deliverable's own step has not run yet.
        AnswerAgentAction(thought_tr="Bitti sanıyorum", goal_tr="Cevapla"),
        ToolAgentAction(
            action="compute",
            thought_tr="Oranı hesaplıyorum",
            goal_tr="Oran kolonu",
            planned_step_id="step_compute",
            outputs_for=("oran_kolonu",),
            arguments={"operation": "ratio", "column": NPL_COL, "other_column": TOTAL_CREDIT_COL},
        ),
    ]
    result = run_agent(
        "npl oranı nedir", planner=ScriptedPlanner(actions), runtime=runtime, budget=AgentBudget()
    )

    premature = next(
        o for o in result.transcript if o.action == "answer" and o.status is ExecutionStatus.INVALID
    )
    assert premature.error_code == "deliverable_not_verified"
    assert "oran_kolonu" in premature.warnings_tr[0]
    assert result.answer.status is ExecutionStatus.OK
    assert any(o.action == "compute" and o.status is ExecutionStatus.OK for o in result.transcript)


def test_g10_revision_cannot_delete_a_required_deliverable_to_fake_success(tmp_path: Path) -> None:
    """G10 (teslim silme başarı olmaz): a `revise_plan` that simply drops the
    still-unverified required `oran_kolonu` deliverable -- rather than
    running its step or reporting why it can't -- must be refused, not
    quietly accepted as a way to reach `answer` early."""

    runtime = make_runtime(tmp_path)
    lakehouse_step = ToolAgentAction(
        action="lakehouse",
        thought_tr="Tabloyu getiriyorum",
        goal_tr="Ham tablo",
        planned_step_id="step_lakehouse",
        outputs_for=("ham_tablo",),
        arguments={"series_ids": [NPL, TOTAL_CREDIT], "start_month": "2021-01", "end_month": "2021-06"},
    )
    compute_step = ToolAgentAction(
        action="compute",
        thought_tr="Oranı hesaplıyorum",
        goal_tr="Oran kolonu",
        planned_step_id="step_compute",
        outputs_for=("oran_kolonu",),
        arguments={"operation": "ratio", "column": NPL_COL, "other_column": TOTAL_CREDIT_COL},
    )
    original_plan = synthesize_plan_for_actions([lakehouse_step, compute_step]).plan
    assert any(d.required for d in original_plan.deliverables if d.id != "ham_tablo")

    shrunk_plan = original_plan.model_copy(
        update={
            "version": 2,
            "deliverables": tuple(d for d in original_plan.deliverables if d.id == "ham_tablo"),
            "steps": tuple(s for s in original_plan.steps if "oran_kolonu" not in s.outputs_for),
        }
    )

    class DropsRequiredDeliverablePlanner:
        def __init__(self) -> None:
            self.calls = 0

        def plan(self, **kwargs: object):
            self.calls += 1
            if self.calls == 1:
                from peanottsmor.agent.contracts import PlanAgentAction

                return PlanAgentAction(thought_tr="t", goal_tr="g", plan=original_plan)
            if self.calls == 2:
                return lakehouse_step
            return RevisePlanAgentAction(
                thought_tr="Zor teslimi kaldırıyorum",
                goal_tr="Plan revizyonu",
                reason_code="data_limitation",
                plan=shrunk_plan,
            )

    result = run_agent(
        "npl oranı nedir", planner=DropsRequiredDeliverablePlanner(), runtime=runtime, budget=AgentBudget()
    )
    rejected_revision = next(
        o for o in result.transcript if o.action == "revise_plan" and o.status is ExecutionStatus.INVALID
    )
    assert rejected_revision.error_code == "plan_invalid"
    assert "silemez" in rejected_revision.warnings_tr[0]
    assert result.answer.status is not ExecutionStatus.OK


def test_g15_g20_correlation_and_presentation_use_the_same_published_table(tmp_path: Path) -> None:
    """G15/G20: analysis and presentation consume the observed table ref,
    never model-supplied values; CSV, chart, and report share that version."""

    runtime = make_runtime(tmp_path)

    class _Planner:
        def __init__(self) -> None:
            self.turn = 0

        def plan(self, **kwargs: object):
            self.turn += 1
            if self.turn == 1:
                from peanottsmor.agent.contracts import PlanAgentAction

                return PlanAgentAction(
                    thought_tr="Tablo, ilişki ve grafik için plan kuruyorum",
                    goal_tr="Plan",
                    plan=AnalysisPlan(
                        question_summary_tr="Kredi serileri arasındaki ilişkiyi ve grafiği göster",
                        deliverables=(
                            DeliverableSpec(id="tablo", description_tr="Çalışma tablosu", kind="table"),
                            DeliverableSpec(id="iliski", description_tr="Korelasyon", kind="analysis"),
                            DeliverableSpec(id="grafik", description_tr="Grafik", kind="chart"),
                            DeliverableSpec(id="rapor", description_tr="Rapor", kind="report"),
                        ),
                        steps=(
                            PlannedStep(id="s1", tool="lakehouse", purpose_tr="Tabloyu getir", outputs_for=("tablo",)),
                            PlannedStep(id="s2", tool="correlation", purpose_tr="Korelasyonu hesapla", outputs_for=("iliski",)),
                            PlannedStep(id="s3", tool="visualize", purpose_tr="Grafik ve rapor", outputs_for=("grafik", "rapor")),
                        ),
                    ),
                )
            if self.turn == 2:
                return ToolAgentAction(
                    action="lakehouse",
                    thought_tr="Kayıtlı iki seriyi getiriyorum",
                    goal_tr="Çalışma tablosu",
                    planned_step_id="s1",
                    outputs_for=("tablo",),
                    arguments={
                        "series_ids": [NPL, TOTAL_CREDIT],
                        "start_month": "2021-01",
                        "end_month": "2021-12",
                    },
                )
            if self.turn == 3:
                return ToolAgentAction(
                    action="correlation",
                    thought_tr="Aynı tablo sürümündeki iki sütunu eşliyorum",
                    goal_tr="Korelasyon",
                    planned_step_id="s2",
                    outputs_for=("iliski",),
                    arguments={
                        "input_ref": "t1",
                        "x": NPL_COL,
                        "y": TOTAL_CREDIT_COL,
                        "method": "spearman",
                    },
                )
            if self.turn == 4:
                return ToolAgentAction(
                    action="visualize",
                    thought_tr="Aynı tablo sürümünden grafiği hazırlıyorum",
                    goal_tr="Grafik ve rapor",
                    planned_step_id="s3",
                    outputs_for=("grafik", "rapor"),
                    arguments={
                        "input_ref": "t1",
                        "kind": "line",
                        "x": "period",
                        "y": TOTAL_CREDIT_COL,
                    },
                )
            return AnswerAgentAction(thought_tr="Teslimler tamamlandı", goal_tr="Cevap")

    result = run_agent(
        "iki kredi serisi arasındaki ilişkiyi grafik ve raporla göster",
        planner=_Planner(),
        runtime=runtime,
        budget=AgentBudget(),
    )

    assert result.answer.status is ExecutionStatus.OK
    artifacts = {
        artifact.kind: artifact
        for artifact in result.answer.artifacts
        if artifact.media_type != "application/vnd.vegalite.v5+json"
    }
    assert {"table", "chart", "report"} <= set(artifacts)
    # The same chart is also published as an interactive Vega-Lite spec.
    assert any(
        artifact.media_type == "application/vnd.vegalite.v5+json"
        for artifact in result.answer.artifacts
    )
    table_ref = artifacts["table"]
    assert artifacts["chart"].parent == ActiveArtifactRef(
        artifact_id=table_ref.artifact_id, version=table_ref.version
    )
    assert artifacts["report"].parent == artifacts["chart"].parent
    table_path = runtime.artifact_store.root / table_ref.artifact_id / f"v{table_ref.version:04d}" / "table.csv"
    chart_path = runtime.artifact_store.root / artifacts["chart"].artifact_id / f"v{artifacts['chart'].version:04d}" / "chart.svg"
    report_path = runtime.artifact_store.root / artifacts["report"].artifact_id / f"v{artifacts['report'].version:04d}" / "report.html"
    assert table_path.is_file()
    assert chart_path.is_file()
    assert report_path.is_file()
    correlation = next(obs for obs in result.transcript if obs.action == "correlation")
    assert correlation.verified_answer_tr is not None


def test_g12_document_table_extract_uses_the_web_url_document_ref(tmp_path: Path) -> None:
    """G12: a document table becomes a real temporary artifact through the
    fetch -> document.inspect/extract boundary, not through model cell text."""

    url = "https://fixture.test/monthly"

    @dataclass
    class _Transport:
        body: bytes

        def get(self, requested: str, **kwargs: object) -> TransportResponse:
            del kwargs
            assert requested == url
            return TransportResponse(
                status=200, headers={"content-type": "text/html"}, body=self.body
            )

    runtime = make_runtime(
        tmp_path,
        fetcher=SafeFetcher(
            transport=_Transport(
                b"<html><body><table><tr><th>Ay</th><th>Toplam</th></tr>"
                b"<tr><td>2024-01</td><td>1.234,56</td></tr></table></body></html>"
            ),
            test_allowed_urls=frozenset({url}),
        ),
    )

    class _Planner:
        def __init__(self) -> None:
            self.turn = 0

        def plan(self, **kwargs: object):
            self.turn += 1
            if self.turn == 1:
                from peanottsmor.agent.contracts import PlanAgentAction

                return PlanAgentAction(
                    thought_tr="Belgeyi okuyup tablosunu çıkaracağım",
                    goal_tr="Plan",
                    plan=AnalysisPlan(
                        question_summary_tr="Belgedeki aylık toplam tablosu",
                        deliverables=(
                            DeliverableSpec(id="belge", description_tr="Kaynak belge", kind="evidence"),
                            DeliverableSpec(id="tablo", description_tr="Çıkarılan tablo", kind="table"),
                        ),
                        steps=(
                            PlannedStep(id="s1", tool="web_url", purpose_tr="Belgeyi getir", outputs_for=("belge",)),
                            PlannedStep(id="s2", tool="document", purpose_tr="Tabloyu çıkar", outputs_for=("tablo",)),
                        ),
                    ),
                )
            if self.turn == 2:
                return ToolAgentAction(
                    action="web_url",
                    thought_tr="Kaynak belgeyi güvenli olarak getiriyorum",
                    goal_tr="Belge",
                    planned_step_id="s1",
                    outputs_for=("belge",),
                    arguments={"url": url},
                )
            if self.turn == 3:
                return ToolAgentAction(
                    action="document",
                    thought_tr="Görünen yapısal tabloyu çıkarıyorum",
                    goal_tr="Tablo",
                    planned_step_id="s2",
                    outputs_for=("tablo",),
                    arguments={
                        "operation": "extract",
                        "input_ref": "doc1",
                        "target": "aylık toplam",
                        "table_id": "table1",
                        "locale": "tr_TR",
                    },
                )
            return AnswerAgentAction(thought_tr="Tablo doğrulandı", goal_tr="Cevap")

    result = run_agent(
        "belgedeki aylık toplamları tablo olarak çıkar",
        planner=_Planner(),
        runtime=runtime,
        budget=AgentBudget(),
    )

    assert result.answer.status is ExecutionStatus.OK
    fetched = next(obs for obs in result.transcript if obs.action == "web_url")
    extracted = next(obs for obs in result.transcript if obs.action == "document")
    assert fetched.document_ref == "doc1"
    assert extracted.table_ref == "t1"
    assert any(artifact.kind == "document" for artifact in result.answer.artifacts)
    assert any(artifact.kind == "table" for artifact in result.answer.artifacts)
