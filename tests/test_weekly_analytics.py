"""The three analytics tools on a weekly table.

Frequency is a property of the table: the tools read it from the key column and
take every per-frequency constant from it, so the model cannot ask for "weekly"
on a monthly table or the reverse. These tests pin that reading, the weekly
floors (52 observations, 26-week segments, 156 weeks of overlap, 104 weeks for a
seasonal fit), the wording, and that each independent verifier agrees with its
own tool's output and rejects a tampered table.

The synthetic table mirrors what the BDDK weekly bulletin actually looks like:
dated rows, one per calendar week, mostly Fridays, with a few dates moved to
another weekday by a holiday. A strict seven-day rule would refuse the real data.
"""

from __future__ import annotations

import datetime as dt
import math
import random

import pytest

from peanottsmor.analytics.recipes._common import (
    FREQUENCY_UNSUPPORTED,
    off_schedule_periods,
    period_keys,
    resolve_window,
)
from peanottsmor.contracts import ActiveArtifactRef, ExecutionStatus
from peanottsmor.evidence import LoadedArtifact
from peanottsmor.orchestration.engine import PLAN_TEMPLATES
from peanottsmor.scripts.registry import build_registry
from peanottsmor.scripts.spec import ScriptExecutionError
from peanottsmor.tools import run_anomaly, run_causality, run_change_detection
from peanottsmor.verification import verify_recipe_payload
from peanottsmor.verification.anomaly import period_labels

from support.analytics import ROOT, compact_size, dataset_rows

REGISTRY = build_registry()
CREDIT = "bddk_total_credit_weekly"
DEPOSITS = "bddk_total_deposits_weekly"
WEEKS = 260
SPIKE_INDEX = 120
SHIFT_INDEX = 130
LEAD = 3
#: Weeks whose date is moved off Friday, as holidays do in the published bulletin.
HOLIDAY_INDICES = (15, 70, SPIKE_INDEX)


def week_dates(count: int = WEEKS) -> list[str]:
    first = dt.date(2021, 1, 8)  # a Friday
    dates = [first + dt.timedelta(weeks=index) for index in range(count)]
    for index in HOLIDAY_INDICES:
        if index < count:
            dates[index] -= dt.timedelta(days=1)
    return [date.isoformat() for date in dates]


def weekly_rows(columns: dict[str, list[float]], count: int = WEEKS) -> tuple[dict[str, str], ...]:
    dates = week_dates(count)
    return tuple(
        {"period": dates[index], **{name: repr(float(values[index])) for name, values in columns.items()}}
        for index in range(count)
    )


def seasonal_spike(seed: int = 5) -> list[float]:
    """A 52-week season, small noise, and one planted spike."""
    rng = random.Random(seed)
    values = [
        1000.0 + 20.0 * math.sin(2 * math.pi * index / 52) + rng.gauss(0, 1.0)
        for index in range(WEEKS)
    ]
    values[SPIKE_INDEX] += 40.0
    return values


def level_shift(seed: int = 9) -> list[float]:
    rng = random.Random(seed)
    return [100.0 + (15.0 if index >= SHIFT_INDEX else 0.0) + rng.gauss(0, 1.0) for index in range(WEEKS)]


def lead_pair(seed: int = 3) -> tuple[list[float], list[float]]:
    rng = random.Random(seed)
    cause = [rng.gauss(0, 1.0) for _ in range(WEEKS)]
    effect = [
        (0.8 * cause[index - LEAD] if index >= LEAD else 0.0) + rng.gauss(0, 0.5)
        for index in range(WEEKS)
    ]
    return cause, effect


def loaded(rows) -> LoadedArtifact:
    return LoadedArtifact(
        ref=ActiveArtifactRef(artifact_id="artifact_weekly", version=1),
        producer=None, tool="lakehouse", rows=tuple(rows), columns=tuple(rows[0]),
    )


def verify(script_id: str, payload, arguments: dict[str, object], parent_rows):
    template = PLAN_TEMPLATES[script_id]
    return verify_recipe_payload(
        run_id="run_weekly", script_ref=payload.result.script_ref, arguments=arguments,
        payload=payload, verifier_ids=template.verifier_ids,
        requirement_ids=template.satisfies_requirement_ids,
        parent_rows=tuple(dict(row) for row in parent_rows), repo_root=ROOT,
    )


def tampered(payload, mutate):
    rows = [dict(row) for row in payload.table_rows]
    mutate(rows)
    return payload.model_copy(update={"table_rows": rows})


# ---------------------------------------------------------------- frequency


def test_frequency_is_read_from_the_key_column_by_both_sides() -> None:
    weekly = weekly_rows({CREDIT: level_shift()})
    labels, frequency = period_keys(weekly)
    assert frequency == "weekly" and labels[0] == "2021-01-08" and len(labels) == WEEKS
    assert period_labels(weekly) == (labels, "weekly")
    # The holiday weeks are off the usual weekday and are still one per calendar week.
    assert off_schedule_periods(labels, "weekly") == [labels[index] for index in HOLIDAY_INDICES]

    monthly = dataset_rows()
    labels, frequency = period_keys(monthly)
    assert frequency == "monthly" and labels[0] == "2021-01"
    assert period_labels(monthly) == (labels, "monthly")
    assert off_schedule_periods(labels, "monthly") == []


def test_a_window_on_a_weekly_table_is_whole_months_of_weeks() -> None:
    labels, frequency = period_keys(weekly_rows({CREDIT: level_shift()}))
    start, end, window = resolve_window(labels, "2022-01", "2022-12", frequency)
    assert (start, end, len(window)) == ("2022-01-07", "2022-12-30", 52)
    with pytest.raises(ScriptExecutionError) as refused:
        resolve_window(labels, "2019-01", "2022-12", frequency)
    assert refused.value.error_code == "data_out_of_range"


def test_a_missing_week_is_a_named_gap_not_a_frequency_problem() -> None:
    rows = list(weekly_rows({CREDIT: level_shift()}))
    del rows[40]
    labels, frequency = period_keys(tuple(rows))
    assert frequency == "weekly"
    with pytest.raises(ScriptExecutionError) as refused:
        resolve_window(labels, None, None, frequency)
    assert refused.value.error_code == "missing_observation"
    assert "2021-10-11" in str(refused.value)  # the Monday of the missing week


@pytest.mark.parametrize(
    "keys",
    [
        ["2021-01", "2021-01-08", "2021-01-15"] + week_dates(60)[3:],            # month and date keys mixed
        [(dt.date(2021, 1, 4) + dt.timedelta(days=i)).isoformat() for i in range(60)],   # daily
        [(dt.date(2021, 1, 31) + dt.timedelta(days=31 * i)).isoformat() for i in range(60)],  # ~monthly, not first-of-month
        ["2021-01-08"],                                                           # a single dated row
    ],
)
def test_a_table_that_is_neither_monthly_nor_weekly_is_refused_as_invalid(keys) -> None:
    rows = tuple({"period": key, CREDIT: "1.0"} for key in keys)
    with pytest.raises(ScriptExecutionError) as refused:
        period_keys(rows)
    assert refused.value.error_code == FREQUENCY_UNSUPPORTED
    with pytest.raises(ValueError):
        period_labels(rows)
    call = run_anomaly({"column": CREDIT, "transform": "none"}, registry=REGISTRY, repo_root=ROOT, active=loaded(rows))
    assert call.result.status is ExecutionStatus.INVALID
    assert call.result.error_code == FREQUENCY_UNSUPPORTED
    assert call.payload is None


# ---------------------------------------------------------------- anomaly


def test_anomaly_finds_the_planted_week_under_a_52_week_season_and_marks_the_holiday_week() -> None:
    rows = weekly_rows({CREDIT: seasonal_spike()})
    arguments = {"column": CREDIT, "transform": "none", "deseasonalize": "yes"}
    call = run_anomaly(arguments, registry=REGISTRY, repo_root=ROOT, active=loaded(rows))
    result = call.result
    assert result.status is ExecutionStatus.OK, result.error_code
    summary = result.summary
    assert summary["frequency"] == "weekly" and summary["deseasonalized"] is True
    assert summary["n_observations"] == WEEKS
    spike_week = week_dates()[SPIKE_INDEX]
    assert summary["anomalies"][0] == {
        "month": spike_week, "score": summary["anomalies"][0]["score"],
        "direction": "up", "off_schedule": True,
    }
    assert summary["n_off_schedule_anomalies"] >= 1
    assert call.payload is not None
    assert call.payload.evidence["seasonal_period"] == 52
    assert call.payload.evidence["frequency"] == "weekly"
    assert call.payload.evidence["off_schedule_periods"] == [week_dates()[i] for i in HOLIDAY_INDICES]
    answer = call.payload.answer_tr
    assert "aykırı hafta bulundu" in answer
    assert f"{spike_week} (yukarı" in answer and "olağan yayın günü dışında" in answer
    assert " ay " not in answer and "aylık" not in " ".join(result.warnings_tr)
    assert any("olağan yayın gününe denk gelmiyor" in warning and spike_week in warning for warning in result.warnings_tr)
    assert call.report is not None and call.report.safe_to_synthesize


def test_a_single_planted_week_is_the_only_flag_without_a_season() -> None:
    rng = random.Random(21)
    values = [500.0 + rng.gauss(0, 1.0) for _ in range(WEEKS)]
    values[200] += 30.0
    rows = weekly_rows({CREDIT: values})
    call = run_anomaly({"column": CREDIT, "transform": "none"}, registry=REGISTRY, repo_root=ROOT, active=loaded(rows))
    summary = call.result.summary
    assert call.result.status is ExecutionStatus.OK, call.result.error_code
    assert [item["month"] for item in summary["anomalies"]] == [week_dates()[200]]
    assert "off_schedule" not in summary["anomalies"][0] and summary["n_off_schedule_anomalies"] == 0
    assert call.payload is not None
    assert f"1 aykırı hafta bulundu; aykırı haftalar: {week_dates()[200]} (yukarı" in call.payload.answer_tr
    assert not any("olağan yayın gününe" in warning for warning in call.result.warnings_tr)


def test_anomaly_weekly_floors_are_a_year_of_weeks_and_two_for_a_season() -> None:
    values = seasonal_spike()
    short = weekly_rows({CREDIT: values}, count=51)
    call = run_anomaly({"column": CREDIT, "transform": "none"}, registry=REGISTRY, repo_root=ROOT, active=loaded(short))
    assert (call.result.status, call.result.error_code) == (ExecutionStatus.INVALID, "insufficient_data")

    one_season = weekly_rows({CREDIT: values}, count=103)
    forced = run_anomaly(
        {"column": CREDIT, "transform": "none", "deseasonalize": "yes"},
        registry=REGISTRY, repo_root=ROOT, active=loaded(one_season),
    )
    assert forced.result.error_code == "insufficient_data"
    plain = run_anomaly({"column": CREDIT, "transform": "none"}, registry=REGISTRY, repo_root=ROOT, active=loaded(one_season))
    assert plain.result.status in {ExecutionStatus.OK, ExecutionStatus.INCONCLUSIVE}
    assert plain.result.summary["deseasonalized"] is False


def test_anomaly_weekly_wording_and_summary_budget_with_many_flags() -> None:
    rng = random.Random(11)
    values = [100.0 + rng.gauss(0, 1.0) * (8.0 if index % 9 == 0 else 1.0) for index in range(WEEKS)]
    rows = weekly_rows({CREDIT: values})
    call = run_anomaly({"column": CREDIT, "threshold": 2.0}, registry=REGISTRY, repo_root=ROOT, active=loaded(rows))
    summary = call.result.summary
    assert call.result.status is ExecutionStatus.OK, call.result.error_code
    assert summary["transform"] == "pct_change" and summary["n_observations"] == WEEKS - 1
    assert summary["n_anomalies"] > 8 and len(summary["anomalies"]) == 8
    assert compact_size(summary) <= 1024
    warnings = " ".join(call.result.warnings_tr)
    assert "haftalık yüzde değişim" in warnings and "ilk haftası" in warnings
    assert "Aykırı hafta sayısı özet sınırını aştı" in warnings
    assert call.payload is not None and "en belirgin olanlar" in call.payload.answer_tr


def test_the_anomaly_verifiers_reject_a_tampered_weekly_table() -> None:
    rows = weekly_rows({CREDIT: seasonal_spike()})
    arguments = {"column": CREDIT, "transform": "none", "deseasonalize": "yes"}
    payload = run_anomaly(arguments, registry=REGISTRY, repo_root=ROOT, active=loaded(rows)).payload
    assert payload is not None and verify("anomaly", payload, arguments, rows).safe_to_synthesize

    def flip_flag(table):
        table[10][f"anomaly_{CREDIT}"] = 1
    def change_parent_cell(table):
        table[5][CREDIT] = "1.0"
    for mutate, code in ((flip_flag, "flags_mismatch"), (change_parent_cell, "parent_column_values_changed")):
        report = verify("anomaly", tampered(payload, mutate), arguments, rows)
        assert not report.safe_to_synthesize
        assert code in report.blocking_failure_codes

    lying = payload.model_copy(update={"result": payload.result.model_copy(
        update={"summary": {**payload.result.summary, "frequency": "monthly"}}
    )})
    report = verify("anomaly", lying, arguments, rows)
    assert "frequency_mismatch" in report.blocking_failure_codes


# ---------------------------------------------------------------- change_point


def test_change_point_finds_the_weekly_level_shift_with_a_26_week_default_segment() -> None:
    rows = weekly_rows({CREDIT: level_shift()})
    arguments = {"column": CREDIT, "transform": "none"}
    call = run_change_detection(arguments, registry=REGISTRY, repo_root=ROOT, active=loaded(rows))
    summary = call.result.summary
    assert call.result.status is ExecutionStatus.OK, call.result.error_code
    assert summary["frequency"] == "weekly" and summary["min_segment_months"] == 26
    dates = week_dates()
    assert summary["breakpoints"] == [{"month": dates[SHIFT_INDEX], "stable": True}]
    assert call.payload is not None and dates[SHIFT_INDEX] in call.payload.answer_tr
    assert call.report is not None and call.report.safe_to_synthesize

    explicit = run_change_detection(
        {**arguments, "min_segment_months": 8}, registry=REGISTRY, repo_root=ROOT, active=loaded(rows)
    )
    assert explicit.result.summary["min_segment_months"] == 8
    # MIA was measured spelling defaults out; an echoed monthly default is not a request for six weeks.
    echoed = run_change_detection(
        {**arguments, "min_segment_months": 6}, registry=REGISTRY, repo_root=ROOT, active=loaded(rows)
    )
    assert echoed.result.summary["min_segment_months"] == 26
    assert echoed.payload is not None and echoed.payload.evidence["params"]["min_segment_requested"] == 6
    assert any("haftalık varsayılanla alındı" in warning for warning in echoed.result.warnings_tr)
    assert not any("haftalık varsayılanla alındı" in warning for warning in explicit.result.warnings_tr)

    too_short = weekly_rows({CREDIT: level_shift()}, count=51)
    refused = run_change_detection(arguments, registry=REGISTRY, repo_root=ROOT, active=loaded(too_short))
    assert refused.result.error_code == "insufficient_data"


def test_the_change_point_verifiers_reject_a_tampered_weekly_table() -> None:
    rows = weekly_rows({CREDIT: level_shift()})
    arguments = {"column": CREDIT, "transform": "none"}
    payload = run_change_detection(arguments, registry=REGISTRY, repo_root=ROOT, active=loaded(rows)).payload
    assert payload is not None and verify("change_point", payload, arguments, rows).safe_to_synthesize

    def move_regime(table):
        table[SHIFT_INDEX - 3][f"regime_{CREDIT}"] = 2
    def change_value(table):
        for index in range(60, 70):
            table[index][CREDIT] = "160.0"
    for mutate in (move_regime, change_value):
        assert not verify("change_point", tampered(payload, mutate), arguments, rows).safe_to_synthesize

    lying = payload.model_copy(update={"result": payload.result.model_copy(
        update={"summary": {**payload.result.summary, "frequency": "monthly"}}
    )})
    assert "frequency_mismatch" in verify("change_point", lying, arguments, rows).blocking_failure_codes


# ---------------------------------------------------------------- lagged_association


def lagged_arguments(**extra: object) -> dict[str, object]:
    return {
        "cause_column": CREDIT, "effect_column": DEPOSITS, "claim_level": "association",
        "hypothesis_tr": "Kredi değişimi mevduatı üç hafta sonra etkiler", "transform": "none", **extra,
    }


def test_lagged_association_finds_a_three_week_lead_with_weekly_defaults() -> None:
    cause, effect = lead_pair()
    rows = weekly_rows({CREDIT: cause, DEPOSITS: effect})
    call = run_causality(lagged_arguments(), registry=REGISTRY, repo_root=ROOT, active=loaded(rows))
    summary = call.result.summary
    assert call.result.status is ExecutionStatus.OK, call.result.error_code
    assert summary["frequency"] == "weekly" and summary["max_lag"] == 12
    assert summary["n"] == WEEKS and summary["best_lag"] == LEAD
    assert call.payload is not None
    assert call.payload.evidence["params"]["min_overlap"] == 156
    answer = call.payload.answer_tr
    assert f"{WEEKS} ortak hafta" in answer and f"{LEAD} hafta gecikmede" in answer
    assert " ay " not in answer and "neden olur" not in answer
    assert call.report is not None and call.report.safe_to_synthesize
    best = next(value for value in call.report.verified_values if value.name == "best_lag")
    assert best.unit == "weeks"

    explicit = run_causality(lagged_arguments(max_lag=4), registry=REGISTRY, repo_root=ROOT, active=loaded(rows))
    assert explicit.result.summary["max_lag"] == 4
    echoed = run_causality(lagged_arguments(max_lag=6), registry=REGISTRY, repo_root=ROOT, active=loaded(rows))
    assert echoed.result.summary["max_lag"] == 12
    assert echoed.payload is not None and echoed.payload.evidence["params"]["max_lag_requested"] == 6


def test_lagged_association_needs_156_weeks_of_overlap() -> None:
    cause, effect = lead_pair()
    rows = weekly_rows({CREDIT: cause, DEPOSITS: effect}, count=150)
    call = run_causality(lagged_arguments(), registry=REGISTRY, repo_root=ROOT, active=loaded(rows))
    assert call.result.status is ExecutionStatus.INCONCLUSIVE
    assert call.result.summary["failed_guard"] == "overlap"
    assert call.result.summary["grade"] == "not_testable"


def test_the_lagged_association_verifiers_reject_a_tampered_weekly_table() -> None:
    cause, effect = lead_pair()
    rows = weekly_rows({CREDIT: cause, DEPOSITS: effect})
    arguments = lagged_arguments()
    payload = run_causality(arguments, registry=REGISTRY, repo_root=ROOT, active=loaded(rows)).payload
    assert payload is not None and verify("lagged_association", payload, arguments, rows).safe_to_synthesize

    def change_effect(table):
        for index in range(100, 140):
            table[index][DEPOSITS] = "0.0"
    report = verify("lagged_association", tampered(payload, change_effect), arguments, rows)
    assert not report.safe_to_synthesize

    lying = payload.model_copy(update={"result": payload.result.model_copy(
        update={"summary": {**payload.result.summary, "frequency": "monthly"}}
    )})
    assert "frequency_mismatch" in verify("lagged_association", lying, arguments, rows).blocking_failure_codes


# ---------------------------------------------------------------- DQ11 end to end


def test_dq11_lakehouse_weekly_table_continues_into_anomaly_through_the_graph(tmp_path) -> None:
    """DQ11: the real weekly total-credit series, published by the Lakehouse tool, scored by anomaly."""

    import json
    from dataclasses import dataclass

    from peanottsmor.catalog import load_catalog
    from peanottsmor.contracts import ExecuteSelection, Phase, QuestionRequest, ScriptRef
    from peanottsmor.evidence import ArtifactStore
    from peanottsmor.evidence.artifacts import load_table
    from peanottsmor.llm import SelectorOutcome
    from peanottsmor.orchestration import answer_question
    from peanottsmor.orchestration.materialise import materialise_series
    from peanottsmor.tools import LakehouseToolRequest

    @dataclass
    class Fixed:
        def select(self, request, descriptors, active_metadata):
            assert active_metadata["producer"] == {"tool": "lakehouse"}
            return SelectorOutcome(ExecuteSelection(
                decision="execute", script_ref=ScriptRef(script_id="anomaly", version="1.0.0"),
                arguments={"column": CREDIT},
            ))

    store = ArtifactStore(ROOT, artifact_root=tmp_path / "artifacts", temp_root=tmp_path / "tmp")
    lake = materialise_series(
        request=LakehouseToolRequest(
            series_ids=("bddk.total_credit.weekly",), start_month="2021-01", end_month="2026-06"
        ),
        catalog=load_catalog(ROOT), repo_root=ROOT, phase=Phase.RECIPE_EXECUTION,
        run_id="run_dq11_lakehouse", artifact_store=store,
    )
    assert lake.result.status is ExecutionStatus.OK, lake.result.error_code
    assert lake.result.summary["grain"] == "weekly" and lake.artifact is not None
    v1 = lake.artifact.active_ref

    answer = answer_question(
        QuestionRequest(
            question_tr="Haftalık toplam kredi serisinde olağandışı haftaları tespit et.",
            active_artifact=v1,
        ),
        selector=Fixed(), registry=REGISTRY, artifact_store=store, repo_root=ROOT,
        database_path=tmp_path / "orchestrator.sqlite3", run_id="run_dq11_anomaly",
    )
    assert answer.status is ExecutionStatus.OK, (answer.error_code, answer.answer_tr)
    assert "aykırı hafta bulundu" in answer.answer_tr
    table = next(item for item in answer.artifacts if item.kind == "table")
    assert (table.artifact_id, table.version, table.parent) == (v1.artifact_id, 2, v1)

    folder = store.root / v1.artifact_id / "v0002"
    evidence = json.loads((folder / "evidence.json").read_text(encoding="utf-8"))
    assert evidence["frequency"] == "weekly" and evidence["transform"] == "pct_change"
    assert evidence["series_ids"] == ["bddk.total_credit.weekly"]
    assert evidence["input_table_sha256"] == load_table(store, v1).metadata.table.sha256
    assert len(evidence["off_schedule_periods"]) == 14
    checks = {check["verifier_id"]: check["status"] for check in evidence["verification"]["checks"]}
    assert checks == {
        "anomaly.recompute": "passed", "anomaly.parent_columns_unchanged": "passed",
        "anomaly.flag_column_wellformed": "passed", "common.evidence_binding": "passed",
        "common.series_binding": "passed",
    }
