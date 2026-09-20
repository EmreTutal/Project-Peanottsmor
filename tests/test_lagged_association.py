"""lagged_association@1.0.0 on synthetic pairs and the frozen dataset.

The synthetic cases pin the verdict table: a planted three-month lead is
found and graded by `claim_level`; independent noise is `inconclusive`; two
random walks in levels fail the stationarity guard and, once differenced,
show nothing (the spurious-correlation case); too little overlap is
`not_testable` before any statistic is computed.
"""

from __future__ import annotations

import tempfile
from pathlib import Path

import pytest
from pydantic import ValidationError

from peanottsmor.analytics.compute import ApplyOperatorParams, apply_operator_to_active_table
from peanottsmor.analytics.causality import LaggedAssociationParams, analyze_lagged_association
from peanottsmor.analytics.causality import (
    CONFOUNDER_WARNING_TR,
    DISCLAIMER_TR,
    EDGE_TRIM_WARNING_TR,
    GRANGER_LIMITED_WARNING_TR,
    GUARD_FAILED_WARNING_TR,
    SCRIPT_REF,
)
from peanottsmor.analytics._series import table_sha256
from peanottsmor.analytics.runtime import AnalysisContext as ExecutionContext
from peanottsmor.analytics.runtime import AnalysisError as ScriptExecutionError
from peanottsmor.contracts import EvidenceGrade, ExecutionStatus
from peanottsmor.evidence import ArtifactStore

from support.analytics import (
    CAUSE,
    EFFECT,
    HYPOTHESIS,
    LOANS,
    RATE,
    ROOT,
    compact_size,
    context,
    publish_lakehouse_table,
    dataset_rows,
    lagged_pair,
    noise_pair,
    pair_rows as rows_of,
    stringified,
    synthetic_rows,
    walk_pair,
)


def run(rows, *, evidence=None, **params):
    params.setdefault("hypothesis_tr", HYPOTHESIS)
    params.setdefault("cause_column", CAUSE)
    params.setdefault("effect_column", EFFECT)
    params.setdefault("claim_level", "association")
    return analyze_lagged_association(
        LaggedAssociationParams(**params), context(rows, evidence=evidence)
    )


def test_a_planted_three_month_lead_is_found_and_graded_by_claim_level() -> None:
    rows = rows_of(*lagged_pair())
    association = run(rows, transform="none")
    summary = association.result.summary
    assert association.result.status is ExecutionStatus.OK
    assert summary["grade"] == EvidenceGrade.HYPOTHESIS_SUPPORTED.value
    assert summary["best_lag"] == 3
    assert summary["robust"] is True
    assert 3 in summary["notable_lags"] and 3 in summary["significant_lags"]
    assert summary["failed_guard"] is None
    assert [item["name"] for item in summary["guards"]] == ["overlap", "constant", "stationarity"]
    assert all(item["passed"] for item in summary["guards"])
    assert summary["n"] == 66 and summary["max_lag"] == 6
    assert summary["alpha"] == round(0.05 / 6, 4)
    assert summary["transforms"] == {"cause": "none", "effect": "none"}
    assert CONFOUNDER_WARNING_TR not in association.result.warnings_tr
    assert association.answer_tr == DISCLAIMER_TR
    assert association.table_rows == [dict(row) for row in rows]
    assert association.evidence["hypothesis_tr"] == HYPOTHESIS
    assert association.evidence["verdict_rule"].endswith(":association")

    causal = run(rows, transform="none", claim_level="causal")
    assert causal.result.summary["grade"] == EvidenceGrade.CAUSAL_CLAIM_NOT_IDENTIFIED.value
    assert causal.result.status is ExecutionStatus.OK
    assert CONFOUNDER_WARNING_TR in causal.result.warnings_tr
    assert causal.result.summary["best_lag"] == 3


def test_the_tool_and_its_verifier_write_nothing_to_stdout(capsys) -> None:
    """Measured live on 18 Sept: a lagged
    association came back as 10.8 KB of statsmodels Granger tables followed by
    the JSON, because statsmodels 0.15 prints them unconditionally. stdout is
    the CLI's answer channel, so both recomputations must stay silent."""

    from peanottsmor.tools.causality import VERIFIER_IDS
    from peanottsmor.verification import verify_tool_payload
    from peanottsmor.verification.values import lagged_association_values

    rows = dataset_rows()
    payload = analyze_lagged_association(
        LaggedAssociationParams(
            cause_column=RATE, effect_column=LOANS, claim_level="causal",
            hypothesis_tr="Faiz düşüşü kredi stokunu artırır",
        ),
        context(rows),
    )
    verify_tool_payload(
        run_id="run_silent", script_ref=SCRIPT_REF,
        arguments={"cause_column": RATE, "effect_column": LOANS, "claim_level": "causal", "hypothesis_tr": "x"},
        payload=payload, verifier_ids=VERIFIER_IDS,
        requirement_ids=("R_lagged_association",),
        value_extractor=lagged_association_values,
        parent_rows=rows,
    )
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "Granger" not in captured.err


def test_independent_noise_is_inconclusive() -> None:
    payload = run(rows_of(*noise_pair()), transform="none")
    summary = payload.result.summary
    assert payload.result.status is ExecutionStatus.INCONCLUSIVE
    assert summary["grade"] == EvidenceGrade.INCONCLUSIVE.value
    assert summary["notable_lags"] == [] and summary["significant_lags"] == []
    assert summary["failed_guard"] is None
    assert isinstance(summary["best_lag"], int)


def test_random_walks_in_levels_fail_stationarity_and_show_nothing_once_differenced() -> None:
    """The spurious-correlation case.

    Two unrelated random walks correlate strongly in levels. The stationarity
    guard refuses to test them as given; with the automatic transforms the
    guard passes and the differenced series show no association.
    """

    rows = rows_of(*walk_pair())
    levels = run(rows, transform="none")
    summary = levels.result.summary
    assert levels.result.status is ExecutionStatus.INCONCLUSIVE
    assert summary["grade"] == EvidenceGrade.NOT_TESTABLE.value
    assert summary["failed_guard"] == "stationarity"
    assert summary["lags"] == [] and summary["best_lag"] is None and summary["robust"] is False
    assert summary["transforms"] == {"cause": "none+diff", "effect": "none+diff"}
    assert GUARD_FAILED_WARNING_TR["stationarity"] in levels.result.warnings_tr
    assert levels.evidence["verdict_rule"] == "guard_failed:stationarity"

    differenced = run(rows)
    summary = differenced.result.summary
    # The guard may difference a series once more; the base transform is the registry's.
    assert summary["transforms"]["cause"].startswith("diff")
    assert summary["transforms"]["effect"].startswith("pct_change")
    assert differenced.evidence["transform_origin"] == {CAUSE: "registry", EFFECT: "registry"}
    assert summary["failed_guard"] is None
    assert summary["grade"] == EvidenceGrade.INCONCLUSIVE.value


def test_too_little_overlap_is_not_testable_before_any_statistic() -> None:
    cause, effect = lagged_pair()
    trailing: list[object] = [*effect[:20], *([None] * 46)]
    payload = run(rows_of(cause, trailing), transform="none")
    summary = payload.result.summary
    assert summary["grade"] == EvidenceGrade.NOT_TESTABLE.value
    assert summary["failed_guard"] == "overlap"
    assert summary["n"] == 20
    assert summary["guards"] == [{"name": "overlap", "passed": False}]
    assert EDGE_TRIM_WARNING_TR in payload.result.warnings_tr
    assert GUARD_FAILED_WARNING_TR["overlap"] in payload.result.warnings_tr


def test_a_constant_series_is_not_testable() -> None:
    cause, _ = lagged_pair()
    payload = run(rows_of(cause, [5.0] * 66), transform="none")
    assert payload.result.summary["failed_guard"] == "constant"
    assert payload.result.summary["grade"] == EvidenceGrade.NOT_TESTABLE.value


def test_real_rate_to_loans_runs_with_the_confounder_warning() -> None:
    payload = run(
        dataset_rows(), cause_column=RATE, effect_column=LOANS, claim_level="causal",
    )
    summary = payload.result.summary
    assert summary["transforms"] == {"cause": "diff", "effect": "pct_change"}
    assert summary["grade"] in {
        EvidenceGrade.INCONCLUSIVE.value,
        EvidenceGrade.WEAK_ASSOCIATION.value,
        EvidenceGrade.CAUSAL_CLAIM_NOT_IDENTIFIED.value,
    }
    assert CONFOUNDER_WARNING_TR in payload.result.warnings_tr
    assert payload.evidence["series_ids"] == ["evds.housing_loan_rate", "bddk.housing_loans.total"]
    assert len(payload.result.sources) == 2
    assert payload.evidence["input_table_sha256"] == table_sha256(dataset_rows())
    assert payload.evidence["parent"] == {"artifact_id": "artifact_test", "version": 1}


def test_a_deflated_column_resolves_through_its_lineage() -> None:
    """A column the operator derived is analysable, and carries its sources."""

    with tempfile.TemporaryDirectory() as directory:
        store = ArtifactStore(
            ROOT, artifact_root=Path(directory) / "artifacts", temp_root=Path(directory) / "tmp"
        )
        _, loaded = publish_lakehouse_table(
            store, ("bddk.housing_loans.total", "evds.cpi", "bddk.consumer_loans.total")
        )
        deflated = apply_operator_to_active_table(
            ApplyOperatorParams(
                operation="deflate",
                column="bddk_housing_loans_total",
                other_column="evds_cpi",
                base_period="2025-12",
            ),
            ExecutionContext(
                repo_root=ROOT, active_artifact=loaded.ref,
                active_rows=loaded.rows, active_producer=loaded.producer,
            ),
        )

    real_column = deflated.result.summary["new_column"]
    payload = run(
        stringified(deflated.table_rows),
        evidence=deflated.evidence,
        cause_column="bddk_consumer_loans_total",
        effect_column=real_column,
        claim_level="causal",
    )
    assert payload.result.summary["transforms"]["effect"] == "pct_change"
    assert "evds.cpi" in payload.evidence["series_ids"]
    assert payload.result.summary["failed_guard"] in {None, "stationarity"}


def test_granger_is_limited_when_the_overlap_cannot_afford_the_requested_lag() -> None:
    payload = run(
        rows_of(*lagged_pair()), transform="none", max_lag=12,
        start_month="2021-01", end_month="2023-12",
    )
    summary = payload.result.summary
    assert summary["n"] == 36
    assert GRANGER_LIMITED_WARNING_TR in payload.result.warnings_tr
    assert summary["lags"][0]["granger_p"] is None
    assert summary["lags"][12]["granger_p"] is None
    assert summary["lags"][3]["granger_p"] is not None


@pytest.mark.parametrize(
    ("params", "error_code"),
    [
        ({"effect_column": CAUSE}, "arguments_invalid"),
        ({"effect_column": "no_such_column"}, "arguments_invalid"),
        ({"effect_column": "month_start"}, "arguments_invalid"),
        ({"cause_column": "synthetic_unknown"}, "arguments_invalid"),
        ({"start_month": "2019-01"}, "data_out_of_range"),
    ],
)
def test_refusals(params: dict[str, object], error_code: str) -> None:
    cause, effect = lagged_pair()
    rows = synthetic_rows({CAUSE: cause, EFFECT: effect, "synthetic_unknown": effect})
    with pytest.raises(ScriptExecutionError) as caught:
        run(rows, transform="none", **params)
    assert caught.value.error_code == error_code


def test_auto_is_refused_for_a_column_without_lineage() -> None:
    cause, effect = lagged_pair()
    rows = synthetic_rows({CAUSE: cause, "synthetic_unknown": effect})
    with pytest.raises(ScriptExecutionError) as caught:
        run(rows, effect_column="synthetic_unknown")
    assert caught.value.error_code == "arguments_invalid"


def test_an_interior_gap_is_invalid_and_never_filled() -> None:
    cause, effect = lagged_pair()
    holed: list[object] = list(effect)
    holed[30] = None
    with pytest.raises(ScriptExecutionError) as caught:
        run(rows_of(cause, holed), transform="none")
    assert caught.value.error_code == "missing_observation"
    assert "2023-07" in str(caught.value)


def test_parameters_are_bounded_and_closed() -> None:
    base = {"cause_column": CAUSE, "effect_column": EFFECT, "hypothesis_tr": HYPOTHESIS,
            "claim_level": "association"}
    for bad in ({"max_lag": 0}, {"max_lag": 13}, {"hypothesis_tr": ""},
                {"hypothesis_tr": "x" * 501}, {"claim_level": "proof"}, {"sql": "select 1"}):
        with pytest.raises(ValidationError):
            LaggedAssociationParams(**{**base, **bad})
    with pytest.raises(ValidationError):
        LaggedAssociationParams(**{k: v for k, v in base.items() if k != "claim_level"})


def test_summary_stays_under_one_kilobyte_at_the_longest_lag() -> None:
    real = run(dataset_rows(), cause_column=RATE, effect_column=LOANS, claim_level="causal", max_lag=12)
    assert len(real.result.summary["lags"]) == 13
    assert compact_size(real.result.summary) <= 1024
    long_name = "housing_loans_real_2025_12_try_million"
    rows = tuple({**row, long_name: row[LOANS]} for row in dataset_rows())
    long_run = run(rows, cause_column=RATE, effect_column=long_name, claim_level="causal", max_lag=12)
    assert compact_size(long_run.result.summary) <= 1024


def test_tool_parameters_are_closed_and_bounded() -> None:
    schema = LaggedAssociationParams.model_json_schema()
    assert schema["additionalProperties"] is False
    assert set(schema["required"]) == {"cause_column", "effect_column", "hypothesis_tr", "claim_level"}
    assert schema["properties"]["max_lag"]["maximum"] == 12
    assert schema["properties"]["hypothesis_tr"]["maxLength"] == 500
