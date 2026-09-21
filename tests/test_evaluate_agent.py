"""The offline evaluator emits the P05 machine-readable acceptance record."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "evaluate_agent.py"


def test_offline_evaluator_records_real_tool_call_and_not_run_live_status(tmp_path: Path) -> None:
    output = tmp_path / "evaluation.json"
    completed = subprocess.run(
        [sys.executable, str(SCRIPT), "--output", str(output)],
        cwd=ROOT,
        check=False,
        capture_output=True,
        text=True,
        timeout=30,
    )

    assert completed.returncode == 0, completed.stderr
    record = json.loads(output.read_text(encoding="utf-8"))
    assert record["scenario_id"] == "G01"
    assert record["test_mode"] == "offline_scripted"
    assert record["live_status"] == "not_run"
    assert record["status"] == "ok"
    assert record["missing_deliverables"] == []
    assert record["plan_revisions"] == []
    assert record["json_errors"] == []
    assert record["actual_tool_calls"] == [
        {
            "step_index": 2,
            "planned_step_id": "s1",
            "action": "lakehouse",
            "status": "ok",
            "error_code": None,
            "table_ref": "t1",
            "document_ref": None,
        }
    ]
    assert record["duration_ms"] >= 0
