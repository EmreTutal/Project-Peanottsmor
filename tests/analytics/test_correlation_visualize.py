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


# --- Several series, two axes (Goal.md §2 çok eksenli grafik) ---------------

import json  # noqa: E402

from peanottsmor.tools.visualize import VEGA_LITE_MEDIA_TYPE  # noqa: E402


def _demo_table(units: dict[str, str], rows: tuple[dict[str, str], ...]) -> LoadedArtifact:
    return LoadedArtifact(
        ref=ActiveArtifactRef(artifact_id="artifact_demo", version=3),
        producer=None,
        rows=rows,
        columns=tuple(rows[0]),
        tool="compute",
        evidence={
            "runtime_column_semantics": {column: {"unit": unit} for column, unit in units.items()}
        },
    )


_DEMO_ROWS = (
    {"period": "2021-01", "kredi_endeks": "100", "kfe_endeks": "100", "faiz": "17.9", "ipotek_pay": "20.1"},
    {"period": "2021-02", "kredi_endeks": "104", "kfe_endeks": "103", "faiz": "18.4", "ipotek_pay": "22.9"},
    {"period": "2021-03", "kredi_endeks": "", "kfe_endeks": "107", "faiz": "19.2", "ipotek_pay": "21.0"},
    {"period": "2021-04", "kredi_endeks": "111", "kfe_endeks": "112", "faiz": "19.0", "ipotek_pay": "18.4"},
)
_DEMO_UNITS = {"kredi_endeks": "index", "kfe_endeks": "index", "faiz": "percent", "ipotek_pay": "percent"}


def _store(tmp_path: Path) -> ArtifactStore:
    return ArtifactStore(tmp_path, artifact_root=tmp_path / "artifacts", temp_root=tmp_path / "tmp")


def test_indices_and_rates_are_drawn_on_two_axes(tmp_path: Path) -> None:
    store = _store(tmp_path)
    call = run_visualize(
        {
            "input_ref": "t1",
            "kind": "line",
            "x": "period",
            "y": ["kredi_endeks", "kfe_endeks", "faiz", "ipotek_pay"],
        },
        active=_demo_table(_DEMO_UNITS, _DEMO_ROWS),
        store=store,
        run_id="visual-test",
    )

    assert call.result.status is ExecutionStatus.OK, call.result
    axes = {item["column"]: item["axis"] for item in call.result.summary["series"]}
    assert axes == {
        "kredi_endeks": "left", "kfe_endeks": "left", "faiz": "right", "ipotek_pay": "right",
    }
    assert call.spec is not None and call.spec.media_type == VEGA_LITE_MEDIA_TYPE
    spec = json.loads((tmp_path / "artifacts" / call.spec.artifact_id / "v0001" / "chart.vl.json").read_text(encoding="utf-8"))
    assert spec["resolve"] == {"scale": {"y": "independent"}}
    assert [layer["encoding"]["y"]["axis"]["orient"] for layer in spec["layer"]] == ["left", "right"]
    # Every plotted value comes from the table; the blank cell is absent, not zero.
    plotted = {(item["x"], item["seri"].split(" ")[0]): item["deger"] for item in spec["data"]["values"]}
    assert plotted[("2021-02", "faiz")] == 18.4
    assert ("2021-03", "kredi_endeks") not in plotted
    svg = (tmp_path / "artifacts" / call.chart.artifact_id / "v0001" / "chart.svg").read_text(encoding="utf-8")
    assert "sağ eksen" in svg
    # The missing March value breaks the index line into two pieces.
    assert svg.count('stroke="#2563eb" stroke-width="2"') == 1  # one segment of 2+ points
    assert svg.count('fill="#2563eb"/>') >= 1  # the lone April point


def test_three_units_are_refused_with_a_way_forward(tmp_path: Path) -> None:
    units = {**_DEMO_UNITS, "kredi_endeks": "TRY_million"}
    call = run_visualize(
        {"input_ref": "t1", "kind": "line", "x": "period", "y": ["kredi_endeks", "kfe_endeks", "faiz"]},
        active=_demo_table(units, _DEMO_ROWS),
        store=_store(tmp_path),
        run_id="visual-test",
    )

    assert call.result.status is ExecutionStatus.INVALID
    assert call.result.error_code == "chart_too_many_units"
    assert "rebase_index" in call.result.warnings_tr[0]


def test_an_explicit_right_axis_must_hold_one_unit(tmp_path: Path) -> None:
    call = run_visualize(
        {
            "input_ref": "t1",
            "kind": "bar",
            "x": "period",
            "y": ["kredi_endeks", "faiz"],
            "right_y": ["kredi_endeks", "faiz"],
        },
        active=_demo_table(_DEMO_UNITS, _DEMO_ROWS),
        store=_store(tmp_path),
        run_id="visual-test",
    )

    assert call.result.error_code == "chart_too_many_units"


def test_group_and_several_series_do_not_mix() -> None:
    import pytest
    from pydantic import ValidationError

    from peanottsmor.tools.visualize import VisualizeToolRequest

    with pytest.raises(ValidationError):
        VisualizeToolRequest.model_validate(
            {"input_ref": "t1", "kind": "line", "x": "p", "y": ["a", "b"], "group": "g"}
        )
    with pytest.raises(ValidationError):
        VisualizeToolRequest.model_validate(
            {"input_ref": "t1", "kind": "line", "x": "p", "y": ["a"], "right_y": ["b"]}
        )
