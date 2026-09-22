"""Each change_point verifier is shown a result that is wrong on purpose.

The known-good material is the tool's own output on the frozen dataset. Every
test below corrupts one property of it and asserts both that the check fails
and which failure code it names.
"""

from __future__ import annotations

import csv
import tempfile
from pathlib import Path

import pytest

from peanottsmor.analytics.change_detection import ChangePointParams, SCRIPT_REF, detect_change_points
from peanottsmor.analytics.runtime import AnalysisContext as ExecutionContext
from peanottsmor.contracts import ActiveArtifactRef, ExecutionStatus
from peanottsmor.contracts.common import AssertionStatus
from peanottsmor.evidence import ArtifactStore
from peanottsmor.tools.change_detection import VERIFIER_IDS
from peanottsmor.tools._analytics import ToolInvocation
from peanottsmor.verification import (
    VERIFIERS,
    require_registered_verifiers,
    verify_tool_payload,
)
from peanottsmor.verification import change_point as cp
from peanottsmor.verification.base import VerificationInput
from peanottsmor.verification.values import change_point_values

from tests.analytics.test_change_point import LOANS, RATE, context, dataset_rows


ROOT = Path(__file__).resolve().parents[2]
REGIME = f"regime_{RATE}"


class _Template:
    verifier_ids = VERIFIER_IDS
    satisfies_requirement_ids = ("R_change_points",)
    requires_active_artifact = True


PLAN_TEMPLATES = {"change_point": _Template()}


def verify_recipe_payload(**kwargs):
    return verify_tool_payload(value_extractor=change_point_values, **kwargs)


@pytest.fixture(scope="module")
def rate_payload():
    return detect_change_points(ChangePointParams(column=RATE), context(dataset_rows()))


@pytest.fixture(scope="module")
def loans_payload():
    return detect_change_points(
        ChangePointParams(column=LOANS, penalty=10.0), context(dataset_rows())
    )


def _input(payload, **overrides) -> VerificationInput:
    fields = {
        "run_id": "run_cp",
        "script_ref": SCRIPT_REF,
        "arguments": {"column": payload.result.summary["column"]},
        "table_rows": tuple(dict(row) for row in payload.table_rows),
        "summary": dict(payload.result.summary),
        "evidence": dict(payload.evidence),
        "warnings_tr": tuple(payload.result.warnings_tr),
        "sources": tuple(payload.result.sources),
        "parent_rows": dataset_rows(),
    }
    fields.update(overrides)
    return VerificationInput(**fields)  # type: ignore[arg-type]


def _rows_with(payload, index: int, column: str, value):
    rows = [dict(row) for row in payload.table_rows]
    rows[index][column] = value
    return tuple(rows)


def _parent_with(index: int, column: str, value):
    rows = [dict(row) for row in dataset_rows()]
    rows[index][column] = value
    return tuple(rows)


def assert_passed(check) -> None:
    assert check.status is AssertionStatus.PASSED, check.observed
    assert check.failure_code is None


def assert_failed(check, failure_code: str) -> None:
    assert check.status is AssertionStatus.FAILED, check.observed
    assert check.failure_code == failure_code, check.observed


def test_the_tools_own_output_passes_every_check(rate_payload, loans_payload) -> None:
    for payload in (rate_payload, loans_payload):
        data = _input(payload)
        assert_passed(cp.verify_recompute(data))
        assert_passed(cp.verify_parent_columns_unchanged(data))
        assert_passed(cp.verify_regime_column_wellformed(data))


def test_verifiers_are_registered_and_bound_by_the_plan_template() -> None:
    template = PLAN_TEMPLATES["change_point"]
    assert template.requires_active_artifact is True
    assert set(template.verifier_ids) == {
        cp.RECOMPUTE_ID, cp.PARENT_COLUMNS_ID, cp.REGIME_COLUMN_ID,
        "common.evidence_binding", "common.series_binding",
    }
    require_registered_verifiers(template.verifier_ids)
    assert VERIFIERS[cp.RECOMPUTE_ID] is cp.verify_recompute


def test_full_report_yields_verified_values_with_units(rate_payload) -> None:
    template = PLAN_TEMPLATES["change_point"]
    report = verify_recipe_payload(
        run_id="run_cp", script_ref=SCRIPT_REF, arguments={"column": RATE},
        payload=rate_payload, verifier_ids=template.verifier_ids,
        requirement_ids=template.satisfies_requirement_ids, parent_rows=dataset_rows(),
    )
    assert report.safe_to_synthesize
    values = {value.name: value for value in report.verified_values}
    assert values["n_breakpoints"].value == 1 and values["n_breakpoints"].unit == "count"
    assert values["n_stable_breakpoints"].value == 1
    assert values["n_observations"].value == 66
    assert values["breakpoint_1_month"].value == "2023-07"
    assert values["breakpoint_1_month"].unit == "YYYY-MM"
    assert values["column"].value == RATE and values["column"].unit == "column_id"
    assert values["start_month"].value == "2021-01" and values["end_month"].value == "2026-06"
    assert isinstance(values["segment_1_mean_original"].value, float)
    assert values["segment_1_mean_original"].unit == "percent"
    assert values["segment_2_mean_original"].value > values["segment_1_mean_original"].value
    assert all(value.computed_by == "change_point@1.0.0" for value in values.values())
    assert all(value.artifact_ref == rate_payload.evidence["evidence_id"] for value in values.values())


def test_an_inconclusive_result_still_verifies(loans_payload) -> None:
    assert loans_payload.result.status is ExecutionStatus.INCONCLUSIVE
    template = PLAN_TEMPLATES["change_point"]
    report = verify_recipe_payload(
        run_id="run_cp", script_ref=SCRIPT_REF, arguments={"column": LOANS},
        payload=loans_payload, verifier_ids=template.verifier_ids,
        requirement_ids=template.satisfies_requirement_ids, parent_rows=dataset_rows(),
    )
    assert report.safe_to_synthesize
    values = {value.name: value for value in report.verified_values}
    assert values["n_stable_breakpoints"].value == 0
    assert values["n_breakpoints"].value >= 1


class TestRecompute:
    def test_a_tampered_cell_moves_a_segment_mean(self, rate_payload) -> None:
        # The same cell is changed in the parent, so only the arithmetic is wrong.
        data = _input(
            rate_payload,
            table_rows=_rows_with(rate_payload, 10, RATE, "19.50"),
            parent_rows=_parent_with(10, RATE, "19.50"),
        )
        assert_failed(cp.verify_recompute(data), "segment_means_mismatch")

    def test_a_tampered_cell_that_moves_the_break_is_caught(self, rate_payload) -> None:
        rows = [dict(row) for row in rate_payload.table_rows]
        parent = [dict(row) for row in dataset_rows()]
        for index in range(20, 30):
            rows[index][RATE] = parent[index][RATE] = "45.0"
        data = _input(rate_payload, table_rows=tuple(rows), parent_rows=tuple(parent))
        assert_failed(cp.verify_recompute(data), "breakpoints_mismatch")

    def test_a_wrong_breakpoint_month_is_caught(self, rate_payload) -> None:
        summary = {**rate_payload.result.summary, "breakpoints": [{"month": "2023-08", "stable": True}]}
        assert_failed(cp.verify_recompute(_input(rate_payload, summary=summary)), "breakpoints_mismatch")

    def test_an_invented_extra_breakpoint_is_caught(self, rate_payload) -> None:
        summary = {
            **rate_payload.result.summary,
            "breakpoints": [{"month": "2023-07", "stable": True}, {"month": "2025-01", "stable": True}],
        }
        assert_failed(cp.verify_recompute(_input(rate_payload, summary=summary)), "breakpoints_mismatch")

    def test_a_wrong_stability_flag_is_caught(self, rate_payload) -> None:
        summary = {**rate_payload.result.summary, "breakpoints": [{"month": "2023-07", "stable": False}]}
        assert_failed(cp.verify_recompute(_input(rate_payload, summary=summary)), "stability_mismatch")

    def test_a_wrong_stable_count_is_caught(self, rate_payload) -> None:
        summary = {**rate_payload.result.summary, "n_stable_breakpoints": 0}
        assert_failed(cp.verify_recompute(_input(rate_payload, summary=summary)), "stability_mismatch")

    def test_a_wrong_observation_count_is_caught(self, rate_payload) -> None:
        summary = {**rate_payload.result.summary, "n_observations": 65}
        assert_failed(cp.verify_recompute(_input(rate_payload, summary=summary)), "observation_count_mismatch")

    def test_a_different_recorded_penalty_is_not_confirmed(self, loans_payload) -> None:
        summary = {**loans_payload.result.summary, "penalty": 5.0}
        assert_failed(cp.verify_recompute(_input(loans_payload, summary=summary)), "breakpoints_mismatch")

    def test_a_recorded_transform_the_data_contradicts_is_caught(self, rate_payload) -> None:
        summary = {**rate_payload.result.summary, "transform": "pct_change"}
        check = cp.verify_recompute(_input(rate_payload, summary=summary))
        assert check.status is AssertionStatus.FAILED
        assert check.failure_code in {"observation_count_mismatch", "breakpoints_mismatch"}

    def test_a_summary_without_the_method_cannot_be_checked(self, rate_payload) -> None:
        summary = {**rate_payload.result.summary, "method": "cusum"}
        assert_failed(cp.verify_recompute(_input(rate_payload, summary=summary)), "summary_incomplete")

    def test_an_unreadable_window_cell_is_caught(self, rate_payload) -> None:
        data = _input(
            rate_payload,
            table_rows=_rows_with(rate_payload, 3, RATE, ""),
            parent_rows=_parent_with(3, RATE, ""),
        )
        assert_failed(cp.verify_recompute(data), "window_unreadable")


class TestParentColumns:
    def test_a_changed_parent_value_is_caught(self, rate_payload) -> None:
        data = _input(rate_payload, table_rows=_rows_with(rate_payload, 5, LOANS, "1.0"))
        assert_failed(cp.verify_parent_columns_unchanged(data), "parent_column_values_changed")

    def test_a_numerically_equal_but_reformatted_value_is_still_a_change(self, rate_payload) -> None:
        original = rate_payload.table_rows[5][LOANS]
        reformatted = f"{float(original):.3f}"
        assert reformatted != original
        data = _input(rate_payload, table_rows=_rows_with(rate_payload, 5, LOANS, reformatted))
        assert_failed(cp.verify_parent_columns_unchanged(data), "parent_column_values_changed")

    def test_a_dropped_row_is_caught(self, rate_payload) -> None:
        data = _input(rate_payload, table_rows=tuple(dict(row) for row in rate_payload.table_rows[:-1]))
        assert_failed(cp.verify_parent_columns_unchanged(data), "row_count_changed")

    def test_a_dropped_column_is_caught(self, rate_payload) -> None:
        rows = tuple({k: v for k, v in row.items() if k != LOANS} for row in rate_payload.table_rows)
        assert_failed(cp.verify_parent_columns_unchanged(_input(rate_payload, table_rows=rows)), "parent_columns_dropped")

    def test_a_second_added_column_is_caught(self, rate_payload) -> None:
        rows = tuple({**row, "extra": 1} for row in rate_payload.table_rows)
        assert_failed(cp.verify_parent_columns_unchanged(_input(rate_payload, table_rows=rows)), "unexpected_columns_added")

    def test_without_a_parent_nothing_can_be_confirmed(self, rate_payload) -> None:
        assert_failed(cp.verify_parent_columns_unchanged(_input(rate_payload, parent_rows=None)), "missing_active_artifact")


class TestRegimeColumn:
    def test_a_jump_in_ids_is_caught(self, rate_payload) -> None:
        data = _input(rate_payload, table_rows=_rows_with(rate_payload, 40, REGIME, 5))
        assert_failed(cp.verify_regime_column_wellformed(data), "regime_ids_not_contiguous")

    def test_a_decrease_is_caught(self, rate_payload) -> None:
        data = _input(rate_payload, table_rows=_rows_with(rate_payload, 40, REGIME, 1))
        assert_failed(cp.verify_regime_column_wellformed(data), "regime_ids_not_contiguous")

    def test_a_hole_in_the_block_is_caught(self, rate_payload) -> None:
        data = _input(rate_payload, table_rows=_rows_with(rate_payload, 20, REGIME, None))
        assert_failed(cp.verify_regime_column_wellformed(data), "regime_block_not_contiguous")

    def test_a_non_integer_label_is_caught(self, rate_payload) -> None:
        data = _input(rate_payload, table_rows=_rows_with(rate_payload, 20, REGIME, "x"))
        assert_failed(cp.verify_regime_column_wellformed(data), "regime_value_invalid")

    def test_a_zero_label_is_caught(self, rate_payload) -> None:
        data = _input(rate_payload, table_rows=_rows_with(rate_payload, 0, REGIME, 0))
        assert_failed(cp.verify_regime_column_wellformed(data), "regime_value_invalid")

    def test_a_missing_regime_column_is_caught(self, rate_payload) -> None:
        rows = tuple({k: v for k, v in row.items() if k != REGIME} for row in rate_payload.table_rows)
        assert_failed(cp.verify_regime_column_wellformed(_input(rate_payload, table_rows=rows)), "regime_column_missing")

    def test_a_label_count_that_disagrees_with_the_summary_is_caught(self, rate_payload) -> None:
        summary = {**rate_payload.result.summary, "n_observations": 65}
        assert_failed(cp.verify_regime_column_wellformed(_input(rate_payload, summary=summary)), "regime_count_mismatch")

    def test_labels_outside_the_declared_window_are_caught(self, rate_payload) -> None:
        summary = {**rate_payload.result.summary, "start_month": "2021-02"}
        assert_failed(cp.verify_regime_column_wellformed(_input(rate_payload, summary=summary)), "regime_outside_window")

    def test_an_increment_that_is_not_a_reported_break_is_caught(self, rate_payload) -> None:
        summary = {**rate_payload.result.summary, "breakpoints": [{"month": "2023-08", "stable": True}]}
        assert_failed(cp.verify_regime_column_wellformed(_input(rate_payload, summary=summary)), "regime_breakpoints_mismatch")

    def test_string_labels_from_a_reloaded_csv_are_accepted(self, rate_payload) -> None:
        rows = tuple(
            {key: "" if value is None else str(value) for key, value in row.items()}
            for row in rate_payload.table_rows
        )
        assert_passed(cp.verify_regime_column_wellformed(_input(rate_payload, table_rows=rows)))
        assert_passed(cp.verify_recompute(_input(rate_payload, table_rows=rows)))
        assert_passed(cp.verify_parent_columns_unchanged(_input(rate_payload, table_rows=rows)))


def test_verifiers_pass_on_the_published_csv_and_fail_once_it_is_tampered(rate_payload) -> None:
    with tempfile.TemporaryDirectory() as directory:
        store = ArtifactStore(
            ROOT, artifact_root=Path(directory) / "artifacts", temp_root=Path(directory) / "tmp"
        )
        parent = ActiveArtifactRef(artifact_id="artifact_cp", version=1)
        store.publish_analysis(
            run_id="run_cp",
            invocation=ToolInvocation(tool_name="change_detection", arguments={"column": RATE}),
            payload=rate_payload, parent=parent,
        )
        table_path = store.root / "artifact_cp" / "v0002" / "table.csv"
        with table_path.open("r", encoding="utf-8-sig", newline="") as handle:
            published = tuple(csv.DictReader(handle))
        clean = _input(rate_payload, table_rows=published)
        assert_passed(cp.verify_recompute(clean))
        assert_passed(cp.verify_parent_columns_unchanged(clean))
        assert_passed(cp.verify_regime_column_wellformed(clean))

        tampered = [dict(row) for row in published]
        tampered[30][RATE] = "18.00"
        with table_path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(tampered[0]), lineterminator="\n")
            writer.writeheader()
            writer.writerows(tampered)
        with table_path.open("r", encoding="utf-8-sig", newline="") as handle:
            reread = tuple(csv.DictReader(handle))
        dirty = _input(rate_payload, table_rows=reread)
        assert_failed(cp.verify_parent_columns_unchanged(dirty), "parent_column_values_changed")
        check = cp.verify_recompute(dirty)
        assert check.status is AssertionStatus.FAILED
        assert check.failure_code in {"segment_means_mismatch", "breakpoints_mismatch"}
        # The store itself refuses to load a version whose bytes no longer match.
        with pytest.raises(Exception):
            store.load(ActiveArtifactRef(artifact_id="artifact_cp", version=2))
