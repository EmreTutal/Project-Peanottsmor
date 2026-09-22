"""Each lagged_association verifier is shown a result that is wrong on purpose."""

from __future__ import annotations

import csv
import tempfile
from pathlib import Path

import pytest

from peanottsmor.analytics.causality import LaggedAssociationParams, SCRIPT_REF, analyze_lagged_association
from peanottsmor.contracts import ActiveArtifactRef
from peanottsmor.contracts.common import AssertionStatus
from peanottsmor.evidence import ArtifactStore
from peanottsmor.tools.causality import VERIFIER_IDS
from peanottsmor.tools._analytics import ToolInvocation
from peanottsmor.verification import (
    VERIFIERS,
    require_registered_verifiers,
    verify_tool_payload,
)
from peanottsmor.verification import lagged_association as la
from peanottsmor.verification.base import VerificationInput
from peanottsmor.verification.values import lagged_association_values

from tests.support.analytics import (
    CAUSE, EFFECT, HYPOTHESIS, LOANS, RATE, ROOT, context, dataset_rows, lagged_pair,
    pair_rows as rows_of, stringified,
)


class _Template:
    verifier_ids = VERIFIER_IDS
    satisfies_requirement_ids = ("R_lagged_association",)
    requires_active_artifact = True


PLAN_TEMPLATES = {"lagged_association": _Template()}


def verify_recipe_payload(**kwargs):
    return verify_tool_payload(value_extractor=lagged_association_values, **kwargs)


def _params(**overrides):
    base = {
        "cause_column": CAUSE, "effect_column": EFFECT, "hypothesis_tr": HYPOTHESIS,
        "claim_level": "association", "transform": "none",
    }
    return LaggedAssociationParams(**{**base, **overrides})


@pytest.fixture(scope="module")
def supported():
    rows = rows_of(*lagged_pair())
    return analyze_lagged_association(_params(), context(rows)), rows


@pytest.fixture(scope="module")
def real():
    rows = dataset_rows()
    params = _params(cause_column=RATE, effect_column=LOANS, claim_level="causal", transform="auto")
    return analyze_lagged_association(params, context(rows)), rows


@pytest.fixture(scope="module")
def not_testable():
    cause, effect = lagged_pair()
    rows = rows_of(cause, [*effect[:20], *([None] * 46)])
    return analyze_lagged_association(_params(), context(rows)), rows


def _input(payload, parent_rows, **overrides) -> VerificationInput:
    summary = payload.result.summary
    fields = {
        "run_id": "run_la",
        "script_ref": SCRIPT_REF,
        "arguments": {
            "cause_column": summary["cause_column"], "effect_column": summary["effect_column"],
            "hypothesis_tr": HYPOTHESIS, "claim_level": summary["claim_level"],
        },
        "table_rows": tuple(dict(row) for row in payload.table_rows),
        "summary": dict(summary),
        "evidence": dict(payload.evidence),
        "warnings_tr": tuple(payload.result.warnings_tr),
        "sources": tuple(payload.result.sources),
        "parent_rows": parent_rows,
    }
    fields.update(overrides)
    return VerificationInput(**fields)  # type: ignore[arg-type]


def assert_passed(check) -> None:
    assert check.status is AssertionStatus.PASSED, check.observed
    assert check.failure_code is None


def assert_failed(check, failure_code: str) -> None:
    assert check.status is AssertionStatus.FAILED, check.observed
    assert check.failure_code == failure_code, check.observed


def test_the_tools_own_output_passes_every_check(supported, real, not_testable) -> None:
    for payload, rows in (supported, real, not_testable):
        data = _input(payload, rows)
        assert_passed(la.verify_recompute(data))
        assert_passed(la.verify_table_unchanged(data))
        assert_passed(la.verify_vocabulary(data))


def test_verifiers_are_registered_and_bound_by_the_plan_template() -> None:
    template = PLAN_TEMPLATES["lagged_association"]
    assert template.requires_active_artifact is True
    assert set(template.verifier_ids) == {
        la.RECOMPUTE_ID, la.TABLE_UNCHANGED_ID, la.VOCABULARY_ID,
        "common.evidence_binding", "common.series_binding",
    }
    require_registered_verifiers(template.verifier_ids)
    assert VERIFIERS[la.RECOMPUTE_ID] is la.verify_recompute


def test_full_report_yields_verified_values_with_units(supported) -> None:
    payload, rows = supported
    template = PLAN_TEMPLATES["lagged_association"]
    report = verify_recipe_payload(
        run_id="run_la", script_ref=SCRIPT_REF,
        arguments={"cause_column": CAUSE, "effect_column": EFFECT},
        payload=payload, verifier_ids=template.verifier_ids,
        requirement_ids=template.satisfies_requirement_ids, parent_rows=rows,
    )
    assert report.safe_to_synthesize
    values = {value.name: value for value in report.verified_values}
    assert values["best_lag"].value == 3 and values["best_lag"].unit == "months"
    assert values["n"].value == 66
    assert values["grade"].value == "hypothesis_supported"
    assert values["grade"].unit == "evidence_grade"
    assert values["failed_guard"].value == ""
    assert isinstance(values["best_lag_ccf"].value, float)
    assert values["best_lag_granger_p"].unit == "p_value"
    assert values["cause_column"].value == CAUSE and values["effect_column"].value == EFFECT
    assert all(value.computed_by == "lagged_association@1.0.0" for value in values.values())


def test_a_not_testable_report_carries_the_guard_and_no_lag_values(not_testable) -> None:
    payload, rows = not_testable
    template = PLAN_TEMPLATES["lagged_association"]
    report = verify_recipe_payload(
        run_id="run_la", script_ref=SCRIPT_REF,
        arguments={"cause_column": CAUSE, "effect_column": EFFECT},
        payload=payload, verifier_ids=template.verifier_ids,
        requirement_ids=template.satisfies_requirement_ids, parent_rows=rows,
    )
    assert report.safe_to_synthesize
    values = {value.name: value for value in report.verified_values}
    assert values["failed_guard"].value == "overlap"
    assert values["grade"].value == "not_testable"
    assert "best_lag" not in values


class TestRecompute:
    def test_a_changed_grade_is_caught(self, supported) -> None:
        payload, rows = supported
        summary = {**payload.result.summary, "grade": "weak_association"}
        assert_failed(la.verify_recompute(_input(payload, rows, summary=summary)), "grade_mismatch")

    def test_a_changed_best_lag_is_caught(self, supported) -> None:
        payload, rows = supported
        summary = {**payload.result.summary, "best_lag": 2}
        assert_failed(la.verify_recompute(_input(payload, rows, summary=summary)), "best_lag_mismatch")

    def test_a_changed_correlation_is_caught(self, supported) -> None:
        payload, rows = supported
        lags = [dict(item) for item in payload.result.summary["lags"]]
        lags[3]["ccf"] = round(lags[3]["ccf"] - 0.05, 3)
        summary = {**payload.result.summary, "lags": lags}
        assert_failed(la.verify_recompute(_input(payload, rows, summary=summary)), "lags_mismatch")

    def test_a_changed_granger_p_is_caught(self, supported) -> None:
        payload, rows = supported
        lags = [dict(item) for item in payload.result.summary["lags"]]
        lags[1]["granger_p"] = 0.5
        summary = {**payload.result.summary, "lags": lags}
        assert_failed(la.verify_recompute(_input(payload, rows, summary=summary)), "lags_mismatch")

    def test_an_invented_significant_lag_is_caught(self, supported) -> None:
        payload, rows = supported
        summary = {**payload.result.summary, "significant_lags": [1, 3]}
        assert_failed(la.verify_recompute(_input(payload, rows, summary=summary)), "flags_mismatch")

    def test_a_flipped_robustness_flag_is_caught(self, supported) -> None:
        payload, rows = supported
        summary = {**payload.result.summary, "robust": False}
        assert_failed(la.verify_recompute(_input(payload, rows, summary=summary)), "robustness_mismatch")

    def test_a_guard_claimed_to_fail_is_caught(self, supported) -> None:
        payload, rows = supported
        summary = {**payload.result.summary, "failed_guard": "overlap"}
        assert_failed(la.verify_recompute(_input(payload, rows, summary=summary)), "guard_mismatch")

    def test_a_guard_claimed_to_pass_is_caught(self, not_testable) -> None:
        payload, rows = not_testable
        summary = {**payload.result.summary, "failed_guard": None}
        assert_failed(la.verify_recompute(_input(payload, rows, summary=summary)), "guard_mismatch")

    def test_a_wrong_recorded_transform_is_caught(self, real) -> None:
        payload, rows = real
        summary = {**payload.result.summary, "transforms": {"cause": "none", "effect": "pct_change"}}
        assert_failed(la.verify_recompute(_input(payload, rows, summary=summary)), "transforms_mismatch")

    def test_a_wrong_overlap_count_is_caught(self, supported) -> None:
        payload, rows = supported
        summary = {**payload.result.summary, "n": 60}
        assert_failed(la.verify_recompute(_input(payload, rows, summary=summary)), "observation_count_mismatch")

    def test_a_tampered_cell_moves_the_statistics(self, supported) -> None:
        payload, rows = supported
        tampered = [dict(row) for row in payload.table_rows]
        parent = [dict(row) for row in rows]
        for index in range(10, 30):
            tampered[index][EFFECT] = parent[index][EFFECT] = "0.0"
        check = la.verify_recompute(_input(payload, tuple(parent), table_rows=tuple(tampered)))
        assert check.status is AssertionStatus.FAILED
        assert check.failure_code in {"lags_mismatch", "flags_mismatch", "best_lag_mismatch", "grade_mismatch"}

    def test_a_summary_without_lags_cannot_be_checked(self, supported) -> None:
        payload, rows = supported
        summary = {key: value for key, value in payload.result.summary.items() if key != "lags"}
        assert_failed(la.verify_recompute(_input(payload, rows, summary=summary)), "summary_incomplete")


class TestTableUnchanged:
    def test_a_changed_cell_is_caught(self, supported) -> None:
        payload, rows = supported
        tampered = [dict(row) for row in payload.table_rows]
        tampered[5][CAUSE] = "1.0"
        assert_failed(la.verify_table_unchanged(_input(payload, rows, table_rows=tuple(tampered))), "cell_changed")

    def test_an_added_column_is_caught(self, supported) -> None:
        payload, rows = supported
        tampered = tuple({**row, "extra": 1} for row in payload.table_rows)
        assert_failed(la.verify_table_unchanged(_input(payload, rows, table_rows=tampered)), "columns_changed")

    def test_a_dropped_row_is_caught(self, supported) -> None:
        payload, rows = supported
        tampered = tuple(dict(row) for row in payload.table_rows[:-1])
        assert_failed(la.verify_table_unchanged(_input(payload, rows, table_rows=tampered)), "row_count_changed")

    def test_without_a_parent_nothing_can_be_confirmed(self, supported) -> None:
        payload, _ = supported
        assert_failed(la.verify_table_unchanged(_input(payload, None)), "missing_active_artifact")

    def test_string_cells_from_a_reloaded_csv_are_accepted(self, real) -> None:
        payload, rows = real
        data = _input(payload, rows, table_rows=stringified(payload.table_rows))
        assert_passed(la.verify_table_unchanged(data))
        assert_passed(la.verify_recompute(data))


class TestVocabulary:
    @pytest.mark.parametrize("phrase", ["neden olur", "nedeniyle", "yol açar", "sebep olur"])
    def test_a_planted_causal_phrase_is_caught(self, supported, phrase: str) -> None:
        payload, rows = supported
        warnings = (*payload.result.warnings_tr, f"Faiz düşüşü kredi artışına {phrase}.")
        assert_failed(la.verify_vocabulary(_input(payload, rows, warnings_tr=warnings)), "causal_vocabulary")

    def test_an_unregistered_grade_is_caught(self, supported) -> None:
        payload, rows = supported
        summary = {**payload.result.summary, "grade": "causal_claim_proven"}
        assert_failed(la.verify_vocabulary(_input(payload, rows, summary=summary)), "grade_not_registered")

    def test_an_unknown_claim_level_is_caught(self, supported) -> None:
        payload, rows = supported
        summary = {**payload.result.summary, "claim_level": "proof"}
        assert_failed(la.verify_vocabulary(_input(payload, rows, summary=summary)), "claim_level_invalid")


def test_verifiers_pass_on_the_published_csv_and_fail_once_it_is_tampered(supported) -> None:
    payload, rows = supported
    with tempfile.TemporaryDirectory() as directory:
        store = ArtifactStore(
            ROOT, artifact_root=Path(directory) / "artifacts", temp_root=Path(directory) / "tmp"
        )
        parent = ActiveArtifactRef(artifact_id="artifact_la", version=1)
        store.publish_analysis(
            run_id="run_la",
            invocation=ToolInvocation(
                tool_name="causality",
                arguments={"cause_column": CAUSE, "effect_column": EFFECT,
                           "hypothesis_tr": HYPOTHESIS, "claim_level": "association"},
            ),
            payload=payload, parent=parent,
        )
        table_path = store.root / "artifact_la" / "v0002" / "table.csv"
        with table_path.open("r", encoding="utf-8-sig", newline="") as handle:
            published = tuple(csv.DictReader(handle))
        clean = _input(payload, rows, table_rows=published)
        assert_passed(la.verify_recompute(clean))
        assert_passed(la.verify_table_unchanged(clean))

        tampered = [dict(row) for row in published]
        for index in range(10, 30):
            tampered[index][EFFECT] = "0.0"
        with table_path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(tampered[0]), lineterminator="\n")
            writer.writeheader()
            writer.writerows(tampered)
        with table_path.open("r", encoding="utf-8-sig", newline="") as handle:
            reread = tuple(csv.DictReader(handle))
        dirty = _input(payload, rows, table_rows=reread)
        assert_failed(la.verify_table_unchanged(dirty), "cell_changed")
        assert la.verify_recompute(dirty).status is AssertionStatus.FAILED
        with pytest.raises(Exception):
            store.load(ActiveArtifactRef(artifact_id="artifact_la", version=2))
