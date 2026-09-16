"""change_point through the renderer and through the public graph entry point.

The renderer tests prove that the answer the user sees is composed from
verified values only, that an `inconclusive` change_point result renders as a
finding, and that the two MVP recipes did not inherit that permission. The
graph test proves the four registration touch points work together: a Q01
table, then a change_point continuation, published as version 2 of the same
artifact with its regime column.
"""

from __future__ import annotations

import json
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path

import pytest

from peanottsmor.analytics.recipes import ChangePointParams, detect_change_points
from peanottsmor.analytics.recipes.change_point import CAUSE_DISCLAIMER_TR, SCRIPT_REF
from peanottsmor.contracts import (
    ActiveArtifactRef,
    EvidenceGrade,
    ExecuteSelection,
    ExecutionStatus,
    QuestionRequest,
    ScriptRef,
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

from test_change_point import LOANS, RATE, context, dataset_rows


ROOT = Path(__file__).resolve().parents[1]
Q01_REF = ScriptRef(script_id="analyze_housing_credit_rate", version="1.0.0")
_NUMBER = re.compile(r"\d+(?:[.,:/=-]\d+)*")


def _render(payload, parent_rows=None):
    payload = add_required_caveats(payload)
    template = PLAN_TEMPLATES["change_point"]
    report = verify_recipe_payload(
        run_id="run_cp", script_ref=SCRIPT_REF,
        arguments={"column": payload.result.summary["column"]},
        payload=payload, verifier_ids=template.verifier_ids,
        requirement_ids=template.satisfies_requirement_ids,
        parent_rows=parent_rows if parent_rows is not None else dataset_rows(),
    )
    return render_verified_payload(payload, report), report


def _unverified_numbers(text: str, rendered_values: list[str]) -> list[str]:
    residue = text
    for value in sorted(rendered_values, key=len, reverse=True):
        residue = residue.replace(value, " ")
    return _NUMBER.findall(residue)


def test_ok_answer_is_built_from_verified_values_only() -> None:
    payload = detect_change_points(ChangePointParams(column=RATE), context(dataset_rows()))
    rendered, report = _render(payload)
    values = [str(value.value) for value in report.verified_values]
    answer = rendered.answer_tr
    assert answer.endswith(CAUSE_DISCLAIMER_TR)
    assert "2023-07" in answer and "1 kararlı kırılma" in answer
    assert "2023-07 öncesi" in answer and "2023-07 sonrası" in answer
    assert _unverified_numbers(answer, values) == []
    for warning in rendered.result.warnings_tr:
        assert _unverified_numbers(warning, values) == []
    claim = rendered.evidence["claims"][0]
    assert claim["grade"] == EvidenceGrade.DESCRIPTIVE.value
    assert CAUSE_DISCLAIMER_TR in claim["caveats_tr"]
    assert GRADE_CAVEATS[EvidenceGrade.DESCRIPTIVE] in rendered.result.warnings_tr
    assert set(claim["verified_value_ids"]) <= {value.value_id for value in report.verified_values}
    assert rendered.evidence["verification"]["safe_to_synthesize"] is True


def test_inconclusive_result_renders_as_a_finding_with_its_own_grade() -> None:
    payload = detect_change_points(
        ChangePointParams(column=LOANS, penalty=10.0), context(dataset_rows())
    )
    assert payload.result.status is ExecutionStatus.INCONCLUSIVE
    rendered, report = _render(payload)
    values = [str(value.value) for value in report.verified_values]
    assert rendered.result.status is ExecutionStatus.INCONCLUSIVE
    assert "kararlı bir kırılma bulunamadı" in rendered.answer_tr
    assert rendered.answer_tr.endswith(CAUSE_DISCLAIMER_TR)
    assert _unverified_numbers(rendered.answer_tr, values) == []
    for warning in rendered.result.warnings_tr:
        assert _unverified_numbers(warning, values) == []
    assert rendered.evidence["claims"][0]["grade"] == EvidenceGrade.INCONCLUSIVE.value
    assert GRADE_CAVEATS[EvidenceGrade.INCONCLUSIVE] in rendered.result.warnings_tr
    assert GRADE_CAVEATS[EvidenceGrade.DESCRIPTIVE] not in rendered.result.warnings_tr


def test_recipe_prose_is_replaced_and_causal_wording_is_refused() -> None:
    payload = detect_change_points(ChangePointParams(column=RATE), context(dataset_rows()))
    lying = payload.model_copy(update={"answer_tr": "999 kırılma; faiz artışı krediye yol açtı."})
    rendered, _ = _render(lying)
    assert "999" not in rendered.answer_tr and "yol açtı" not in rendered.answer_tr

    causal = payload.model_copy(update={"result": payload.result.model_copy(
        update={"warnings_tr": ["Kırılma faiz artışına yol açtı."]}
    )})
    with pytest.raises(UnsafeSynthesis):
        _render(causal)


def test_a_tampered_summary_cannot_render() -> None:
    payload = detect_change_points(ChangePointParams(column=RATE), context(dataset_rows()))
    summary = {**payload.result.summary, "breakpoints": [{"month": "2023-09", "stable": True}]}
    tampered = payload.model_copy(update={"result": payload.result.model_copy(update={"summary": summary})})
    with pytest.raises(UnsafeSynthesis):
        _render(tampered)


def test_inconclusive_is_still_refused_for_the_mvp_recipes() -> None:
    from test_claims_renderer import _payload, _report

    payload = _payload()
    inconclusive = payload.model_copy(update={"result": payload.result.model_copy(
        update={"status": ExecutionStatus.INCONCLUSIVE}
    )})
    with pytest.raises(UnsafeSynthesis):
        render_verified_payload(inconclusive, _report(payload))
    with pytest.raises(UnsafeSynthesis):
        add_required_caveats(payload.model_copy(update={"result": payload.result.model_copy(
            update={"script_ref": ScriptRef(script_id="not_a_script", version="1.0.0")}
        )}))


@dataclass
class FixedSelector:
    outcomes: list[SelectorOutcome]
    calls: int = 0

    def select(self, request, descriptors, active_metadata):
        self.calls += 1
        assert any(spec.script_ref == SCRIPT_REF for spec in descriptors)
        return self.outcomes.pop(0)


def _graph_run(column: str, **arguments: object):
    selector = FixedSelector([
        SelectorOutcome(ExecuteSelection(
            decision="execute", script_ref=Q01_REF,
            arguments={"start_month": "2021-01", "end_month": "2025-12"},
        )),
        SelectorOutcome(ExecuteSelection(
            decision="execute", script_ref=SCRIPT_REF,
            arguments={"column": column, **arguments},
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
                question_tr="Bu tabloda faizin seviyesi ne zaman değişti?",
                active_artifact=ActiveArtifactRef(artifact_id=table_v1.artifact_id, version=1),
            ),
            selector=selector, registry=build_registry(), artifact_store=store,
            repo_root=ROOT, database_path=database, run_id="run_cp",
        )
        version_two = store.load(ActiveArtifactRef(artifact_id=table_v1.artifact_id, version=2))
        evidence = json.loads(
            (store.root / table_v1.artifact_id / "v0002" / "evidence.json").read_text(encoding="utf-8")
        )
        return q01, change, table_v1, version_two, evidence


def test_change_point_continues_a_q01_table_through_the_graph() -> None:
    q01, change, table_v1, version_two, evidence = _graph_run(RATE)
    assert q01.status is ExecutionStatus.OK
    assert change.status is ExecutionStatus.OK, change.error_code
    assert change.selected_script == SCRIPT_REF
    table_v2 = next(item for item in change.artifacts if item.kind == "table")
    assert (table_v2.artifact_id, table_v2.version) == (table_v1.artifact_id, 2)
    assert table_v2.parent == ActiveArtifactRef(artifact_id=table_v1.artifact_id, version=1)
    assert version_two.columns[-1] == f"regime_{RATE}"
    assert version_two.rows[0][f"regime_{RATE}"] == "1"
    assert "2023-07" in change.answer_tr
    assert change.answer_tr.endswith(CAUSE_DISCLAIMER_TR)
    assert evidence["claims"][0]["text_tr"] == change.answer_tr
    assert evidence["input_table_sha256"] == table_v1.sha256
    assert evidence["verification"]["safe_to_synthesize"] is True


def test_an_inconclusive_change_point_run_is_published_as_a_finding() -> None:
    _, change, table_v1, version_two, evidence = _graph_run(LOANS, penalty=10.0)
    assert change.status is ExecutionStatus.INCONCLUSIVE, change.error_code
    assert change.error_code is None
    assert any(item.kind == "table" for item in change.artifacts)
    assert version_two.columns[-1] == f"regime_{LOANS}"
    assert "kararlı bir kırılma bulunamadı" in change.answer_tr
    assert evidence["grade"] == EvidenceGrade.INCONCLUSIVE.value
