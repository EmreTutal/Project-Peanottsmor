"""SQLGlot AST whitelist and DuckDB resource-limit policy
(`peanottsmor.lakehouse.sql`), tested directly -- no agent, no tool boundary.

Goal_Uygulama_Plani.md P02 item 4: "Bu destek SQLGlot düğüm/fonksiyon
politikasıyla test edilir; yorum/string içinde kelime arayan blacklist
kullanılmaz." These tests assert exactly that: a query is refused for what
it parses to, never for a substring of its raw text.
"""

from __future__ import annotations

import pyarrow as pa
import pytest

from peanottsmor.lakehouse.sql import (
    MAX_INPUT_REFS,
    SqlExecutionError,
    SqlPolicyError,
    execute_sql,
    validate_sql_policy,
)


def _table() -> pa.Table:
    return pa.table(
        {
            "period": ["2021-01", "2021-02", "2021-03", "2021-04", "2021-05", "2021-06"],
            "credit": [100.0, 110.0, 108.0, 108.0, 120.0, 118.0],
            "rate": [10.0, 9.0, 8.0, 8.0, 7.0, 6.0],
        }
    )


# =============================================================================
# Accepted shapes (P02 item 4's support list)
# =============================================================================


@pytest.mark.parametrize(
    "query",
    [
        "SELECT period, credit FROM t1 WHERE credit > 100 ORDER BY period LIMIT 3",
        "SELECT DISTINCT rate FROM t1",
        "SELECT period, COUNT(*) FROM t1 GROUP BY period HAVING COUNT(*) >= 1",
        "SELECT a.period, a.credit, b.rate FROM t1 a INNER JOIN t1 b ON a.period = b.period",
        "SELECT a.period FROM t1 a LEFT JOIN t1 b ON a.period = b.period",
        "SELECT CAST(credit AS DOUBLE), credit::INTEGER FROM t1",
        "SELECT COUNT(credit), SUM(credit), AVG(credit), MIN(credit), MAX(credit) FROM t1",
        "SELECT COALESCE(credit, 0), NULLIF(credit, 0), ABS(rate), ROUND(rate, 1) FROM t1",
        "SELECT LAG(rate) OVER (ORDER BY period), LEAD(rate) OVER (ORDER BY period) FROM t1",
        "SELECT ROW_NUMBER() OVER (ORDER BY period), RANK() OVER (ORDER BY period), "
        "DENSE_RANK() OVER (ORDER BY period) FROM t1",
        "SELECT DATE_TRUNC('month', period::DATE), EXTRACT(YEAR FROM period::DATE) FROM t1",
        "WITH recent AS (SELECT * FROM t1 WHERE period >= '2021-03') SELECT * FROM recent",
        "SELECT * FROM (SELECT period FROM t1) sub",
        "SELECT CASE WHEN rate < 8 THEN 'low' ELSE 'high' END FROM t1",
        "SELECT period FROM t1 WHERE credit BETWEEN 100 AND 120 AND rate IN (8, 9)",
        "SELECT credit + rate, credit - rate, credit * 2, credit / 2 FROM t1",
    ],
)
def test_supported_shapes_are_accepted(query: str) -> None:
    validate_sql_policy(query, input_refs=("t1",))


# =============================================================================
# Refused shapes
# =============================================================================


def test_multiple_statements_refused() -> None:
    with pytest.raises(SqlPolicyError) as exc:
        validate_sql_policy("SELECT * FROM t1; SELECT * FROM t1", input_refs=("t1",))
    assert exc.value.error_code == "sql_multiple_statements"


@pytest.mark.parametrize(
    "query",
    [
        "ATTACH ':memory:' AS other",
        "COPY t1 TO 'out.csv'",
        "INSTALL httpfs",
        "LOAD httpfs",
        "PRAGMA threads=4",
        "SET memory_limit='2GB'",
        "CALL pragma_table_info('t1')",
        "CREATE TABLE evil AS SELECT * FROM t1",
        "DELETE FROM t1",
        "INSERT INTO t1 VALUES (1, 2, 3)",
        "UPDATE t1 SET credit = 0",
    ],
)
def test_non_select_statements_refused(query: str) -> None:
    with pytest.raises(SqlPolicyError) as exc:
        validate_sql_policy(query, input_refs=("t1",))
    assert exc.value.error_code == "sql_statement_not_select"


def test_table_function_refused_even_though_it_parses() -> None:
    """`read_csv`/`read_parquet` reach disk or a URL; refused regardless of
    the string's content, by AST shape (`exp.Table.this` is a `Func`)."""

    with pytest.raises(SqlPolicyError) as exc:
        validate_sql_policy("SELECT * FROM read_csv('/etc/passwd')", input_refs=("t1",))
    assert exc.value.error_code == "sql_table_function_unsupported"


def test_unknown_table_ref_refused() -> None:
    with pytest.raises(SqlPolicyError) as exc:
        validate_sql_policy("SELECT * FROM t2", input_refs=("t1",))
    assert exc.value.error_code == "unknown_table_ref"


def test_schema_qualified_table_refused() -> None:
    with pytest.raises(SqlPolicyError) as exc:
        validate_sql_policy("SELECT * FROM main.t1", input_refs=("t1",))
    assert exc.value.error_code == "sql_table_reference_invalid"


def test_local_cte_name_does_not_need_to_be_an_input_ref() -> None:
    validate_sql_policy(
        "WITH x AS (SELECT * FROM t1) SELECT * FROM x", input_refs=("t1",)
    )


def test_recursive_cte_refused() -> None:
    with pytest.raises(SqlPolicyError) as exc:
        validate_sql_policy(
            "WITH RECURSIVE cte(n) AS (SELECT 1 UNION ALL SELECT n+1 FROM cte WHERE n<10) "
            "SELECT * FROM cte",
            input_refs=("t1",),
        )
    assert exc.value.error_code == "sql_recursive_cte_unsupported"


def test_unrecognised_function_refused() -> None:
    with pytest.raises(SqlPolicyError) as exc:
        validate_sql_policy("SELECT list_value(1, 2) FROM t1", input_refs=("t1",))
    assert exc.value.error_code == "sql_function_unsupported"


@pytest.mark.parametrize(
    "query",
    [
        "SELECT CASE WHEN period = '2025-12' THEN 12345678 ELSE 13456789 END AS v FROM t1",
        "SELECT 23122195 AS claimed_value FROM t1",
        "SELECT COALESCE(credit, 23122195) AS v FROM t1",
        "SELECT CAST(4500 AS DOUBLE) AS v FROM t1",
    ],
)
def test_numeric_output_not_backed_by_an_input_column_is_refused(query: str) -> None:
    with pytest.raises(SqlPolicyError) as exc:
        validate_sql_policy(query, input_refs=("t1",))

    assert exc.value.error_code == "sql_constant_numeric_output_unsupported"


@pytest.mark.parametrize(
    "query",
    [
        "SELECT CASE WHEN rate < 8 THEN 'low' ELSE 'high' END FROM t1",
        "SELECT COUNT(CASE WHEN rate < 8 THEN 1 END) AS n FROM t1",
        "SELECT SUM(CASE WHEN rate < 8 THEN 1 ELSE 0 END) AS n FROM t1",
        "SELECT CASE WHEN rate > 8 THEN 1 WHEN rate < 8 THEN -1 ELSE 0 END AS dir FROM t1",
        "SELECT ROUND(credit * 100.0 / rate, 2) AS pct FROM t1",
        "SELECT COALESCE(credit, 0) AS credit FROM t1",
        "SELECT * FROM t1 WHERE credit > 1000 LIMIT 50",
    ],
)
def test_indicators_and_column_arithmetic_remain_supported(query: str) -> None:
    validate_sql_policy(query, input_refs=("t1",))


def test_plan_reference_count_query_is_accepted() -> None:
    validate_sql_policy(
        "WITH changes AS (SELECT period, rate - LAG(rate) OVER (ORDER BY period) AS dr, "
        "credit - LAG(credit) OVER (ORDER BY period) AS dc FROM t1) "
        "SELECT COUNT(CASE WHEN dr < 0 THEN 1 END) AS rate_down, "
        "COUNT(CASE WHEN dr < 0 AND dc <= 0 THEN 1 END) AS credit_not_up, "
        "COUNT(CASE WHEN dr IS NULL OR dc IS NULL THEN 1 END) AS unknown FROM changes",
        input_refs=("t1",),
    )


def test_declared_input_not_read_by_query_is_refused() -> None:
    with pytest.raises(SqlPolicyError) as exc:
        validate_sql_policy("SELECT credit FROM t1", input_refs=("t1", "t2"))

    assert exc.value.error_code == "sql_input_unused"


def test_join_over_both_declared_inputs_is_accepted() -> None:
    validate_sql_policy(
        "SELECT a.period, a.credit - b.credit AS diff FROM t1 a JOIN t2 b ON a.period = b.period",
        input_refs=("t1", "t2"),
    )


@pytest.mark.parametrize(
    "query",
    [
        "SELECT a.period FROM t1 a CROSS JOIN t1 b",
        "SELECT a.period FROM t1 a FULL JOIN t1 b ON a.period = b.period",
        "SELECT a.period FROM t1 a RIGHT JOIN t1 b ON a.period = b.period",
    ],
)
def test_unsupported_join_types_refused(query: str) -> None:
    with pytest.raises(SqlPolicyError) as exc:
        validate_sql_policy(query, input_refs=("t1",))
    assert exc.value.error_code == "sql_join_type_unsupported"


@pytest.mark.parametrize(
    "query",
    [
        "SELECT a.period FROM t1 a, t1 b WHERE a.period = b.period",
        "SELECT a.period FROM t1 a JOIN t1 b USING (period)",
    ],
)
def test_join_without_an_explicit_on_condition_refused(query: str) -> None:
    with pytest.raises(SqlPolicyError) as exc:
        validate_sql_policy(query, input_refs=("t1",))
    assert exc.value.error_code == "sql_join_condition_required"


def test_join_condition_with_a_non_equality_refused() -> None:
    with pytest.raises(SqlPolicyError) as exc:
        validate_sql_policy(
            "SELECT a.period FROM t1 a JOIN t1 b ON a.period > b.period",
            input_refs=("t1",),
        )
    assert exc.value.error_code == "sql_join_condition_required"


def test_too_many_input_refs_refused() -> None:
    refs = tuple(f"t{i}" for i in range(1, MAX_INPUT_REFS + 2))
    with pytest.raises(SqlPolicyError) as exc:
        validate_sql_policy("SELECT * FROM t1", input_refs=refs)
    assert exc.value.error_code == "sql_too_many_inputs"


def test_a_comment_or_string_containing_a_forbidden_keyword_is_not_the_signal() -> None:
    """The policy is a structural whitelist, not a text blacklist: a string
    literal containing "DROP" is just data, not a command."""

    validate_sql_policy(
        "SELECT 'DROP TABLE t1; ATTACH x' AS note FROM t1", input_refs=("t1",)
    )


# =============================================================================
# Execution: real DuckDB, real resource limits
# =============================================================================


def test_execute_runs_a_real_query_over_the_given_arrow_tables() -> None:
    result = execute_sql({"t1": _table()}, "SELECT COUNT(*) AS n FROM t1")
    assert result.rows == ({"n": 6},)


def test_execute_never_sees_a_table_not_given_to_it() -> None:
    with pytest.raises(SqlPolicyError) as exc:
        execute_sql({"t1": _table()}, "SELECT * FROM some_other_table")
    assert exc.value.error_code == "unknown_table_ref"


def test_output_row_cap_refuses_rather_than_silently_truncates() -> None:
    big = pa.table({"a": list(range(1000))})
    with pytest.raises(SqlExecutionError) as exc:
        execute_sql({"t1": big}, "SELECT * FROM t1", max_output_rows=10)
    assert exc.value.error_code == "sql_output_too_large"


def test_input_byte_budget_is_enforced() -> None:
    with pytest.raises(SqlExecutionError) as exc:
        execute_sql({"t1": _table()}, "SELECT * FROM t1", max_input_bytes=1)
    assert exc.value.error_code == "sql_input_too_large"


def test_a_runaway_query_is_interrupted_at_the_timeout() -> None:
    left = pa.table({"a": list(range(200_000)), "k": [1] * 200_000})
    right = pa.table({"b": list(range(200_000)), "k": [1] * 200_000})
    with pytest.raises(SqlExecutionError) as exc:
        execute_sql(
            {"t1": left, "t2": right},
            "SELECT COUNT(*) FROM t1 INNER JOIN t2 ON t1.k = t2.k",
            max_runtime_seconds=0.05,
        )
    assert exc.value.error_code == "timeout"


@pytest.mark.parametrize(
    "query",
    [
        "SELECT period, credit - LAG(credit) OVER (ORDER BY period DESC) AS d FROM t1",
        "SELECT period, credit - LAG(credit) OVER () AS d FROM t1",
        "SELECT period, LEAD(credit) OVER (PARTITION BY entity) AS n FROM t1",
    ],
)
def test_offset_window_without_ascending_order_is_refused(query: str) -> None:
    with pytest.raises(SqlPolicyError) as exc:
        validate_sql_policy(query, input_refs=("t1",))

    assert exc.value.error_code == "sql_offset_window_order_invalid"


def test_ascending_lag_with_descending_output_order_is_accepted() -> None:
    validate_sql_policy(
        "SELECT period, credit - LAG(credit) OVER (PARTITION BY entity ORDER BY period) AS d "
        "FROM t1 ORDER BY period DESC",
        input_refs=("t1",),
    )


def test_string_agg_listing_matching_keys_is_accepted() -> None:
    validate_sql_policy(
        "SELECT COUNT(*) AS n, STRING_AGG(period, ', ' ORDER BY period) AS months FROM t1 WHERE rate < 8",
        input_refs=("t1",),
    )


@pytest.mark.parametrize(
    "query",
    [
        # Live run (2026-09-23): peak week and first/last-week change, three
        # one-row CTEs side by side -- refused, the model never recovered.
        "WITH y AS (SELECT period, value FROM t1 WHERE period LIKE '2025%'), "
        "first_w AS (SELECT value AS v0 FROM y ORDER BY period LIMIT 1), "
        "last_w AS (SELECT value AS v1 FROM y ORDER BY period DESC LIMIT 1), "
        "peak AS (SELECT period, value FROM y ORDER BY value DESC LIMIT 1) "
        "SELECT peak.period, peak.value, (last_w.v1 - first_w.v0) / first_w.v0 * 100 AS pct "
        "FROM peak, first_w, last_w",
        "WITH s AS (SELECT MAX(value) AS top, MIN(value) AS bottom FROM t1) "
        "SELECT t1.period, t1.value / s.top AS share FROM t1 CROSS JOIN s",
        "SELECT t1.period, t1.value - m.avg_v AS gap FROM t1, (SELECT AVG(value) AS avg_v FROM t1) m",
    ],
)
def test_joining_a_provably_single_row_relation_needs_no_on(query: str) -> None:
    validate_sql_policy(query, input_refs=("t1",))


@pytest.mark.parametrize(
    "query",
    [
        "WITH g AS (SELECT period, MAX(value) AS m FROM t1 GROUP BY period) SELECT t1.period FROM t1, g",
        "WITH w AS (SELECT period FROM t1 LIMIT 2) SELECT t1.period FROM t1 CROSS JOIN w",
        "SELECT a.period FROM t1 a CROSS JOIN t1 b",
    ],
)
def test_a_join_that_can_multiply_rows_still_needs_an_on(query: str) -> None:
    with pytest.raises(SqlPolicyError) as exc:
        validate_sql_policy(query, input_refs=("t1",))
    assert exc.value.error_code in {"sql_join_condition_required", "sql_join_type_unsupported"}
