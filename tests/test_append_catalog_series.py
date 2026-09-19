"""Faz 2a: registered catalog series appended to the active table by month.

The test that says the most is the Q02 one: Q02 was a hand-written recipe, and
here the same numbers are reached with no question-specific code -- Q01's table,
"TÜFE ekle", then the generic `deflate` continuation -- and compared with the
recipe month by month. The rest pins the join itself, its independent check, its
refusals, and that it works on a table no recipe made.
"""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest

from peanottsmor.analytics.recipes.append_catalog_series import SCRIPT_REF
from peanottsmor.analytics.recipes.deflate_housing_credit import (
    DeflateHousingCreditParams,
    deflate_housing_credit,
)
from peanottsmor.analytics.recipes.housing_credit_rate import (
    HousingCreditRateParams,
    analyze_housing_credit_rate,
)
from peanottsmor.analytics.recipes.operator_continuation import (
    SCRIPT_REF as OPERATOR_REF,
)
from peanottsmor.contracts import (
    ActiveArtifactRef,
    ExecuteSelection,
    ExecutionStatus,
    QuestionRequest,
)
from peanottsmor.evidence import ArtifactStore
from peanottsmor.evidence.artifacts import LoadedArtifact
from peanottsmor.evidence.claims import add_required_caveats, render_verified_payload
from peanottsmor.orchestration.engine import PLAN_TEMPLATES
from peanottsmor.orchestration.execution import RunFailure, execute_recipe
from peanottsmor.scripts.registry import build_registry
from peanottsmor.scripts.spec import ExecutionContext
from peanottsmor.verification.registry import verify_recipe_payload

from test_banking_ratio_recipes import q09_payload
from test_flexible_series import _external_payload

ROOT = Path(__file__).resolve().parents[1]
REGISTRY = build_registry()
TEMPLATE = PLAN_TEMPLATES[SCRIPT_REF.script_id]
CPI = "evds_cpi"
CREDIT = "housing_loans_total_try_million"


def _as_loaded(payload, *, version: int = 1, producer=None) -> LoadedArtifact:
    rows = tuple(
        {key: "" if value is None else str(value) for key, value in row.items()}
        for row in payload.table_rows
    )
    return LoadedArtifact(
        ref=ActiveArtifactRef(artifact_id="artifact_append", version=version),
        producer=producer or payload.result.script_ref,
        columns=tuple(rows[0]),
        rows=rows,
        evidence=payload.evidence,
    )


def _execute(script_ref, arguments, active: LoadedArtifact):
    return execute_recipe(
        run_id="run_append",
        selection=ExecuteSelection(decision="execute", script_ref=script_ref, arguments=arguments),
        warnings_tr=(),
        request=QuestionRequest(question_tr="aktif tabloya seri ekle", active_artifact=active.ref),
        active=active,
        registry=REGISTRY,
        repo_root=ROOT,
    )


def _report(payload, active: LoadedArtifact, arguments, template=TEMPLATE, script_ref=SCRIPT_REF):
    return verify_recipe_payload(
        run_id="run_append",
        script_ref=script_ref,
        arguments=arguments,
        payload=payload,
        verifier_ids=template.verifier_ids,
        requirement_ids=template.satisfies_requirement_ids,
        parent_rows=tuple(dict(row) for row in active.rows),
    )


def _statuses(report) -> dict[str, str]:
    return {check.verifier_id: check.status.value for check in report.checks}


@pytest.fixture(scope="module")
def q01_active() -> LoadedArtifact:
    payload = analyze_housing_credit_rate(
        HousingCreditRateParams(start_month="2021-01", end_month="2025-12"),
        ExecutionContext(repo_root=ROOT),
    )
    return _as_loaded(payload)


def test_cpi_is_appended_to_q01_and_verified(q01_active) -> None:
    arguments = {"series_queries": ["TÜFE"]}
    payload = add_required_caveats(_execute(SCRIPT_REF, arguments, q01_active))

    assert list(payload.table_rows[0]) == [*q01_active.columns, CPI]
    statuses = _statuses(_report(payload, q01_active, arguments))
    assert set(statuses.values()) == {"passed"}, statuses
    rendered = render_verified_payload(payload, _report(payload, q01_active, arguments))
    assert "1 kayıtlı seri (evds_cpi)" in rendered.answer_tr
    assert "60 ayına eklendi" in rendered.answer_tr


def test_q02_is_reached_generically_and_matches_the_recipe_to_the_kurus(q01_active) -> None:
    """Q01 → append TÜFE → deflate: no Q02 code, Q02's numbers."""

    appended = _execute(SCRIPT_REF, {"series_queries": ["TÜFE"]}, q01_active)
    with_cpi = _as_loaded(appended, version=2)
    arguments = {
        "operation": "deflate", "column": CREDIT, "other_column": CPI, "base_period": "2025-12",
    }
    generic = add_required_caveats(_execute(OPERATOR_REF, arguments, with_cpi))
    operator_template = PLAN_TEMPLATES[OPERATOR_REF.script_id]
    statuses = _statuses(
        _report(generic, with_cpi, arguments, operator_template, OPERATOR_REF)
    )
    assert statuses["operator.deflate_recomputed"] == "passed"
    assert statuses["continuation.parent_preserved"] == "passed"

    recipe = deflate_housing_credit(
        DeflateHousingCreditParams(base_month="2025-12"),
        ExecutionContext(
            repo_root=ROOT,
            active_artifact=q01_active.ref,
            active_rows=q01_active.rows,
            active_producer=q01_active.producer,
        ),
    )
    real = f"{CREDIT}_real_2025_12"
    for ours, theirs in zip(generic.table_rows, recipe.table_rows, strict=True):
        assert Decimal(str(ours[real])) == Decimal(
            str(theirs["housing_loans_real_2025_12_try_million"])
        ), ours["month_start"]


def test_catalog_values_catches_a_value_on_the_wrong_month(q01_active) -> None:
    arguments = {"series_queries": ["TÜFE"]}
    payload = _execute(SCRIPT_REF, arguments, q01_active)
    rows = [dict(row) for row in payload.table_rows]
    rows[10][CPI], rows[11][CPI] = rows[11][CPI], rows[10][CPI]
    tampered = payload.model_copy(update={"table_rows": rows})
    assert _statuses(_report(tampered, q01_active, arguments))["append.catalog_values"] == "failed"


def test_parent_preserved_catches_a_changed_parent_cell(q01_active) -> None:
    arguments = {"series_queries": ["TÜFE"]}
    payload = _execute(SCRIPT_REF, arguments, q01_active)
    rows = [dict(row) for row in payload.table_rows]
    rows[3][CREDIT] = "1"
    tampered = payload.model_copy(update={"table_rows": rows})
    statuses = _statuses(_report(tampered, q01_active, arguments))
    assert statuses["continuation.parent_preserved"] == "failed"


@pytest.mark.parametrize(
    ("queries", "code"),
    [
        (["hastane yatak doluluk oranı"], "series_not_registered"),
        (["toplam krediler"], "column_already_exists"),
    ],
)
def test_refusals_keep_their_codes(queries, code) -> None:
    active = _as_loaded(q09_payload())
    with pytest.raises(RunFailure) as caught:
        _execute(SCRIPT_REF, {"series_queries": queries}, active)
    assert caught.value.error_code == code


def test_a_table_longer_than_the_series_is_refused_not_padded(q01_active) -> None:
    months = [f"2026-{index:02d}" for index in range(1, 13)]
    rows = tuple({"month_start": f"{month}-01", CREDIT: "1"} for month in months)
    active = LoadedArtifact(
        ref=q01_active.ref, producer=q01_active.producer,
        columns=tuple(rows[0]), rows=rows,
    )
    with pytest.raises(RunFailure) as caught:
        _execute(SCRIPT_REF, {"series_queries": ["TÜFE"]}, active)
    assert caught.value.error_code in {"series_not_registered", "data_out_of_range"}


def test_an_external_series_takes_a_catalog_series_beside_it(tmp_path) -> None:
    """The join direction the design recommends: short external first, catalog appended."""

    params, payload = _external_payload()
    store = ArtifactStore(ROOT, artifact_root=tmp_path / "a", temp_root=tmp_path / "t")
    published = store.publish(
        run_id="external",
        selection=ExecuteSelection(
            decision="execute",
            script_ref=payload.result.script_ref,
            arguments=params.model_dump(mode="json"),
        ),
        payload=payload,
    )
    active = store.load(
        ActiveArtifactRef(
            artifact_id=published.artifacts[0].artifact_id,
            version=published.artifacts[0].version,
        )
    )
    arguments = {"series_queries": ["politika faizi"]}
    result = add_required_caveats(_execute(SCRIPT_REF, arguments, active))
    assert result.evidence["runtime_series"] == payload.evidence["runtime_series"]
    statuses = _statuses(_report(result, active, arguments))
    assert set(statuses.values()) == {"passed"}, statuses


def test_q01_then_cpi_then_deflate_through_the_orchestrator(tmp_path) -> None:
    pytest.importorskip("langgraph.checkpoint.sqlite")
    from peanottsmor.analytics.recipes.housing_credit_rate import SCRIPT_REF as Q01_REF
    from peanottsmor.llm.selector import SelectorOutcome
    from peanottsmor.orchestration import answer_question

    store = ArtifactStore(ROOT, artifact_root=tmp_path / "a", temp_root=tmp_path / "t")

    def ask(question, script_ref, arguments, active=None):
        class _Selector:
            def select(self, request, descriptors, active_metadata):
                return SelectorOutcome(
                    decision=ExecuteSelection(
                        decision="execute", script_ref=script_ref, arguments=arguments
                    )
                )

        answer = answer_question(
            QuestionRequest(question_tr=question, active_artifact=active),
            selector=_Selector(), registry=REGISTRY, artifact_store=store,
            repo_root=ROOT, database_path=tmp_path / "orchestrator.sqlite3",
        )
        assert answer.status is ExecutionStatus.OK, answer.answer_tr
        table = next(ref for ref in answer.artifacts if ref.kind == "table")
        return answer, ActiveArtifactRef(artifact_id=table.artifact_id, version=table.version)

    _, q01 = ask(
        "2021-2025 konut kredisi ve faizini göster.", Q01_REF,
        {"start_month": "2021-01", "end_month": "2025-12"},
    )
    answer, with_cpi = ask("Tabloya TÜFE'yi ekle.", SCRIPT_REF, {"series_queries": ["TÜFE"]}, q01)
    assert "evds_cpi" in answer.answer_tr
    answer, real = ask(
        "Konut kredisini TÜFE ile 2025 Aralık fiyatlarına çevir.",
        OPERATOR_REF,
        {"operation": "deflate", "column": CREDIT, "other_column": CPI, "base_period": "2025-12"},
        with_cpi,
    )
    assert real.version == q01.version + 2
    assert f"{CREDIT}_real_2025_12" in store.load(real).columns
