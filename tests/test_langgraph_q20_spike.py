from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest


pytest.importorskip("langgraph")
pytest.importorskip("langgraph.checkpoint.sqlite")

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "spikes" / "langgraph_q20_resume.py"


def _run(*args: str) -> list[dict[str, object]]:
    completed = subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    return [json.loads(line) for line in completed.stdout.splitlines() if line.strip()]


def test_q20_interrupt_survives_process_restart_and_resumes() -> None:
    temp_root = ROOT / "runtime" / "tmp"
    temp_root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="langgraph_q20_", dir=temp_root) as directory:
        database = Path(directory) / "q20-checkpoints.sqlite3"
        _assert_restart_flow(database)


def _assert_restart_flow(database: Path) -> None:
    common = (
        "--database",
        str(database),
        "--run-id",
        "run_q20_test",
        "--session-id",
        "session_q20_test",
    )

    started = _run("start", *common)
    start_event = started[-1]
    assert start_event["event"] == "start_complete"
    assert start_event["next"] == ["await_clarification"]
    assert start_event["state"]["phase"] == "waiting_for_user"
    assert start_event["state"]["active_artifact"] == {
        "artifact_id": "artifact_q01",
        "version": 2,
    }

    resumed = _run("resume", *common, "--choice", "bist100")
    resume_event = resumed[-1]
    assert resume_event["event"] == "resume_complete"
    assert resume_event["next"] == []
    assert resume_event["state"]["phase"] == "completed"
    assert resume_event["state"]["confirmed_entity"] == "bist100"
    assert resume_event["state"]["revision"] == 1
    assert resumed[0]["event"] == "clarification_node_entered"
    assert started[0]["process_id"] != resumed[0]["process_id"]

    inspected = _run("inspect", *common)
    assert inspected[-1]["state"] == resume_event["state"]
    assert inspected[-1]["checkpoint_id"] == resume_event["checkpoint_id"]

    duplicate = _run("resume", *common, "--choice", "xtumy")
    assert duplicate[-1]["event"] == "resume_noop_terminal"
    assert duplicate[-1]["state"] == resume_event["state"]
    assert duplicate[-1]["checkpoint_id"] == resume_event["checkpoint_id"]
