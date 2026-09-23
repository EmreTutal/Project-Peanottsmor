"""Safe, policy-checked DuckDB execution over Arrow tables the agent already
holds -- never a file, a URL, or a second table the model merely names.

Two layers, matching `Goal_Uygulama_Plani.md` P02:

1. `validate_sql_policy` parses the query with SQLGlot in the DuckDB dialect
   and walks the resulting AST against an explicit allow-list of node and
   function types. This is a whitelist, not a blacklist over the raw text --
   a comment or a string literal containing the word "DROP" is irrelevant,
   and a query is rejected only for what it actually parses to. A successful
   parse is not proof of safety or of meaning; it only means the shape is one
   this module is willing to run.
2. `execute_sql` runs exactly the query `validate_sql_policy` accepted, in a
   fresh in-memory DuckDB connection whose configuration is locked at
   creation (external access, extension autoinstall/autoload all off, thread
   and memory caps set once). The connection is never reused across calls and
   never shared with another conversation.

DuckDB's own settings narrow the blast radius; they are not, by themselves,
a security sandbox against adversarial SQL from an untrusted model --
https://duckdb.org/docs/current/operations_manual/securing_duckdb/overview
says as much. The AST whitelist is what actually keeps ATTACH, COPY,
INSTALL, LOAD, PRAGMA, SET, CALL, multi-statement input, recursive CTEs,
table-valued functions (`read_csv`, `read_parquet`, ...) and unrecognised
function calls out, regardless of what the locked connection would allow.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass

import duckdb
import pyarrow as pa
import sqlglot
from sqlglot import exp
from sqlglot.errors import ParseError as SqlglotParseError

#: An input ref list longer than this has no legitimate single-query use yet
#: and only grows the surface a query can address.
MAX_INPUT_REFS = 8

#: Resource defaults from `config/agent/runtime.v1.json`'s SQL section
#: (`Goal_Uygulama_Plani.md` P02 item 7) -- adjustable starting limits, not a
#: capacity claim.
DEFAULT_MAX_RUNTIME_SECONDS = 30.0
DEFAULT_MAX_THREADS = 2
DEFAULT_MAX_MEMORY = "512MB"
DEFAULT_MAX_INPUT_BYTES = 64 * 1024 * 1024
DEFAULT_MAX_OUTPUT_ROWS = 100_000
DEFAULT_MAX_OUTPUT_BYTES = 32 * 1024 * 1024

#: Batch size used while streaming the result out from DuckDB so a runaway
#: query is caught at the row cap rather than after the whole result set was
#: already materialised.
_FETCH_BATCH_ROWS = 2_000


class SqlPolicyError(RuntimeError):
    """The query itself is refused: not SELECT-shaped, or a node/function/
    table reference outside the allow-list. Never reached DuckDB."""

    def __init__(self, error_code: str, message_tr: str) -> None:
        super().__init__(message_tr)
        self.error_code = error_code


class SqlExecutionError(RuntimeError):
    """The query passed policy but DuckDB refused it, timed out, or the
    result exceeded a resource limit."""

    def __init__(self, error_code: str, message_tr: str) -> None:
        super().__init__(message_tr)
        self.error_code = error_code


# =============================================================================
# Policy: the exact node and function shapes this tool is willing to run
# =============================================================================

#: Structural / clause / operator node types. Everything else in the parsed
#: tree is refused, including this module's own dialect quirks: a node type
#: not explicitly named here is out, not "probably fine".
_ALLOWED_NODE_TYPES: frozenset[type[exp.Expression]] = frozenset(
    {
        exp.Select,
        exp.With,
        exp.CTE,
        exp.From,
        exp.Where,
        # `COUNT(*) FILTER (WHERE ...)`: an aggregate's own WHERE.
        exp.Filter,
        exp.Group,
        exp.Having,
        exp.Order,
        exp.Ordered,
        exp.Limit,
        exp.Distinct,
        exp.Join,
        exp.Star,
        exp.Column,
        exp.Identifier,
        exp.TableAlias,
        exp.Alias,
        exp.Table,
        exp.Subquery,
        exp.Literal,
        exp.Null,
        exp.Boolean,
        exp.DataType,
        exp.Window,
        # `ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW` and
        # `LAST_VALUE(x IGNORE NULLS)`: carrying a decision-dated rate (a
        # policy rate page) forward to every month of a monthly table.
        exp.WindowSpec,
        exp.IgnoreNulls,
        exp.Paren,
        exp.Tuple,
        exp.Var,
        exp.EQ,
        exp.NEQ,
        exp.GT,
        exp.GTE,
        exp.LT,
        exp.LTE,
        exp.Is,
        exp.Not,
        exp.Between,
        exp.In,
        exp.Like,
        exp.Add,
        exp.Sub,
        exp.Mul,
        exp.Div,
        exp.Neg,
    }
)

#: `exp.Func` subclasses this tool accepts, read straight off
#: `Goal_Uygulama_Plani.md` P02 item 4's list. `exp.Cast` is both a function
#: and a structural node in SQLGlot's own hierarchy and is allowed either way.
_ALLOWED_FUNC_TYPES: frozenset[type[exp.Func]] = frozenset(
    {
        exp.Cast,
        # `CASE`, the internal `IF` sqlglot rewrites some of its branches to,
        # and (in this dialect) `AND`/`OR` are all `exp.Func` subclasses, not
        # only logical/structural nodes -- they must be listed here too or
        # the `isinstance(node, exp.Func)` branch below rejects them first.
        exp.Case,
        exp.If,
        exp.And,
        exp.Or,
        exp.Count,
        exp.Sum,
        exp.Avg,
        exp.Min,
        exp.Max,
        exp.Coalesce,
        exp.Nullif,
        exp.Abs,
        exp.Round,
        exp.Lag,
        exp.Lead,
        exp.RowNumber,
        # STRING_AGG/GROUP_CONCAT: lists the matching keys (e.g. which months)
        # beside a count, rather than making the model restate them.
        exp.GroupConcat,
        # DATE_TRUNC: SQLGlot picks `DateTrunc` or `TimestampTrunc` depending
        # on the inferred type of its argument.
        exp.DateTrunc,
        exp.TimestampTrunc,
        exp.Extract,
        # Month keys from a dated table (STRFTIME(CAST(tarih AS DATE),
        # '%Y-%m')), the last decision of a month (ARG_MAX(rate, day)), and
        # that value carried forward (LAST_VALUE ... IGNORE NULLS). All pure;
        # measured live (2026-09-23): a TCMB rate page's decision dates could
        # not be aligned to a monthly loan table without them.
        exp.StrToTime,
        exp.TimeToStr,
        exp.ArgMax,
        exp.ArgMin,
        exp.LastValue,
        exp.FirstValue,
    }
)

#: SQLGlot has no dedicated node for RANK/DENSE_RANK -- they parse as
#: `exp.Anonymous`, the same class an entirely unrecognised function name
#: gets. Anonymous is refused unconditionally except for exactly these two
#: names, both explicitly required (P02 item 4).
_ALLOWED_ANONYMOUS_FUNCS = frozenset({"RANK", "DENSE_RANK"})

#: A JOIN's `side`/`kind` pair this policy accepts. Both an implicit comma
#: join and a `JOIN ... USING (...)` are structurally `exp.Join` nodes with
#: no `on` expression, so they are refused by the separate "on is required"
#: check below, not by this table.
_ALLOWED_JOIN_SIDE_KIND: frozenset[tuple[str, str]] = frozenset(
    {
        ("", ""),
        ("", "INNER"),
        ("LEFT", ""),
        ("LEFT", "OUTER"),
    }
)


def _reject(error_code: str, message_tr: str) -> None:
    raise SqlPolicyError(error_code, message_tr)


def _is_single_row(select: exp.Expression) -> bool:
    """A SELECT that can return at most one row: `LIMIT 1`, or aggregates
    only with no GROUP BY (and no window, which keeps every input row)."""

    if not isinstance(select, exp.Select):
        return False
    limit = select.args.get("limit")
    if limit is not None:
        amount = limit.args.get("expression")
        if isinstance(amount, exp.Literal) and amount.is_int and int(amount.this) <= 1:
            return True
    if select.args.get("group") is not None or select.find(exp.Window) is not None:
        return False
    return bool(select.expressions) and all(
        expression.find(exp.AggFunc) is not None for expression in select.expressions
    )


def _joins_single_row(join: exp.Join, ctes: dict[str, exp.Expression]) -> bool:
    """The joined relation is provably one row, so a join without `ON`
    places its values beside every row and cannot multiply any."""

    target = join.this
    if isinstance(target, exp.Subquery):
        return _is_single_row(target.this)
    if isinstance(target, exp.Table) and target.name in ctes:
        return _is_single_row(ctes[target.name])
    return False


def _check_join(join: exp.Join, ctes: dict[str, exp.Expression] | None = None) -> None:
    side = (join.side or "").upper()
    kind = (join.kind or "").upper()
    if (
        join.args.get("on") is None
        and not join.args.get("using")
        and (side, kind) in {("", ""), ("", "CROSS")}
        and _joins_single_row(join, ctes or {})
    ):
        return
    if (side, kind) not in _ALLOWED_JOIN_SIDE_KIND:
        _reject(
            "sql_join_type_unsupported",
            f"Desteklenmeyen JOIN türü: {side or kind or 'CROSS/comma'}. "
            "Yalnız açık eşitlik koşullu INNER veya LEFT JOIN kabul edilir.",
        )
    on = join.args.get("on")
    if on is None:
        _reject(
            "sql_join_condition_required",
            "JOIN açık bir ON koşulu taşımalı (comma-join veya USING(...) kabul edilmez). "
            "Tek satırlık değerleri yan yana koymak için yalnız tek satır dönen bir CTE "
            "veya alt sorgu (LIMIT 1 ya da GROUP BY'sız toplama) virgülle eklenebilir.",
        )
    _check_join_condition(on)


def _check_join_condition(node: exp.Expression) -> None:
    """A JOIN's `on` must be one equality, or an AND-chain of equalities.

    This is also what `verification/sql.py`'s many-to-many key check reads to
    find the join columns -- an OR, a range comparison, or a function call in
    the condition would make that check meaningless, so those are refused
    here rather than accepted and silently unchecked later.
    """

    if isinstance(node, exp.And):
        _check_join_condition(node.left)
        _check_join_condition(node.right)
        return
    if isinstance(node, exp.EQ):
        return
    _reject(
        "sql_join_condition_required",
        "JOIN koşulu yalnız eşitliklerin VE ile birleşiminden oluşabilir "
        f"({type(node).__name__!r} kabul edilmiyor).",
    )


def _check_table_reference(table: exp.Table, *, input_refs: frozenset[str], cte_names: frozenset[str]) -> None:
    if isinstance(table.this, exp.Func):
        _reject(
            "sql_table_function_unsupported",
            f"Tablo fonksiyonları kabul edilmiyor: {table.this.sql(dialect='duckdb')!r}.",
        )
    if table.args.get("db") or table.args.get("catalog"):
        _reject(
            "sql_table_reference_invalid",
            f"Şema/katalog nitelikli tablo adı kabul edilmiyor: {table.sql(dialect='duckdb')!r}.",
        )
    name = table.name
    if name in cte_names:
        return
    if name not in input_refs:
        _reject(
            "unknown_table_ref",
            f"{name!r} verilen inputs ref'leri veya sorgudaki CTE adları arasında değil.",
        )


def _check_function(node: exp.Func) -> None:
    if isinstance(node, exp.Anonymous):
        name = str(node.this).upper()
        if name not in _ALLOWED_ANONYMOUS_FUNCS:
            _reject(
                "sql_function_unsupported",
                f"Desteklenmeyen fonksiyon: {name!r}.",
            )
        return
    if type(node) not in _ALLOWED_FUNC_TYPES:
        _reject(
            "sql_function_unsupported",
            f"Desteklenmeyen fonksiyon: {type(node).__name__!r}.",
        )


#: Numeric constants a projection may emit without deriving them from an
#: input column: indicator/sign values (`CASE WHEN ... THEN 1 ELSE 0 END`,
#: `COUNT(CASE WHEN ... THEN 1 END)`, a -1/0/1 direction flag).
_INDICATOR_CONSTANTS = frozenset({-1.0, 0.0, 1.0})

#: Wrappers through which a constant still reaches the output unchanged or
#: as one of several alternatives.
_VALUE_PASSTHROUGH = (exp.Alias, exp.Paren, exp.Neg, exp.Cast, exp.TryCast)


def _value_leaves(node: exp.Expression):
    """Yield the sub-expressions whose value can become a projection's value.

    Conditions (`WHEN ...`) only choose between values and are not leaves;
    CASE branches and COALESCE alternatives are.
    """

    if isinstance(node, _VALUE_PASSTHROUGH):
        yield from _value_leaves(node.this)
    elif isinstance(node, exp.Case):
        for item in node.args.get("ifs", ()):
            yield from _value_leaves(item.args["true"])
        if node.args.get("default") is not None:
            yield from _value_leaves(node.args["default"])
    elif isinstance(node, exp.Coalesce):
        yield from _value_leaves(node.this)
        for item in node.expressions:
            yield from _value_leaves(item)
    else:
        yield node


def _manufactured_number(leaf: exp.Expression) -> str | None:
    """Return the SQL of a numeric constant no input row contributes to."""

    if leaf.find(exp.Column, exp.Star, exp.AggFunc, exp.Window) is not None:
        return None
    for literal in leaf.find_all(exp.Literal):
        if literal.is_string:
            continue
        try:
            value = float(literal.this)
        except ValueError:
            continue
        if value not in _INDICATOR_CONSTANTS:
            return leaf.sql(dialect="duckdb")
    return None


def _check_output_provenance(select: exp.Select) -> None:
    """Refuse numeric output values that do not come from an input table.

    A number selected as a constant (bare, in a CASE branch, or as a COALESCE
    fallback) is indistinguishable from a value the model claims to have read
    somewhere that never became an input table. Constants in predicates,
    limits, rounding precision and arithmetic on input columns remain
    supported, as do text labels and -1/0/1 indicators.
    """

    for projection in select.expressions:
        for leaf in _value_leaves(projection):
            manufactured = _manufactured_number(leaf)
            if manufactured is not None:
                _reject(
                    "sql_constant_numeric_output_unsupported",
                    f"Çıktı değeri {manufactured!r} hiçbir girdi sütunundan türemiyor. "
                    "Sayısal değerler girdi tablolarından gelmeli; belgedeki bir değer "
                    "önce tablo olarak yayımlanıp inputs içinde verilmelidir.",
                )


def _check_offset_window(window: exp.Window) -> None:
    """LAG/LEAD must run over an explicit ascending order.

    Without ORDER BY the neighbouring row is arbitrary; with a descending
    order `x - LAG(x)` silently becomes "this period minus the next one",
    flipping the sign of every change (measured live: monthly increases
    reported as negative). Output order is set by the outer ORDER BY instead.
    """

    if not isinstance(window.this, (exp.Lag, exp.Lead)):
        return
    order = window.args.get("order")
    keys = order.expressions if order is not None else []
    if not keys or any(key.args.get("desc") for key in keys):
        _reject(
            "sql_offset_window_order_invalid",
            "LAG/LEAD penceresi OVER (... ORDER BY <zaman sütunu> ASC) ile artan sırada "
            "tanımlanmalı; sonucu ters göstermek için dış sorguda ORDER BY ... DESC kullanın.",
        )


def _check_offset_window_keys(
    con: duckdb.DuckDBPyConnection, tree: exp.Expression, tables: dict[str, pa.Table]
) -> None:
    """LAG/LEAD needs an order that tells every row of a partition apart.

    If two rows share the ORDER BY key, which of them is "previous" is up to
    the engine and the computed change is arbitrary (measured live: a
    constant label column used as the month order). Checked on the actual
    input rows where the window reads one input table directly by plain
    columns; windows over CTEs or expressions are left to the policy above.
    """

    for window in tree.find_all(exp.Window):
        if not isinstance(window.this, (exp.Lag, exp.Lead)):
            continue
        select = window.find_ancestor(exp.Select)
        source = select.args.get("from") if select is not None else None
        table = source.this if source is not None else None
        if (
            select is None
            or select.args.get("joins")
            or not isinstance(table, exp.Table)
            or table.name not in tables
        ):
            continue
        order = window.args.get("order")
        keys = [
            *window.args.get("partition_by", ()),
            *(ordered.this for ordered in (order.expressions if order is not None else ())),
        ]
        if not keys or not all(isinstance(key, exp.Column) for key in keys):
            continue
        probe = (
            exp.select("1")
            .from_(exp.to_table(table.name))
            .group_by(*(exp.column(key.name) for key in keys))
            .having("COUNT(*) > 1")
            .limit(1)
        )
        if select.args.get("where") is not None:
            probe = probe.where(select.args["where"].this.copy().transform(_unqualify))
        if con.execute(probe.sql(dialect="duckdb")).fetchone() is not None:
            _reject(
                "sql_offset_window_order_not_unique",
                "LAG/LEAD sıra anahtarı her satırı ayırt etmiyor: "
                f"{', '.join(key.sql(dialect='duckdb') for key in keys)} aynı değeri birden çok "
                "satırda taşıyor. Dönemi tek başına belirleyen sütun(lar)la sıralayın.",
            )


def _unqualify(node: exp.Expression) -> exp.Expression:
    if isinstance(node, exp.Column) and node.table:
        return exp.column(node.name)
    return node


def _check_inputs_used(tree: exp.Select, *, input_refs: tuple[str, ...], cte_names: frozenset[str]) -> None:
    """Every declared input must be read by the query.

    An unused input means the result silently ignores a table the step said
    it compares or combines, so the step's claim would not be backed by it.
    """

    referenced = {table.name for table in tree.find_all(exp.Table)} - cte_names
    unused = [ref for ref in input_refs if ref not in referenced]
    if unused:
        _reject(
            "sql_input_unused",
            f"inputs içinde verilen tablo(lar) sorguda kullanılmıyor: {', '.join(unused)}. "
            "Gereksiz girdiyi çıkarın veya karşılaştırmaya gerçekten dahil edin.",
        )


def validate_sql_policy(query: str, *, input_refs: tuple[str, ...]) -> exp.Select:
    """Parse `query` in the DuckDB dialect and refuse anything outside the
    explicit node/function/table-reference allow-list.

    Returns the parsed `exp.Select` on success, purely so a caller that wants
    it (join-key analysis, table name extraction) does not have to re-parse.
    A successful return is a shape decision, never a semantic or safety
    guarantee about what the query means.
    """

    if len(input_refs) > MAX_INPUT_REFS:
        _reject(
            "sql_too_many_inputs",
            f"En fazla {MAX_INPUT_REFS} girdi ref'i kabul edilir, {len(input_refs)} verildi.",
        )
    ref_set = frozenset(input_refs)

    try:
        statements = sqlglot.parse(query, read="duckdb")
    except SqlglotParseError as exc:
        raise SqlPolicyError("sql_syntax_invalid", f"SQL ayrıştırılamadı: {exc}") from exc

    statements = [s for s in statements if s is not None]
    if len(statements) != 1:
        raise SqlPolicyError(
            "sql_multiple_statements",
            f"Tam olarak bir sorgu kabul edilir, {len(statements)} ifade bulundu.",
        )
    tree = statements[0]
    if not isinstance(tree, exp.Select):
        raise SqlPolicyError(
            "sql_statement_not_select",
            f"Yalnız SELECT (ve WITH ... SELECT) kabul edilir, {type(tree).__name__!r} bulundu.",
        )

    with_clause = tree.find(exp.With)
    if with_clause is not None and with_clause.args.get("recursive"):
        raise SqlPolicyError(
            "sql_recursive_cte_unsupported", "Recursive CTE (WITH RECURSIVE) kabul edilmiyor."
        )
    cte_names = frozenset(cte.alias for cte in tree.find_all(exp.CTE))
    ctes = {cte.alias: cte.this for cte in tree.find_all(exp.CTE)}

    for node in tree.walk():
        if isinstance(node, exp.Func):
            _check_function(node)
            continue
        if isinstance(node, exp.Join):
            _check_join(node, ctes)
            # exp.Join itself is not in _ALLOWED_NODE_TYPES (it carries
            # side/kind as string args the walk would otherwise flag as
            # unknown children) -- validated structurally above instead.
            continue
        if isinstance(node, exp.Table):
            _check_table_reference(node, input_refs=ref_set, cte_names=cte_names)
            continue
        if type(node) not in _ALLOWED_NODE_TYPES:
            raise SqlPolicyError(
                "sql_node_unsupported",
                f"Desteklenmeyen SQL öğesi: {type(node).__name__!r}.",
            )

    for window in tree.find_all(exp.Window):
        _check_offset_window(window)
    for select in tree.find_all(exp.Select):
        _check_output_provenance(select)
    _check_inputs_used(tree, input_refs=input_refs, cte_names=cte_names)
    return tree


# =============================================================================
# Execution: one fresh, locked-down, in-memory DuckDB connection per call
# =============================================================================


@dataclass(frozen=True)
class SqlExecutionResult:
    columns: tuple[str, ...]
    rows: tuple[dict[str, object], ...]
    row_count: int
    truncated: bool
    elapsed_ms: float


def _input_byte_size(tables: dict[str, pa.Table]) -> int:
    return sum(table.nbytes for table in tables.values())


def _new_connection(*, max_threads: int, max_memory: str) -> duckdb.DuckDBPyConnection:
    """A connection that cannot be reconfigured after this call returns.

    `lock_configuration` freezes every setting at creation, so a query that
    tried `SET threads=...`/`SET memory_limit=...` -- both refused by policy
    anyway, since `Set` is not an `exp.Select` -- would fail a second,
    independent way even if policy were somehow bypassed.
    """

    return duckdb.connect(
        ":memory:",
        config={
            "enable_external_access": False,
            "autoinstall_known_extensions": False,
            "autoload_known_extensions": False,
            "threads": max_threads,
            "memory_limit": max_memory,
            "lock_configuration": True,
        },
    )


def execute_sql(
    tables: dict[str, pa.Table],
    query: str,
    *,
    max_runtime_seconds: float = DEFAULT_MAX_RUNTIME_SECONDS,
    max_threads: int = DEFAULT_MAX_THREADS,
    max_memory: str = DEFAULT_MAX_MEMORY,
    max_input_bytes: int = DEFAULT_MAX_INPUT_BYTES,
    max_output_rows: int = DEFAULT_MAX_OUTPUT_ROWS,
    max_output_bytes: int = DEFAULT_MAX_OUTPUT_BYTES,
) -> SqlExecutionResult:
    """Validate `query` against policy, then run it over `tables` in a fresh
    in-memory DuckDB connection with hard resource limits.

    `tables` are registered under their given names directly from Arrow --
    the model's input never opens a file. The connection, and everything
    registered on it, is discarded when this call returns; nothing here is
    reused across calls or shared with another conversation.
    """

    validate_sql_policy(query, input_refs=tuple(tables))

    if _input_byte_size(tables) > max_input_bytes:
        raise SqlExecutionError(
            "sql_input_too_large",
            f"Girdi tablolarının toplam boyutu {max_input_bytes} bayt sınırını aşıyor.",
        )

    con = _new_connection(max_threads=max_threads, max_memory=max_memory)
    try:
        for name, table in tables.items():
            con.register(name, table)
        _check_offset_window_keys(con, sqlglot.parse_one(query, read="duckdb"), tables)

        t_start = time.perf_counter()
        timer = threading.Timer(max_runtime_seconds, con.interrupt)
        timer.start()
        try:
            cursor = con.execute(query)
        except duckdb.InterruptException as exc:
            raise SqlExecutionError(
                "timeout", f"Sorgu {max_runtime_seconds:.0f} saniye sınırını aştı."
            ) from exc
        except duckdb.Error as exc:
            raise SqlExecutionError("sql_execution_failed", f"Sorgu çalıştırılamadı: {exc}") from exc
        finally:
            timer.cancel()

        columns = tuple(cursor.description[i][0] for i in range(len(cursor.description or ())))
        rows: list[dict[str, object]] = []
        output_bytes = 0
        truncated = False
        timer = threading.Timer(max_runtime_seconds, con.interrupt)
        timer.start()
        try:
            reader = cursor.to_arrow_reader(batch_size=_FETCH_BATCH_ROWS)
            for batch in reader:
                output_bytes += batch.nbytes
                if output_bytes > max_output_bytes:
                    truncated = True
                    break
                batch_rows = batch.to_pylist()
                if len(rows) + len(batch_rows) > max_output_rows:
                    truncated = True
                    break
                rows.extend(batch_rows)
        except duckdb.InterruptException as exc:
            raise SqlExecutionError(
                "timeout", f"Sorgu {max_runtime_seconds:.0f} saniye sınırını aştı."
            ) from exc
        except duckdb.Error as exc:
            raise SqlExecutionError("sql_execution_failed", f"Sorgu sonucu okunamadı: {exc}") from exc
        finally:
            timer.cancel()

        elapsed_ms = (time.perf_counter() - t_start) * 1000.0
        if truncated:
            # Overflow is refused outright, never silently cut: a partial
            # result presented as complete is exactly the failure mode
            # `Goal_Uygulama_Plani.md` P02 item 7 rules out.
            raise SqlExecutionError(
                "sql_output_too_large",
                f"Sorgu sonucu {max_output_rows} satır / {max_output_bytes} bayt sınırını aşıyor; "
                "sonucu daraltan bir sorgu (LIMIT, ek filtre, agregasyon) deneyin.",
            )
        return SqlExecutionResult(
            columns=columns,
            rows=tuple(rows),
            row_count=len(rows),
            truncated=False,
            elapsed_ms=elapsed_ms,
        )
    finally:
        con.close()
