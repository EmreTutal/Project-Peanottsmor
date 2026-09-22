"""Each anomaly verifier is shown a result that is wrong on purpose."""

from __future__ import annotations

import csv
import tempfile
from pathlib import Path

import pytest

from peanottsmor.analytics.anomaly import AnomalyParams, SCRIPT_REF, detect_anomalies
from peanottsmor.contracts import ActiveArtifactRef, ExecutionStatus
from peanottsmor.contracts.common import AssertionStatus
from peanottsmor.evidence import ArtifactStore
from peanottsmor.tools.anomaly import VERIFIER_IDS
from peanottsmor.tools._analytics import ToolInvocation
from peanottsmor.verification import (
    VERIFIERS,
    require_registered_verifiers,
    verify_tool_payload,
)
from peanottsmor.verification import anomaly as an
from peanottsmor.verification.base import VerificationInput
from peanottsmor.verification.values import anomaly_values

from tests.support.analytics import (
    DERIVED, ROOT, SALES, SHIFT_INDEX, SPIKE_INDEX, context, dataset_rows, month_starts, noise,
    shifted_series, spike_series, stringified, synthetic_rows,
)


SPIKE_MONTH = month_starts()[SPIKE_INDEX][:7]
FLAG = f"anomaly_{DERIVED}"
SCORE = f"anomaly_score_{DERIVED}"


class _Template:
    verifier_ids = VERIFIER_IDS
    satisfies_requirement_ids = ("R_anomalies",)
    requires_active_artifact = True


PLAN_TEMPLATES = {"anomaly": _Template()}


def verify_recipe_payload(**kwargs):
    return verify_tool_payload(value_extractor=anomaly_values, **kwargs)


def spike_rows():
    return synthetic_rows({DERIVED: spike_series()})


@pytest.fixture(scope="module")
def spike_payload():
    return detect_anomalies(AnomalyParams(column=DERIVED, transform="none"), context(spike_rows()))


@pytest.fixture(scope="module")
def sales_payload():
    return detect_anomalies(AnomalyParams(column=SALES), context(dataset_rows()))


@pytest.fixture(scope="module")
def regime_payload():
    regimes = [1] * SHIFT_INDEX + [2] * (66 - SHIFT_INDEX)
    rows = synthetic_rows({DERIVED: shifted_series(), f"regime_{DERIVED}": regimes})
    return detect_anomalies(AnomalyParams(column=DERIVED, transform="none"), context(rows)), rows


@pytest.fixture(scope="module")
def small_regime_payload():
    """A regime under MIN_REGIME_GROUP_SIZE, so its months are left unscored."""
    values = spike_series()
    tiny_start = 61
    for index in range(tiny_start, 66):
        values[index] = 1.0
    values[65] = 500.0
    regimes = [1] * tiny_start + [2] * (66 - tiny_start)
    rows = synthetic_rows({DERIVED: values, f"regime_{DERIVED}": regimes})
    return detect_anomalies(AnomalyParams(column=DERIVED, transform="none"), context(rows)), rows


def _input(payload, parent_rows, **overrides) -> VerificationInput:
    fields = {
        "run_id": "run_an",
        "script_ref": SCRIPT_REF,
        "arguments": {"column": payload.result.summary["column"]},
        "table_rows": tuple(dict(row) for row in payload.table_rows),
        "summary": dict(payload.result.summary),
        "evidence": dict(payload.evidence),
        "warnings_tr": tuple(payload.result.warnings_tr),
        "sources": tuple(payload.result.sources),
        "parent_rows": parent_rows,
    }
    fields.update(overrides)
    return VerificationInput(**fields)  # type: ignore[arg-type]


def _rows_with(payload, index: int, column: str, value):
    rows = [dict(row) for row in payload.table_rows]
    rows[index][column] = value
    return tuple(rows)


def assert_passed(check) -> None:
    assert check.status is AssertionStatus.PASSED, check.observed
    assert check.failure_code is None


def assert_failed(check, failure_code: str) -> None:
    assert check.status is AssertionStatus.FAILED, check.observed
    assert check.failure_code == failure_code, check.observed


def test_the_tools_own_output_passes_every_check(spike_payload, sales_payload, regime_payload) -> None:
    regime, regime_rows = regime_payload
    for payload, parent in ((spike_payload, spike_rows()), (sales_payload, dataset_rows()), (regime, regime_rows)):
        data = _input(payload, parent)
        assert_passed(an.verify_recompute(data))
        assert_passed(an.verify_parent_columns_unchanged(data))
        assert_passed(an.verify_flag_column_wellformed(data))


def test_a_regime_below_minimum_size_verifies_as_unscored(small_regime_payload) -> None:
    """The verifier must independently agree a too-small regime was left
    unscored -- not just that the recipe's own claim about it is internally
    consistent.
    """

    payload, rows = small_regime_payload
    data = _input(payload, rows)
    assert_passed(an.verify_recompute(data))
    tiny_regime_rows = [
        row for row in payload.table_rows if row.get(f"regime_{DERIVED}") == "2"
    ]
    assert len(tiny_regime_rows) == 5
    # Unscored: the score cell is empty/None (nothing to recompute), but the
    # flag cell is a real 0 -- unscored still means "not flagged".
    assert all(row[FLAG] == 0 and row[SCORE] is None for row in tiny_regime_rows)


def test_a_fabricated_score_inside_a_too_small_regime_is_caught(small_regime_payload) -> None:
    """If a score were published for a regime too small to score, the
    verifier must refuse it rather than trust the recipe's claim.
    """

    payload, rows = small_regime_payload
    tampered = _rows_with(payload, 65, SCORE, "9.999")
    tampered = tuple(
        {**row, FLAG: "1"} if index == 65 else row for index, row in enumerate(tampered)
    )
    data = _input(payload, rows, table_rows=tampered)
    assert_failed(an.verify_recompute(data), "scores_mismatch")


def test_verifiers_are_registered_and_bound_by_the_plan_template() -> None:
    template = PLAN_TEMPLATES["anomaly"]
    assert template.requires_active_artifact is True
    assert set(template.verifier_ids) == {
        an.RECOMPUTE_ID, an.PARENT_COLUMNS_ID, an.FLAG_COLUMN_ID,
        "common.evidence_binding", "common.series_binding",
    }
    require_registered_verifiers(template.verifier_ids)
    assert VERIFIERS[an.RECOMPUTE_ID] is an.verify_recompute


def test_full_report_yields_verified_values_with_units(spike_payload) -> None:
    template = PLAN_TEMPLATES["anomaly"]
    report = verify_recipe_payload(
        run_id="run_an", script_ref=SCRIPT_REF, arguments={"column": DERIVED},
        payload=spike_payload, verifier_ids=template.verifier_ids,
        requirement_ids=template.satisfies_requirement_ids, parent_rows=spike_rows(),
    )
    assert report.safe_to_synthesize
    values = {value.name: value for value in report.verified_values}
    assert values["n_anomalies"].value == 1 and values["n_anomalies"].unit == "count"
    assert values["n_observations"].value == 66
    assert values["anomaly_1_month"].value == SPIKE_MONTH
    assert values["anomaly_1_score"].unit == "robust_z"
    assert isinstance(values["anomaly_1_score"].value, float)
    assert values["column"].value == DERIVED
    assert all(value.computed_by == "anomaly@1.0.0" for value in values.values())


def test_an_inconclusive_result_still_verifies() -> None:
    rows = synthetic_rows({DERIVED: noise()})
    payload = detect_anomalies(AnomalyParams(column=DERIVED, transform="none"), context(rows))
    assert payload.result.status is ExecutionStatus.INCONCLUSIVE
    template = PLAN_TEMPLATES["anomaly"]
    report = verify_recipe_payload(
        run_id="run_an", script_ref=SCRIPT_REF, arguments={"column": DERIVED},
        payload=payload, verifier_ids=template.verifier_ids,
        requirement_ids=template.satisfies_requirement_ids, parent_rows=rows,
    )
    assert report.safe_to_synthesize
    values = {value.name: value for value in report.verified_values}
    assert values["n_anomalies"].value == 0
    assert "anomaly_1_month" not in values


class TestRecompute:
    def test_a_flipped_flag_is_caught(self, spike_payload) -> None:
        data = _input(spike_payload, spike_rows(), table_rows=_rows_with(spike_payload, 5, FLAG, 1))
        assert_failed(an.verify_recompute(data), "flags_mismatch")

    def test_a_changed_score_is_caught(self, spike_payload) -> None:
        original = spike_payload.table_rows[5][SCORE]
        data = _input(spike_payload, spike_rows(), table_rows=_rows_with(spike_payload, 5, SCORE, original + 0.01))
        assert_failed(an.verify_recompute(data), "scores_mismatch")

    def test_a_wrong_listed_month_is_caught(self, spike_payload) -> None:
        summary = dict(spike_payload.result.summary)
        summary["anomalies"] = [{**summary["anomalies"][0], "month": "2021-02"}]
        assert_failed(an.verify_recompute(_input(spike_payload, spike_rows(), summary=summary)), "anomalies_mismatch")

    def test_a_wrong_direction_is_caught(self, spike_payload) -> None:
        summary = dict(spike_payload.result.summary)
        summary["anomalies"] = [{**summary["anomalies"][0], "direction": "down"}]
        assert_failed(an.verify_recompute(_input(spike_payload, spike_rows(), summary=summary)), "anomalies_mismatch")

    def test_a_wrong_count_is_caught(self, spike_payload) -> None:
        summary = {**spike_payload.result.summary, "n_anomalies": 2}
        assert_failed(an.verify_recompute(_input(spike_payload, spike_rows(), summary=summary)), "anomaly_count_mismatch")

    def test_a_different_recorded_threshold_is_not_confirmed(self, spike_payload) -> None:
        summary = {**spike_payload.result.summary, "threshold": 2.0}
        check = an.verify_recompute(_input(spike_payload, spike_rows(), summary=summary))
        assert check.status is AssertionStatus.FAILED
        assert check.failure_code in {"flags_mismatch", "anomaly_count_mismatch"}

    def test_a_recorded_seasonal_step_the_data_contradicts_is_caught(self, sales_payload) -> None:
        summary = {**sales_payload.result.summary, "deseasonalized": False}
        check = an.verify_recompute(_input(sales_payload, dataset_rows(), summary=summary))
        assert check.status is AssertionStatus.FAILED
        assert check.failure_code in {"scores_mismatch", "flags_mismatch"}

    def test_per_regime_claimed_without_a_regime_column_is_caught(self, spike_payload) -> None:
        summary = {**spike_payload.result.summary, "per_regime": True}
        assert_failed(an.verify_recompute(_input(spike_payload, spike_rows(), summary=summary)), "regime_column_missing")

    def test_a_summary_without_the_method_cannot_be_checked(self, spike_payload) -> None:
        summary = {**spike_payload.result.summary, "method": "zscore"}
        assert_failed(an.verify_recompute(_input(spike_payload, spike_rows(), summary=summary)), "summary_incomplete")

    def test_a_scored_cell_outside_the_window_is_caught(self, spike_payload) -> None:
        payload = detect_anomalies(
            AnomalyParams(column=DERIVED, transform="none", start_month="2022-01"), context(spike_rows())
        )
        rows = [dict(row) for row in payload.table_rows]
        rows[0][FLAG], rows[0][SCORE] = 0, 0.0
        assert_failed(an.verify_recompute(_input(payload, spike_rows(), table_rows=tuple(rows))), "cells_outside_window")


class TestParentColumns:
    def test_a_changed_parent_value_is_caught(self, spike_payload) -> None:
        data = _input(spike_payload, spike_rows(), table_rows=_rows_with(spike_payload, 3, DERIVED, "1.0"))
        assert_failed(an.verify_parent_columns_unchanged(data), "parent_column_values_changed")

    def test_a_dropped_row_is_caught(self, spike_payload) -> None:
        data = _input(spike_payload, spike_rows(), table_rows=tuple(dict(row) for row in spike_payload.table_rows[:-1]))
        assert_failed(an.verify_parent_columns_unchanged(data), "row_count_changed")

    def test_a_missing_score_column_is_caught(self, spike_payload) -> None:
        rows = tuple({k: v for k, v in row.items() if k != SCORE} for row in spike_payload.table_rows)
        assert_failed(an.verify_parent_columns_unchanged(_input(spike_payload, spike_rows(), table_rows=rows)), "unexpected_columns_added")

    def test_an_extra_column_is_caught(self, spike_payload) -> None:
        rows = tuple({**row, "extra": 1} for row in spike_payload.table_rows)
        assert_failed(an.verify_parent_columns_unchanged(_input(spike_payload, spike_rows(), table_rows=rows)), "unexpected_columns_added")

    def test_without_a_parent_nothing_can_be_confirmed(self, spike_payload) -> None:
        assert_failed(an.verify_parent_columns_unchanged(_input(spike_payload, None)), "missing_active_artifact")


class TestFlagColumn:
    def test_a_flag_that_contradicts_its_score_is_caught(self, spike_payload) -> None:
        data = _input(spike_payload, spike_rows(), table_rows=_rows_with(spike_payload, 5, FLAG, 1))
        assert_failed(an.verify_flag_column_wellformed(data), "flag_threshold_mismatch")

    def test_a_non_binary_flag_is_caught(self, spike_payload) -> None:
        data = _input(spike_payload, spike_rows(), table_rows=_rows_with(spike_payload, 5, FLAG, 2))
        assert_failed(an.verify_flag_column_wellformed(data), "flag_value_invalid")

    def test_a_flag_without_a_score_is_caught(self, spike_payload) -> None:
        data = _input(spike_payload, spike_rows(), table_rows=_rows_with(spike_payload, 5, SCORE, None))
        assert_failed(an.verify_flag_column_wellformed(data), "flag_score_alignment")

    def test_a_non_numeric_score_is_caught(self, spike_payload) -> None:
        data = _input(spike_payload, spike_rows(), table_rows=_rows_with(spike_payload, 5, SCORE, "x"))
        assert_failed(an.verify_flag_column_wellformed(data), "score_value_invalid")

    def test_a_count_that_disagrees_with_the_flags_is_caught(self, spike_payload) -> None:
        summary = {**spike_payload.result.summary, "n_anomalies": 0}
        assert_failed(an.verify_flag_column_wellformed(_input(spike_payload, spike_rows(), summary=summary)), "anomaly_count_mismatch")

    def test_a_listed_month_that_is_not_flagged_is_caught(self, spike_payload) -> None:
        summary = dict(spike_payload.result.summary)
        summary["anomalies"] = [{**summary["anomalies"][0], "month": "2021-02"}]
        assert_failed(an.verify_flag_column_wellformed(_input(spike_payload, spike_rows(), summary=summary)), "listed_anomalies_mismatch")

    def test_string_cells_from_a_reloaded_csv_are_accepted(self, spike_payload) -> None:
        rows = stringified(spike_payload.table_rows)
        assert_passed(an.verify_flag_column_wellformed(_input(spike_payload, spike_rows(), table_rows=rows)))
        assert_passed(an.verify_recompute(_input(spike_payload, spike_rows(), table_rows=rows)))
        assert_passed(an.verify_parent_columns_unchanged(_input(spike_payload, spike_rows(), table_rows=rows)))


def test_verifiers_pass_on_the_published_csv_and_fail_once_it_is_tampered(spike_payload) -> None:
    with tempfile.TemporaryDirectory() as directory:
        store = ArtifactStore(
            ROOT, artifact_root=Path(directory) / "artifacts", temp_root=Path(directory) / "tmp"
        )
        parent = ActiveArtifactRef(artifact_id="artifact_an", version=1)
        store.publish_analysis(
            run_id="run_an",
            invocation=ToolInvocation(tool_name="anomaly", arguments={"column": DERIVED}),
            payload=spike_payload, parent=parent,
        )
        table_path = store.root / "artifact_an" / "v0002" / "table.csv"
        with table_path.open("r", encoding="utf-8-sig", newline="") as handle:
            published = tuple(csv.DictReader(handle))
        clean = _input(spike_payload, spike_rows(), table_rows=published)
        assert_passed(an.verify_recompute(clean))
        assert_passed(an.verify_parent_columns_unchanged(clean))
        assert_passed(an.verify_flag_column_wellformed(clean))

        tampered = [dict(row) for row in published]
        tampered[SPIKE_INDEX][FLAG] = "0"
        with table_path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(tampered[0]), lineterminator="\n")
            writer.writeheader()
            writer.writerows(tampered)
        with table_path.open("r", encoding="utf-8-sig", newline="") as handle:
            reread = tuple(csv.DictReader(handle))
        dirty = _input(spike_payload, spike_rows(), table_rows=reread)
        assert_failed(an.verify_recompute(dirty), "flags_mismatch")
        assert_failed(an.verify_flag_column_wellformed(dirty), "flag_threshold_mismatch")
        with pytest.raises(Exception):
            store.load(ActiveArtifactRef(artifact_id="artifact_an", version=2))
