"""Faz 2: one prompt runs a bounded four-step workflow, each step verified and published.

Implementation gates from `docs/GENEL_CEKIRDEK_FINANS_FAZ_PLANI.md` §5:
four completed steps; each step reads the previous verified version; the parent
chain holds and the final table carries every column; a failing middle step
stops the run with nothing after it; the same prompt gives the same schema and
lineage; a repeated command does not publish again; the model cannot change the
steps.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

pytest.importorskip("langgraph.checkpoint.sqlite")

from peanottsmor.contracts import (  # noqa: E402
    ActiveArtifactRef,
    ExecuteSelection,
    ExecutionStatus,
    QuestionRequest,
)
from peanottsmor.evidence import ArtifactStore  # noqa: E402
from peanottsmor.llm.selector import SelectorOutcome  # noqa: E402
from peanottsmor.orchestration import answer_question  # noqa: E402
from peanottsmor.orchestration import langgraph_adapter  # noqa: E402
from peanottsmor.scripts.registry import build_registry  # noqa: E402
from peanottsmor.workflows.ratio_change_anomaly import (  # noqa: E402
    CHANGE_COLUMN,
    DENOMINATOR_COLUMN,
    NUMERATOR_COLUMN,
    RATIO_COLUMN,
    SCRIPT_REF,
    STEP_IDS,
    RatioChangeAnomalyParams,
    build_steps,
)

ROOT = Path(__file__).resolve().parents[1]
QUESTION = (
    "2021-01–2026-06 arasında takipteki alacakların toplam kredilere oranını kur, "
    "aylık yüzde-puan farkını hesapla ve sıra dışı ay olup olmadığını tara; varsa göster."
)


class _Selector:
    def __init__(self, arguments: dict[str, object] | None = None) -> None:
        self.arguments = arguments or {"start_month": "2021-01", "end_month": "2026-06"}
        self.menus: list[tuple[str, ...]] = []

    def select(self, request, descriptors, active_metadata):
        self.menus.append(tuple(item.script_ref.script_id for item in descriptors))
        return SelectorOutcome(
            decision=ExecuteSelection(
                decision="execute", script_ref=SCRIPT_REF, arguments=self.arguments
            )
        )


def _ask(tmp_path: Path, selector=None, *, command_id: str = "cmd_wf", store=None):
    store = store or ArtifactStore(ROOT, artifact_root=tmp_path / "a", temp_root=tmp_path / "t")
    answer = answer_question(
        QuestionRequest(question_tr=QUESTION),
        selector=selector or _Selector(),
        registry=build_registry(),
        artifact_store=store,
        repo_root=ROOT,
        database_path=tmp_path / "orchestrator.sqlite3",
        run_id=f"run_{command_id}",
        session_id="sess_wf",
        command_id=command_id,
    )
    return answer, store


def _versions(store: ArtifactStore) -> list[Path]:
    return sorted(store.root.glob("*/v*"))


def test_the_workflow_is_on_the_menu_and_its_steps_come_from_code() -> None:
    registry = build_registry()
    assert SCRIPT_REF.script_id in {item.script_ref.script_id for item in registry.selectable()}
    assert SCRIPT_REF.script_id not in {
        item.script_ref.script_id for item in registry.descriptors()
    }
    steps = build_steps(RatioChangeAnomalyParams())
    assert tuple(step.step_id for step in steps) == STEP_IDS
    assert [step.script_ref.script_id for step in steps] == [
        "build_registered_series_table",
        "apply_operator_to_active_table",
        "apply_operator_to_active_table",
        "anomaly",
    ]
    # Every step after the first reads exactly the step before it.
    for previous, step in zip(steps, steps[1:]):
        assert [binding.source_step_id for binding in step.input_bindings] == [previous.step_id]


@pytest.mark.parametrize(
    "arguments",
    [
        {"start_month": "2021-01", "end_month": "2026-06", "steps": ["anything"]},
        {"start_month": "2021-01", "end_month": "2026-06", "formula": "a/b"},
        {"start_month": "2026-06", "end_month": "2021-01"},
    ],
)
def test_the_model_cannot_add_steps_formulas_or_a_broken_window(tmp_path, arguments) -> None:
    answer, store = _ask(tmp_path, _Selector(arguments))
    assert answer.error_code == "arguments_invalid"
    assert _versions(store) == []


def test_one_prompt_runs_four_verified_steps_as_a_version_chain(tmp_path) -> None:
    selector = _Selector()
    answer, store = _ask(tmp_path, selector)

    # Two axes: the workflow completed (OK, four verified versions) and its
    # finding keeps its own grade -- on these 65 months no month passes the
    # registered threshold, which stays an `inconclusive` finding in evidence.
    assert answer.error_code is None, answer.answer_tr
    assert answer.status is ExecutionStatus.OK
    assert SCRIPT_REF.script_id in selector.menus[0]
    versions = _versions(store)
    assert len(versions) == 4
    assert len({path.parent.name for path in versions}) == 1, "one artifact, four versions"

    for number, path in enumerate(versions, start=1):
        evidence = json.loads((path / "evidence.json").read_text(encoding="utf-8"))
        record = evidence["workflow"]
        assert record["step_id"] == STEP_IDS[number - 1]
        assert record["step_index"] == number and record["step_count"] == 4
        # Each step records the verified versions it was built on.
        assert [item["version"] for item in record["previous_steps"]] == list(range(1, number))
        checks = evidence["verification"]["checks"]
        assert not [check for check in checks if check["status"] in {"failed", "not_testable"}]

    final = store.load(ActiveArtifactRef(artifact_id=versions[-1].parent.name, version=4))
    for column in (NUMERATOR_COLUMN, DENOMINATOR_COLUMN, RATIO_COLUMN, CHANGE_COLUMN):
        assert column in final.columns
    assert any(column.startswith("anomaly") for column in final.columns)
    assert final.parent is not None and final.parent.version == 3
    assert answer.answer_tr.startswith("4 adımlı iş akışı tamamlandı")
    last = json.loads((versions[-1] / "evidence.json").read_text(encoding="utf-8"))
    assert last["grade"] == "inconclusive"
    assert {claim["grade"] for claim in last["claims"]} == {"inconclusive"}
    assert any("aykırı ay bulunamadı" in line for line in answer.answer_tr.splitlines())
    # The replayed answer (read back from result.json) says the same.
    result = json.loads((versions[-1] / "result.json").read_text(encoding="utf-8"))
    assert result["status"] == "ok"


def test_a_failing_middle_step_publishes_nothing_after_it(tmp_path, monkeypatch) -> None:
    real_execute = langgraph_adapter.execute_recipe

    def tampered(**kwargs):
        payload = real_execute(**kwargs)
        if kwargs["selection"].arguments.get("operation") == "delta":
            rows = [dict(row) for row in payload.table_rows]
            rows[5][CHANGE_COLUMN] = 999.0
            payload = payload.model_copy(update={"table_rows": rows})
        return payload

    monkeypatch.setattr(langgraph_adapter, "execute_recipe", tampered)
    answer, store = _ask(tmp_path)

    assert answer.error_code is not None
    assert "3. adımı" in answer.answer_tr
    # Steps 1 and 2 verified and stay as evidence; step 3 and 4 never published.
    assert len(_versions(store)) == 2


def test_the_same_prompt_gives_the_same_schema_and_lineage(tmp_path) -> None:
    first, first_store = _ask(tmp_path / "one")
    second, second_store = _ask(tmp_path / "two")

    def shape(store):
        rows = []
        for path in _versions(store):
            meta = json.loads((path / "result.json").read_text(encoding="utf-8"))
            header = (path / "table.csv").read_text(encoding="utf-8").splitlines()[0]
            rows.append((meta["selected_script"]["script_id"], header))
        return rows

    assert first.status is second.status is ExecutionStatus.OK
    assert shape(first_store) == shape(second_store)


def test_a_repeated_command_does_not_publish_again(tmp_path) -> None:
    first, store = _ask(tmp_path)
    before = _versions(store)
    again, _ = _ask(tmp_path, store=store)
    assert again.answer_tr == first.answer_tr
    assert _versions(store) == before


def test_the_trace_of_the_final_version_shows_the_four_step_chain(tmp_path) -> None:
    from peanottsmor.orchestration.trace import build_run_trace
    from peanottsmor.ui.trace_view import trace_lines

    answer, store = _ask(tmp_path)
    final = _versions(store)[-1]
    trace = build_run_trace(
        artifact_store=store,
        artifact=ActiveArtifactRef(artifact_id=final.parent.name, version=4),
        database_path=tmp_path / "orchestrator.sqlite3",
    )
    assert trace.workflow_id == f"{SCRIPT_REF.script_id}@{SCRIPT_REF.version}"
    assert trace.workflow_step == "4/4"
    assert trace.workflow_steps == tuple(
        f"{step_id} → v{number}" for number, step_id in enumerate(STEP_IDS, start=1)
    )
    lines = trace_lines(trace)
    assert f"İş akışı: {trace.workflow_id} · adım 4/4" in lines
    assert "İş akışı tamamlandı · 4/4 adım doğrulandı" in lines
    assert "Bulgu: inconclusive" in lines
    assert "  4. s4_anomaly → v4" in lines
    # The medallion card shows too: step 1 read no Gold, but the chain is intact.
    assert trace.parent_version == 3
