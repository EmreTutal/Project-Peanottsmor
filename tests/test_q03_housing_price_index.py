from __future__ import annotations

import tempfile
from dataclasses import dataclass
from pathlib import Path

from peanottsmor.analytics.recipes import (
    DeflateHousingCreditParams,
    HousingCreditRateParams,
    HousingPriceIndexParams,
    LaggedAssociationParams,
    analyze_housing_credit_rate,
    analyze_lagged_association,
    append_housing_price_index,
    deflate_housing_credit,
)
from peanottsmor.analytics.recipes.deflate_housing_credit import SCRIPT_REF as Q02_REF
from peanottsmor.analytics.recipes.housing_credit_rate import SCRIPT_REF as Q01_REF
from peanottsmor.analytics.recipes.housing_price_index import (
    KFE_COLUMN,
    SCRIPT_REF as Q03_KFE_REF,
)
from peanottsmor.analytics.recipes.lagged_association import SCRIPT_REF as LAG_REF
from peanottsmor.contracts import (
    ActiveArtifactRef,
    ExecuteSelection,
    ExecutionStatus,
    QuestionRequest,
)
from peanottsmor.evidence import ArtifactStore, add_required_caveats, render_verified_payload
from peanottsmor.llm import SelectorOutcome
from peanottsmor.orchestration import answer_question
from peanottsmor.orchestration.engine import PLAN_TEMPLATES
from peanottsmor.scripts.registry import build_registry
from peanottsmor.scripts.spec import ExecutionContext, ScriptExecutionError
from peanottsmor.verification import verify_recipe_payload


ROOT = Path(__file__).resolve().parents[1]
REAL_COLUMN = "housing_loans_real_2025_12_try_million"


def _q02_payload():
    q01 = analyze_housing_credit_rate(
        HousingCreditRateParams(start_month="2021-01", end_month="2025-12"),
        ExecutionContext(repo_root=ROOT),
    )
    q02 = deflate_housing_credit(
        DeflateHousingCreditParams(base_month="2025-12"),
        ExecutionContext(
            repo_root=ROOT,
            active_artifact=ActiveArtifactRef(artifact_id="housing", version=1),
            active_rows=tuple(q01.table_rows),
            active_producer=Q01_REF,
        ),
    )
    return q02


def _q03_payload():
    q02 = _q02_payload()
    q03 = append_housing_price_index(
        HousingPriceIndexParams(),
        ExecutionContext(
            repo_root=ROOT,
            active_artifact=ActiveArtifactRef(artifact_id="housing", version=2),
            active_rows=tuple(q02.table_rows),
            active_producer=Q02_REF,
        ),
    )
    return q02, q03


def _verify(q02, q03):
    template = PLAN_TEMPLATES[Q03_KFE_REF.script_id]
    return verify_recipe_payload(
        run_id="run_q03_kfe",
        script_ref=Q03_KFE_REF,
        arguments={},
        payload=add_required_caveats(q03),
        verifier_ids=template.verifier_ids,
        requirement_ids=template.satisfies_requirement_ids,
        parent_rows=tuple(q02.table_rows),
    )


def test_q03_kfe_requires_an_active_q02_table() -> None:
    try:
        append_housing_price_index(
            HousingPriceIndexParams(),
            ExecutionContext(
                repo_root=ROOT,
                active_artifact=ActiveArtifactRef(artifact_id="housing", version=1),
                active_rows=tuple(),
                active_producer=Q01_REF,
            ),
        )
    except ScriptExecutionError as exc:
        assert exc.error_code == "missing_context"
    else:
        raise AssertionError("Q03 KFE continuation accepted a non-Q02 parent")


def test_q03_kfe_preserves_every_parent_cell_and_matches_real_data() -> None:
    q02, q03 = _q03_payload()
    assert q03.result.summary == {
        "month_count": 60,
        "start_month": "2021-01",
        "end_month": "2025-12",
        "index_column": KFE_COLUMN,
        "opening_index": 16.49,
        "closing_index": 204.36,
    }
    for parent, produced in zip(q02.table_rows, q03.table_rows, strict=True):
        assert {name: produced[name] for name in parent} == parent
        assert set(produced) == {*parent, KFE_COLUMN}


def test_q03_kfe_independent_verification_and_renderer_pass() -> None:
    q02, q03 = _q03_payload()
    material = add_required_caveats(q03)
    report = _verify(q02, q03)
    assert report.safe_to_synthesize
    rendered = render_verified_payload(material, report)
    assert "60 aylik" in rendered.answer_tr
    assert "16.49" in rendered.answer_tr and "204.36" in rendered.answer_tr
    assert "nedensellik" in rendered.result.warnings_tr[0]


def test_q03_kfe_tampered_source_value_is_blocked() -> None:
    q02, q03 = _q03_payload()
    rows = [dict(row) for row in q03.table_rows]
    rows[8][KFE_COLUMN] = float(rows[8][KFE_COLUMN]) + 1
    corrupted = q03.model_copy(update={"table_rows": rows})
    report = _verify(q02, corrupted)
    assert not report.safe_to_synthesize
    assert "housing_price_index_mismatch" in report.blocking_failure_codes


def test_q03_kfe_table_is_accepted_by_the_causality_recipe() -> None:
    _, q03 = _q03_payload()
    payload = analyze_lagged_association(
        LaggedAssociationParams(
            cause_column=KFE_COLUMN,
            effect_column=REAL_COLUMN,
            hypothesis_tr=(
                "Konut fiyat artisi sonraki aylardaki reel konut kredisi buyumesiyle "
                "iliskili olabilir."
            ),
            claim_level="causal",
            max_lag=3,
            transform="auto",
        ),
        ExecutionContext(
            repo_root=ROOT,
            active_artifact=ActiveArtifactRef(artifact_id="housing", version=3),
            active_rows=tuple(q03.table_rows),
            active_producer=Q03_KFE_REF,
        ),
    )
    assert payload.result.status in {ExecutionStatus.OK, ExecutionStatus.INCONCLUSIVE}
    assert payload.result.summary["claim_level"] == "causal"
    assert payload.result.summary["transforms"]["cause"].startswith("pct_change")
    assert payload.result.summary["transforms"]["effect"].startswith("pct_change")
    assert payload.evidence["parent"] == {"artifact_id": "housing", "version": 3}


@dataclass
class FixedSelector:
    outcomes: list[SelectorOutcome]

    def select(self, request, descriptors, active_metadata):
        return self.outcomes.pop(0)


def test_q01_q02_kfe_and_causality_publish_versions_one_through_four() -> None:
    selector = FixedSelector(
        [
            SelectorOutcome(
                ExecuteSelection(
                    decision="execute",
                    script_ref=Q01_REF,
                    arguments={"start_month": "2021-01", "end_month": "2025-12"},
                )
            ),
            SelectorOutcome(
                ExecuteSelection(
                    decision="execute",
                    script_ref=Q02_REF,
                    arguments={"base_month": "2025-12"},
                )
            ),
            SelectorOutcome(
                ExecuteSelection(decision="execute", script_ref=Q03_KFE_REF, arguments={})
            ),
            SelectorOutcome(
                ExecuteSelection(
                    decision="execute",
                    script_ref=LAG_REF,
                    arguments={
                        "cause_column": KFE_COLUMN,
                        "effect_column": REAL_COLUMN,
                        "hypothesis_tr": (
                            "Konut fiyat artisi sonraki aylardaki reel konut kredisi "
                            "buyumesiyle iliskili olabilir."
                        ),
                        "claim_level": "causal",
                        "max_lag": 3,
                        "transform": "auto",
                    },
                )
            ),
        ]
    )
    with tempfile.TemporaryDirectory() as directory:
        temp = Path(directory)
        store = ArtifactStore(
            ROOT, artifact_root=temp / "artifacts", temp_root=temp / "tmp"
        )
        database = temp / "orchestrator.sqlite3"
        registry = build_registry()

        q01 = answer_question(
            QuestionRequest(question_tr="2021-2025 konut kredisi ve faiz tablosu"),
            selector=selector,
            registry=registry,
            artifact_store=store,
            repo_root=ROOT,
            database_path=database,
            run_id="run_q01",
        )
        table = next(item for item in q01.artifacts if item.kind == "table")
        q02 = answer_question(
            QuestionRequest(
                question_tr="Nominali koru, 2025 Aralik fiyatlariyla reel hale getir",
                active_artifact=ActiveArtifactRef(
                    artifact_id=table.artifact_id, version=1
                ),
            ),
            selector=selector,
            registry=registry,
            artifact_store=store,
            repo_root=ROOT,
            database_path=database,
            run_id="run_q02",
        )
        assert next(item for item in q02.artifacts if item.kind == "table").version == 2
        q03 = answer_question(
            QuestionRequest(
                question_tr="Ayni tabloya aylik Konut Fiyat Endeksini ekle",
                active_artifact=ActiveArtifactRef(
                    artifact_id=table.artifact_id, version=2
                ),
            ),
            selector=selector,
            registry=registry,
            artifact_store=store,
            repo_root=ROOT,
            database_path=database,
            run_id="run_q03_kfe",
        )
        assert q03.status is ExecutionStatus.OK, q03.error_code
        table_v3 = next(item for item in q03.artifacts if item.kind == "table")
        assert (table_v3.artifact_id, table_v3.version) == (table.artifact_id, 3)
        loaded_v2 = store.load(
            ActiveArtifactRef(artifact_id=table.artifact_id, version=2)
        )
        loaded_v3 = store.load(
            ActiveArtifactRef(artifact_id=table.artifact_id, version=3)
        )
        for before, after in zip(loaded_v2.rows, loaded_v3.rows, strict=True):
            assert {name: after[name] for name in before} == before
        assert loaded_v3.columns == (*loaded_v2.columns, KFE_COLUMN)

        causal = answer_question(
            QuestionRequest(
                question_tr="Konut fiyat artisi reel kredi buyumesini acikliyor mu?",
                active_artifact=ActiveArtifactRef(
                    artifact_id=table.artifact_id, version=3
                ),
            ),
            selector=selector,
            registry=registry,
            artifact_store=store,
            repo_root=ROOT,
            database_path=database,
            run_id="run_q03_causal",
        )
        assert causal.status in {ExecutionStatus.OK, ExecutionStatus.INCONCLUSIVE}
        assert causal.error_code is None
        assert causal.selected_script == LAG_REF
        table_v4 = next(item for item in causal.artifacts if item.kind == "table")
        assert (table_v4.artifact_id, table_v4.version) == (table.artifact_id, 4)


def test_q03_kfe_is_registered_and_has_a_plan() -> None:
    registered = build_registry().lookup(Q03_KFE_REF)
    assert registered.params_model is HousingPriceIndexParams
    assert PLAN_TEMPLATES[Q03_KFE_REF.script_id].script_ref == Q03_KFE_REF
