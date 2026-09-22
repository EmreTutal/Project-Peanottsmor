"""Regression tests for the opt-in T03 live-evaluation harness."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.evaluate_agent_live import _saved_records, _summarize


def _record(
    scenario_id: str,
    variation_index: int,
    *,
    status: str = "ok",
    planner_calls: int = 5,
    json_errors: int = 0,
    answer_tr: str = "Doğrulanmış yanıt.",
) -> dict[str, object]:
    return {
        "scenario_id": scenario_id,
        "variation_index": variation_index,
        "live_status": "ran",
        "final_status": status,
        "answer_tr": answer_tr,
        "commit": "abc123",
        "planner_calls": planner_calls,
        "json_error_count": json_errors,
        "tool_call_count": 1,
        "argument_error_count": 0,
        "repairs_attempted": 0,
        "repairs_succeeded": 0,
    }


def test_summary_uses_planner_calls_for_json_valid_rate() -> None:
    records = [
        _record("G01", 1, planner_calls=5, json_errors=1),
        _record("G02", 1, planner_calls=5, json_errors=2),
    ]

    summary = _summarize(records)

    assert summary["planner_call_count_total"] == 10
    assert summary["json_error_count_total"] == 3
    assert summary["json_valid_rate"] == 0.7


def test_summary_marks_ninety_percent_target_explicitly() -> None:
    records = [_record("G01", index) for index in range(1, 10)]
    records.append(_record("G02", 1, status="inconclusive"))

    summary = _summarize(records)

    assert summary["final_status_ok_rate"] == 0.9
    assert summary["target_ok_rate_met"] is True


def test_summary_rejects_ok_runs_with_empty_answers() -> None:
    records = [_record("G01", index) for index in range(1, 11)]
    records[0]["answer_tr"] = ""

    summary = _summarize(records)

    assert summary["final_status_ok_rate"] == 1.0
    assert summary["empty_ok_count"] == 1
    assert summary["target_ok_rate_met"] is False


def test_saved_records_rebuilds_full_set_after_partial_rerun(tmp_path: Path) -> None:
    first = _record("G01", 1)
    second = _record("G02", 2)
    for name, payload in (
        ("t03_G01_v1.json", first),
        ("t03_G02_v2.json", second),
        ("t03_G99_v1.json", _record("G99", 1)),
    ):
        (tmp_path / name).write_text(json.dumps(payload), encoding="utf-8")
    (tmp_path / "t03_summary.json").write_text("{}", encoding="utf-8")

    records = _saved_records(tmp_path)

    assert {(item["scenario_id"], item["variation_index"]) for item in records} == {
        ("G01", 1),
        ("G02", 2),
    }
