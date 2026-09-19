"""anomaly@1.0.0 on synthetic series and the frozen dataset.

The synthetic cases pin the method: one planted spike is the only flag; a
level shift without a regime label is misread as a run of anomalies (the
documented failure mode that change_point exists to prevent); with the label
only the spike remains. The real-data cases pin the registry-driven choices
(transform, deseasonalising) without pinning which months come out.
"""

from __future__ import annotations

import tempfile
from pathlib import Path

import pytest
from pydantic import ValidationError

from peanottsmor.analytics.recipes import (
    AnomalyParams,
    HousingCreditRateParams,
    analyze_housing_credit_rate,
    detect_anomalies,
)
from peanottsmor.analytics.recipes.anomaly import (
    DESEASONALIZED_WARNING_TR,
    DISCLAIMER_TR,
    DROPPED_FIRST_ROW_WARNING_TR,
    MAX_SUMMARY_ANOMALIES,
    NO_ANOMALY_WARNING_TR,
    NO_REGIME_WARNING_TR,
    PER_REGIME_WARNING_TR,
    SCRIPT_REF,
    SMALL_REGIME_SKIPPED_WARNING_TR,
    TRUNCATED_SUMMARY_WARNING_TR,
    UNLABELLED_REGIME_WARNING_TR,
)
from peanottsmor.analytics.recipes._common import table_sha256
from peanottsmor.contracts import ActiveArtifactRef, ExecuteSelection, ExecutionStatus
from peanottsmor.evidence import ArtifactStore
from peanottsmor.scripts.registry import build_registry
from peanottsmor.scripts.spec import ExecutionContext, ScriptExecutionError

from support.analytics import (
    DERIVED,
    LOANS,
    Q01_REF,
    Q02_REF,
    RATE,
    ROOT,
    SALES,
    SHIFT_INDEX,
    SPIKE_INDEX,
    compact_size,
    context,
    dataset_rows,
    month_starts,
    noise,
    shifted_series,
    spike_series,
    stringified,
    synthetic_rows,
)


SYN = "synthetic_value"
SPIKE_MONTH = month_starts()[SPIKE_INDEX][:7]


def run(rows, **params):
    return detect_anomalies(AnomalyParams(**params), context(rows))


def flagged_months(payload, column: str) -> list[str]:
    return [
        row["month_start"][:7]
        for row in payload.table_rows
        if row[f"anomaly_{column}"] == 1
    ]


def test_a_single_spike_is_the_only_flag() -> None:
    payload = run(synthetic_rows({SYN: spike_series()}), column=SYN, transform="none")
    summary = payload.result.summary
    assert payload.result.status is ExecutionStatus.OK
    assert flagged_months(payload, SYN) == [SPIKE_MONTH]
    assert summary["n_anomalies"] == 1
    assert summary["anomalies"][0]["month"] == SPIKE_MONTH
    assert summary["anomalies"][0]["direction"] == "up"
    assert summary["anomalies"][0]["score"] >= 3.5
    assert summary["per_regime"] is False
    assert summary["deseasonalized"] is False
    assert summary["method"] == "robust_mad"
    assert summary["threshold"] == 3.5
    assert NO_REGIME_WARNING_TR in payload.result.warnings_tr
    assert payload.answer_tr == DISCLAIMER_TR
    assert payload.table_rows[SPIKE_INDEX][f"anomaly_score_{SYN}"] == summary["anomalies"][0]["score"]


def test_a_level_shift_without_a_regime_label_is_read_as_a_run_of_anomalies() -> None:
    """Known failure mode: a global MAD cannot tell a shift from outliers.

    Every month after the shift sits far from the global median, so most of
    them are flagged. That is why the tool recommends running change_point
    first; the next test shows the regime label curing it.
    """

    payload = run(synthetic_rows({SYN: shifted_series()}), column=SYN, transform="none")
    flagged = flagged_months(payload, SYN)
    assert len(flagged) >= 5
    assert sum(1 for month in flagged if month >= month_starts()[SHIFT_INDEX][:7]) >= 5
    assert payload.result.summary["per_regime"] is False


def test_a_regime_label_confines_scores_to_each_regime() -> None:
    regimes = [1] * SHIFT_INDEX + [2] * (66 - SHIFT_INDEX)
    rows = synthetic_rows({SYN: shifted_series(), f"regime_{SYN}": regimes})
    payload = run(rows, column=SYN, transform="none")
    assert flagged_months(payload, SYN) == [SPIKE_MONTH]
    assert payload.result.summary["per_regime"] is True
    assert PER_REGIME_WARNING_TR in payload.result.warnings_tr
    assert NO_REGIME_WARNING_TR not in payload.result.warnings_tr
    assert payload.evidence["anomalies"][0]["regime"] == 1
    assert UNLABELLED_REGIME_WARNING_TR not in payload.result.warnings_tr


def test_unlabelled_rows_inside_a_regime_table_are_scored_as_their_own_group() -> None:
    regimes: list[object] = [None] * 10 + [1] * (SHIFT_INDEX - 10) + [2] * (66 - SHIFT_INDEX)
    rows = synthetic_rows({SYN: shifted_series(), f"regime_{SYN}": regimes})
    payload = run(rows, column=SYN, transform="none")
    assert UNLABELLED_REGIME_WARNING_TR in payload.result.warnings_tr
    assert flagged_months(payload, SYN) == [SPIKE_MONTH]


def test_a_regime_too_small_to_score_is_skipped_with_a_warning_not_silently_zeroed() -> None:
    """A regime under the minimum group size must not be scored at all.

    `robust_zscore`'s own contract (primitives/transforms.py) is that a group
    whose MAD is 0 maps every value to score 0.0 -- correct for that function,
    but silently indistinguishable from "nothing here is unusual" when the
    real reason is "too few points in this regime to tell". A regime this
    small commonly has a near-constant MAD (a handful of repeated or
    barely-moving values), so an obvious outlier inside it can score exactly
    0.0 and never be flagged, with no warning saying scoring was skipped.
    """

    values = spike_series()
    # Last 5 months: a separate, tiny regime -- 4 identical values plus one
    # obvious outlier. With this few points and this many ties, MAD is 0 and
    # the outlier would silently score 0.0 without a minimum-group-size guard.
    tiny_regime_start = 61
    for index in range(tiny_regime_start, 66):
        values[index] = 1.0
    values[65] = 500.0
    regimes = [1] * tiny_regime_start + [2] * (66 - tiny_regime_start)
    rows = synthetic_rows({SYN: values, f"regime_{SYN}": regimes})

    payload = run(rows, column=SYN, transform="none")

    assert SMALL_REGIME_SKIPPED_WARNING_TR in payload.result.warnings_tr
    # The large regime's real spike is still found -- the guard must not
    # suppress scoring outside the small regime.
    assert SPIKE_MONTH in flagged_months(payload, SYN)
    # Nothing in the tiny regime is asserted as an anomaly (skipped, not
    # scored) -- in particular the planted 500.0 outlier is not silently
    # reported as "normal" via a 0.0 score; it is simply not scored at all.
    tiny_regime_months = {
        month_starts()[index][:7] for index in range(tiny_regime_start, 66)
    }
    assert not (tiny_regime_months & set(flagged_months(payload, SYN)))


def test_a_real_flow_series_is_deseasonalized_by_default() -> None:
    payload = run(dataset_rows(), column=SALES)
    summary = payload.result.summary
    assert summary["transform"] == "pct_change"
    assert summary["deseasonalized"] is True
    assert DESEASONALIZED_WARNING_TR in payload.result.warnings_tr
    assert DROPPED_FIRST_ROW_WARNING_TR in payload.result.warnings_tr
    assert payload.result.status in {ExecutionStatus.OK, ExecutionStatus.INCONCLUSIVE}
    assert payload.evidence["seasonal_period"] == 12
    assert payload.evidence["params"]["seasonal_period"] == 12
    assert summary["n_observations"] == 65
    assert summary["unit"] == "count"


def test_a_real_rate_series_is_scored_in_level_without_deseasonalizing() -> None:
    payload = run(dataset_rows(), column=RATE)
    summary = payload.result.summary
    assert summary["transform"] == "none"
    assert summary["deseasonalized"] is False
    assert "seasonal_period" not in payload.evidence
    assert summary["n_observations"] == 66
    assert payload.evidence["series_ids"] == ["evds.housing_loan_rate"]
    assert payload.result.sources == ["https://evds3.tcmb.gov.tr/tumSeriler/450501/bie_kt100h"]


def test_explicit_deseasonalize_runs_stl_on_any_series() -> None:
    payload = run(dataset_rows(), column=RATE, deseasonalize="yes")
    assert payload.result.summary["deseasonalized"] is True
    assert payload.evidence["seasonal_period"] == 12


def test_pure_noise_is_inconclusive_not_an_error() -> None:
    payload = run(synthetic_rows({SYN: noise()}), column=SYN, transform="none")
    assert payload.result.status is ExecutionStatus.INCONCLUSIVE
    assert payload.result.error_code is None
    assert payload.result.summary["n_anomalies"] == 0
    assert payload.result.summary["anomalies"] == []
    assert NO_ANOMALY_WARNING_TR in payload.result.warnings_tr
    assert all(row[f"anomaly_{SYN}"] == 0 for row in payload.table_rows)


@pytest.mark.parametrize("missing", ["", "nan"])
def test_a_missing_value_inside_the_window_is_invalid(missing: str) -> None:
    values: list[object] = list(spike_series())
    values[20] = missing
    with pytest.raises(ScriptExecutionError) as caught:
        run(synthetic_rows({SYN: values}), column=SYN, transform="none")
    assert caught.value.error_code == "missing_observation"
    assert month_starts()[20][:7] in str(caught.value)


def test_threshold_and_other_parameters_are_bounded_and_closed() -> None:
    for bad in ({"threshold": 1.0}, {"threshold": 6.5}, {"deseasonalize": "maybe"},
                {"transform": "diff"}, {"sql": "select 1"}):
        with pytest.raises(ValidationError):
            AnomalyParams(column=RATE, **bad)


@pytest.mark.parametrize(
    ("params", "error_code"),
    [
        ({"column": SYN}, "arguments_invalid"),
        ({"column": "no_such_column", "transform": "none"}, "arguments_invalid"),
        ({"column": "month_start", "transform": "none"}, "arguments_invalid"),
        ({"column": SYN, "transform": "none", "start_month": "2025-01"}, "insufficient_data"),
        ({"column": SYN, "transform": "none", "start_month": "2019-01"}, "data_out_of_range"),
    ],
)
def test_refusals(params: dict[str, object], error_code: str) -> None:
    with pytest.raises(ScriptExecutionError) as caught:
        run(synthetic_rows({SYN: spike_series()}), **params)
    assert caught.value.error_code == error_code


def test_explicit_deseasonalize_needs_two_full_years_after_the_transform() -> None:
    with pytest.raises(ScriptExecutionError) as caught:
        run(
            dataset_rows(), column=SALES, deseasonalize="yes",
            start_month="2021-01", end_month="2022-12",
        )
    assert caught.value.error_code == "insufficient_data"
    quiet = run(
        dataset_rows(), column=SALES, start_month="2021-01", end_month="2022-12",
    )
    assert quiet.result.summary["deseasonalized"] is False


def test_a_second_run_on_its_own_output_is_refused_but_another_column_is_fine() -> None:
    first = run(dataset_rows(), column=RATE)
    again = stringified(first.table_rows)
    with pytest.raises(ScriptExecutionError) as caught:
        run(again, column=RATE)
    assert caught.value.error_code == "arguments_invalid"
    other = detect_anomalies(AnomalyParams(column=LOANS), context(again, Q02_REF))
    assert f"anomaly_{RATE}" in other.table_rows[0]
    assert f"anomaly_{LOANS}" in other.table_rows[0]


def test_parent_columns_are_untouched_and_the_new_columns_are_wellformed() -> None:
    rows = dataset_rows()
    payload = run(rows, column=LOANS, start_month="2021-06", end_month="2025-12")
    flag_column, score_column = f"anomaly_{LOANS}", f"anomaly_score_{LOANS}"
    assert len(payload.table_rows) == len(rows)
    for before, after in zip(rows, payload.table_rows, strict=True):
        assert {key: after[key] for key in before} == before
        assert set(after) == set(before) | {flag_column, score_column}
    flags = [row[flag_column] for row in payload.table_rows]
    scores = [row[score_column] for row in payload.table_rows]
    # Outside the window and on the first window month the transform drops,
    # both cells are empty rather than filled.
    assert flags[:6] == [None] * 6 and scores[:6] == [None] * 6
    assert flags[-6:] == [None] * 6 and scores[-6:] == [None] * 6
    assert (flags[5], scores[5]) == (None, None)
    labelled = [(flag, score) for flag, score in zip(flags, scores) if flag is not None]
    assert len(labelled) == payload.result.summary["n_observations"] == 54
    assert all(flag in (0, 1) for flag, _ in labelled)
    assert all(isinstance(score, float) and round(score, 3) == score for _, score in labelled)
    assert all((flag == 1) == (abs(score) >= 3.5) for flag, score in labelled)


def test_summary_stays_under_one_kilobyte_even_with_many_anomalies() -> None:
    long_name = "housing_loans_real_2025_12_try_million"
    values = noise()
    for index in range(0, 66, 3):
        values[index] = round(values[index] + (8.0 if index % 2 else -8.0), 4)
    payload = run(synthetic_rows({long_name: values}), column=long_name, transform="none", threshold=2.0)
    summary = payload.result.summary
    assert summary["n_anomalies"] > MAX_SUMMARY_ANOMALIES
    assert len(summary["anomalies"]) == MAX_SUMMARY_ANOMALIES
    assert len(payload.evidence["anomalies"]) == summary["n_anomalies"]
    assert TRUNCATED_SUMMARY_WARNING_TR in payload.result.warnings_tr
    assert compact_size(summary) <= 1024
    scores = [abs(item["score"]) for item in summary["anomalies"]]
    assert scores == sorted(scores, reverse=True)


def test_evidence_binds_series_sources_and_method() -> None:
    payload = run(dataset_rows(), column=SALES)
    evidence = payload.evidence
    assert evidence["evidence_id"] in payload.result.evidence_ids
    assert evidence["series_ids"] == ["evds.housing_sales.total"]
    assert evidence["method"] == "robust_mad"
    assert evidence["params"]["mad_scale"] == 1.4826
    assert evidence["threshold"] == 3.5
    assert evidence["parent"] == {"artifact_id": "artifact_test", "version": 1}
    assert len(evidence["dataset_sha256"]) == 64
    assert evidence["input_table_sha256"] == table_sha256(dataset_rows())
    assert evidence["n_anomalies"] == len(evidence["anomalies"])


def test_derived_column_evidence_carries_its_lineage() -> None:
    rows = synthetic_rows({DERIVED: spike_series()})
    payload = run(rows, column=DERIVED, transform="none")
    assert payload.evidence["series_ids"] == ["bddk.housing_loans.total"]
    assert payload.result.sources == ["https://www.bddk.gov.tr/BultenHaftalik/tr/Gelismis"]


def test_input_table_sha256_equals_the_hash_of_the_file_the_store_wrote() -> None:
    q01 = analyze_housing_credit_rate(
        HousingCreditRateParams(start_month="2021-01", end_month="2025-12"),
        ExecutionContext(repo_root=ROOT),
    )
    with tempfile.TemporaryDirectory() as directory:
        store = ArtifactStore(
            ROOT, artifact_root=Path(directory) / "artifacts", temp_root=Path(directory) / "tmp"
        )
        selection = ExecuteSelection(
            decision="execute", script_ref=Q01_REF,
            arguments={"start_month": "2021-01", "end_month": "2025-12"},
        )
        published = store.publish(run_id="run_q01", selection=selection, payload=q01)
        table = next(ref for ref in published.artifacts if ref.kind == "table")
        loaded = store.load(ActiveArtifactRef(artifact_id=table.artifact_id, version=1))

        payload = detect_anomalies(
            AnomalyParams(column=RATE),
            ExecutionContext(
                repo_root=ROOT, active_artifact=loaded.ref,
                active_rows=loaded.rows, active_producer=loaded.producer,
            ),
        )
        assert payload.evidence["input_table_sha256"] == table.sha256

        store.publish(
            run_id="run_anomaly",
            selection=ExecuteSelection(
                decision="execute", script_ref=SCRIPT_REF, arguments={"column": RATE}
            ),
            payload=payload, parent=loaded.ref,
        )
        version_two = store.load(ActiveArtifactRef(artifact_id=table.artifact_id, version=2))
        assert version_two.producer == SCRIPT_REF
        assert version_two.columns == (*loaded.columns, f"anomaly_{RATE}", f"anomaly_score_{RATE}")
        for before, after in zip(loaded.rows, version_two.rows, strict=True):
            assert {key: after[key] for key in before} == before


def test_registry_entry_follows_the_existing_recipes() -> None:
    registered = build_registry().lookup(SCRIPT_REF)
    spec = registered.spec
    assert spec.requires_active_artifact is True
    assert spec.description_tr == (
        "Aylık bir seride kendi örüntüsüne uymayan ayları işaretler. Hata veya neden belirtmez. "
        "Değerleri düzeltmez veya temizlemez; aykırı ayları çıkarılmış ya da düzeltilmiş yeni "
        "bir seri üretmez."
    )
    schema = spec.parameters_schema
    assert schema["additionalProperties"] is False
    assert schema["required"] == ["column"]
    assert schema["properties"]["threshold"]["minimum"] == 2.0
    assert schema["properties"]["threshold"]["maximum"] == 6.0
    assert set(schema["properties"]) == {
        "column", "transform", "threshold", "deseasonalize", "start_month", "end_month",
    }
    assert registered.handler is detect_anomalies
