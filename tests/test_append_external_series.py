"""Faz 3: a confirmed short external series appended to a longer active table.

Implementation gates from `docs/GENEL_CEKIRDEK_FINANS_FAZ_PLANI.md` §6: each
alignment policy is deterministic; dropped months and the parent window are
verified in evidence; zero overlap is refused; the user's confirmation cannot be
skipped; the appended series continues into the generic analytics tools.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from peanottsmor.analytics.recipes.append_external_series import (
    SCRIPT_REF,
    AppendExternalSeriesParams,
    append_external_series_to_active_table,
)
from peanottsmor.analytics.recipes.external_monthly_series import using_inputs
from peanottsmor.analytics.recipes.housing_credit_rate import (
    HousingCreditRateParams,
    analyze_housing_credit_rate,
)
from peanottsmor.contracts import ActiveArtifactRef, ExecuteSelection
from peanottsmor.evidence.claims import add_required_caveats, render_verified_payload
from peanottsmor.orchestration.engine import PLAN_TEMPLATES
from peanottsmor.scripts.spec import ExecutionContext, ScriptExecutionError
from peanottsmor.verification.registry import verify_recipe_payload
from peanottsmor.web.fetch import TransportResponse

ROOT = Path(__file__).resolve().parents[1]
URL = "https://example.test/issizlik.csv"
TEMPLATE = PLAN_TEMPLATES[SCRIPT_REF.script_id]
BASE_ARGUMENTS = {
    "url": URL,
    "series_name": "TÜİK işsizlik oranı",
    "period_label": "Tarih",
    "value_label": "İşsizlik Oranı",
    "unit": "percent",
    "measure_type": "rate",
    "expected_content_hint": "text",
}


def _csv(start_year: int, months: int, *, skip: str | None = None) -> bytes:
    rows = ["Tarih;İşsizlik Oranı"]
    for index in range(months):
        year, month = start_year + index // 12, index % 12 + 1
        period = f"{year:04d}-{month:02d}"
        if period == skip:
            continue
        value = 10 + (index % 12) / 10 + (2 if index >= 24 else 0)
        rows.append(f"{period};{value:.1f}".replace(".", ","))
    return ("\n".join(rows) + "\n").encode("utf-8")


class _Transport:
    def __init__(self, body: bytes) -> None:
        self.body = body
        self.calls = 0

    def get(self, url: str, **_: object) -> TransportResponse:
        assert url == URL
        self.calls += 1
        return TransportResponse(
            status=200, headers={"content-type": "text/csv; charset=utf-8"}, body=self.body
        )


def _q01_rows() -> tuple[dict[str, str], ...]:
    payload = analyze_housing_credit_rate(
        HousingCreditRateParams(start_month="2021-01", end_month="2025-12"),
        ExecutionContext(repo_root=ROOT),
    )
    return tuple(
        {key: "" if value is None else str(value) for key, value in row.items()}
        for row in payload.table_rows
    )


def _context(rows) -> ExecutionContext:
    return ExecutionContext(
        repo_root=ROOT,
        active_artifact=ActiveArtifactRef(artifact_id="artifact_parent", version=1),
        active_rows=rows,
    )


def _run(rows, body: bytes, **overrides):
    params = AppendExternalSeriesParams(**{**BASE_ARGUMENTS, **overrides, "confirmed": True})
    with using_inputs(_Transport(body)):
        payload = append_external_series_to_active_table(params, _context(rows))
    return params, payload


def _report(params, payload, rows):
    return verify_recipe_payload(
        run_id="run_ext",
        script_ref=SCRIPT_REF,
        arguments=params.model_dump(mode="json"),
        payload=payload,
        verifier_ids=TEMPLATE.verifier_ids,
        requirement_ids=TEMPLATE.satisfies_requirement_ids,
        parent_rows=tuple(dict(row) for row in rows),
    )


def _statuses(report) -> dict[str, str]:
    return {check.verifier_id: check.status.value for check in report.checks}


@pytest.fixture(scope="module")
def q01_rows():
    return _q01_rows()


def test_intersection_cuts_to_the_common_window_and_says_so(q01_rows) -> None:
    params, payload = _run(q01_rows, _csv(2022, 48), alignment_policy="intersection")
    payload = add_required_caveats(payload)

    assert len(payload.table_rows) == 48
    alignment = payload.evidence["alignment"]
    assert alignment["dropped_count"] == 12
    assert alignment["window"] == {"start": "2022-01", "end": "2025-12", "months": 48}
    assert alignment["parent_window"] == {"start": "2021-01", "end": "2025-12", "months": 60}
    report = _report(params, payload, q01_rows)
    assert set(_statuses(report).values()) == {"passed"}, _statuses(report)
    rendered = render_verified_payload(payload, report)
    assert "2021-01–2025-12 döneminden 2022-01–2025-12 dönemine kırpıldı" in rendered.answer_tr
    assert "12 ay dışarıda kaldı" in rendered.answer_tr


def test_full_coverage_is_the_default_and_refuses_a_shorter_series(q01_rows) -> None:
    with pytest.raises(ScriptExecutionError) as caught:
        _run(q01_rows, _csv(2022, 48))
    assert caught.value.error_code == "alignment_required"
    assert "açıkça belirtin" in str(caught.value)


def test_full_coverage_passes_when_the_series_covers_every_month(q01_rows) -> None:
    rows = q01_rows[12:]  # 2022-01..2025-12, the external series' own span
    params, payload = _run(rows, _csv(2022, 48))
    assert payload.evidence["alignment"]["dropped_count"] == 0
    report = _report(params, add_required_caveats(payload), rows)
    assert set(_statuses(report).values()) == {"passed"}


@pytest.mark.parametrize(
    ("body", "policy", "code"),
    [
        (_csv(2030, 12), "intersection", "data_out_of_range"),
        (_csv(2022, 48, skip="2023-06"), "intersection", "data_precondition_failed"),
    ],
)
def test_no_overlap_and_a_gap_in_the_overlap_are_refused(q01_rows, body, policy, code) -> None:
    with pytest.raises(ScriptExecutionError) as caught:
        _run(q01_rows, body, alignment_policy=policy)
    assert caught.value.error_code == code


def test_an_unconfirmed_series_is_never_fetched(q01_rows) -> None:
    transport = _Transport(_csv(2022, 48))
    params = AppendExternalSeriesParams(**BASE_ARGUMENTS, alignment_policy="intersection")
    with using_inputs(transport), pytest.raises(ScriptExecutionError) as caught:
        append_external_series_to_active_table(params, _context(q01_rows))
    assert caught.value.error_code == "clarification_required"
    assert transport.calls == 0


def test_the_window_check_catches_a_misreported_drop(q01_rows) -> None:
    params, payload = _run(q01_rows, _csv(2022, 48), alignment_policy="intersection")
    alignment = {**payload.evidence["alignment"], "dropped_count": 0, "dropped_months": []}
    tampered = payload.model_copy(update={"evidence": {**payload.evidence, "alignment": alignment}})
    assert _statuses(_report(params, tampered, q01_rows))["continuation.parent_window_preserved"] == "failed"


def test_the_value_check_catches_a_cell_that_is_not_the_observation(q01_rows) -> None:
    params, payload = _run(q01_rows, _csv(2022, 48), alignment_policy="intersection")
    column = payload.evidence["added_columns"][0]
    rows = [dict(row) for row in payload.table_rows]
    rows[4][column] = 99.9
    tampered = payload.model_copy(update={"table_rows": rows})
    assert _statuses(_report(params, tampered, q01_rows))["append.external_values"] == "failed"


# --- Through the orchestrator: confirmation, publication, continuation ------------


def test_q01_then_confirmed_external_append_then_lagged_association(tmp_path) -> None:
    pytest.importorskip("langgraph.checkpoint.sqlite")
    from peanottsmor.analytics.recipes.housing_credit_rate import SCRIPT_REF as Q01
    from peanottsmor.contracts import ClarificationAnswer, ExecutionStatus, QuestionRequest
    from peanottsmor.contracts import ScriptRef
    from peanottsmor.evidence import ArtifactStore
    from peanottsmor.llm.selector import SelectorOutcome
    from peanottsmor.orchestration import answer_clarification, answer_question
    from peanottsmor.scripts.registry import build_registry

    store = ArtifactStore(ROOT, artifact_root=tmp_path / "a", temp_root=tmp_path / "t")
    database = tmp_path / "orchestrator.sqlite3"
    transport = _Transport(_csv(2022, 48))

    def ask(question, script_ref, arguments, active=None, command="cmd"):
        class _Selector:
            def select(self, request, descriptors, active_metadata):
                return SelectorOutcome(
                    decision=ExecuteSelection(
                        decision="execute", script_ref=script_ref, arguments=arguments
                    )
                )

        with using_inputs(transport):
            return answer_question(
                QuestionRequest(question_tr=question, active_artifact=active),
                selector=_Selector(), registry=build_registry(), artifact_store=store,
                repo_root=ROOT, database_path=database, session_id="sess_ext",
                command_id=command, run_id=f"run_{command}",
            )

    q01 = ask("2021-2025 konut kredisi ve faizini göster.", Q01,
              {"start_month": "2021-01", "end_month": "2025-12"}, command="cmd_q01")
    table = next(ref for ref in q01.artifacts if ref.kind == "table")
    parent = ActiveArtifactRef(artifact_id=table.artifact_id, version=table.version)

    asked = ask(
        f"{URL} adresindeki işsizlik oranını bu tabloya ekle ve ortak dönemde karşılaştır.",
        SCRIPT_REF, {**BASE_ARGUMENTS, "alignment_policy": "intersection", "confirmed": True},
        active=parent, command="cmd_ext",
    )
    assert asked.clarification is not None and transport.calls == 0
    assert "hizalama: ortak dönem" in asked.clarification.question_tr

    with using_inputs(transport):
        confirmed = answer_clarification(
            ClarificationAnswer(
                clarification_id=asked.clarification.clarification_id,
                resume_token=asked.clarification.resume_token,
                selected_choice_id="confirm",
            ),
            run_id=asked.run_id, session_id="sess_ext", command_id="cmd_confirm",
            repo_root=ROOT, database_path=database, artifact_store=store,
        )
    assert confirmed.status is ExecutionStatus.OK, confirmed.answer_tr
    appended = next(ref for ref in confirmed.artifacts if ref.kind == "table")
    assert appended.artifact_id == parent.artifact_id and appended.version == 2
    loaded = store.load(ActiveArtifactRef(artifact_id=appended.artifact_id, version=2))
    assert len(loaded.rows) == 48
    column = next(name for name in loaded.columns if name.startswith("external_"))

    related = ask(
        "İşsizlik oranı ile konut kredisi arasında gecikmeli ilişki var mı?",
        ScriptRef(script_id="lagged_association", version="1.0.0"),
        {
            "cause_column": column,
            "effect_column": "housing_loans_total_try_million",
            "hypothesis_tr": "İşsizlik oranı konut kredisiyle gecikmeli ilişkili mi?",
            "claim_level": "association",
        },
        active=ActiveArtifactRef(artifact_id=appended.artifact_id, version=2),
        command="cmd_lag",
    )
    # A verified answer or an honest grade: either way no error and a published version.
    assert related.error_code is None, related.answer_tr
    evidence = json.loads(
        (store.root / appended.artifact_id / "v0003" / "evidence.json").read_text(encoding="utf-8")
    )
    assert evidence["grade"]


def test_declining_the_proposal_publishes_nothing(tmp_path) -> None:
    pytest.importorskip("langgraph.checkpoint.sqlite")
    from peanottsmor.contracts import ClarificationAnswer, QuestionRequest
    from peanottsmor.evidence import ArtifactStore
    from peanottsmor.llm.selector import SelectorOutcome
    from peanottsmor.orchestration import answer_clarification, answer_question
    from peanottsmor.scripts.registry import build_registry

    store = ArtifactStore(ROOT, artifact_root=tmp_path / "a", temp_root=tmp_path / "t")
    database = tmp_path / "orchestrator.sqlite3"
    transport = _Transport(_csv(2022, 48))

    class _Selector:
        def select(self, request, descriptors, active_metadata):
            return SelectorOutcome(
                decision=ExecuteSelection(
                    decision="execute", script_ref=SCRIPT_REF,
                    arguments={**BASE_ARGUMENTS, "alignment_policy": "intersection"},
                )
            )

    # A real parent: a published Q01 table in this store.
    from peanottsmor.analytics.recipes.housing_credit_rate import SCRIPT_REF as Q01

    q01_payload = analyze_housing_credit_rate(
        HousingCreditRateParams(start_month="2021-01", end_month="2025-12"),
        ExecutionContext(repo_root=ROOT),
    )
    published = store.publish(
        run_id="seed",
        selection=ExecuteSelection(decision="execute", script_ref=Q01, arguments={}),
        payload=q01_payload,
    )
    parent = next(ref for ref in published.artifacts if ref.kind == "table")
    active = ActiveArtifactRef(artifact_id=parent.artifact_id, version=parent.version)
    with using_inputs(transport):
        asked = answer_question(
            QuestionRequest(question_tr=f"{URL} serisini ekle", active_artifact=active),
            selector=_Selector(), registry=build_registry(), artifact_store=store,
            repo_root=ROOT, database_path=database, session_id="sess_dec",
            command_id="cmd_ask", run_id="run_dec",
        )
        answer_clarification(
            ClarificationAnswer(
                clarification_id=asked.clarification.clarification_id,
                resume_token=asked.clarification.resume_token,
                selected_choice_id="cancel",
            ),
            run_id=asked.run_id, session_id="sess_dec", command_id="cmd_cancel",
            repo_root=ROOT, database_path=database, artifact_store=store,
        )
    assert transport.calls == 0
    assert sorted(path.name for path in (store.root / parent.artifact_id).iterdir()) == ["v0001"]
