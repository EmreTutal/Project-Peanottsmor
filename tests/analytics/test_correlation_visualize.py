from __future__ import annotations

from pathlib import Path

from peanottsmor.contracts import ActiveArtifactRef, ExecutionStatus
from peanottsmor.evidence.artifacts import ArtifactStore, LoadedArtifact
from peanottsmor.tools.correlation import run_correlation
from peanottsmor.tools.describe import run_describe
from peanottsmor.tools.visualize import run_visualize


def _active(rows: tuple[dict[str, str], ...]) -> LoadedArtifact:
    return LoadedArtifact(
        ref=ActiveArtifactRef(artifact_id="artifact_source", version=1),
        producer=None,
        rows=rows,
        columns=tuple(rows[0]),
        tool="document",
        evidence={
            "document_extraction": {
                "cell_status_counts": {
                    "parsed": 0,
                    "model_extracted": 2,
                    "ambiguous": 1,
                    "missing": 0,
                }
            }
        },
    )


def test_correlation_reports_matched_and_excluded_observations() -> None:
    active = _active(
        (
            {"period": "2024-01", "x": "1", "y": "2"},
            {"period": "2024-02", "x": "2", "y": "4"},
            {"period": "2024-03", "x": "", "y": "6"},
            {"period": "2024-04", "x": "4", "y": "8"},
        )
    )

    call = run_correlation(
        {"input_ref": "t1", "x": "x", "y": "y", "method": "pearson"}, active=active
    )

    assert call.result.status is ExecutionStatus.OK
    assert call.result.summary["coefficient"] == 1.0
    assert call.result.summary["matched_n"] == 3
    assert call.result.summary["excluded_n"] == 1
    assert call.answer_tr is not None and "nedenselliği" not in call.answer_tr


def test_correlation_refuses_constant_or_too_short_series() -> None:
    constant = _active(
        (
            {"period": "2024-01", "x": "1", "y": "2"},
            {"period": "2024-02", "x": "1", "y": "3"},
            {"period": "2024-03", "x": "1", "y": "4"},
        )
    )
    call = run_correlation({"input_ref": "t1", "x": "x", "y": "y"}, active=constant)

    assert call.result.status is ExecutionStatus.INCONCLUSIVE
    assert call.result.error_code == "correlation_constant_series"


def test_correlation_refuses_native_only_columns() -> None:
    active = _active(
        (
            {"period": "2024-01", "x": "1", "y": "2"},
            {"period": "2024-02", "x": "2", "y": "3"},
            {"period": "2024-03", "x": "3", "y": "5"},
        )
    )
    active = LoadedArtifact(
        **{
            **active.__dict__,
            "evidence": {
                "runtime_column_semantics": {
                    "x": {"status": "native_only"},
                    "y": {"status": "ready"},
                }
            },
        }
    )

    call = run_correlation(
        {"input_ref": "t1", "x": "x", "y": "y"}, active=active
    )

    assert call.result.status is ExecutionStatus.INVALID
    assert call.result.error_code == "native_only_transformation_forbidden"

    described = run_describe(
        {"input_ref": "t1", "column": "x"}, active=active
    )
    assert described.result.status is ExecutionStatus.INVALID
    assert described.result.error_code == "native_only_transformation_forbidden"

    ready_only = run_correlation(
        {"input_ref": "t1", "x": "y", "y": "y"}, active=active
    )
    assert ready_only.result.status is ExecutionStatus.OK


def test_visualize_uses_only_active_table_values_and_escapes_report_html(tmp_path: Path) -> None:
    active = _active(
        (
            {"period": "2024-01", "x": "1", "y": "2", "group": "<script>alert(1)</script>"},
            {"period": "2024-02", "x": "2", "y": "3", "group": "<script>alert(1)</script>"},
            {"period": "2024-03", "x": "3", "y": "5", "group": "diğer"},
        )
    )
    store = ArtifactStore(
        tmp_path, artifact_root=tmp_path / "artifacts", temp_root=tmp_path / "tmp"
    )

    call = run_visualize(
        {"input_ref": "t1", "kind": "line", "x": "period", "y": "y", "group": "group"},
        active=active,
        store=store,
        run_id="visual-test",
    )

    assert call.result.status is ExecutionStatus.OK
    assert call.chart is not None and call.report is not None
    assert call.chart.parent == active.ref
    assert call.report.parent == active.ref
    assert "model çıkarımı" in call.result.warnings_tr[0]
    svg = (store.root / call.chart.artifact_id / "v0001" / "chart.svg").read_text(encoding="utf-8")
    report = (store.root / call.report.artifact_id / "v0001" / "report.html").read_text(encoding="utf-8")
    assert "<script>" not in svg
    assert "<script>" not in report
    assert "&lt;script&gt;" in report
