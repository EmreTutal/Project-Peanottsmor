"""Not a second SQL engine: this wraps `lakehouse/sql.py`'s real DuckDB
execution with the checks that decide whether the *call* was legitimate, not
whether the *query* means what the question asked.

`Goal_Uygulama_Plani.md` P02 item 8 is explicit about the boundary: input
ownership, the query policy, the real execution, output-shape checks, and
recording the SQL together with its input refs and output -- never a second
recomputation of what the query already computed. A query running twice would
not be independent verification; it would be the same arithmetic asked to
agree with itself.

The one thing this module adds beyond `lakehouse/sql.py`'s own execution is
the equality-join safety check (P02 item 10): before running a query whose
JOIN keys are not provably unique on both sides, refuse it as an unsupported
many-to-many join rather than let a silent row multiplication reach the
answer. The check is best-effort -- it only fires when a join column is
table-qualified and that table resolves to one of the given input refs; an
unqualified or otherwise unattributable join column is left to DuckDB itself.
"""

from __future__ import annotations

from dataclasses import dataclass

import pyarrow as pa
import pyarrow.compute as pc
from sqlglot import exp

from ..lakehouse.sql import (
    SqlExecutionError,
    SqlExecutionResult,
    SqlPolicyError,
    execute_sql,
    validate_sql_policy,
)


@dataclass(frozen=True)
class SqlAuditRecord:
    """What gets kept for evidence: the exact call, not a re-derivation of it."""

    query: str
    input_refs: tuple[str, ...]
    output_columns: tuple[str, ...]
    row_count: int
    elapsed_ms: float


@dataclass(frozen=True)
class VerifiedSqlResult:
    execution: SqlExecutionResult
    audit: SqlAuditRecord


def _table_alias_map(tree: exp.Select) -> dict[str, str]:
    """`{alias_or_base_name: base_table_name}` for every table this query
    reads, CTEs included (a CTE's own name is both sides of its own entry,
    which is harmless: a join against a CTE has no input-table Arrow data to
    check uniqueness against, so `_resolve_ref` below never matches one to a
    real table)."""

    mapping: dict[str, str] = {}
    for table in tree.find_all(exp.Table):
        mapping[table.alias_or_name] = table.name
    return mapping


def _resolve_ref(column: exp.Column, alias_map: dict[str, str], tables: dict[str, pa.Table]) -> tuple[str, str] | None:
    """`(ref_name, column_name)` this qualified column resolves to, or
    `None` when it is unqualified or does not name one of the given tables."""

    qualifier = column.table
    if not qualifier:
        return None
    ref = alias_map.get(qualifier)
    if ref is None or ref not in tables:
        return None
    return ref, column.this.name if isinstance(column.this, exp.Identifier) else str(column.this)


def _equality_pairs(node: exp.Expression) -> list[tuple[exp.Column, exp.Column]]:
    """Every `Column = Column` leaf under an AND-chain (`validate_sql_policy`
    already refused anything else in a JOIN's `on`, so a plain `exp.EQ`/`exp.And`
    walk here is exhaustive, not a guess)."""

    if isinstance(node, exp.And):
        return _equality_pairs(node.left) + _equality_pairs(node.right)
    if isinstance(node, exp.EQ) and isinstance(node.left, exp.Column) and isinstance(node.right, exp.Column):
        return [(node.left, node.right)]
    return []


def _is_unique(table: pa.Table, column: str) -> bool:
    if column not in table.column_names:
        # Not attributable to a real column on this side (e.g. a derived
        # alias) -- leave it unchecked rather than guess.
        return True
    col = table.column(column)
    total = col.length() - pc.sum(pc.is_null(col)).as_py()
    if total == 0:
        return True
    distinct = pc.count_distinct(col, mode="only_valid").as_py()
    return distinct == total


def _check_join_key_cardinality(tree: exp.Select, tables: dict[str, pa.Table]) -> None:
    alias_map = _table_alias_map(tree)
    for join in tree.find_all(exp.Join):
        on = join.args.get("on")
        if on is None:
            continue
        for left_col, right_col in _equality_pairs(on):
            left_ref = _resolve_ref(left_col, alias_map, tables)
            right_ref = _resolve_ref(right_col, alias_map, tables)
            if left_ref is None or right_ref is None:
                continue
            left_ok = _is_unique(tables[left_ref[0]], left_ref[1])
            right_ok = _is_unique(tables[right_ref[0]], right_ref[1])
            if not (left_ok and right_ok):
                # First version requires the equality key to be unique on
                # *both* sides (Goal_Uygulama_Plani.md P02 item 10) -- a
                # plain one-to-many join is also refused, not only
                # many-to-many, so a duplicated key never silently multiplies
                # rows on either side.
                raise SqlExecutionError(
                    "sql_join_many_to_many_unsupported",
                    f"JOIN anahtarı ({left_ref[0]}.{left_ref[1]} = {right_ref[0]}.{right_ref[1]}) "
                    "her iki tarafta da tekil değil; ilk sürüm yalnız bire-bir eşitlik "
                    "join'lerini destekler. Önce GROUP BY ile aggregate edip anahtarı "
                    "tekilleştirin.",
                )


def verify_sql_execution(
    tables: dict[str, pa.Table],
    query: str,
    **execute_kwargs: object,
) -> VerifiedSqlResult:
    """Validate, cardinality-check, execute, and record one SQL call.

    Raises `SqlPolicyError`/`SqlExecutionError` exactly as `lakehouse.sql`
    does; this only adds the join-cardinality check in between and the audit
    record on success.
    """

    tree = validate_sql_policy(query, input_refs=tuple(tables))
    _check_join_key_cardinality(tree, tables)
    execution = execute_sql(tables, query, **execute_kwargs)
    audit = SqlAuditRecord(
        query=query,
        input_refs=tuple(tables),
        output_columns=execution.columns,
        row_count=execution.row_count,
        elapsed_ms=execution.elapsed_ms,
    )
    return VerifiedSqlResult(execution=execution, audit=audit)
