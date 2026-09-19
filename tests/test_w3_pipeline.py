"""Publication checks exercised through the public graph entry point."""

from __future__ import annotations

import json
import tempfile
from dataclasses import replace
from pathlib import Path

import pytest

from peanottsmor.contracts import ExecuteSelection, QuestionRequest, ScriptRef
from peanottsmor.evidence import ArtifactStore
from peanottsmor.llm import SelectorOutcome
from peanottsmor.orchestration import answer_question
from peanottsmor.orchestration.refusal import explain_refusal
from peanottsmor.orchestration.state_store import OrchestratorStateStore
from peanottsmor.scripts.registry import ScriptRegistry, build_registry


ROOT = Path(__file__).resolve().parents[1]
Q01 = ScriptRef(script_id="analyze_housing_credit_rate", version="1.0.0")


@pytest.fixture
def tmp_path():
    temp_root = ROOT / "runtime" / "tmp"
    temp_root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="w3_pipeline_", dir=temp_root) as directory:
        yield Path(directory)


class FixedSelector:
    def select(self, request, descriptors, active_metadata):
        return SelectorOutcome(ExecuteSelection(
            decision="execute", script_ref=Q01,
            arguments={"start_month": "2021-01", "end_month": "2021-02"},
        ))


def _run(tmp_path, alteration):
    base = build_registry()
    q01 = base.lookup(Q01)

    def handler(params, context):
        return alteration(q01.handler(params, context))

    registry = ScriptRegistry(tuple(
        replace(base.lookup(spec.script_ref), handler=handler)
        if spec.script_ref == Q01 else base.lookup(spec.script_ref)
        for spec in base.descriptors()
    ))
    store = ArtifactStore(ROOT, artifact_root=tmp_path / "artifacts", temp_root=tmp_path / "tmp")
    database = tmp_path / "state.sqlite3"
    answer = answer_question(
        QuestionRequest(question_tr="2021 Ocak–Şubat konut kredisi ve faizini göster."),
        selector=FixedSelector(), registry=registry, artifact_store=store,
        repo_root=ROOT, session_id="session_w3", command_id="cmd_w3",
        expected_revision=0, database_path=database,
    )
    return answer, store, OrchestratorStateStore(database).read_session("session_w3")


def test_bad_recipe_sentence_and_missing_caveat_produce_a_correct_verified_answer(tmp_path) -> None:
    def corrupt(payload):
        return payload.model_copy(update={
            "answer_tr": "999 ay incelendi; faiz kredi artışına neden oldu.",
            "result": payload.result.model_copy(update={"warnings_tr": []}),
        })

    answer, store, session = _run(tmp_path, corrupt)
    assert answer.status.value == "ok"
    assert "2 ay incelendi" in answer.answer_tr and "999" not in answer.answer_tr
    assert "neden oldu" not in answer.answer_tr
    assert any("enflasyondan arındırılmamıştır" in warning for warning in answer.warnings_tr)
    assert answer.session_revision == session.revision == 1
    table = next(ref for ref in answer.artifacts if ref.kind == "table")
    evidence = json.loads((store.root / table.artifact_id / "v0001" / "evidence.json").read_text(encoding="utf-8"))
    assert evidence["claims"][0]["text_tr"] == answer.answer_tr
    assert evidence["verified_values"]


def test_corrupt_counter_cannot_publish_or_move_the_session(tmp_path) -> None:
    def corrupt(payload):
        summary = {**payload.result.summary, "rate_decreased_month_count": 999}
        return payload.model_copy(update={"result": payload.result.model_copy(update={"summary": summary})})

    answer, store, session = _run(tmp_path, corrupt)
    assert answer.error_code == "counter_disagreement"
    assert answer.artifacts == [] and not store.root.exists()
    assert answer.session_revision == session.revision == 0


def test_causal_warning_is_blocked_before_publication(tmp_path) -> None:
    def corrupt(payload):
        return payload.model_copy(update={"result": payload.result.model_copy(
            update={"warnings_tr": ["Faiz düşüşü kredi artışına yol açtı."]}
        )})

    answer, store, session = _run(tmp_path, corrupt)
    assert answer.error_code == "claim_rendering_blocked"
    assert answer.artifacts == [] and not store.root.exists()
    assert session.revision == 0
    # GUVENLIK_GUARDRAIL_PLANI.md section 10: only the curated, redacted
    # sentence reaches the user -- not the raw UnsafeSynthesis message
    # (which would otherwise leak internal library wording, e.g. the
    # evidence grade's enum value and the verifier's own phrasing).
    assert answer.answer_tr == explain_refusal("claim_rendering_blocked")
    assert "nedensellik iddiasına izin vermiyor" not in answer.answer_tr
