"""change_point@1.0.0 on the frozen dataset and on synthetic series.

The real-data cases pin the breaks the tool must find on the handoff table;
the synthetic cases pin the behaviour the spec demands independently of the
data: a planted shift is found, noise is `inconclusive`, a gap is refused and
never filled, and an unregistered column gets no automatic transform.
"""

from __future__ import annotations

import csv
import json
import random
import tempfile
from pathlib import Path

import pytest

from peanottsmor.analytics.recipes import (
    ChangePointParams,
    HousingCreditRateParams,
    analyze_housing_credit_rate,
    detect_change_points,
)
from peanottsmor.analytics.recipes.change_point import (
    CAUSE_DISCLAIMER_TR,
    DROPPED_FIRST_ROW_WARNING_TR,
    MAX_SUMMARY_BREAKPOINTS,
    SCRIPT_REF,
    SHORT_WINDOW_WARNING_TR,
    TRUNCATED_SUMMARY_WARNING_TR,
    table_sha256,
)
from peanottsmor.contracts import (
    ActiveArtifactRef,
    ExecuteSelection,
    ExecutionStatus,
    RecipePayload,
    ScriptRef,
)
from peanottsmor.evidence import ArtifactStore
from peanottsmor.scripts.registry import build_registry
from peanottsmor.scripts.spec import ExecutionContext, ScriptExecutionError


ROOT = Path(__file__).resolve().parents[1]
Q01_REF = ScriptRef(script_id="analyze_housing_credit_rate", version="1.0.0")
Q02_REF = ScriptRef(script_id="deflate_housing_credit", version="1.0.0")
RATE = "housing_loan_rate_percent"
LOANS = "housing_loans_total_try_million"
SYNTHETIC = "synthetic_value"


def dataset_rows() -> tuple[dict[str, str], ...]:
    path = ROOT / "data" / "handoff" / "day1" / "p0_monthly_dataset.csv"
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return tuple(csv.DictReader(handle))


def months(count: int = 66) -> list[str]:
    result: list[str] = []
    year, month = 2021, 1
    for _ in range(count):
        result.append(f"{year:04d}-{month:02d}-01")
        month += 1
        if month == 13:
            year, month = year + 1, 1
    return result


def synthetic_rows(values: list[object]) -> tuple[dict[str, str], ...]:
    return tuple(
        {"month_start": month, SYNTHETIC: "" if value is None else str(value)}
        for month, value in zip(months(len(values)), values)
    )


def noise(seed: int = 7, count: int = 66) -> list[float]:
    generator = random.Random(seed)
    return [round(100.0 + generator.gauss(0.0, 1.0), 4) for _ in range(count)]


def context(
    rows: tuple[dict[str, str], ...], producer: ScriptRef = Q01_REF
) -> ExecutionContext:
    return ExecutionContext(
        repo_root=ROOT,
        active_artifact=ActiveArtifactRef(artifact_id="artifact_test", version=1),
        active_rows=rows,
        active_producer=producer,
    )


def run(rows: tuple[dict[str, str], ...], **params: object) -> RecipePayload:
    return detect_change_points(ChangePointParams(**params), context(rows))


def compact_size(summary: dict[str, object]) -> int:
    return len(json.dumps(summary, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


@pytest.mark.parametrize("penalty", [3.0, 5.0, 10.0])
def test_rate_has_exactly_one_stable_break_in_july_2023(penalty: float) -> None:
    payload = run(dataset_rows(), column=RATE, penalty=penalty)
    summary = payload.result.summary
    assert payload.result.status is ExecutionStatus.OK
    assert summary["transform"] == "none"
    assert summary["method"] == "pelt_l2"
    assert summary["penalty"] == penalty
    assert summary["min_segment_months"] == 6
    assert summary["breakpoints"] == [{"month": "2023-07", "stable": True}]
    assert summary["n_breakpoints"] == summary["n_stable_breakpoints"] == 1
    assert summary["n_observations"] == 66
    assert [segment["start"] for segment in summary["segments"]] == ["2021-01", "2023-07"]
    assert [segment["n"] for segment in summary["segments"]] == [30, 36]
    assert summary["segments"][0]["mean_original"] < summary["segments"][1]["mean_original"]
    assert summary["unit"] == "percent"
    assert payload.result.warnings_tr == []
    assert payload.answer_tr == CAUSE_DISCLAIMER_TR


def test_loans_auto_resolves_to_pct_change_and_finds_the_growth_breaks() -> None:
    payload = run(dataset_rows(), column=LOANS)
    summary = payload.result.summary
    assert summary["transform"] == "pct_change"
    assert payload.evidence["transform_origin"] == "registry"
    # A breakpoint is the first month of the new growth regime: the growth
    # observed in August is the first that belongs to the post-July regime.
    assert payload.result.status is ExecutionStatus.OK
    assert summary["breakpoints"] == [
        {"month": "2023-02", "stable": True},
        {"month": "2023-08", "stable": True},
        {"month": "2024-08", "stable": True},
    ]
    assert summary["n_stable_breakpoints"] == 3
    assert summary["n_observations"] == 65
    assert DROPPED_FIRST_ROW_WARNING_TR in payload.result.warnings_tr
    assert any("yüzde değişim" in warning for warning in payload.result.warnings_tr)
    assert payload.table_rows[0][f"regime_{LOANS}"] is None
    assert payload.table_rows[1][f"regime_{LOANS}"] == 1


def test_synthetic_level_shift_at_index_40_is_found_and_stable() -> None:
    values = noise()
    shifted = values[:40] + [value + 10.0 for value in values[40:]]
    payload = run(synthetic_rows(shifted), column=SYNTHETIC, transform="none")
    assert payload.result.status is ExecutionStatus.OK
    assert payload.result.summary["breakpoints"] == [
        {"month": months()[40][:7], "stable": True}
    ]
    regimes = [row[f"regime_{SYNTHETIC}"] for row in payload.table_rows]
    assert regimes == [1] * 40 + [2] * 26


def test_synthetic_flat_series_is_inconclusive_not_an_error() -> None:
    payload = run(synthetic_rows(noise()), column=SYNTHETIC, transform="none")
    assert payload.result.status is ExecutionStatus.INCONCLUSIVE
    assert payload.result.error_code is None
    assert payload.result.summary["n_stable_breakpoints"] == 0
    assert all(item["stable"] is False for item in payload.result.summary["breakpoints"])
    assert any("inconclusive" in warning for warning in payload.result.warnings_tr)
    assert payload.answer_tr.endswith(CAUSE_DISCLAIMER_TR)


@pytest.mark.parametrize("missing", ["", "nan", "NaN"])
def test_a_missing_value_inside_the_window_is_invalid_and_names_the_month(missing: str) -> None:
    values: list[object] = list(noise())
    values[30] = missing
    with pytest.raises(ScriptExecutionError) as caught:
        run(synthetic_rows(values), column=SYNTHETIC, transform="none")
    assert caught.value.error_code == "missing_observation"
    assert "2023-07" in str(caught.value)


def test_a_missing_month_row_is_invalid_and_never_filled() -> None:
    rows = dataset_rows()
    without_july = rows[:30] + rows[31:]
    with pytest.raises(ScriptExecutionError) as caught:
        run(without_july, column=RATE)
    assert caught.value.error_code == "missing_observation"
    assert "2023-07" in str(caught.value)


def test_an_unregistered_column_with_auto_is_invalid_but_runs_with_an_explicit_transform() -> None:
    rows = synthetic_rows(noise())
    with pytest.raises(ScriptExecutionError) as caught:
        run(rows, column=SYNTHETIC)
    assert caught.value.error_code == "arguments_invalid"
    assert "transform" in str(caught.value)
    payload = run(rows, column=SYNTHETIC, transform="pct_change")
    assert payload.result.summary["transform"] == "pct_change"
    assert payload.evidence["transform_origin"] == "explicit"


def test_a_window_too_short_for_the_segment_length_warns_and_is_inconclusive() -> None:
    payload = run(
        dataset_rows(), column=RATE, start_month="2024-01", end_month="2026-06",
        min_segment_months=24,
    )
    assert payload.result.summary["n_observations"] == 30
    assert payload.result.status is ExecutionStatus.INCONCLUSIVE
    assert payload.result.summary["n_breakpoints"] == 0
    assert SHORT_WINDOW_WARNING_TR in payload.result.warnings_tr
    default = run(dataset_rows(), column=RATE)
    assert SHORT_WINDOW_WARNING_TR not in default.result.warnings_tr


def test_too_few_observations_is_invalid() -> None:
    with pytest.raises(ScriptExecutionError) as caught:
        run(dataset_rows(), column=RATE, start_month="2025-01", end_month="2026-06")
    assert caught.value.error_code == "insufficient_data"


@pytest.mark.parametrize(
    ("params", "error_code"),
    [
        ({"column": "no_such_column"}, "arguments_invalid"),
        ({"column": "month_start"}, "arguments_invalid"),
        ({"column": "bddk_observation_date", "transform": "none"}, "arguments_invalid"),
        ({"column": RATE, "start_month": "2024-01", "end_month": "2023-01"}, "arguments_invalid"),
        ({"column": RATE, "start_month": "2019-01"}, "data_out_of_range"),
    ],
)
def test_bad_column_or_window_is_invalid(params: dict[str, object], error_code: str) -> None:
    with pytest.raises(ScriptExecutionError) as caught:
        run(dataset_rows(), **params)
    assert caught.value.error_code == error_code


def test_model_settable_parameters_are_bounded_and_closed() -> None:
    for bad in ({"penalty": 0.5}, {"penalty": 25}, {"min_segment_months": 2},
                {"min_segment_months": 30}, {"transform": "diff"}, {"sql": "select 1"},
                {"artifact_ref": {"artifact_id": "a", "version": 1}}):
        with pytest.raises(Exception):
            ChangePointParams(column=RATE, **bad)


def test_missing_active_table_is_a_context_error() -> None:
    with pytest.raises(ScriptExecutionError) as caught:
        detect_change_points(ChangePointParams(column=RATE), ExecutionContext(repo_root=ROOT))
    assert caught.value.error_code == "missing_context"


def test_any_producer_is_accepted_and_a_second_run_on_its_own_output_is_refused() -> None:
    rows = dataset_rows()
    first = detect_change_points(ChangePointParams(column=RATE), context(rows, Q02_REF))
    assert first.result.status is ExecutionStatus.OK
    second_input = tuple(
        {key: "" if value is None else str(value) for key, value in row.items()}
        for row in first.table_rows
    )
    with pytest.raises(ScriptExecutionError) as caught:
        run(second_input, column=RATE)
    assert caught.value.error_code == "arguments_invalid"
    # A different column on the same table is fine: the regime column it adds
    # is new, and the earlier regime column is carried along untouched.
    other = run(second_input, column=LOANS)
    assert f"regime_{RATE}" in other.table_rows[0]
    assert f"regime_{LOANS}" in other.table_rows[0]


def test_parent_columns_are_untouched_and_the_regime_column_is_wellformed() -> None:
    rows = dataset_rows()
    payload = run(rows, column=LOANS, start_month="2021-06", end_month="2025-12")
    regime_column = f"regime_{LOANS}"
    assert len(payload.table_rows) == len(rows)
    for before, after in zip(rows, payload.table_rows, strict=True):
        assert {key: after[key] for key in before} == before
        assert set(after) == set(before) | {regime_column}
    regimes = [row[regime_column] for row in payload.table_rows]
    months_list = [row["month_start"][:7] for row in payload.table_rows]
    labelled = [(month, regime) for month, regime in zip(months_list, regimes) if regime is not None]
    # Outside the window, and on the first window month the transform drops,
    # the cell is empty rather than filled.
    assert regimes[:6] == [None] * 6
    assert labelled[0][0] == "2021-07"
    assert labelled[-1][0] == "2025-12"
    assert regimes[-6:] == [None] * 6
    ids = [regime for _, regime in labelled]
    assert ids[0] == 1
    assert all(isinstance(regime, int) for regime in ids)
    assert all(after - before in (0, 1) for before, after in zip(ids, ids[1:]))
    assert len(labelled) == payload.result.summary["n_observations"]
    assert payload.result.summary["start_month"] == "2021-06"
    assert payload.result.summary["end_month"] == "2025-12"


def test_summary_stays_under_one_kilobyte_even_when_breaks_are_many() -> None:
    long_name = "housing_loans_real_2025_12_try_million"
    rows = tuple({**row, long_name: row[LOANS]} for row in dataset_rows())
    payload = run(rows, column=long_name, transform="pct_change", penalty=1.0, min_segment_months=3)
    summary = payload.result.summary
    assert summary["n_breakpoints"] > MAX_SUMMARY_BREAKPOINTS
    assert len(summary["breakpoints"]) == MAX_SUMMARY_BREAKPOINTS
    assert len(summary["segments"]) == MAX_SUMMARY_BREAKPOINTS + 1
    assert len(payload.evidence["breakpoints"]) == summary["n_breakpoints"]
    assert TRUNCATED_SUMMARY_WARNING_TR in payload.result.warnings_tr
    assert compact_size(summary) <= 1024
    default = run(dataset_rows(), column=LOANS)
    assert compact_size(default.result.summary) <= 1024


def test_evidence_binds_series_sources_and_method() -> None:
    payload = run(dataset_rows(), column=RATE)
    evidence = payload.evidence
    assert evidence["evidence_id"] in payload.result.evidence_ids
    assert evidence["series_ids"] == ["evds.housing_loan_rate"]
    assert payload.result.sources == ["https://evds3.tcmb.gov.tr/tumSeriler/450501/bie_kt100h"]
    assert evidence["method"] == "pelt_l2"
    assert evidence["params"]["sensitivity_penalties"] == [2.5, 5.0, 7.5]
    assert evidence["parent"] == {"artifact_id": "artifact_test", "version": 1}
    assert len(evidence["dataset_sha256"]) == 64
    assert evidence["input_table_sha256"] == table_sha256(dataset_rows())
    breakpoint = evidence["breakpoints"][0]
    assert breakpoint["month"] == "2023-07" and breakpoint["stable"] is True
    assert breakpoint["mean_before_original"] < breakpoint["mean_after_original"]
    assert breakpoint["penalties_present"] == [2.5, 5.0, 7.5]


def test_derived_column_evidence_carries_its_lineage() -> None:
    real = "housing_loans_real_2025_12_try_million"
    rows = tuple({**row, real: row[LOANS]} for row in dataset_rows())
    payload = run(rows, column=real, transform="pct_change")
    assert payload.evidence["series_ids"] == ["bddk.housing_loans.total", "evds.cpi"]
    assert len(payload.result.sources) == 2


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

        payload = detect_change_points(
            ChangePointParams(column=RATE),
            ExecutionContext(
                repo_root=ROOT, active_artifact=loaded.ref,
                active_rows=loaded.rows, active_producer=loaded.producer,
            ),
        )
        assert payload.evidence["input_table_sha256"] == table.sha256

        second = store.publish(
            run_id="run_cp",
            selection=ExecuteSelection(
                decision="execute", script_ref=SCRIPT_REF, arguments={"column": RATE}
            ),
            payload=payload, parent=loaded.ref,
        )
        version_two = store.load(ActiveArtifactRef(artifact_id=table.artifact_id, version=2))
        assert version_two.producer == SCRIPT_REF
        assert version_two.columns == (*loaded.columns, f"regime_{RATE}")
        for before, after in zip(loaded.rows, version_two.rows, strict=True):
            assert {key: after[key] for key in before} == before
        assert second.status is ExecutionStatus.OK


def test_registry_entry_follows_the_existing_recipes() -> None:
    registered = build_registry().lookup(SCRIPT_REF)
    spec = registered.spec
    assert spec.requires_active_artifact is True
    assert spec.description_tr == (
        "Aylık bir serinin ortalama seviyesinin veya büyüme hızının değiştiği "
        "tarihleri bulur. Neden belirtmez. Aktif tablodaki bir sütunun 'seviyesi ne "
        "zaman değişti', 'ne zaman kırıldı' veya 'rejim değiştirdi' soruları bu tarife "
        "gider; tabloyu yeniden üretmez."
    )
    assert spec.allowed_phases == ("recipe_execution",)
    schema = spec.parameters_schema
    assert schema["additionalProperties"] is False
    assert schema["required"] == ["column"]
    assert schema["properties"]["penalty"]["minimum"] == 1.0
    assert schema["properties"]["penalty"]["maximum"] == 20.0
    assert set(schema["properties"]) == {
        "column", "transform", "penalty", "min_segment_months", "start_month", "end_month",
    }
    assert registered.handler is detect_change_points
