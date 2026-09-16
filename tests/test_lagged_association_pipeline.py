"""lagged_association through the renderer and through the public graph entry point."""

from __future__ import annotations

import json
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path

import pytest

from peanottsmor.analytics.recipes import LaggedAssociationParams, analyze_lagged_association
from peanottsmor.analytics.recipes.lagged_association import SCRIPT_REF
from peanottsmor.contracts import (
    ActiveArtifactRef,
    EvidenceGrade,
    ExecuteSelection,
    ExecutionStatus,
    QuestionRequest,
)
from peanottsmor.evidence import (
    ArtifactStore,
    UnsafeSynthesis,
    add_required_caveats,
    render_verified_payload,
)
from peanottsmor.evidence.analytics_claims import LAGGED_CAVEAT_TR, LAGGED_FORBIDDEN_TR
from peanottsmor.evidence.claims import GRADE_CAVEATS
from peanottsmor.llm import SelectorOutcome
from peanottsmor.orchestration import answer_question
from peanottsmor.orchestration.engine import PLAN_TEMPLATES
from peanottsmor.scripts.registry import build_registry
from peanottsmor.verification import verify_recipe_payload

from support.analytics import (
    CAUSE, EFFECT, HYPOTHESIS, LOANS, Q01_REF, RATE, ROOT, context, lagged_pair,
    pair_rows as rows_of,
)


_NUMBER = re.compile(r"\d+(?:[.,:/=-]\d+)*")


def _payload(rows, **overrides):
    params = {
        "cause_column": CAUSE, "effect_column": EFFECT, "hypothesis_tr": HYPOTHESIS,
        "claim_level": "association", "transform": "none", **overrides,
    }
    return analyze_lagged_association(LaggedAssociationParams(**params), context(rows))


def _render(payload, parent_rows):
    payload = add_required_caveats(payload)
    template = PLAN_TEMPLATES["lagged_association"]
    summary = payload.result.summary
    report = verify_recipe_payload(
        run_id="run_la", script_ref=SCRIPT_REF,
        arguments={"cause_column": summary["cause_column"], "effect_column": summary["effect_column"]},
        payload=payload, verifier_ids=template.verifier_ids,
        requirement_ids=template.satisfies_requirement_ids, parent_rows=parent_rows,
    )
    return render_verified_payload(payload, report), report


def _unverified_numbers(text: str, rendered_values: list[str]) -> list[str]:
    residue = text
    for value in sorted(rendered_values, key=len, reverse=True):
        residue = residue.replace(value, " ")
    return _NUMBER.findall(residue)


def _assert_clean(text: str) -> None:
    lowered = text.casefold()
    assert not any(phrase in lowered for phrase in LAGGED_FORBIDDEN_TR), text


def test_supported_answer_is_built_from_verified_values_only() -> None:
    rows = rows_of(*lagged_pair())
    rendered, report = _render(_payload(rows), rows)
    values = [str(value.value) for value in report.verified_values]
    answer = rendered.answer_tr
    assert answer.endswith(LAGGED_CAVEAT_TR)
    assert "3 ay gecikmede" in answer and "korundu" in answer
    assert "hipotezle tutarlı" in answer
    assert _unverified_numbers(answer, values) == []
    _assert_clean(answer)
    for warning in rendered.result.warnings_tr:
        assert _unverified_numbers(warning, values) == []
        _assert_clean(warning)
    claim = rendered.evidence["claims"][0]
    assert claim["grade"] == EvidenceGrade.HYPOTHESIS_SUPPORTED.value
    assert GRADE_CAVEATS[EvidenceGrade.HYPOTHESIS_SUPPORTED] in claim["caveats_tr"]
    assert rendered.evidence["hypothesis_tr"] == HYPOTHESIS


def test_causal_claim_renders_as_not_identified_with_the_confounder_warning() -> None:
    rows = rows_of(*lagged_pair())
    rendered, _ = _render(_payload(rows, claim_level="causal"), rows)
    assert "nedensel etki tanımlanamadı" in rendered.answer_tr
    assert rendered.evidence["claims"][0]["grade"] == EvidenceGrade.CAUSAL_CLAIM_NOT_IDENTIFIED.value
    assert any("eksik kontrol değişkenleri" in warning for warning in rendered.result.warnings_tr)
    _assert_clean(rendered.answer_tr)


def test_not_testable_result_renders_as_a_finding() -> None:
    cause, effect = lagged_pair()
    rows = rows_of(cause, [*effect[:20], *([None] * 46)])
    payload = _payload(rows)
    assert payload.result.status is ExecutionStatus.INCONCLUSIVE
    rendered, report = _render(payload, rows)
    values = [str(value.value) for value in report.verified_values]
    assert "test edilemedi" in rendered.answer_tr
    assert "ortak gözlem sayısı" in rendered.answer_tr
    assert _unverified_numbers(rendered.answer_tr, values) == []
    assert rendered.evidence["claims"][0]["grade"] == EvidenceGrade.NOT_TESTABLE.value
    assert GRADE_CAVEATS[EvidenceGrade.NOT_TESTABLE] in rendered.result.warnings_tr


def test_planted_causal_wording_is_blocked_before_publication() -> None:
    rows = rows_of(*lagged_pair())
    payload = _payload(rows)
    lying = payload.model_copy(update={"answer_tr": "Faiz düşüşü krediye neden olur."})
    rendered, _ = _render(lying, rows)
    assert "neden olur" not in rendered.answer_tr
    causal = payload.model_copy(update={"result": payload.result.model_copy(
        update={"warnings_tr": [*payload.result.warnings_tr, "Faiz artışı kredi düşüşüne neden olur."]}
    )})
    with pytest.raises(UnsafeSynthesis):
        _render(causal, rows)


def test_a_tampered_grade_cannot_render() -> None:
    rows = rows_of(*lagged_pair())
    payload = _payload(rows)
    summary = {**payload.result.summary, "grade": "hypothesis_supported", "robust": False}
    tampered = payload.model_copy(update={"result": payload.result.model_copy(update={"summary": summary})})
    with pytest.raises(UnsafeSynthesis):
        _render(tampered, rows)


@dataclass
class FixedSelector:
    outcomes: list[SelectorOutcome]
    calls: int = 0

    def select(self, request, descriptors, active_metadata):
        self.calls += 1
        assert any(spec.script_ref == SCRIPT_REF for spec in descriptors)
        return self.outcomes.pop(0)


def test_lagged_association_continues_a_q01_table_through_the_graph() -> None:
    selector = FixedSelector([
        SelectorOutcome(ExecuteSelection(
            decision="execute", script_ref=Q01_REF,
            arguments={"start_month": "2021-01", "end_month": "2025-12"},
        )),
        SelectorOutcome(ExecuteSelection(
            decision="execute", script_ref=SCRIPT_REF,
            arguments={
                "cause_column": RATE, "effect_column": LOANS,
                "hypothesis_tr": HYPOTHESIS, "claim_level": "causal",
            },
        )),
    ])
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        store = ArtifactStore(ROOT, artifact_root=root / "artifacts", temp_root=root / "tmp")
        database = root / "orchestrator.sqlite3"
        q01 = answer_question(
            QuestionRequest(question_tr="2021 Ocak ile 2025 Aralık arasında krediyi ve faizi göster"),
            selector=selector, registry=build_registry(), artifact_store=store,
            repo_root=ROOT, database_path=database, run_id="run_q01",
        )
        table_v1 = next(item for item in q01.artifacts if item.kind == "table")
        answer = answer_question(
            QuestionRequest(
                question_tr="Faiz düşüşü kredi stokunu artırır mı? Hipotezi test et.",
                active_artifact=ActiveArtifactRef(artifact_id=table_v1.artifact_id, version=1),
            ),
            selector=selector, registry=build_registry(), artifact_store=store,
            repo_root=ROOT, database_path=database, run_id="run_la",
        )
        assert answer.status in {ExecutionStatus.OK, ExecutionStatus.INCONCLUSIVE}, answer.error_code
        assert answer.error_code is None
        assert answer.selected_script == SCRIPT_REF
        table_v2 = next(item for item in answer.artifacts if item.kind == "table")
        assert (table_v2.artifact_id, table_v2.version) == (table_v1.artifact_id, 2)
        v1 = store.load(ActiveArtifactRef(artifact_id=table_v1.artifact_id, version=1))
        v2 = store.load(ActiveArtifactRef(artifact_id=table_v1.artifact_id, version=2))
        assert v2.columns == v1.columns and v2.rows == v1.rows
        assert answer.answer_tr.endswith(LAGGED_CAVEAT_TR)
        _assert_clean(answer.answer_tr)
        assert any("eksik kontrol değişkenleri" in warning for warning in answer.warnings_tr)
        evidence = json.loads(
            (store.root / table_v1.artifact_id / "v0002" / "evidence.json").read_text(encoding="utf-8")
        )
        assert evidence["hypothesis_tr"] == HYPOTHESIS
        assert evidence["claims"][0]["text_tr"] == answer.answer_tr
        assert evidence["input_table_sha256"] == table_v1.sha256
