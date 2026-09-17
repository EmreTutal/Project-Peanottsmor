"""The graph's runtime guarantees, driven across real process boundaries.

W2's acceptance is not "the graph runs". It is that a run recorded by one
process can be read by another, that a resubmitted command does no work, that a
stale screen cannot write, and that a finished run is not re-entered. Each of
those is checked here against a real SQLite file, with a fixture selector so no
model is called.
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

import pytest

from peanottsmor.contracts import QuestionRequest
from peanottsmor.evidence import ArtifactStore


pytest.importorskip("langgraph")
pytest.importorskip("langgraph.checkpoint.sqlite")

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "tests" / "support" / "graph_process.py"

Q01_SCRIPT = "analyze_housing_credit_rate"
Q02_SCRIPT = "deflate_housing_credit"
Q01_ARGUMENTS = json.dumps({"start_month": "2021-01", "end_month": "2025-12"})
Q02_ARGUMENTS = json.dumps({"base_month": "2024-06"})
QUESTION_Q01 = "2021-2025 arası konut kredisi bakiyesi ve faizini aylık göster."
QUESTION_Q02 = "2024 Haziran fiyatlarıyla reel kredi sütunu ekle."


def _call(*args: str) -> dict:
    """Run the helper as its own process and return its single JSON line."""
    completed = subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    lines = [line for line in completed.stdout.splitlines() if line.strip()]
    return json.loads(lines[-1])


@dataclass
class _Workspace:
    directory: Path

    @property
    def database(self) -> Path:
        return self.directory / "orchestrator.sqlite3"

    @property
    def artifacts(self) -> Path:
        return self.directory / "artifacts"

    def run(self, **options: object) -> dict:
        args = [
            "run",
            "--database",
            str(self.database),
            "--artifacts",
            str(self.artifacts),
        ]
        for name, value in options.items():
            if value is None:
                continue
            args += [f"--{name.replace('_', '-')}", str(value)]
        return _call(*args)

    def inspect(self, *, run_id: str, session_id: str) -> dict:
        return _call(
            "inspect",
            "--database",
            str(self.database),
            "--run-id",
            run_id,
            "--session-id",
            session_id,
        )


@dataclass
class _EmptySelector:
    """Stands in where no model call may happen."""

    def select(self, request, descriptors, active_metadata):
        raise AssertionError("a finished run must not call the selector again")


@pytest.fixture
def workspace():
    # Under `runtime/tmp` so a leftover directory lands where the repo already
    # ignores scratch files rather than in the user's temp folder.
    temp_root = ROOT / "runtime" / "tmp"
    temp_root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="w2_graph_", dir=temp_root) as directory:
        yield _Workspace(Path(directory))


def _table(answer: dict) -> dict:
    return next(ref for ref in answer["artifacts"] if ref["kind"] == "table")


def _run_q01(workspace: _Workspace, **overrides: object) -> dict:
    options: dict[str, object] = {
        "run_id": "run_q01",
        "session_id": "sess_1",
        "command_id": "cmd_q01",
        "question": QUESTION_Q01,
        "script": Q01_SCRIPT,
        "arguments": Q01_ARGUMENTS,
    }
    options.update(overrides)
    return workspace.run(**options)


def test_a_second_process_continues_the_table_the_first_one_made(workspace) -> None:
    first = _run_q01(workspace)
    assert first["status"] == "ok"
    assert first["selector_calls"] == 1
    assert first["session_revision"] == 1
    table_v1 = _table(first)

    second = workspace.run(
        run_id="run_q02",
        session_id="sess_1",
        command_id="cmd_q02",
        question=QUESTION_Q02,
        script=Q02_SCRIPT,
        arguments=Q02_ARGUMENTS,
        artifact_id=table_v1["artifact_id"],
        artifact_version=table_v1["version"],
    )
    table_v2 = _table(second)

    assert second["status"] == "ok"
    assert second["session_revision"] == 2
    assert second["selected_script"]["script_id"] == Q02_SCRIPT
    assert table_v2["artifact_id"] == table_v1["artifact_id"]
    assert (table_v1["version"], table_v2["version"]) == (1, 2)
    # Two processes, two runs, one session that knows where it got to.
    assert first["process_id"] != second["process_id"]

    session = workspace.inspect(run_id="run_q02", session_id="sess_1")["session"]
    assert session["revision"] == 2
    assert session["last_run_id"] == "run_q02"
    assert session["active_artifact"] == {
        "artifact_id": table_v2["artifact_id"],
        "version": 2,
    }


def test_the_checkpoint_trace_is_readable_from_another_process(workspace) -> None:
    _run_q01(workspace)
    inspected = workspace.inspect(run_id="run_q01", session_id="sess_1")

    # One checkpoint per node boundary, plus the empty one before any input.
    assert inspected["checkpoint_count"] == 6
    assert inspected["phases"][-1] == "completed"
    assert "recipe_execution" in inspected["phases"]

    final = inspected["final"]
    assert final["step_id"] == f"step_1_{Q01_SCRIPT}"
    assert final["plan_version"] == 1
    assert final["selection"] == {"script_id": Q01_SCRIPT, "version": "1.0.0"}
    assert final["context_package_id"].startswith("ctx_")
    assert final["produced_artifact"]["version"] == 1
    assert final["error_code"] is None
    assert final["completed_step_ids"] == [f"step_1_{Q01_SCRIPT}"]


def test_the_checkpoint_holds_the_question_only_as_a_hash(workspace) -> None:
    _run_q01(workspace)
    inspected = workspace.inspect(run_id="run_q01", session_id="sess_1")
    stored = json.dumps(inspected["final"], ensure_ascii=False)
    assert QUESTION_Q01 not in stored
    assert "konut kredisi" not in stored.lower()
    assert len(inspected["final"]["question_sha256"]) == 64
    assert "document.bin" not in stored
    assert "<html" not in stored
    assert "</html>" not in stored


def test_a_resubmitted_command_does_no_work_in_a_new_process(workspace) -> None:
    first = _run_q01(workspace)
    table = _table(first)

    # No `--script`, so the fixture selector holds no decision and raises if the
    # graph asks it for one. Reaching an answer proves nothing was re-executed.
    replay = _run_q01(workspace, run_id="run_q01_retry", script=None, arguments=None)

    assert replay["selector_calls"] == 0
    assert replay["status"] == "ok"
    assert _table(replay) == table
    # The replay answers from the first run, and says so.
    assert replay["run_id"] == "run_q01"

    session = workspace.inspect(run_id="run_q01", session_id="sess_1")["session"]
    assert session["revision"] == 1


def test_a_command_from_a_stale_screen_is_refused(workspace) -> None:
    _run_q01(workspace)

    stale = workspace.run(
        run_id="run_stale",
        session_id="sess_1",
        command_id="cmd_stale",
        question=QUESTION_Q02,
        script=Q02_SCRIPT,
        arguments=Q02_ARGUMENTS,
        expected_revision=0,
    )

    assert stale["status"] == "invalid"
    assert stale["error_code"] == "revision_conflict"
    assert stale["artifacts"] == []
    assert stale["selector_calls"] == 0
    assert stale["session_revision"] == 1

    session = workspace.inspect(run_id="run_q01", session_id="sess_1")["session"]
    assert session["revision"] == 1
    assert session["last_run_id"] == "run_q01"


def test_a_finished_run_is_not_re_entered(workspace) -> None:
    from langgraph.checkpoint.sqlite import SqliteSaver

    from peanottsmor.orchestration.langgraph_adapter import (
        RunDependencies,
        _RunCarrier,
        build_orchestrator_graph,
    )
    from peanottsmor.scripts.registry import build_registry

    _run_q01(workspace)

    def checkpoint_count() -> int:
        with SqliteSaver.from_conn_string(str(workspace.database)) as saver:
            return len(list(saver.list({"configurable": {"thread_id": "run_q01"}})))

    before = checkpoint_count()
    deps = RunDependencies(
        request=QuestionRequest(question_tr=QUESTION_Q01),
        selector=_EmptySelector(),
        registry=build_registry(),
        artifact_store=ArtifactStore(
            ROOT,
            artifact_root=workspace.artifacts,
            temp_root=workspace.artifacts / "tmp",
        ),
        repo_root=ROOT,
    )
    carrier = _RunCarrier()
    with SqliteSaver.from_conn_string(str(workspace.database)) as saver:
        graph = build_orchestrator_graph(deps, carrier, saver)
        state = graph.invoke(None, config={"configurable": {"thread_id": "run_q01"}})

    assert state["phase"] == "completed"
    assert checkpoint_count() == before
    # No node ran: the selector would have raised, and nothing was carried out.
    assert carrier.answer is None


def test_an_invented_script_stops_without_publishing(workspace) -> None:
    # A name nobody registered is a question the system does not support. The
    # earlier execution path reported `script_not_registered` here, because the
    # registry lookup happened first; plan compilation now separates the two
    # cases, and a wrong version of a real script keeps that older code.
    refused = workspace.run(
        run_id="run_bad",
        session_id="sess_1",
        command_id="cmd_bad",
        question="BIST 100 verisini getir",
        script="make_it_up",
        arguments="{}",
    )

    assert refused["status"] == "invalid"
    assert refused["error_code"] == "unsupported_question"
    assert refused["artifacts"] == []

    inspected = workspace.inspect(run_id="run_bad", session_id="sess_1")
    assert inspected["final"]["phase"] == "inconclusive"
    assert inspected["final"]["error_code"] == "unsupported_question"
    # A failed run leaves the session where it was.
    assert inspected["session"]["revision"] == 0


def test_a_registered_script_at_an_unknown_version_is_refused() -> None:
    # Kept as a unit check rather than a subprocess run: the refusal happens in
    # plan compilation, and spending two processes to see it buys nothing.
    from peanottsmor.contracts import ScriptRef
    from peanottsmor.orchestration.engine import PlanCompilationError, compile_plan

    with pytest.raises(PlanCompilationError) as refused:
        compile_plan(
            run_id="run_1",
            script_ref=ScriptRef(script_id=Q01_SCRIPT, version="9.9.9"),
            arguments={},
            has_active_artifact=False,
        )
    assert refused.value.reason_code == "script_not_registered"


def test_a_continuation_without_an_active_table_is_refused(workspace) -> None:
    refused = workspace.run(
        run_id="run_no_table",
        session_id="sess_1",
        command_id="cmd_no_table",
        question=QUESTION_Q02,
        script=Q02_SCRIPT,
        arguments=Q02_ARGUMENTS,
    )

    assert refused["status"] == "invalid"
    assert refused["error_code"] == "missing_context"
    assert refused["artifacts"] == []

    inspected = workspace.inspect(run_id="run_no_table", session_id="sess_1")
    assert inspected["final"]["phase"] == "inconclusive"
    assert inspected["session"]["revision"] == 0


def test_the_same_selection_produces_a_stable_execution_fingerprint(workspace) -> None:
    assert _run_q01(workspace)["status"] == "ok"
    repeated = _run_q01(workspace, run_id="run_q01_again", command_id="cmd_q01_again")
    assert repeated["status"] == "ok"

    fingerprints = {
        workspace.inspect(run_id=run_id, session_id="sess_1")["final"][
            "execution_fingerprint"
        ]
        for run_id in ("run_q01", "run_q01_again")
    }
    # Same script, same arguments, same inputs: one fingerprint, which is what
    # makes a repeated execution detectable rather than merely slow.
    assert len(fingerprints) == 1


def test_product_q20_resumes_in_another_process_and_preserves_the_active_table(workspace) -> None:
    first = _run_q01(workspace)
    table = _table(first)
    asked = workspace.run(
        run_id="run_q20", session_id="sess_1", command_id="cmd_q20",
        question=("BIST 100 endeksinin aylık değişimini hesapla: "
                  "https://www.borsaistanbul.com/endeks/xtumy"),
        expected_revision=1,
    )
    assert asked["selector_calls"] == 0 and asked["artifacts"] == []
    assert asked["error_code"] == "clarification_required"
    assert asked["session_revision"] == 2
    clarification = asked["clarification"]
    resumed = _call(
        "resume", "--database", str(workspace.database),
        "--run-id", "run_q20", "--session-id", "sess_1", "--command-id", "cmd_q20_answer",
        "--clarification-id", clarification["clarification_id"],
        "--resume-token", clarification["resume_token"], "--choice", "bist100",
        "--expected-revision", "2",
    )
    assert asked["process_id"] != resumed["process_id"]
    assert resumed["run_id"] == "run_q20"
    assert resumed["error_code"] == "data_limitation" and resumed["artifacts"] == []
    assert resumed["session_revision"] == 3
    inspected = workspace.inspect(run_id="run_q20", session_id="sess_1")
    assert inspected["final"]["phase"] == "inconclusive"
    assert inspected["final"]["confirmed_facts"] == {"entity": "bist100"}
    assert inspected["final"]["selection"] is None
    assert inspected["final"]["input_artifact"] == {
        "artifact_id": table["artifact_id"], "version": table["version"],
    }
    assert inspected["session"]["active_artifact"] == inspected["final"]["input_artifact"]
    assert inspected["session"]["pending_run_id"] is None


def test_execute_step_loops_typed_tools_without_document_bytes(tmp_path) -> None:
    from peanottsmor.contracts import (
        ExecuteSelection,
        InputBinding,
        Phase,
        QuestionRequest,
        ScriptRef,
        ToolPlanStep,
    )
    from peanottsmor.evidence import ArtifactStore
    from peanottsmor.orchestration.engine import compile_typed_plan
    from peanottsmor.orchestration.graph_state import RunStateModel, to_graph_state
    from peanottsmor.orchestration.langgraph_adapter import (
        RunDependencies,
        _RunCarrier,
        _build_nodes,
        question_sha256,
    )
    from peanottsmor.scripts.registry import build_registry

    plan = compile_typed_plan(
        run_id="run_tools",
        requirement_ids=("R_housing_credit_rate_table",),
        steps=[
            ToolPlanStep(
                step_id="s_search",
                tool_name="web_search",
                arguments={"query": "BDDK"},
                output_key="candidate_id",
            ),
            ToolPlanStep(
                step_id="s_fetch",
                tool_name="web_url",
                output_key="document_artifact_ref",
                input_bindings=(
                    InputBinding(
                        source_step_id="s_search",
                        source_key="candidate_id",
                        target_argument="candidate_id",
                    ),
                ),
            ),
        ],
    )
    deps = RunDependencies(
        request=QuestionRequest(question_tr=QUESTION_Q01),
        selector=_EmptySelector(),
        registry=build_registry(),
        artifact_store=ArtifactStore(
            ROOT,
            artifact_root=tmp_path / "artifacts",
            temp_root=tmp_path / "tmp",
        ),
        repo_root=ROOT,
    )
    carrier = _RunCarrier()
    carrier.plan = plan
    carrier.selection = ExecuteSelection(
        decision="execute",
        script_ref=ScriptRef(script_id=Q01_SCRIPT, version="1.0.0"),
        arguments={},
    )
    _select, _validate, execute_step, _finish = _build_nodes(deps, carrier)
    hashed = question_sha256(QUESTION_Q01)
    initial = to_graph_state(
        RunStateModel(
            run_id="run_tools",
            session_id="sess_tools",
            command_id="cmd_tools",
            domain_revision=0,
            phase=Phase.PLAN_VALIDATION,
            question_sha256=hashed,
            plan_version=1,
            step_id="s_search",
        )
    )
    after_first = execute_step(initial)
    after_second = execute_step(after_first)
    assert after_first["completed_step_ids"] == ["s_search"]
    assert after_second["completed_step_ids"] == ["s_search", "s_fetch"]
    assert after_first["candidate_set_id"]
    assert after_first["last_tool_name"] == "web_search"
    assert after_second["last_tool_name"] == "web_url"
    # Recorder-only web_url does not fetch, so the checkpoint must not invent
    # a document pointer. Recipes publish the real document after I/O.
    assert after_first.get("document_artifact") is None
    assert after_second.get("document_artifact") is None
    dumped = json.dumps(after_second, ensure_ascii=False)
    assert "<html" not in dumped
    assert "document.bin" not in dumped
    assert QUESTION_Q01 not in dumped
    from peanottsmor.orchestration.engine import next_graph_node_after_step

    assert (
        next_graph_node_after_step(
            plan, tuple(after_second["completed_step_ids"]), still_running=True
        )
        == "finish"
    )
