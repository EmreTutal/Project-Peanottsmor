"""Regression tests for the opt-in T03 live-evaluation harness."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from peanottsmor.catalog.evaluation import PhraseCase
from scripts.evaluate_agent_live import (
    _saved_records,
    _summarize,
    _summarize_binding,
    binding_outcome,
    catalog_binding_scenarios,
)
from tests.support.catalog import load_phrase_suite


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


def test_summary_never_passes_a_target_using_mixed_commits() -> None:
    earlier = _record("G01", 1)
    later = _record("G02", 1)
    later["commit"] = "def456"

    summary = _summarize([earlier, later])

    assert summary["commits"] == ["abc123", "def456"]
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


def test_saved_records_for_current_commit_excludes_older_runs(tmp_path: Path) -> None:
    current = _record("G01", 1)
    earlier = _record("G02", 1)
    earlier["commit"] = "def456"
    (tmp_path / "t03_G01_v1.json").write_text(json.dumps(current), encoding="utf-8")
    (tmp_path / "t03_G02_v1.json").write_text(json.dumps(earlier), encoding="utf-8")

    records = _saved_records(tmp_path, commit="abc123")

    assert [(item["scenario_id"], item["commit"]) for item in records] == [
        ("G01", "abc123")
    ]


# --- T04.0 catalog-binding group ------------------------------------------------


def _obs(step: int, action: str, status: str = "ok") -> dict[str, object]:
    return {"step_index": step, "action": action, "status": status}


def _binding_record(
    transcript: list[dict[str, object]],
    series_ids: tuple[str, ...] = (),
    *,
    final_error_code: str | None = None,
) -> dict[str, object]:
    return {
        "transcript": transcript,
        "artifacts": [{"evidence": {"series_ids": list(series_ids)}}] if series_ids else [],
        "final_error_code": final_error_code,
    }


def _phrase_case(category: str, **labels: object) -> PhraseCase:
    return PhraseCase.model_validate(
        {"id": "X01", "group": "test", "phrase": "p", "category": category, **labels}
    )


def test_binding_scenarios_ask_each_reviewed_phrase_once() -> None:
    suite = load_phrase_suite()
    scenarios = catalog_binding_scenarios(suite)

    assert [s.scenario_id for s in scenarios] == [f"CB_{case.id}" for case in suite.cases]
    assert all(len(s.questions) == 1 for s in scenarios)
    assert all(case.phrase in s.questions[0] for case, s in zip(suite.cases, scenarios))


def test_turns_count_to_the_first_successful_read_and_searches_before_it() -> None:
    record = _binding_record(
        [
            _obs(1, "plan"),
            _obs(2, "catalog", "inconclusive"),
            _obs(3, "catalog"),
            _obs(4, "lakehouse", "invalid"),
            _obs(5, "lakehouse"),
            _obs(6, "catalog"),
        ],
        ("bddk.consumer_loans.total",),
    )

    outcome = binding_outcome(
        record, _phrase_case("series", expected=["bddk.consumer_loans.total"])
    )

    assert outcome["turns_to_binding"] == 5
    assert outcome["catalog_searches_before_binding"] == 2
    assert outcome["correct"] is True


@pytest.mark.parametrize(
    ("category", "labels", "read", "correct"),
    [
        ("acceptable_series", {"expected": ["a", "b"]}, ("b",), True),
        ("series", {"expected": ["a"]}, ("z",), False),
        ("multi_series", {"expected": ["a", "b"]}, ("a",), False),
        ("multi_series", {"expected": ["a", "b"]}, ("a", "b"), True),
        ("derived", {"components": ["a", "b"]}, ("a", "b"), True),
        ("derived", {"components": ["a", "b"]}, ("a",), False),
    ],
)
def test_binding_is_judged_by_the_case_category(
    category: str, labels: dict[str, object], read: tuple[str, ...], correct: bool
) -> None:
    record = _binding_record([_obs(1, "plan"), _obs(2, "lakehouse")], read)

    assert binding_outcome(record, _phrase_case(category, **labels))["correct"] is correct


def test_a_none_phrase_is_correct_only_as_a_no_data_stop_without_a_read() -> None:
    stopped = _binding_record([_obs(1, "plan"), _obs(2, "catalog")], final_error_code="no_matching_data")
    read = _binding_record([_obs(1, "plan"), _obs(2, "lakehouse")], ("a",))

    assert binding_outcome(stopped, _phrase_case("none"))["correct"] is True
    assert binding_outcome(stopped, _phrase_case("none"))["turns_to_binding"] is None
    assert binding_outcome(read, _phrase_case("none"))["correct"] is False


def test_binding_summary_reports_median_turns_over_bound_runs_only() -> None:
    def ran(category: str, turns: int | None, correct: bool) -> dict[str, object]:
        return {
            "live_status": "ran",
            "commit": "abc",
            "binding": {"category": category, "turns_to_binding": turns, "correct": correct},
        }

    summary = _summarize_binding(
        [ran("series", 3, True), ran("series", 5, False), ran("none", None, True)]
    )

    assert summary["bound"] == 2
    assert summary["turns_to_binding_median"] == 4
    assert summary["correct"] == 2
    assert summary["by_category"]["series"] == {"ran": 2, "correct": 1, "bound": 2}


def test_a_lakehouse_table_without_evidence_is_judged_by_its_columns() -> None:
    """Live 2026-09-23: lakehouse tables carry no evidence.json, so every
    binding scored `correct=False` with no series read at all."""

    record = {
        "transcript": [_obs(1, "plan"), _obs(2, "lakehouse")],
        "artifacts": [
            {
                "ref": {"kind": "table"},
                "columns": ["period", "bddk_housing_loans_total"],
                "evidence": None,
            }
        ],
    }

    outcome = binding_outcome(record, _phrase_case("series", expected=["bddk.housing_loans.total"]))

    assert outcome["bound_series_ids"] == ["bddk.housing_loans.total"]
    assert outcome["correct"] is True
