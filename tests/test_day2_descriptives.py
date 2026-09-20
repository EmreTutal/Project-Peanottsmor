from __future__ import annotations

import csv
import json
import shutil
from pathlib import Path

from peanottsmor.analytics.day2_descriptives import materialize_day2_descriptives
from peanottsmor.verification.day2_descriptives import verify_day2_descriptives


ROOT = Path(__file__).resolve().parents[1]
PARENT_RUN = "20260916T173242"
RUN_ID = "20260916T180000"


def _copy_inputs(target: Path) -> None:
    files = (
        ("data/features/day2_feature_matrix.csv", "data/features/day2_feature_matrix.csv"),
        ("data/quality/day2_feature_quality.json", "data/quality/day2_feature_quality.json"),
        ("config/analysis/day2_plan.v1.json", "config/analysis/day2_plan.v1.json"),
        ("analysis/plans/day2_causal_edges.csv", "analysis/plans/day2_causal_edges.csv"),
        (
            "tests/fixtures/day2_parent_transformation_ledger.csv",
            f"output/day2-analysis/{PARENT_RUN}/transformation_ledger.csv",
        ),
    )
    for source_relative, destination_relative in files:
        source = ROOT / source_relative
        destination = target / destination_relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)


def _materialize(target: Path) -> dict[str, Path]:
    return materialize_day2_descriptives(
        target,
        run_id=RUN_ID,
        created_at="2026-09-16T18:00:00+03:00",
        parent_feature_run_id=PARENT_RUN,
    )


def test_day2_descriptive_package_is_deterministic_and_verified(tmp_path: Path) -> None:
    _copy_inputs(tmp_path)
    outputs = _materialize(tmp_path)
    run_dir = tmp_path / "output/day2-analysis" / RUN_ID
    first = {
        str(path.relative_to(run_dir)): path.read_bytes()
        for path in run_dir.rglob("*")
        if path.is_file()
    }
    _materialize(tmp_path)
    second = {
        str(path.relative_to(run_dir)): path.read_bytes()
        for path in run_dir.rglob("*")
        if path.is_file()
    }
    assert second == first
    report = verify_day2_descriptives(tmp_path, run_id=RUN_ID)
    assert report == {
        "status": "pass",
        "run_id": RUN_ID,
        "descriptive_rows": 234,
        "correlation_rows": 28,
        "diagnostic_rows": 61,
        "figure_count": 4,
        "primary_sample_rows": 61,
        "errors": [],
    }
    assert outputs["summary"].is_file()


def test_day2_correlations_use_only_the_locked_common_sample(tmp_path: Path) -> None:
    _copy_inputs(tmp_path)
    outputs = _materialize(tmp_path)
    with outputs["correlation_table"].open("r", encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == 28
    assert {row["n_obs"] for row in rows} == {"61"}
    assert {row["sample_definition"] for row in rows} == {
        "locked 61-row primary common sample"
    }
    target = next(
        row for row in rows
        if row["variable_x"] == "log_forward_mortgaged_sales_total_1_3"
        and row["variable_y"] == "rate_change_pp"
    )
    assert float(target["correlation"]) < 0
    assert target["evidence_level"] == "descriptive"


def test_day2_diagnostics_preserve_ambiguity_and_all_months(tmp_path: Path) -> None:
    _copy_inputs(tmp_path)
    outputs = _materialize(tmp_path)
    with outputs["diagnostics"].open("r", encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert {row["model_id"] for row in rows} == {"PREMODEL-D2-003"}
    assert sum(row["diagnostic"].startswith("adf:") for row in rows) == 12
    assert sum(row["diagnostic"].startswith("kpss:") for row in rows) == 12
    assert "unit_root_not_rejected" in {row["status"] for row in rows}
    assert "stationarity_rejected" in {row["status"] for row in rows}
    unusual = [row for row in rows if row["status"] == "investigate_keep_in_primary"]
    assert unusual
    assert all("retained" in row["interpretation"] for row in unusual)
    summary = json.loads(outputs["summary"].read_text(encoding="utf-8"))
    assert summary["claim_limits"]["primary_exposure_coefficient_estimated"] is False
    assert summary["diagnostics"]["flagged_month_policy"] == "retain_all"


def test_day2_verifier_rejects_corrupted_statistics(tmp_path: Path) -> None:
    _copy_inputs(tmp_path)
    outputs = _materialize(tmp_path)
    text = outputs["descriptive_statistics"].read_text(encoding="utf-8")
    outputs["descriptive_statistics"].write_text(
        text.replace("30.466969697", "31.466969697", 1), encoding="utf-8"
    )
    report = verify_day2_descriptives(tmp_path, run_id=RUN_ID)
    assert report["status"] == "fail"
    assert any("mean does not independently recompute" in error for error in report["errors"])
    assert any("manifest output hash mismatch" in error for error in report["errors"])


def test_day2_manifest_records_diagnostic_conventions(tmp_path: Path) -> None:
    _copy_inputs(tmp_path)
    outputs = _materialize(tmp_path)
    manifest = json.loads(outputs["manifest"].read_text(encoding="utf-8"))
    assert manifest["stage"] == "D2-003"
    assert manifest["parent_feature_run_id"] == PARENT_RUN
    assert manifest["seed"] == 20260916
    assert manifest["diagnostic_conventions"]["stability_split"].endswith(
        "2023-09 / 2023-10"
    )
