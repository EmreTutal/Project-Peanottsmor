"""anomaly through the renderer and through the public graph entry point."""

from __future__ import annotations

import json
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path

import pytest

from peanottsmor.analytics.recipes import AnomalyParams, detect_anomalies
from peanottsmor.analytics.recipes.anomaly import DISCLAIMER_TR, SCRIPT_REF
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
from peanottsmor.evidence.claims import GRADE_CAVEATS
from peanottsmor.llm import SelectorOutcome
from peanottsmor.orchestration import answer_question
from peanottsmor.orchestration.engine import PLAN_TEMPLATES
from peanottsmor.scripts.registry import build_registry
from peanottsmor.verification import verify_recipe_payload

from support.analytics import (
    DERIVED, Q01_REF, ROOT, SPIKE_INDEX, context, month_starts, noise, spike_series, synthetic_rows,
)


_NUMBER = re.compile(r"\d+(?:[.,:/=-]\d+)*")
SPIKE_MONTH = month_starts()[SPIKE_INDEX][:7]


def _spike_rows():
    return synthetic_rows({DERIVED: spike_series()})


def _render(payload, parent_rows):
    payload = add_required_caveats(payload)
    template = PLAN_TEMPLATES["anomaly"]
    report = verify_recipe_payload(
        run_id="run_an", script_ref=SCRIPT_REF,
        arguments={"column": payload.result.summary["column"]},
        payload=payload, verifier_ids=template.verifier_ids,
        requirement_ids=template.satisfies_requirement_ids, parent_rows=parent_rows,
    )
    return render_verified_payload(payload, report), report


def _unverified_numbers(text: str, rendered_values: list[str]) -> list[str]:
    residue = text
    for value in sorted(rendered_values, key=len, reverse=True):
        residue = residue.replace(value, " ")
    return _NUMBER.findall(residue)


def test_ok_answer_is_built_from_verified_values_only() -> None:
    rows = _spike_rows()
    payload = detect_anomalies(AnomalyParams(column=DERIVED, transform="none"), context(rows))
    rendered, report = _render(payload, rows)
    values = [str(value.value) for value in report.verified_values]
    answer = rendered.answer_tr
    assert answer.endswith(DISCLAIMER_TR)
    assert "1 aykırı ay bulundu" in answer
    assert f"{SPIKE_MONTH} (yukarı, " in answer
    assert _unverified_numbers(answer, values) == []
    for warning in rendered.result.warnings_tr:
        assert _unverified_numbers(warning, values) == []
    claim = rendered.evidence["claims"][0]
    assert claim["grade"] == EvidenceGrade.DESCRIPTIVE.value
    assert DISCLAIMER_TR in claim["caveats_tr"]
    assert rendered.evidence["verification"]["safe_to_synthesize"] is True


def test_inconclusive_result_renders_as_a_finding_with_its_own_grade() -> None:
    rows = synthetic_rows({DERIVED: noise()})
    payload = detect_anomalies(AnomalyParams(column=DERIVED, transform="none"), context(rows))
    assert payload.result.status is ExecutionStatus.INCONCLUSIVE
    rendered, report = _render(payload, rows)
    values = [str(value.value) for value in report.verified_values]
    assert "eşik değerinde aykırı ay bulunamadı" in rendered.answer_tr
    assert rendered.answer_tr.endswith(DISCLAIMER_TR)
    assert _unverified_numbers(rendered.answer_tr, values) == []
    assert rendered.evidence["claims"][0]["grade"] == EvidenceGrade.INCONCLUSIVE.value
    assert GRADE_CAVEATS[EvidenceGrade.INCONCLUSIVE] in rendered.result.warnings_tr


def test_recipe_prose_is_replaced_and_causal_wording_is_refused() -> None:
    rows = _spike_rows()
    payload = detect_anomalies(AnomalyParams(column=DERIVED, transform="none"), context(rows))
    lying = payload.model_copy(update={"answer_tr": "999 aykırı ay; şok krediye yol açtı."})
    rendered, _ = _render(lying, rows)
    assert "999" not in rendered.answer_tr and "yol açtı" not in rendered.answer_tr
    causal = payload.model_copy(update={"result": payload.result.model_copy(
        update={"warnings_tr": ["Aykırı ay faiz artışına yol açtı."]}
    )})
    with pytest.raises(UnsafeSynthesis):
        _render(causal, rows)


def test_a_tampered_summary_cannot_render() -> None:
    rows = _spike_rows()
    payload = detect_anomalies(AnomalyParams(column=DERIVED, transform="none"), context(rows))
    summary = dict(payload.result.summary)
    summary["anomalies"] = [{**summary["anomalies"][0], "month": "2021-03"}]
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


def test_anomaly_continues_a_q01_table_through_the_graph() -> None:
    selector = FixedSelector([
        SelectorOutcome(ExecuteSelection(
            decision="execute", script_ref=Q01_REF,
            arguments={"start_month": "2021-01", "end_month": "2025-12"},
        )),
        SelectorOutcome(ExecuteSelection(
            decision="execute", script_ref=SCRIPT_REF,
            # Q01 leaves its first delta row empty; the window starts after it.
            arguments={"column": DERIVED, "transform": "none", "start_month": "2021-02"},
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
        change = answer_question(
            QuestionRequest(
                question_tr="Bu tabloda kredi değişimi hangi aylarda olağandışı?",
                active_artifact=ActiveArtifactRef(artifact_id=table_v1.artifact_id, version=1),
            ),
            selector=selector, registry=build_registry(), artifact_store=store,
            repo_root=ROOT, database_path=database, run_id="run_an",
        )
        assert change.status in {ExecutionStatus.OK, ExecutionStatus.INCONCLUSIVE}, change.error_code
        assert change.error_code is None
        assert change.selected_script == SCRIPT_REF
        table_v2 = next(item for item in change.artifacts if item.kind == "table")
        assert (table_v2.artifact_id, table_v2.version) == (table_v1.artifact_id, 2)
        version_two = store.load(ActiveArtifactRef(artifact_id=table_v1.artifact_id, version=2))
        assert version_two.columns[-2:] == (f"anomaly_{DERIVED}", f"anomaly_score_{DERIVED}")
        assert change.answer_tr.endswith(DISCLAIMER_TR)
        evidence = json.loads(
            (store.root / table_v1.artifact_id / "v0002" / "evidence.json").read_text(encoding="utf-8")
        )
        assert evidence["claims"][0]["text_tr"] == change.answer_tr
        assert evidence["input_table_sha256"] == table_v1.sha256
        assert evidence["verification"]["safe_to_synthesize"] is True
