"""Test suite for conditional flag operator AST, evaluation, operator continuation, and independent verifier.

Verifies:
1. Predicate AST evaluation (Comparisons, Boolean combinations, NOT).
2. null_policy: propagate, false, true.
3. Multi-row and multi-column predicates.
4. apply_operator_to_active_table with operation="conditional_flag".
5. Independent recomputation via verify_conditional_flag_recomputed.
6. Predicates comparing incommensurable quantities are refused (the Q01
   failure: a level compared to its own delta instead of to zero).
"""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from peanottsmor.analytics.operators.base import OperatorError
from peanottsmor.analytics.operators.conditional_flag import (
    BooleanPredicate,
    ColumnOperand,
    ComparisonPredicate,
    ConditionalFlagParams,
    LiteralOperand,
    NotPredicate,
    apply_conditional_flag,
    describe_predicate_tr,
    extract_predicate_columns,
)
from peanottsmor.analytics.operators.delta import DeltaParams, apply_delta
from peanottsmor.analytics.compute import (
    ApplyOperatorParams,
    apply_operator_to_active_table,
    reject_self_referential_comparisons,
)
from peanottsmor.contracts import (
    ActiveArtifactRef,
    AssertionStatus,
    DerivedTable,
    Frequency,
    MeasureType,
    ScriptRef,
    TableColumn,
)
from peanottsmor.evidence.artifacts import LoadedArtifact
from peanottsmor.verification.base import VerificationInput
from peanottsmor.verification.operators import verify_conditional_flag_recomputed

ROOT = Path(__file__).resolve().parents[1]
REF = ScriptRef(script_id="operator_continuation", version="1.0.0")
NPL = "bddk_nonperforming_loans_month_end"
CREDIT = "bddk_total_credit_month_end"


def _as_loaded(payload) -> LoadedArtifact:
    rows = tuple(
        {key: "" if value is None else str(value) for key, value in row.items()}
        for row in payload.table_rows
    )
    return LoadedArtifact(
        ref=ActiveArtifactRef(artifact_id="artifact_parent", version=1),
        producer=payload.result.script_ref,
        columns=tuple(rows[0]),
        rows=rows,
        evidence=payload.evidence,
    )


def a_table(values: list[float | None], name: str = "val") -> DerivedTable:
    periods = tuple(f"2021-{index + 1:02d}" for index in range(len(values)))
    return DerivedTable(
        periods=periods,
        source_columns=(
            TableColumn(
                name=name,
                series_id="test.series",
                source_column="raw",
                dataset_id="test_dataset",
                snapshot_id="test_dataset@000000000000",
                unit="oran",
                measure_type=MeasureType.RATIO,
                frequency=Frequency.MONTHLY,
                aggregation_rule="as_is",
            ),
        ),
        rows=tuple(
            {"period": period, name: value}
            for period, value in zip(periods, values, strict=True)
        ),
        snapshot_ids=("test_dataset@000000000000",),
        series_ids=("test.series",),
    )


def an_input(table: DerivedTable) -> VerificationInput:
    return VerificationInput(
        run_id="run_test",
        script_ref=REF,
        table_rows=tuple(dict(row) for row in table.rows),
        derived_table=table,
    )


def with_cell(table: DerivedTable, index: int, column: str, value: object) -> DerivedTable:
    rows = [dict(row) for row in table.rows]
    rows[index][column] = value
    return table.model_copy(update={"rows": tuple(rows)})


def test_predicate_ast_and_column_extraction() -> None:
    pred = BooleanPredicate(
        kind="all",
        items=(
            ComparisonPredicate(
                kind="comparison",
                op="gt",
                left=ColumnOperand(kind="column", name="npl"),
                right=LiteralOperand(kind="literal", value=50.0),
            ),
            NotPredicate(
                kind="not",
                item=ComparisonPredicate(
                    kind="comparison",
                    op="eq",
                    left=ColumnOperand(kind="column", name="status"),
                    right=LiteralOperand(kind="literal", value="closed"),
                ),
            ),
        ),
    )

    cols = extract_predicate_columns(pred)
    assert set(cols) == {"npl", "status"}


def test_apply_conditional_flag_with_various_predicates() -> None:
    table = a_table([10.0, 25.0, 5.0], name="npl")

    # Predicate: npl > 15.0
    params = ConditionalFlagParams(
        output_column="high_npl",
        predicate=ComparisonPredicate(
            kind="comparison",
            op="gt",
            left=ColumnOperand(kind="column", name="npl"),
            right=LiteralOperand(kind="literal", value=15.0),
        ),
        null_policy="propagate",
    )

    outcome = apply_conditional_flag(params, table)
    res_table = outcome.table
    assert "high_npl" in res_table.column_names
    flag_vals = [r["high_npl"] for r in res_table.rows]
    assert flag_vals == [False, True, False]


def test_null_policy_behavior() -> None:
    table = a_table([10.0, None, 20.0], name="val")

    pred = ComparisonPredicate(
        kind="comparison",
        op="gt",
        left=ColumnOperand(kind="column", name="val"),
        right=LiteralOperand(kind="literal", value=15.0),
    )

    # 1. Propagate null
    p_prop = ConditionalFlagParams(output_column="f", predicate=pred, null_policy="propagate")
    res_prop = apply_conditional_flag(p_prop, table).table
    assert [r["f"] for r in res_prop.rows] == [False, None, True]

    # 2. Null as false
    p_false = ConditionalFlagParams(output_column="f", predicate=pred, null_policy="false")
    res_false = apply_conditional_flag(p_false, table).table
    assert [r["f"] for r in res_false.rows] == [False, False, True]

    # 3. Null as true
    p_true = ConditionalFlagParams(output_column="f", predicate=pred, null_policy="true")
    res_true = apply_conditional_flag(p_true, table).table
    assert [r["f"] for r in res_true.rows] == [False, True, True]


def test_apply_operator_to_active_table_conditional_flag() -> None:
    import tempfile

    from peanottsmor.contracts import ExecutionStatus
    from peanottsmor.evidence import ArtifactStore
    from peanottsmor.tools.compute import run_compute
    from support.analytics import publish_lakehouse_table

    with tempfile.TemporaryDirectory() as directory:
        store = ArtifactStore(
            ROOT,
            artifact_root=Path(directory) / "artifacts",
            temp_root=Path(directory) / "tmp",
        )
        _, active = publish_lakehouse_table(
            store,
            ("bddk.nonperforming_loans.month_end", "bddk.total_credit.month_end"),
        )

    call = run_compute(
        {
            "operation": "conditional_flag",
            "output_column": "npl_above_credit",
            "predicate": {
                "kind": "comparison",
                "op": "gt",
                "left": {"kind": "column", "name": NPL},
                "right": {"kind": "column", "name": CREDIT},
            },
            # Small planners often represent an omitted optional field as
            # explicit JSON null. The compute boundary must apply the same
            # default as true omission rather than refusing before execution.
            "null_policy": None,
        },
        repo_root=ROOT,
        active=active,
        run_id="run_test",
        store=None,
    )

    assert call.result.status is ExecutionStatus.OK
    payload = call.payload
    assert payload is not None
    assert payload.table_rows is not None
    assert "npl_above_credit" in payload.table_rows[0]
    # NPL is always smaller than Total Credit, so all flags should be False
    assert all(r["npl_above_credit"] is False for r in payload.table_rows)
    assert payload.evidence["operation"] == "conditional_flag"
    assert payload.evidence["output_column"] == "npl_above_credit"
    assert payload.evidence["null_policy"] == "propagate"
    assert payload.result.summary["null_policy"] == "propagate"
    assert payload.result.summary["matching_period_count"] == 0
    assert payload.result.summary["matching_periods"] == []
    assert "Koşulu sağlayan ay yok." in payload.answer_tr


def test_flat_compute_params_reject_non_null_fields_from_another_operation() -> None:
    """Nullable placeholders are absence; a real cross-operation value is not."""

    with pytest.raises(ValidationError, match="delta takes no null_policy"):
        ApplyOperatorParams(
            operation="delta",
            column="value",
            null_policy="propagate",
        )


def test_independent_verifier_conditional_flag_recomputed() -> None:
    table = a_table([40.0, 80.0, 60.0], name="score")
    params = ConditionalFlagParams(
        output_column="passed",
        predicate=ComparisonPredicate(
            kind="comparison",
            op="gte",
            left=ColumnOperand(kind="column", name="score"),
            right=LiteralOperand(kind="literal", value=60.0),
        ),
        null_policy="propagate",
    )
    derived = apply_conditional_flag(params, table).table

    # Valid check passes
    check_pass = verify_conditional_flag_recomputed(an_input(derived))
    assert check_pass.status is AssertionStatus.PASSED

    # Tampered table cell fails with operator_value_mismatch
    tampered = with_cell(derived, 0, "passed", True)  # originally False
    check_fail = verify_conditional_flag_recomputed(an_input(tampered))
    assert check_fail.status is AssertionStatus.FAILED
    assert check_fail.failure_code == "operator_value_mismatch"


def a_multi_column_table(
    data: dict[str, list[float | None]],
    periods: list[str] | None = None,
) -> DerivedTable:
    cols = list(data.keys())
    n = len(next(iter(data.values())))
    if periods is None:
        periods = [f"2023-{i + 1:02d}" for i in range(n)]
    source_cols = tuple(
        TableColumn(
            name=cname,
            series_id=f"test.{cname}",
            source_column="raw",
            dataset_id="test_dataset",
            snapshot_id="test_dataset@000000000000",
            unit="unit",
            measure_type=MeasureType.FLOW,
            frequency=Frequency.MONTHLY,
            aggregation_rule="as_is",
        )
        for cname in cols
    )
    rows = tuple(
        {"period": periods[i], **{c: data[c][i] for c in cols}}
        for i in range(n)
    )
    return DerivedTable(
        periods=tuple(periods),
        source_columns=source_cols,
        rows=rows,
        snapshot_ids=("test_dataset@000000000000",),
        series_ids=tuple(f"test.{c}" for c in cols),
    )


def _generate_random_predicate(
    columns: list[str],
    rng: random.Random,
    depth: int = 0,
    max_depth: int = 3,
) -> ComparisonPredicate | BooleanPredicate | NotPredicate:
    if depth >= max_depth or rng.random() < 0.4:
        op = rng.choice(["lt", "lte", "gt", "gte", "eq", "ne"])
        left = ColumnOperand(kind="column", name=rng.choice(columns))
        if rng.random() < 0.5:
            right = ColumnOperand(kind="column", name=rng.choice(columns))
        else:
            right = LiteralOperand(kind="literal", value=round(rng.uniform(-50.0, 50.0), 2))
        return ComparisonPredicate(kind="comparison", op=op, left=left, right=right)

    choice = rng.choice(["all", "any", "not"])
    if choice == "not":
        item = _generate_random_predicate(columns, rng, depth + 1, max_depth)
        return NotPredicate(kind="not", item=item)
    else:
        num_items = rng.randint(2, 3)
        items = tuple(
            _generate_random_predicate(columns, rng, depth + 1, max_depth)
            for _ in range(num_items)
        )
        return BooleanPredicate(kind=choice, items=items)


def test_randomized_predicate_trees_agree_with_independent_verifier() -> None:
    import random
    rng = random.Random(42)
    columns = ["alpha", "beta", "gamma"]

    for iteration in range(30):
        # Generate random table data with 12 rows
        data = {
            col: [
                None if rng.random() < 0.15 else round(rng.uniform(-100.0, 100.0), 2)
                for _ in range(12)
            ]
            for col in columns
        }
        table = a_multi_column_table(data)
        predicate = _generate_random_predicate(columns, rng, depth=0, max_depth=3)
        null_policy = rng.choice(["propagate", "false", "true"])

        params = ConditionalFlagParams(
            output_column="flag",
            predicate=predicate,
            null_policy=null_policy,
        )

        outcome = apply_conditional_flag(params, table)
        derived = outcome.table

        # Verify against independent verifier (both with and without parent_rows)
        inp = VerificationInput(
            run_id="run_test",
            script_ref=REF,
            table_rows=tuple(dict(row) for row in derived.rows),
            derived_table=derived,
            parent_rows=tuple(dict(row) for row in table.rows),
        )
        check = verify_conditional_flag_recomputed(inp)
        assert check.status is AssertionStatus.PASSED, f"Iteration {iteration} failed: {check.observed}"

        # Tampering test: find a row and flip its value
        tampered_idx = rng.randint(0, 11)
        original_val = derived.rows[tampered_idx]["flag"]
        tampered_val = not original_val if isinstance(original_val, bool) else True
        tampered = with_cell(derived, tampered_idx, "flag", tampered_val)
        tampered_inp = VerificationInput(
            run_id="run_test",
            script_ref=REF,
            table_rows=tuple(dict(row) for row in tampered.rows),
            derived_table=tampered,
            parent_rows=tuple(dict(row) for row in table.rows),
        )
        tampered_check = verify_conditional_flag_recomputed(tampered_inp)
        assert tampered_check.status is AssertionStatus.FAILED
        assert tampered_check.failure_code == "operator_value_mismatch"


# =============================================================================
# Comparison-measure guards: the Q01 regression
#
# The recorded run in docs/logs/log.md compared `evds_housing_loan_rate`
# (a rate) to `evds_housing_loan_rate_delta` (its own delta, in percentage
# points) instead of comparing the delta to a literal 0. Every row evaluated
# to False, `matching_period_count` was 0, and the answer said no month
# qualified when four actually did. Nothing rejected the predicate because it
# was syntactically valid and numerically well-defined -- just meaningless.
# =============================================================================

def a_two_measure_table() -> DerivedTable:
    """Three columns spanning three different (measure_type, unit) pairs."""

    periods = ("2021-01", "2021-02", "2021-03")

    def col(name: str, unit: str, measure: MeasureType) -> TableColumn:
        return TableColumn(
            name=name,
            series_id=f"test.{name}",
            source_column="raw",
            dataset_id="test_dataset",
            snapshot_id="test_dataset@000000000000",
            unit=unit,
            measure_type=measure,
            frequency=Frequency.MONTHLY,
            aggregation_rule="as_is",
        )

    cols = (
        col("rate", "yüzde", MeasureType.RATE),
        col("rate_delta", "yüzde puan", MeasureType.FLOW),
        col("balance", "TRY_million", MeasureType.STOCK),
        col("count", "adet", MeasureType.STOCK),
    )
    rows = tuple(
        {
            "period": period,
            "rate": 18.0 + index,
            "rate_delta": -0.4,
            "balance": 276000.0 + index,
            "count": 10 + index,
        }
        for index, period in enumerate(periods)
    )
    return DerivedTable(
        periods=periods,
        source_columns=cols,
        rows=rows,
        snapshot_ids=("test_dataset@000000000000",),
        series_ids=tuple(c.series_id for c in cols),
    )


def test_conditional_flag_rejects_column_vs_column_measure_type_mismatch() -> None:
    """A rate is not on the same footing as its own delta in percentage points."""
    table = a_two_measure_table()
    params = ConditionalFlagParams(
        output_column="flag",
        predicate=ComparisonPredicate(
            kind="comparison",
            op="lt",
            left=ColumnOperand(kind="column", name="rate"),
            right=ColumnOperand(kind="column", name="rate_delta"),
        ),
    )
    with pytest.raises(OperatorError) as exc_info:
        apply_conditional_flag(params, table)
    assert exc_info.value.error_code == "measure_type_unsupported"


def test_conditional_flag_rejects_column_vs_column_unit_mismatch() -> None:
    """Same measure_type (STOCK) but different units is still not comparable."""
    table = a_two_measure_table()
    params = ConditionalFlagParams(
        output_column="flag",
        predicate=ComparisonPredicate(
            kind="comparison",
            op="gt",
            left=ColumnOperand(kind="column", name="balance"),
            right=ColumnOperand(kind="column", name="count"),
        ),
    )
    with pytest.raises(OperatorError) as exc_info:
        apply_conditional_flag(params, table)
    assert exc_info.value.error_code == "unit_mismatch"


def test_conditional_flag_accepts_delta_compared_to_zero_literal() -> None:
    """The corrected Q01 predicate: a change column compared to literal 0."""
    table = a_two_measure_table()
    params = ConditionalFlagParams(
        output_column="rate_fell",
        predicate=ComparisonPredicate(
            kind="comparison",
            op="lt",
            left=ColumnOperand(kind="column", name="rate_delta"),
            right=LiteralOperand(kind="literal", value=0.0),
        ),
    )
    outcome = apply_conditional_flag(params, table)
    assert all(r["rate_fell"] is True for r in outcome.table.rows)


def test_conditional_flag_rejects_string_literal_against_numeric_column() -> None:
    """A column name typed where a number was meant must not become a silent
    always-null comparison."""
    table = a_table([10.0, 25.0, 5.0], name="npl")
    params = ConditionalFlagParams(
        output_column="flag",
        predicate=ComparisonPredicate(
            kind="comparison",
            op="lt",
            left=ColumnOperand(kind="column", name="npl"),
            right=LiteralOperand(kind="literal", value="npl_delta"),
        ),
    )
    with pytest.raises(OperatorError) as exc_info:
        apply_conditional_flag(params, table)
    assert exc_info.value.error_code == "measure_type_unsupported"


def test_conditional_flag_rejects_non_boolean_literal_against_flag_column() -> None:
    """A FLAG column may only be compared to true/false."""
    table = a_table([10.0, 25.0, 5.0], name="npl")
    high = ConditionalFlagParams(
        output_column="high_npl",
        predicate=ComparisonPredicate(
            kind="comparison",
            op="gt",
            left=ColumnOperand(kind="column", name="npl"),
            right=LiteralOperand(kind="literal", value=15.0),
        ),
    )
    flagged = apply_conditional_flag(high, table).table

    params = ConditionalFlagParams(
        output_column="bad",
        predicate=ComparisonPredicate(
            kind="comparison",
            op="eq",
            left=ColumnOperand(kind="column", name="high_npl"),
            right=LiteralOperand(kind="literal", value=1),
        ),
    )
    with pytest.raises(OperatorError) as exc_info:
        apply_conditional_flag(params, flagged)
    assert exc_info.value.error_code == "measure_type_unsupported"


def test_conditional_flag_output_measure_type_is_flag_not_ratio() -> None:
    """A boolean column must not be labelled RATIO -- that would let `delta`
    treat the difference of two booleans as a percentage-point quantity."""
    table = a_table([10.0, 25.0, 5.0], name="npl")
    params = ConditionalFlagParams(
        output_column="high_npl",
        predicate=ComparisonPredicate(
            kind="comparison",
            op="gt",
            left=ColumnOperand(kind="column", name="npl"),
            right=LiteralOperand(kind="literal", value=15.0),
        ),
    )
    flagged = apply_conditional_flag(params, table).table
    column = flagged.column("high_npl")
    assert column is not None
    assert column.measure_type is MeasureType.FLAG


def test_delta_refuses_a_flag_column() -> None:
    table = a_table([10.0, 25.0, 5.0], name="npl")
    params = ConditionalFlagParams(
        output_column="high_npl",
        predicate=ComparisonPredicate(
            kind="comparison",
            op="gt",
            left=ColumnOperand(kind="column", name="npl"),
            right=LiteralOperand(kind="literal", value=15.0),
        ),
    )
    flagged = apply_conditional_flag(params, table).table

    with pytest.raises(OperatorError) as exc_info:
        apply_delta(DeltaParams(column="high_npl"), flagged)
    assert exc_info.value.error_code == "measure_type_unsupported"


def test_reject_self_referential_comparisons_flags_a_column_vs_its_own_input() -> None:
    """`compare_columns` cannot catch this: a rate and a stock's pct_change can
    share neither measure_type nor unit by construction, but two columns that
    are literally the same series at different steps (a level and its own
    delta or ratio) can still slip past a type/unit check in principle, so the
    run's own lineage record is checked directly."""
    predicate = ComparisonPredicate(
        kind="comparison",
        op="lt",
        left=ColumnOperand(kind="column", name="rate"),
        right=ColumnOperand(kind="column", name="rate_delta"),
    )
    with pytest.raises(Exception) as exc_info:
        reject_self_referential_comparisons(
            predicate, {"rate_delta": {"inputs": ["rate"]}}
        )
    assert getattr(exc_info.value, "error_code", None) == "measure_type_unsupported"

    # Direction does not matter.
    with pytest.raises(Exception):
        reject_self_referential_comparisons(
            predicate, {"rate": {"inputs": ["rate_delta"]}}
        )

    # An unrelated pair passes.
    reject_self_referential_comparisons(predicate, {})


def test_describe_predicate_tr_renders_a_readable_condition() -> None:
    predicate = BooleanPredicate(
        kind="all",
        items=(
            ComparisonPredicate(
                kind="comparison",
                op="lt",
                left=ColumnOperand(kind="column", name="rate_delta"),
                right=LiteralOperand(kind="literal", value=0),
            ),
            ComparisonPredicate(
                kind="comparison",
                op="lte",
                left=ColumnOperand(kind="column", name="balance_pct_change"),
                right=LiteralOperand(kind="literal", value=0),
            ),
        ),
    )
    assert (
        describe_predicate_tr(predicate)
        == "(rate_delta < 0) ve (balance_pct_change ≤ 0)"
    )
