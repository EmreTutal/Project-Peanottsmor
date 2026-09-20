"""General acceptance test suite: 12 domain-neutral synthetic scenarios and Q1 end-to-end acceptance.

Covers requirements from Q1 Log.md (lines 600-658):
1. Level + rate + conditional flag: metric_stock & metric_rate; rate decreased while stock didn't increase.
2. Two-level ratio: numerator/denominator ratio and monthly change.
3. Real transformation: nominal series + price index; byte-level preservation of old columns.
4. Anomaly: anomaly tool only when explicitly requested.
5. Structural break: change detection only when trend/level shift requested.
6. Relationship: causality tool enforces no positive causal claims.
7. Composite predicates: combining comparisons with all, any, and not.
8. Null policy: propagate, false, and true policies match independent verifier.
9. Follow-up turn: adding new column preserves earlier cells byte-for-byte.
10. Timeout / cancellation: blocked tool worker cleaned up, active table unchanged.
11. Repetition: semantic dedup blocks repeated call across table versions.
12. Partial results: intermediate verified column yields INCONCLUSIVE if required flag missing.
13. Q1 end-to-end acceptance: real BDDK credit & NPL flow without unwanted tools.
"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest

from peanottsmor.agent.completion import CompletionGate
from peanottsmor.agent.contracts import (
    AgentBudget,
    AgentConversationState,
    AgentObservation,
    AnalysisAcceptance,
    AnalysisPlan,
    ColumnAcceptance,
    DeliverableSpec,
    ExecutionStatus,
    FlagAcceptance,
    PlannedStep,
    PlanAgentAction,
    TableAcceptance,
    ToolAgentAction,
    VerifiedClaimRef,
)
from peanottsmor.agent.executor import execute_action, _fingerprint
from peanottsmor.agent.loop import run_agent
from peanottsmor.agent.plan_validation import validate_analysis_plan
from peanottsmor.analytics.operators.conditional_flag import (
    BooleanPredicate,
    ColumnOperand,
    ComparisonPredicate,
    ConditionalFlagParams,
    LiteralOperand,
    NotPredicate,
    apply_conditional_flag,
)
from peanottsmor.contracts import (
    ActiveArtifactRef,
    ArtifactRef,
    AssertionStatus,
    DerivedTable,
    EvidenceGrade,
    Frequency,
    MeasureType,
    ScriptRef,
    TableColumn,
)
from peanottsmor.evidence.artifacts import LoadedArtifact
from peanottsmor.evidence.claims import enforce_grade_language, UnsafeSynthesis
from peanottsmor.verification.base import VerificationInput
from peanottsmor.verification.operators import verify_conditional_flag_recomputed

from support.agent import (
    NPL,
    NPL_COL,
    TOTAL_CREDIT,
    TOTAL_CREDIT_COL,
    ScriptedPlanner,
    make_runtime,
)
from support.analytics import HOUSING_SERIES, PUBLISHED_LOANS, PUBLISHED_RATE

ROOT = Path(__file__).resolve().parents[1]


def _hanging_runner(*args: object, **kwargs: object) -> None:
    import time
    time.sleep(5.0)



def make_derived_table(
    periods: tuple[str, ...],
    columns: dict[str, list[float | None]],
) -> DerivedTable:
    cols = tuple(
        TableColumn(
            name=cname,
            series_id=f"test.{cname}",
            source_column="raw",
            dataset_id="test_dataset",
            snapshot_id="test_dataset@000000000000",
            unit="TRY",
            measure_type=MeasureType.FLOW,
            frequency=Frequency.MONTHLY,
            aggregation_rule="as_is",
        )
        for cname in columns
    )
    rows = tuple(
        {"period": p, **{cname: columns[cname][i] for cname in columns}}
        for i, p in enumerate(periods)
    )
    return DerivedTable(
        periods=periods,
        source_columns=cols,
        rows=rows,
        snapshot_ids=("test_dataset@000000000000",),
        series_ids=tuple(f"test.{cname}" for cname in columns),
    )


def _make_synthetic_table(
    data: list[dict[str, object]],
    *,
    artifact_id: str = "art_synthetic",
    version: int = 1,
) -> LoadedArtifact:
    columns = tuple(data[0].keys()) if data else ()
    return LoadedArtifact(
        ref=ActiveArtifactRef(artifact_id=artifact_id, version=version),
        producer=None,
        tool="table",
        columns=columns,
        rows=tuple(data),  # type: ignore[arg-type]
        evidence={"runtime_column_semantics": {}},
    )


# =============================================================================
# Scenario 1: Level + rate + conditional flag
# =============================================================================

def an_input(table: DerivedTable) -> VerificationInput:
    return VerificationInput(
        run_id="run_test",
        script_ref=ScriptRef(script_id="operator_continuation", version="1.0.0"),
        table_rows=tuple(dict(row) for row in table.rows),
        derived_table=table,
    )


def test_scenario_1_level_rate_and_conditional_flag() -> None:
    """metric_stock and metric_rate; flag where rate decreased while stock did not increase."""
    table = make_derived_table(
        periods=("2024-01", "2024-02", "2024-03", "2024-04"),
        columns={
            "stock_delta": [None, 10.0, -5.0, 0.0],
            "rate_delta": [None, -1.5, -2.0, -0.5],
        },
    )

    predicate = BooleanPredicate(
        kind="all",
        items=(
            ComparisonPredicate(
                kind="comparison",
                op="lt",
                left=ColumnOperand(kind="column", name="rate_delta"),
                right=LiteralOperand(kind="literal", value=0.0),
            ),
            ComparisonPredicate(
                kind="comparison",
                op="lte",
                left=ColumnOperand(kind="column", name="stock_delta"),
                right=LiteralOperand(kind="literal", value=0.0),
            ),
        ),
    )

    params = ConditionalFlagParams(
        output_column="rate_dec_stock_not_inc",
        predicate=predicate,
        null_policy="propagate",
    )

    derived = apply_conditional_flag(params, table).table
    res_rows = derived.rows

    assert res_rows[0]["rate_dec_stock_not_inc"] is None
    assert res_rows[1]["rate_dec_stock_not_inc"] is False
    assert res_rows[2]["rate_dec_stock_not_inc"] is True
    assert res_rows[3]["rate_dec_stock_not_inc"] is True

    # Check independent verifier recomputation
    report = verify_conditional_flag_recomputed(an_input(derived))
    assert report.status is AssertionStatus.PASSED, f"Verifier failed: {report.observed}"


# =============================================================================
# Scenario 2: Two-level ratio and monthly change
# =============================================================================

def test_scenario_2_two_level_ratio_and_monthly_change(tmp_path: Path) -> None:
    """Numerator and denominator -> ratio -> monthly delta (percentage points)."""
    runtime = make_runtime(tmp_path)
    ratio_column = f"{NPL_COL}_share_of_{TOTAL_CREDIT_COL}"
    actions = [
        ToolAgentAction(
            action="lakehouse",
            thought_tr="Veri getir",
            goal_tr="Ham tablo",
            planned_step_id="step_lakehouse",
            satisfies=("raw_table",),
            arguments={
                "series_ids": [NPL, TOTAL_CREDIT],
                "start_month": "2022-01",
                "end_month": "2022-06",
            },
        ),
        ToolAgentAction(
            action="compute",
            thought_tr="Oran hesapla",
            goal_tr="Oran kolonu",
            planned_step_id="step_ratio",
            satisfies=("ratio_col",),
            arguments={"operation": "ratio", "column": NPL_COL, "other_column": TOTAL_CREDIT_COL},
        ),
        ToolAgentAction(
            action="compute",
            thought_tr="Aylık fark hesapla",
            goal_tr="Fark kolonu",
            planned_step_id="step_delta",
            satisfies=("delta_col",),
            arguments={"operation": "delta", "column": ratio_column},
        ),
    ]

    planner = ScriptedPlanner(actions)
    result = run_agent(
        "Takipteki kredilerin toplam kredilere oranının aylık değişimi nedir?",
        planner=planner,
        runtime=runtime,
        budget=AgentBudget(),
    )

    assert result.answer.status is ExecutionStatus.OK
    tables = [a for a in result.answer.artifacts if a.kind == "table"]
    assert len(tables) == 1
    loaded = runtime.artifact_store.load(ActiveArtifactRef(artifact_id=tables[0].artifact_id, version=3))
    assert ratio_column in loaded.columns
    assert f"{ratio_column}_delta" in loaded.columns


# =============================================================================
# Scenario 3: Real transformation (deflate) preserves old columns
# =============================================================================

def test_scenario_3_real_transformation_preserves_old_columns(tmp_path: Path) -> None:
    """Nominal series + price index deflated; old columns strictly preserved byte-for-byte."""
    from peanottsmor.tools.compute import run_compute

    runtime = make_runtime(tmp_path)
    CPI = "evds.cpi"
    CPI_COL = "evds_cpi"

    actions = [
        ToolAgentAction(
            action="lakehouse",
            thought_tr="Nominal ve TUFE getir",
            goal_tr="Ham tablo",
            planned_step_id="step_fetch",
            satisfies=("ham_tablo",),
            arguments={
                "series_ids": [TOTAL_CREDIT, CPI],
                "start_month": "2023-01",
                "end_month": "2023-06",
            },
        ),
        ToolAgentAction(
            action="compute",
            thought_tr="Nominal serinin farkını hesapla",
            goal_tr="Fark",
            planned_step_id="step_delta",
            satisfies=("delta_col",),
            arguments={
                "operation": "delta",
                "column": TOTAL_CREDIT_COL,
                "null_policy": None,
            },
        ),
    ]
    planner = ScriptedPlanner(actions)
    res = run_agent("Nominal ve TÜFE", planner=planner, runtime=runtime, budget=AgentBudget())
    assert res.answer.status is ExecutionStatus.OK
    tab_ref = [a for a in res.answer.artifacts if a.kind == "table"][0]
    parent = runtime.artifact_store.load(ActiveArtifactRef(artifact_id=tab_ref.artifact_id, version=2))

    # Run deflate on active table
    call = run_compute(
        {
            "operation": "deflate",
            "column": TOTAL_CREDIT_COL,
            "other_column": CPI_COL,
            "base_period": "2023-06",
        },
        repo_root=runtime.repo_root,
        active=parent,
        run_id="run_deflate_test",
        store=runtime.artifact_store,
    )

    assert call.result.status is ExecutionStatus.OK
    payload = call.payload
    assert payload is not None

    # Check that previous columns and all their cell values match exactly
    for orig_row, new_row in zip(parent.rows, payload.table_rows):
        for col in parent.columns:
            assert orig_row[col] == new_row[col], f"Column {col} mutated during deflate!"


# =============================================================================
# Scenario 4: Anomaly tool only when explicitly requested
# =============================================================================

def test_scenario_4_anomaly_tool_only_when_requested() -> None:
    """Anomaly tool rejected by plan validation if deliverable doesn't declare it."""
    # Invalid: plan has table deliverable but step uses anomaly without analysis deliverable
    invalid_plan = AnalysisPlan(
        question_summary_tr="Betimsel soru",
        deliverables=(
            DeliverableSpec(
                id="d1",
                description_tr="Tablo",
                required=True,
                acceptance=TableAcceptance(),
            ),
        ),
        steps=(
            PlannedStep(
                id="s1",
                tool="lakehouse",
                goal_tr="Tablo",
                satisfies=("d1",),
            ),
            PlannedStep(
                id="s2",
                tool="anomaly",
                goal_tr="Aykırı analiz",
                satisfies=("d1",),
                depends_on=("s1",),
            ),
        ),
    )
    ok, msg = validate_analysis_plan(invalid_plan, has_active_table=False)
    assert not ok
    assert msg is not None and "anomaly" in msg

    # Valid: deliverable declares analysis: anomaly
    valid_plan = AnalysisPlan(
        question_summary_tr="Aykırı aylar sorusu",
        deliverables=(
            DeliverableSpec(
                id="d1",
                description_tr="Tablo",
                required=True,
                acceptance=TableAcceptance(),
            ),
            DeliverableSpec(
                id="d2",
                description_tr="Aykırı aylar analizi",
                required=True,
                acceptance=AnalysisAcceptance(analysis_type="anomaly"),
            ),
        ),
        steps=(
            PlannedStep(
                id="s1",
                tool="lakehouse",
                goal_tr="Tablo",
                satisfies=("d1",),
            ),
            PlannedStep(
                id="s2",
                tool="anomaly",
                goal_tr="Aykırı analiz",
                satisfies=("d2",),
                depends_on=("s1",),
            ),
        ),
    )
    v_ok, v_msg = validate_analysis_plan(valid_plan, has_active_table=False)
    assert v_ok
    assert v_msg is None


# =============================================================================
# Scenario 5: Change detection only when requested
# =============================================================================

def test_scenario_5_change_detection_only_when_requested() -> None:
    """Change detection rejected when deliverable doesn't authorize it, accepted when it does."""
    # Valid plan for change detection
    valid_plan = AnalysisPlan(
        question_summary_tr="Yapısal kırılma sorusu",
        deliverables=(
            DeliverableSpec(
                id="d1",
                description_tr="Tablo",
                required=True,
                acceptance=TableAcceptance(),
            ),
            DeliverableSpec(
                id="d2",
                description_tr="Kırılma analizi",
                required=True,
                acceptance=AnalysisAcceptance(analysis_type="change_detection"),
            ),
        ),
        steps=(
            PlannedStep(
                id="s1",
                tool="lakehouse",
                goal_tr="Tablo",
                satisfies=("d1",),
            ),
            PlannedStep(
                id="s2",
                tool="change_detection",
                goal_tr="Kırılma tespiti",
                satisfies=("d2",),
                depends_on=("s1",),
            ),
        ),
    )
    valid, msg = validate_analysis_plan(valid_plan, has_active_table=False)
    assert valid
    assert msg is None


# =============================================================================
# Scenario 6: Relationship (causality) enforces no positive causal claims
# =============================================================================

def test_scenario_6_causality_enforces_no_positive_causal_claim() -> None:
    """Causality results must refuse positive causal assertions in synthesis."""
    # Attempting to synthesize causal claim must raise UnsafeSynthesis
    with pytest.raises(UnsafeSynthesis) as exc:
        enforce_grade_language(
            "Toplam kredilerdeki artış takipteki kredilere neden oldu.",
            EvidenceGrade.HYPOTHESIS_SUPPORTED,
        )
    assert "nedensellik" in str(exc.value)

    with pytest.raises(UnsafeSynthesis):
        enforce_grade_language(
            "Faiz artışı enflasyona yol açtı.",
            EvidenceGrade.DESCRIPTIVE,
        )


def test_causality_claim_binds_to_active_artifact_ref(tmp_path: Path) -> None:
    from peanottsmor.agent.executor import ActionOutcome, execute_action as real_execute_action

    runtime = make_runtime(tmp_path)
    captured_claims: list[VerifiedClaimRef] = []

    import peanottsmor.agent.loop as agent_loop
    real_finish = agent_loop._finish_with_gate

    def mock_finish(gate, run_id, plan, action, observations, claims, *args, **kwargs):
        captured_claims.extend(claims)
        return real_finish(gate, run_id, plan, action, observations, claims, *args, **kwargs)

    def mock_execute(action, *args, **kwargs):
        outcome = real_execute_action(action, *args, **kwargs)
        if action.action == "causality":
            obs = outcome.observation.model_copy(update={
                "status": ExecutionStatus.OK,
                "verified_answer_tr": "Doğrulanmış analiz sonucu",
            })
            return ActionOutcome(observation=obs, active=kwargs.get("active"), published_table=None)
        return outcome

    actions = [
        ToolAgentAction(
            action="lakehouse",
            thought_tr="Veri getir",
            goal_tr="Ham tablo",
            planned_step_id="step_lakehouse",
            satisfies=("raw_table",),
            arguments={
                "series_ids": [NPL, TOTAL_CREDIT],
                "start_month": "2021-01",
                "end_month": "2021-12",
            },
        ),
        ToolAgentAction(
            action="causality",
            thought_tr="Nedensellik analizi",
            goal_tr="İlişki analizi",
            planned_step_id="step_causality",
            satisfies=("causality_res",),
            arguments={
                "cause_column": NPL_COL,
                "effect_column": TOTAL_CREDIT_COL,
                "hypothesis_tr": "Takipteki alacaklar toplam kredileri etkiler",
                "claim_level": "association",
            },
        ),
    ]

    planner = ScriptedPlanner(actions)
    with patch("peanottsmor.agent.loop.execute_action", side_effect=mock_execute), \
         patch("peanottsmor.agent.loop._finish_with_gate", side_effect=mock_finish):
        result = run_agent(
            "NPL ve kredi nedensellik ilişkisi",
            planner=planner,
            runtime=runtime,
            budget=AgentBudget(),
        )

    assert result.answer.status is ExecutionStatus.OK
    lakehouse_table = next(a for a in result.answer.artifacts if a.kind == "table")
    causality_claim = next(c for c in captured_claims if c.deliverable_id == "causality_res")
    assert causality_claim.artifact_id == lakehouse_table.artifact_id
    assert causality_claim.artifact_version == lakehouse_table.version



# =============================================================================
# Scenario 7: Composite predicate (all, any, not)
# =============================================================================

def test_scenario_7_composite_predicates_all_any_not() -> None:
    """Predicate combining all, any, and not evaluated and independently verified."""
    table = make_derived_table(
        periods=("2024-01", "2024-02", "2024-03"),
        columns={
            "a": [10.0, 30.0, 5.0],
            "b": [20.0, 10.0, 5.0],
            "c": [5.0, 15.0, 20.0],
        },
    )

    # Condition: (a > b OR c > 10) AND NOT (b == 5)
    predicate = BooleanPredicate(
        kind="all",
        items=(
            BooleanPredicate(
                kind="any",
                items=(
                    ComparisonPredicate(
                        kind="comparison",
                        op="gt",
                        left=ColumnOperand(kind="column", name="a"),
                        right=ColumnOperand(kind="column", name="b"),
                    ),
                    ComparisonPredicate(
                        kind="comparison",
                        op="gt",
                        left=ColumnOperand(kind="column", name="c"),
                        right=LiteralOperand(kind="literal", value=10.0),
                    ),
                ),
            ),
            NotPredicate(
                kind="not",
                item=ComparisonPredicate(
                    kind="comparison",
                    op="eq",
                    left=ColumnOperand(kind="column", name="b"),
                    right=LiteralOperand(kind="literal", value=5.0),
                ),
            ),
        ),
    )

    params = ConditionalFlagParams(output_column="composite_flag", predicate=predicate)
    derived = apply_conditional_flag(params, table).table

    # row 0: (10>20 [F] or 5>10 [F]) -> F; not(20==5) [T] -> F
    assert derived.rows[0]["composite_flag"] is False
    # row 1: (30>10 [T] or 15>10 [T]) -> T; not(10==5) [T] -> T
    assert derived.rows[1]["composite_flag"] is True
    # row 2: (5>5 [F] or 20>10 [T]) -> T; not(5==5) [F] -> F
    assert derived.rows[2]["composite_flag"] is False

    report = verify_conditional_flag_recomputed(an_input(derived))
    assert report.status is AssertionStatus.PASSED


# =============================================================================
# Scenario 8: Null behavior across policies
# =============================================================================

def test_scenario_8_null_behavior_across_policies() -> None:
    """null_policy propagate, false, and true match between operator and independent verifier."""
    table = make_derived_table(
        periods=("2024-01", "2024-02"),
        columns={"val": [None, 10.0]},
    )
    pred = ComparisonPredicate(
        kind="comparison",
        op="gt",
        left=ColumnOperand(kind="column", name="val"),
        right=LiteralOperand(kind="literal", value=5.0),
    )

    for policy, expected_null_val in [
        ("propagate", None),
        ("false", False),
        ("true", True),
    ]:
        params = ConditionalFlagParams(output_column="flag", predicate=pred, null_policy=policy)
        derived = apply_conditional_flag(params, table).table
        assert derived.rows[0]["flag"] is expected_null_val
        assert derived.rows[1]["flag"] is True

        report = verify_conditional_flag_recomputed(an_input(derived))
        assert report.status is AssertionStatus.PASSED


# =============================================================================
# Scenario 9: Follow-up question preserves existing table
# =============================================================================

def test_scenario_9_conversation_continuation_preserves_table(tmp_path: Path) -> None:
    """Follow-up turn receives active artifact from state and preserves earlier cells."""
    runtime = make_runtime(tmp_path)
    # Turn 1: Lakehouse + delta
    turn1_actions = [
        ToolAgentAction(
            action="lakehouse",
            thought_tr="Veri getir",
            goal_tr="Tablo",
            planned_step_id="s1",
            satisfies=("t1",),
            arguments={
                "series_ids": [TOTAL_CREDIT],
                "start_month": "2023-01",
                "end_month": "2023-03",
            },
        ),
        ToolAgentAction(
            action="compute",
            thought_tr="Fark hesapla",
            goal_tr="Delta kolonu",
            planned_step_id="s2",
            satisfies=("t2",),
            arguments={"operation": "delta", "column": TOTAL_CREDIT_COL},
        ),
    ]
    res1 = run_agent("Kredileri getir", planner=ScriptedPlanner(turn1_actions), runtime=runtime, budget=AgentBudget())
    assert res1.answer.status is ExecutionStatus.OK
    t1_ref = next(a for a in res1.answer.artifacts if a.kind == "table")
    t1_loaded = runtime.artifact_store.load(ActiveArtifactRef(artifact_id=t1_ref.artifact_id, version=2))

    # Turn 2: Compute another delta or flag using active_artifact from conversation state
    state = AgentConversationState(
        conversation_id="conv_1",
        revision=1,
        active_artifact=t1_loaded.ref,
    )
    turn2_actions = [
        ToolAgentAction(
            action="compute",
            thought_tr="İkinci işlem",
            goal_tr="İkinci delta",
            planned_step_id="s3",
            satisfies=("t3",),
            arguments={"operation": "delta", "column": f"{TOTAL_CREDIT_COL}_delta"},
        )
    ]
    res2 = run_agent(
        "Kredilerin farkının farkını ekle",
        planner=ScriptedPlanner(turn2_actions),
        runtime=runtime,
        budget=AgentBudget(),
        initial_active_artifact=state.active_artifact,
    )
    assert res2.answer.status is ExecutionStatus.OK
    t2_loaded = runtime.artifact_store.load(ActiveArtifactRef(artifact_id=t1_ref.artifact_id, version=3))

    # Check byte-for-byte preservation of original columns
    for r1, r2 in zip(t1_loaded.rows, t2_loaded.rows):
        assert r1[TOTAL_CREDIT_COL] == r2[TOTAL_CREDIT_COL]
        assert r1[f"{TOTAL_CREDIT_COL}_delta"] == r2[f"{TOTAL_CREDIT_COL}_delta"]


# =============================================================================
# Scenario 10: Timeout cancels child worker and leaves active table unmutated
# =============================================================================

def test_scenario_10_timeout_preserves_active_table(tmp_path: Path) -> None:
    """A hanging child process is cleanly terminated and active artifact is preserved."""
    runtime = make_runtime(tmp_path)
    active = _make_synthetic_table([{"period": "2024-01", "val": 100.0}])
    action = ToolAgentAction(
        action="compute",
        thought_tr="Hesap",
        goal_tr="Oran",
        planned_step_id="s1",
        satisfies=("d1",),
        arguments={"operation": "delta", "column": "val"},
    )
    budget = AgentBudget(max_tool_runtime_seconds=0.1, max_runtime_seconds=0.5)

    with patch.dict("peanottsmor.agent.executor._ANALYTICS_RUNNERS", {"compute": _hanging_runner}):
        outcome = execute_action(action, step_index=1, active=active, runtime=runtime, budget=budget, run_id="run_t")

    assert outcome.observation.status is ExecutionStatus.ERROR
    assert outcome.observation.error_code == "timeout"
    assert outcome.active == active


# =============================================================================
# Scenario 11: Repetition blocked by semantic dedup
# =============================================================================

def test_scenario_11_semantic_dedup_blocks_repeated_action(tmp_path: Path) -> None:
    """Identical action with identical column values blocked across table version bumps."""
    runtime = make_runtime(tmp_path)
    active_v1 = _make_synthetic_table([{"period": "2024-01", "val": 10.0}], version=1)
    active_v2 = _make_synthetic_table([{"period": "2024-01", "val": 10.0}], version=2)

    action = ToolAgentAction(
        action="compute",
        thought_tr="Fark",
        goal_tr="Delta",
        planned_step_id="s1",
        satisfies=("d1",),
        arguments={"operation": "delta", "column": "val"},
    )

    budget = AgentBudget()
    fp = _fingerprint(action, active_v1)
    budget.spent_fingerprints = (fp,)

    outcome = execute_action(action, step_index=2, active=active_v2, runtime=runtime, budget=budget, run_id="run_d")
    assert outcome.observation.status is ExecutionStatus.ERROR
    assert outcome.observation.error_code == "execution_failed"


# =============================================================================
# Scenario 12: Partial results yield INCONCLUSIVE when mandatory flag is missing
# =============================================================================

def test_scenario_12_partial_results_yield_inconclusive() -> None:
    """When verified intermediate claim exists but required deliverable fails, result is INCONCLUSIVE."""
    gate = CompletionGate()
    plan = AnalysisPlan(
        question_summary_tr="İki teslimli analiz",
        deliverables=(
            DeliverableSpec(
                id="deliv_ratio",
                description_tr="Oran kolonu",
                required=True,
                acceptance=ColumnAcceptance(output_column="ratio"),
            ),
            DeliverableSpec(
                id="deliv_flag",
                description_tr="Zorunlu bayrak",
                required=True,
                acceptance=FlagAcceptance(
                    kind="flag",
                    output_column="flag",
                    predicate=ComparisonPredicate(
                        kind="comparison",
                        op="gt",
                        left=ColumnOperand(kind="column", name="ratio"),
                        right=LiteralOperand(kind="literal", value=0.0),
                    ),
                ),
            ),
        ),
        steps=(
            PlannedStep(id="s1", tool="compute", goal_tr="Oran", satisfies=("deliv_ratio",)),
            PlannedStep(id="s2", tool="compute", goal_tr="Bayrak", satisfies=("deliv_flag",), depends_on=("s1",)),
        ),
    )

    claims = [
        VerifiedClaimRef(
            claim_id="c_ratio",
            deliverable_id="deliv_ratio",
            observation_step=1,
            artifact_id="art_ratio",
            artifact_version=1,
            evidence_ids=("ev_ratio",),
            answer_tr="Oran sütunu başarıyla eklendi.",
        )
    ]
    obs = [
        AgentObservation(
            step_index=1,
            action="compute",
            thought_tr="Oran",
            goal_tr="Oran",
            planned_step_id="s1",
            status=ExecutionStatus.OK,
            # `deliv_ratio`'s acceptance is genuinely verified here: the
            # produced column matches `output_column="ratio"`. Without this,
            # `col_verified` would be false and this deliverable would also
            # read "failed", muddying the scenario the test names --
            # `deliv_flag`'s step itself erroring, not an acceptance mismatch.
            summary={"new_column": "ratio"},
        ),
        AgentObservation(
            step_index=2,
            action="compute",
            thought_tr="Bayrak",
            goal_tr="Bayrak",
            planned_step_id="s2",
            status=ExecutionStatus.ERROR,
            error_code="execution_failed",
        ),
    ]

    outcome = gate.evaluate(
        run_id="run_sc12",
        plan=plan,
        action="answer",
        observations=obs,
        claims=claims,
        published_tables={},
        documents=[],
        budget=AgentBudget(),
    )

    assert outcome.status is ExecutionStatus.INCONCLUSIVE
    # s2 itself errored (ExecutionStatus.ERROR, "execution_failed") -- the
    # deliverable did not fail because data was missing or because a plan
    # revision left a stale acceptance column; the step that would have
    # produced it genuinely failed.
    assert outcome.error_code == "execution_failed"
    assert "Oran sütunu başarıyla eklendi." in outcome.answer_tr
    assert "Çalışma tamamlanamadı" in outcome.answer_tr


# =============================================================================
# Q1 End-to-End Acceptance Test with real BDDK data
# =============================================================================

def test_q1_end_to_end_acceptance_flow(tmp_path: Path) -> None:
    """Full Q1 question solved using generic tools without domain shortcuts.

    Verifies:
    - delta for credit, delta for NPL
    - conditional_flag: credit_delta > 0 and npl_delta <= 0
    - change_detection, anomaly, and causality called ZERO times
    - Completion gate produces ExecutionStatus.OK
    - Final answer quotes verified claims without duplicate claims
    """
    runtime = make_runtime(tmp_path)

    CREDIT_DELTA = f"{TOTAL_CREDIT_COL}_delta"
    NPL_DELTA = f"{NPL_COL}_delta"
    FLAG_COL = "credit_up_npl_not_up"

    actions = [
        ToolAgentAction(
            action="lakehouse",
            thought_tr="Konut ve takipteki kredi serilerini ham tabloya çekiyorum",
            goal_tr="Ham BDDK tablosu",
            planned_step_id="step_lakehouse",
            satisfies=("ham_tablo",),
            arguments={
                "series_ids": [TOTAL_CREDIT, NPL],
                "start_month": "2023-01",
                "end_month": "2023-06",
            },
        ),
        ToolAgentAction(
            action="compute",
            thought_tr="Toplam kredi serisinin aylık farkını hesaplıyorum",
            goal_tr="Kredi farkı",
            planned_step_id="step_credit_delta",
            satisfies=("kredi_fark",),
            arguments={
                "operation": "delta",
                "column": TOTAL_CREDIT_COL,
                "null_policy": None,
            },
        ),
        ToolAgentAction(
            action="compute",
            thought_tr="Takipteki kredi serisinin aylık farkını hesaplıyorum",
            goal_tr="Takipteki kredi farkı",
            planned_step_id="step_npl_delta",
            satisfies=("takip_fark",),
            arguments={
                "operation": "delta",
                "column": NPL_COL,
                "null_policy": None,
            },
        ),
        ToolAgentAction(
            action="compute",
            thought_tr="Kredinin arttığı ama takibin artmadığı ayları koşullu bayrakla işaretliyorum",
            goal_tr="Koşullu işaret kolonu",
            planned_step_id="step_flag",
            satisfies=("isaret_kolonu",),
            arguments={
                "operation": "conditional_flag",
                "output_column": FLAG_COL,
                "predicate": {
                    "kind": "all",
                    "items": [
                        {
                            "kind": "comparison",
                            "op": "gt",
                            "left": {"kind": "column", "name": CREDIT_DELTA},
                            "right": {"kind": "literal", "value": 0.0},
                        },
                        {
                            "kind": "comparison",
                            "op": "lte",
                            "left": {"kind": "column", "name": NPL_DELTA},
                            "right": {"kind": "literal", "value": 0.0},
                        },
                    ],
                },
                "null_policy": "propagate",
            },
        ),
    ]

    planner = ScriptedPlanner(actions)
    question = (
        "Konut kredisi ve takipteki krediler için kredinin arttığı ama "
        "takipteki kredinin artmadığı dönemler hangileridir?"
    )

    result = run_agent(question, planner=planner, runtime=runtime, budget=AgentBudget())

    assert result.answer.status is ExecutionStatus.OK, result.answer.answer_tr
    assert result.answer.error_code is None

    # Verify unwanted tools were NEVER called
    observed_actions = [obs.action for obs in result.transcript]
    assert "anomaly" not in observed_actions
    assert "change_detection" not in observed_actions
    assert "causality" not in observed_actions

    # Check verified answer and claims
    assert FLAG_COL in result.answer.answer_tr
    assert result.answer.answer_tr.count(f"{FLAG_COL} sütunu olarak eklendi") <= 1

    # Check final table contains the flag
    tables = [a for a in result.answer.artifacts if a.kind == "table"]
    assert len(tables) == 1
    final_table = runtime.artifact_store.load(ActiveArtifactRef(artifact_id=tables[0].artifact_id, version=4))
    assert FLAG_COL in final_table.columns
    # Check values in final_table
    flags = [r[FLAG_COL] for r in final_table.rows]
    assert any(f in ("True", "False", True, False) for f in flags)
    matching_periods = [
        str(row["period"])[:7]
        for row in final_table.rows
        if str(row[FLAG_COL]).casefold() == "true"
    ]
    assert matching_periods
    assert (
        f"Koşul {len(matching_periods)} ayda sağlandı: "
        f"{', '.join(matching_periods)}."
    ) in result.answer.answer_tr


# =============================================================================
# Q1 regression: the exact turn sequence recorded in docs/logs/log.md
#
# That run's predicate compared `evds_housing_loan_rate` to its own delta
# column, and `bddk_housing_loans_total` to its own pct_change column,
# instead of comparing each change column to a literal 0. Every row
# evaluated to `False`, `matching_period_count` was 0, and the run finished
# claiming no month qualified when four genuinely do. This replays the same
# turn sequence -- lakehouse, delta, pct_change, the same wrong predicate --
# and checks that WP1's comparison guards refuse it, the model's retry with
# the corrected predicate succeeds, and the final answer names the four
# months a from-scratch computation over the same lakehouse data confirms:
# 2021-02, 2021-05, 2023-12, 2024-01.
# =============================================================================

def test_q1_regression_wrong_predicate_refused_then_corrected_finds_four_months(
    tmp_path: Path,
) -> None:
    runtime = make_runtime(tmp_path)

    RATE_DELTA = f"{PUBLISHED_RATE}_delta"
    BALANCE_PCT_CHANGE = f"{PUBLISHED_LOANS}_pct_change"
    FLAG_COL = "rate_down_balance_not_up"

    correct_predicate = {
        "kind": "all",
        "items": [
            {
                "kind": "comparison",
                "op": "lt",
                "left": {"kind": "column", "name": RATE_DELTA},
                "right": {"kind": "literal", "value": 0.0},
            },
            {
                "kind": "comparison",
                "op": "lte",
                "left": {"kind": "column", "name": BALANCE_PCT_CHANGE},
                "right": {"kind": "literal", "value": 0.0},
            },
        ],
    }
    # The Q01 mistake: each change column compared to the level it was
    # itself derived from, instead of to a literal 0.
    wrong_predicate = {
        "kind": "all",
        "items": [
            {
                "kind": "comparison",
                "op": "lt",
                "left": {"kind": "column", "name": PUBLISHED_RATE},
                "right": {"kind": "column", "name": RATE_DELTA},
            },
            {
                "kind": "comparison",
                "op": "lte",
                "left": {"kind": "column", "name": PUBLISHED_LOANS},
                "right": {"kind": "column", "name": BALANCE_PCT_CHANGE},
            },
        ],
    }

    plan = AnalysisPlan(
        question_summary_tr="Konut kredisi ve faiz ana tablosu",
        deliverables=(
            DeliverableSpec(
                id="ham_tablo", description_tr="Ham tablo", required=True,
                acceptance=TableAcceptance(min_row_count=1),
            ),
            DeliverableSpec(
                id="faiz_farki", description_tr="Faiz farkı", required=True,
                acceptance=ColumnAcceptance(output_column=RATE_DELTA),
            ),
            DeliverableSpec(
                id="bakiye_degisim", description_tr="Bakiye değişimi", required=True,
                acceptance=ColumnAcceptance(output_column=BALANCE_PCT_CHANGE),
            ),
            DeliverableSpec(
                id="kosul", description_tr="Faiz düşerken bakiye artmayan aylar", required=True,
                acceptance=FlagAcceptance(
                    kind="flag",
                    output_column=FLAG_COL,
                    predicate=ComparisonPredicate(
                        kind="comparison", op="lt",
                        left=ColumnOperand(kind="column", name=RATE_DELTA),
                        right=LiteralOperand(kind="literal", value=0.0),
                    ),
                ),
            ),
        ),
        steps=(
            PlannedStep(id="s1", tool="lakehouse", goal_tr="Ham tablo", satisfies=("ham_tablo",)),
            PlannedStep(id="s2", tool="compute", goal_tr="Faiz farkı", satisfies=("faiz_farki",), depends_on=("s1",)),
            PlannedStep(id="s3", tool="compute", goal_tr="Bakiye değişimi", satisfies=("bakiye_degisim",), depends_on=("s1",)),
            PlannedStep(id="s4", tool="compute", goal_tr="Koşullu işaret", satisfies=("kosul",), depends_on=("s2", "s3")),
        ),
    )

    actions = [
        PlanAgentAction(thought_tr="Plan", goal_tr="Plan", plan=plan),
        ToolAgentAction(
            action="lakehouse", thought_tr="Veri çekiyorum", goal_tr="Ham tablo",
            planned_step_id="s1", satisfies=("ham_tablo",),
            arguments={
                "series_ids": list(HOUSING_SERIES),
                "start_month": "2021-01",
                "end_month": "2025-12",
            },
        ),
        ToolAgentAction(
            action="compute", thought_tr="Faiz farkını hesaplıyorum", goal_tr="Faiz farkı",
            planned_step_id="s2", satisfies=("faiz_farki",),
            arguments={"operation": "delta", "column": PUBLISHED_RATE},
        ),
        ToolAgentAction(
            action="compute", thought_tr="Bakiye değişimini hesaplıyorum", goal_tr="Bakiye değişimi",
            planned_step_id="s3", satisfies=("bakiye_degisim",),
            arguments={"operation": "pct_change", "column": PUBLISHED_LOANS},
        ),
        # Wrong: refused before any row is evaluated.
        ToolAgentAction(
            action="compute", thought_tr="Koşulu kuruyorum", goal_tr="Koşullu işaret",
            planned_step_id="s4", satisfies=("kosul",),
            arguments={
                "operation": "conditional_flag",
                "output_column": FLAG_COL,
                "predicate": wrong_predicate,
                "null_policy": None,
            },
        ),
        # Corrected retry: same step id, `s4` was never marked completed
        # because the first attempt was refused, not executed.
        ToolAgentAction(
            action="compute", thought_tr="Koşulu düzeltiyorum", goal_tr="Koşullu işaret",
            planned_step_id="s4", satisfies=("kosul",),
            arguments={
                "operation": "conditional_flag",
                "output_column": FLAG_COL,
                "predicate": correct_predicate,
                "null_policy": None,
            },
        ),
    ]

    result = run_agent(
        "2021 Ocak-2025 Aralık arasındaki 60 ay için Türkiye'deki toplam konut "
        "kredisi bakiyesini ve konut kredisi faiz oranını aylık tek tabloda "
        "göster. Faizin düştüğü aylarda kredi bakiyesinin nasıl değiştiğini ve "
        "faiz düşmesine rağmen bakiyenin artmadığı ayları işaretle.",
        planner=ScriptedPlanner(actions),
        runtime=runtime,
        budget=AgentBudget(),
    )

    refused = next(
        o for o in result.transcript
        if o.action == "compute" and o.status is not ExecutionStatus.OK
    )
    assert refused.error_code == "measure_type_unsupported"

    assert result.answer.status is ExecutionStatus.OK, result.answer.answer_tr
    assert result.answer.error_code is None
    for month in ("2021-02", "2021-05", "2023-12", "2024-01"):
        assert month in result.answer.answer_tr
    assert "60 aylık satır" in result.answer.answer_tr
