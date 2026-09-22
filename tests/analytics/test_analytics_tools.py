"""The three analytics tools at the public boundary.

Each handler follows the runtime's order: validate, execute,
verify, render, publish. What these tests prove is the envelope: the public
name is on the result, a bad argument is a refusal rather than a traceback, an
`inconclusive` finding crosses unchanged, and a table the Lakehouse tool
produced (keyed by `period`, columns named after series ids) is accepted.
"""

from __future__ import annotations

import tempfile
from pathlib import Path

import pytest

from peanottsmor.analytics.change_detection import CAUSE_DISCLAIMER_TR
from peanottsmor.catalog import load_catalog
from peanottsmor.contracts import ActiveArtifactRef, ExecutionStatus, ToolResult
from peanottsmor.evidence import ArtifactStore, LoadedArtifact
from peanottsmor.lakehouse import column_name
from peanottsmor.tools import (
    LakehouseToolRequest,
    run_anomaly,
    run_causality,
    run_change_detection,
    run_lakehouse,
)

from tests.support.analytics import (
    DERIVED, LOANS, PUBLISHED_RATE, RATE, ROOT, TABLE_REF, dataset_rows, noise,
    publish_lakehouse_table, spike_series, synthetic_rows,
)


NPL = "bddk.nonperforming_loans.month_end"
TOTAL_CREDIT = "bddk.total_credit.month_end"


def loaded(rows, producer=TABLE_REF, artifact_id="artifact_test", version=1) -> LoadedArtifact:
    return LoadedArtifact(
        ref=ActiveArtifactRef(artifact_id=artifact_id, version=version),
        producer=producer,
        rows=tuple(rows),
        columns=tuple(rows[0]),
    )


def test_change_detection_returns_a_verified_tool_result_under_its_public_name() -> None:
    call = run_change_detection(
        {"column": RATE}, repo_root=ROOT, active=loaded(dataset_rows())
    )
    result = call.result
    assert isinstance(result, ToolResult)
    assert result.tool_name == "change_detection"
    assert result.status is ExecutionStatus.OK, result.error_code
    assert result.summary["breakpoints"] == [{"month": "2023-07", "stable": True}]
    assert result.evidence_ids == ["change-point-housing_loan_rate_percent-v1"]
    assert all(source.startswith("https://") for source in result.sources)
    assert result.artifact_ids == []
    assert call.report is not None and call.report.safe_to_synthesize
    assert call.payload is not None
    assert call.payload.answer_tr.endswith(CAUSE_DISCLAIMER_TR)
    assert "2023-07" in call.payload.answer_tr
    assert call.answer is None


@pytest.mark.parametrize(
    ("arguments", "error_code"),
    [
        ({"column": RATE, "penalty": 99}, "arguments_invalid"),
        ({"column": RATE, "sql": "select 1"}, "arguments_invalid"),
        ({"column": "no_such_column"}, "arguments_invalid"),
        ({"column": RATE, "start_month": "2019-01"}, "data_out_of_range"),
        # A derived column with no known lineage or kind: `auto` is still refused.
        ({"column": "unregistered_series"}, "arguments_invalid"),
    ],
)
def test_a_bad_argument_is_a_refusal_not_an_exception(arguments, error_code) -> None:
    rows = tuple({**row, "unregistered_series": row[RATE]} for row in dataset_rows())
    call = run_change_detection(arguments, repo_root=ROOT, active=loaded(rows))
    assert call.result.status is ExecutionStatus.INVALID
    assert call.result.error_code == error_code
    assert call.result.tool_name == "change_detection"
    assert call.payload is None and call.answer is None


def test_anomaly_passes_an_inconclusive_finding_through_unchanged() -> None:
    rows = synthetic_rows({DERIVED: noise()})
    call = run_anomaly(
        {"column": DERIVED, "transform": "none"},
        repo_root=ROOT, active=loaded(rows),
    )
    assert call.result.tool_name == "anomaly"
    assert call.result.status is ExecutionStatus.INCONCLUSIVE
    assert call.result.error_code is None
    assert call.result.summary["n_anomalies"] == 0
    assert call.payload is not None and call.payload.result.status is ExecutionStatus.INCONCLUSIVE


def test_anomaly_reports_a_planted_spike_under_its_public_name() -> None:
    rows = synthetic_rows({DERIVED: spike_series()})
    call = run_anomaly(
        {"column": DERIVED, "transform": "none"},
        repo_root=ROOT, active=loaded(rows),
    )
    assert call.result.status is ExecutionStatus.OK
    assert call.result.summary["n_anomalies"] == 1
    assert call.result.summary["anomalies"][0]["month"] == "2023-07"


def test_causality_grades_without_causal_language() -> None:
    call = run_causality(
        {
            "cause_column": RATE, "effect_column": LOANS, "claim_level": "causal",
            "hypothesis_tr": "Faiz düşüşü kredi stokunu artırır",
        },
        repo_root=ROOT, active=loaded(dataset_rows()),
    )
    assert call.result.tool_name == "causality"
    assert call.result.status in {ExecutionStatus.OK, ExecutionStatus.INCONCLUSIVE}
    assert call.result.summary["grade"] in {
        "inconclusive", "weak_association", "causal_claim_not_identified",
    }
    assert any("karıştırıcı değişkenler" in warning for warning in call.result.warnings_tr)
    assert call.payload is not None
    assert "neden olur" not in call.payload.answer_tr


def test_with_a_store_the_verified_result_is_published_as_the_next_version() -> None:
    with tempfile.TemporaryDirectory() as directory:
        store = ArtifactStore(
            ROOT, artifact_root=Path(directory) / "artifacts", temp_root=Path(directory) / "tmp"
        )
        lakehouse_call, active = publish_lakehouse_table(store)
        artifact_id = lakehouse_call.artifact.artifact_id
        call = run_change_detection(
            {"column": PUBLISHED_RATE}, repo_root=ROOT, active=active,
            run_id="run_cd", store=store,
        )
        assert call.result.status is ExecutionStatus.OK, call.result.error_code
        assert call.result.artifact_ids == [artifact_id]
        assert call.answer is not None and call.answer.status is ExecutionStatus.OK
        version_two = store.load(ActiveArtifactRef(artifact_id=artifact_id, version=2))
        assert version_two.columns[-1] == f"regime_{PUBLISHED_RATE}"
        assert version_two.producer.script_id == "change_point"


def test_a_lakehouse_produced_table_is_accepted_with_its_period_key() -> None:
    lakehouse = run_lakehouse(
        LakehouseToolRequest(series_ids=(NPL, TOTAL_CREDIT), start_month="2021-01", end_month="2026-06"),
        catalog=load_catalog(ROOT), repo_root=ROOT,
    )
    assert lakehouse.result.status is ExecutionStatus.OK, lakehouse.result.error_code
    assert lakehouse.table is not None
    rows = tuple(
        {key: "" if value is None else str(value) for key, value in row.items()}
        for row in lakehouse.table.rows
    )
    assert "period" in rows[0] and "month_start" not in rows[0]
    npl_column = column_name(NPL)
    call = run_change_detection(
        {"column": npl_column}, repo_root=ROOT,
        active=loaded(rows, producer=TABLE_REF),
    )
    assert call.result.status in {ExecutionStatus.OK, ExecutionStatus.INCONCLUSIVE}, call.result.error_code
    assert call.result.summary["transform"] == "pct_change"
    assert call.result.summary["unit"] == "TRY_million"
    assert call.payload is not None
    assert call.payload.evidence["series_ids"] == [NPL]
    assert f"regime_{npl_column}" in call.payload.table_rows[0]
    assert call.report is not None and call.report.safe_to_synthesize


def test_native_weekly_lakehouse_table_passes_anomaly_and_its_verifiers() -> None:
    with tempfile.TemporaryDirectory() as directory:
        store = ArtifactStore(
            ROOT,
            artifact_root=Path(directory) / "artifacts",
            temp_root=Path(directory) / "tmp",
        )
        lakehouse = run_lakehouse(
            LakehouseToolRequest(
                series_ids=("bddk.total_credit.weekly", "bddk.total_deposits.weekly"),
                start_month="2024-07",
                end_month="2026-06",
                target_frequency="weekly",
            ),
            catalog=load_catalog(ROOT),
            repo_root=ROOT,
            store=store,
        )
        assert lakehouse.artifact is not None
        active = store.load(lakehouse.artifact.active_ref)

        call = run_anomaly(
            {
                "column": "bddk_total_credit_weekly",
                "start_month": "2024-07",
                "end_month": "2026-06",
            },
            repo_root=ROOT,
            active=active,
        )

        assert call.result.status in {ExecutionStatus.OK, ExecutionStatus.INCONCLUSIVE}
        assert call.result.error_code is None
        assert call.result.summary["frequency"] == "weekly"
        assert call.result.summary["n_observations"] == 103
        assert call.report is not None and call.report.safe_to_synthesize
