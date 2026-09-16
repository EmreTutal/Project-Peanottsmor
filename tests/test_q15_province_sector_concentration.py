from __future__ import annotations

from copy import deepcopy
from pathlib import Path

import pytest

from peanottsmor.analytics.operators.panel_hhi import PanelHHIParams, apply_panel_hhi
from peanottsmor.analytics.recipes import (
    ProvinceSectorConcentrationParams,
    analyze_province_sector_concentration,
)
from peanottsmor.analytics.recipes.province_sector_concentration import SCRIPT_REF
from peanottsmor.contracts import ExecuteSelection, ExecutionStatus, QuestionRequest
from peanottsmor.evidence import ArtifactStore, add_required_caveats, render_verified_payload
from peanottsmor.catalog import load_catalog
from peanottsmor.lakehouse import build_panel_table, column_name
from peanottsmor.llm import SelectorOutcome
from peanottsmor.orchestration import answer_question
from peanottsmor.orchestration.engine import PLAN_TEMPLATES
from peanottsmor.scripts.registry import build_registry
from peanottsmor.scripts.spec import ExecutionContext, ScriptExecutionError
from peanottsmor.verification import verify_recipe_payload


ROOT = Path(__file__).resolve().parents[1]
ARGUMENTS = {
    "start_year": 2021,
    "start_quarter": 1,
    "end_year": 2026,
    "end_quarter": 2,
}


def _panel():
    return build_panel_table(
        ("finturk.sectoral.tourism", "finturk.sectoral.agriculture"),
        catalog=load_catalog(ROOT),
        repo_root=ROOT,
        start_period="2021-03",
        end_period="2026-06",
    )


def _operator_params():
    return PanelHHIParams(
        sector_id="tourism",
        sector_label_tr="Turizm",
        value_series_id="finturk.sectoral.tourism",
        expected_periods=tuple(
            f"{year:04d}-{quarter * 3:02d}"
            for year in range(2021, 2027)
            for quarter in range(1, 5)
            if (year, quarter) <= (2026, 2)
        ),
    )


class _Q15Selector:
    def select(self, request, descriptors, active_metadata):
        return SelectorOutcome(
            ExecuteSelection(
                decision="execute",
                script_ref=SCRIPT_REF,
                arguments=ARGUMENTS,
            )
        )


def _payload():
    return analyze_province_sector_concentration(
        ProvinceSectorConcentrationParams(**ARGUMENTS),
        ExecutionContext(repo_root=ROOT),
    )


def _report(payload):
    template = PLAN_TEMPLATES[SCRIPT_REF.script_id]
    return verify_recipe_payload(
        run_id="run_q15",
        script_ref=SCRIPT_REF,
        arguments=ARGUMENTS,
        payload=payload,
        verifier_ids=template.verifier_ids,
        requirement_ids=template.satisfies_requirement_ids,
    )


def test_q15_golden_hhi_periods_population_and_lineage() -> None:
    payload = _payload()
    assert payload.result.summary == {
        "start_period": "2021-Q1",
        "end_period": "2026-Q2",
        "period_count": 22,
        "expected_province_count": 81,
        "sector_count": 2,
        "row_count": 3564,
        "top_group_row_count": 440,
        "max_increase_transition_count": 2,
        "coverage_status": "complete",
        "tourism_max_increase_periods": "2021-Q4",
        "tourism_max_hhi_change": 207.282746,
        "agriculture_max_increase_periods": "2023-Q4",
        "agriculture_max_hhi_change": 34.242228,
    }
    assert len(payload.table_rows) == 22 * 81 * 2
    assert payload.table_rows[0] == {
        "month_start": "2021-03-01",
        "period_label": "2021-Q1",
        "sector": "tourism",
        "sector_label_tr": "Turizm",
        "entity": "ANTALYA",
        "rank_desc": 1,
        "balance_try_million": 57165.359,
        "province_share_percent": 42.621829,
        "hhi_0_10000": 3026.388627,
        "hhi_change_qoq": None,
        "hhi_contribution_qoq": None,
        "is_top_group": True,
        "is_max_increase_period": False,
    }
    assert payload.evidence["operator_pipeline"]["operator_ref"] == "panel_hhi@1.0.0"
    assert payload.evidence["maximum_increases"] == [
        {
            "sector": "tourism",
            "from_period": "2021-09",
            "to_period": "2021-12",
            "from_period_label": "2021-Q3",
            "to_period_label": "2021-Q4",
            "hhi_change_unrounded": "207.282746357957628701676885",
            "province_contribution_sum_unrounded": "207.2827463579576287016768877",
        },
        {
            "sector": "agriculture_and_fisheries",
            "from_period": "2023-09",
            "to_period": "2023-12",
            "from_period_label": "2023-Q3",
            "to_period_label": "2023-Q4",
            "hhi_change_unrounded": "34.2422277091027209533192796",
            "province_contribution_sum_unrounded": "34.24222770910272095331928010",
        },
    ]
    assert len(payload.evidence["foreign_context"]) == 44
    assert all(
        item["included_in_domestic_hhi"] is False
        for item in payload.evidence["foreign_context"]
    )


def test_q15_independent_verification_and_closed_renderer_pass() -> None:
    payload = add_required_caveats(_payload())
    report = _report(payload)
    assert report.safe_to_synthesize, report.blocking_failure_codes
    assert {check.verifier_id for check in report.checks} >= {
        "province_sector_concentration.panel_shape",
        "province_sector_concentration.shares_hhi",
        "province_sector_concentration.change_contributions",
        "province_sector_concentration.ranking_ties",
        "province_sector_concentration.units_population_claims",
    }
    rendered = render_verified_payload(payload, report)
    assert "2021-Q1–2026-Q2" in rendered.answer_tr
    assert "22 çeyrekte 81 il ve 2 sektör" in rendered.answer_tr
    assert "2021-Q4" in rendered.answer_tr
    assert "2023-Q4" in rendered.answer_tr
    assert any(
        "yeni kredi kullandırımını göstermez" in warning
        for warning in rendered.result.warnings_tr
    )
    assert rendered.evidence["grade"] == "descriptive"


def test_q15_fixture_routing_runs_through_public_runtime_and_publishes(tmp_path) -> None:
    store = ArtifactStore(
        ROOT,
        artifact_root=tmp_path / "artifacts",
        temp_root=tmp_path / "tmp",
    )
    answer = answer_question(
        QuestionRequest(
            question_tr=(
                "2021 ilk çeyrek-2026 ikinci çeyrek arasında turizm ve tarım "
                "kredilerinin il bazındaki dağılımını ve yoğunlaşmasını göster."
            )
        ),
        selector=_Q15Selector(),
        registry=build_registry(),
        artifact_store=store,
        repo_root=ROOT,
        run_id="runtime_q15",
        session_id="runtime_q15_session",
        command_id="runtime_q15_command",
        database_path=tmp_path / "orchestrator.sqlite3",
    )
    assert answer.status is ExecutionStatus.OK
    assert answer.selected_script == SCRIPT_REF
    assert answer.error_code is None
    assert "22 çeyrekte 81 il ve 2 sektör" in answer.answer_tr
    assert {artifact.kind for artifact in answer.artifacts} == {"table", "evidence"}


def test_q15_wrong_denominator_share_hhi_or_scale_is_blocked() -> None:
    payload = add_required_caveats(_payload())
    rows = [dict(row) for row in payload.table_rows]
    rows[0]["province_share_percent"] += 1
    report = _report(payload.model_copy(update={"table_rows": rows}))
    assert not report.safe_to_synthesize
    assert "province_sector_concentration_arithmetic_mismatch" in report.blocking_failure_codes

    evidence = deepcopy(payload.evidence)
    evidence["source_values"][0]["hhi_unrounded"] = "1"
    report = _report(payload.model_copy(update={"evidence": evidence}))
    assert not report.safe_to_synthesize
    assert "province_sector_concentration_arithmetic_mismatch" in report.blocking_failure_codes

    evidence = deepcopy(payload.evidence)
    evidence["units"]["display_balance"]["conversion"] = "/1000000"
    report = _report(payload.model_copy(update={"evidence": evidence}))
    assert not report.safe_to_synthesize
    assert "province_sector_concentration_arithmetic_mismatch" in report.blocking_failure_codes


def test_q15_wrong_period_order_delta_or_contribution_is_blocked() -> None:
    payload = add_required_caveats(_payload())
    target_index = next(
        index
        for index, row in enumerate(payload.table_rows)
        if row["sector"] == "tourism" and row["period_label"] == "2021-Q2"
    )
    rows = [dict(row) for row in payload.table_rows]
    rows[target_index]["hhi_contribution_qoq"] += 1
    report = _report(payload.model_copy(update={"table_rows": rows}))
    assert not report.safe_to_synthesize
    assert "province_sector_concentration_change_mismatch" in report.blocking_failure_codes

    evidence = deepcopy(payload.evidence)
    evidence["maximum_increases"][0]["to_period"] = "2022-03"
    report = _report(payload.model_copy(update={"evidence": evidence}))
    assert not report.safe_to_synthesize
    assert "province_sector_concentration_change_mismatch" in report.blocking_failure_codes

    rows = [dict(row) for row in payload.table_rows]
    rows[0], rows[1] = rows[1], rows[0]
    report = _report(payload.model_copy(update={"table_rows": rows}))
    assert not report.safe_to_synthesize
    assert "province_sector_concentration_ranking_mismatch" in report.blocking_failure_codes


def test_q15_missing_row_rank_or_rounded_order_corruption_is_blocked() -> None:
    payload = add_required_caveats(_payload())
    rows = [dict(row) for row in payload.table_rows[1:]]
    report = _report(payload.model_copy(update={"table_rows": rows}))
    assert not report.safe_to_synthesize
    assert "province_sector_concentration_shape_mismatch" in report.blocking_failure_codes

    rows = [dict(row) for row in payload.table_rows]
    rows[0]["rank_desc"] = 2
    report = _report(payload.model_copy(update={"table_rows": rows}))
    assert not report.safe_to_synthesize
    assert "province_sector_concentration_ranking_mismatch" in report.blocking_failure_codes

    rows = [dict(row) for row in payload.table_rows]
    rows[9]["is_top_group"] = False
    report = _report(payload.model_copy(update={"table_rows": rows}))
    assert not report.safe_to_synthesize
    assert "province_sector_concentration_ranking_mismatch" in report.blocking_failure_codes


def test_q15_foreign_sector_map_and_claim_faults_are_blocked() -> None:
    payload = add_required_caveats(_payload())
    evidence = deepcopy(payload.evidence)
    evidence["foreign_context"][0]["included_in_domestic_hhi"] = True
    report = _report(payload.model_copy(update={"evidence": evidence}))
    assert not report.safe_to_synthesize
    assert "province_sector_concentration_semantics_mismatch" in report.blocking_failure_codes

    evidence = deepcopy(payload.evidence)
    evidence["series_ids"][1] = "finturk.sectoral.construction"
    report = _report(payload.model_copy(update={"evidence": evidence}))
    assert not report.safe_to_synthesize
    assert "province_sector_concentration_semantics_mismatch" in report.blocking_failure_codes

    evidence = deepcopy(payload.evidence)
    evidence["map"]["fallback_used"] = True
    report = _report(payload.model_copy(update={"evidence": evidence}))
    assert not report.safe_to_synthesize
    assert "province_sector_concentration_semantics_mismatch" in report.blocking_failure_codes

    warnings = [*payload.result.warnings_tr, "Turizm talebi yoğunlaşmaya neden oldu."]
    changed = payload.model_copy(
        update={"result": payload.result.model_copy(update={"warnings_tr": warnings})}
    )
    report = _report(changed)
    assert not report.safe_to_synthesize
    assert "province_sector_concentration_semantics_mismatch" in report.blocking_failure_codes


def test_q15_operator_fails_on_missing_or_duplicate_panel_keys() -> None:
    panel = _panel()
    with pytest.raises(ScriptExecutionError, match="eksik veya fazla"):
        apply_panel_hhi(
            _operator_params(), panel.model_copy(update={"rows": panel.rows[:-1]})
        )
    with pytest.raises(ScriptExecutionError, match="yinelenen panel anahtarı"):
        apply_panel_hhi(
            _operator_params(),
            panel.model_copy(update={"rows": (*panel.rows, panel.rows[0])}),
        )


def test_q15_operator_fails_on_missing_balance_or_zero_domestic_total() -> None:
    panel = _panel()
    value_column = column_name("finturk.sectoral.tourism")
    rows = [dict(row) for row in panel.rows]
    rows[0][value_column] = None
    with pytest.raises(ScriptExecutionError, match="eksik bakiye"):
        apply_panel_hhi(_operator_params(), panel.model_copy(update={"rows": rows}))

    zero_rows = [
        {
            **row,
            value_column: (
                0
                if row[panel.period_column] == "2021-03"
                and row[panel.entity_column] != "YURT DIŞI"
                else row[value_column]
            ),
        }
        for row in panel.rows
    ]
    with pytest.raises(ScriptExecutionError, match="toplamı pozitif değil"):
        apply_panel_hhi(
            _operator_params(), panel.model_copy(update={"rows": zero_rows})
        )


def test_q15_operator_fails_on_wrong_unit_or_short_period_grid() -> None:
    panel = _panel()
    columns = list(panel.columns)
    tourism_index = next(
        index
        for index, item in enumerate(columns)
        if item.series_id == "finturk.sectoral.tourism"
    )
    columns[tourism_index] = columns[tourism_index].model_copy(update={"unit": "TRY_million"})
    with pytest.raises(ScriptExecutionError, match="metaverisi uyumsuz"):
        apply_panel_hhi(
            _operator_params(), panel.model_copy(update={"columns": tuple(columns)})
        )
    with pytest.raises(ScriptExecutionError, match="beklenen çeyreklerle"):
        apply_panel_hhi(
            _operator_params(), panel.model_copy(update={"periods": panel.periods[:-1]})
        )
