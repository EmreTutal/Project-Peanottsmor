"""A readable Turkish sentence for a `sql` result: names, numbers, units.

The raw form ("period=2025-12, max_delta=36087.0") was faithful but hard to
read next to the question. This keeps the same facts and adds what the
catalog already knows: a source column's Turkish name and unit, Turkish
number formatting, and the unit of a computed column when it can be derived
from the expression (a difference or extreme of one TRY-million column is
TRY million; anything divided is a ratio, shown as % when multiplied by
100). When the unit cannot be derived, none is shown -- never guessed.
"""

from __future__ import annotations

import re
from collections.abc import Iterable

import sqlglot
from sqlglot import exp

#: Catalog units to the short form a reader expects after a number.
UNIT_TR: dict[str, str] = {
    "TRY_million": "mn TL",
    "TRY_billion": "mlr TL",
    "TRY_thousand": "bin TL",
    "TRY": "TL",
    "USD_million": "mn USD",
    "USD": "USD",
    "percent": "%",
    "index": "endeks",
    "count": "adet",
    "kg": "kg",
    "persons": "kişi",
}
_PERIOD_NAMES = frozenset({"period", "month_start", "donem", "dönem", "ay", "tarih", "date", "week"})
_PERIOD_VALUE = re.compile(r"^\d{4}(-\d{2}){0,2}$")
_RATIO_NAME = re.compile(r"oran|pct|percent|yuzde|yüzde|share|pay|ratio", re.IGNORECASE)
MAX_SQL_ANSWER_ROWS = 24


def catalog_columns(catalog: Iterable[object] | None) -> dict[str, tuple[str, str]]:
    """`{column_name: (name_tr, unit)}` for every catalog series, keyed the
    way the lakehouse names its columns (dots become underscores)."""

    out: dict[str, tuple[str, str]] = {}
    for meta in catalog or ():
        series_id = getattr(meta, "series_id", None)
        if not series_id:
            continue
        out[str(series_id).replace(".", "_")] = (
            str(getattr(meta, "name_tr", "") or ""),
            str(getattr(meta, "unit", "") or ""),
        )
    return out


def format_number_tr(value: object) -> str:
    """36087.0 -> 36.087 ; 48.77 -> 48,77 ; 512258.715 -> 512.258,715."""

    if value is None:
        return "boş"
    if isinstance(value, bool):
        return str(value)
    try:
        number = float(value)
    except (TypeError, ValueError):
        return str(value)
    if number != number:  # NaN
        return str(value)
    if number.is_integer() and abs(number) < 1e15:
        return f"{int(number):,}".replace(",", ".")
    # Two decimals, like the executor's own `_value_tr`: one format in the product.
    text = f"{number:,.2f}".replace(",", "\x00").replace(".", ",").replace("\x00", ".")
    return text[:-3] if text.endswith(",00") else text


def _is_period_column(name: str, sample: object) -> bool:
    """Only the table's own period key is written bare; an alias such as
    `max_period` keeps its label, as the executor's renderer writes it."""

    return name.lower() in _PERIOD_NAMES


def column_units(query: str, columns: Iterable[str], known: dict[str, tuple[str, str]]) -> dict[str, str]:
    """Unit per result column, derived from the query's own expressions."""

    try:
        tree = sqlglot.parse_one(query, read="duckdb")
    except Exception:  # noqa: BLE001 - rendering must never fail a verified result
        return {}
    aliases: dict[str, exp.Expression] = {}
    for alias in tree.find_all(exp.Alias):
        if alias.alias:
            aliases.setdefault(alias.alias, alias.this)

    def resolve(expression: exp.Expression, depth: int = 0) -> tuple[set[str], bool, bool]:
        """(source columns, divides, multiplies by 100) reached through aliases."""

        sources: set[str] = set()
        divides = expression.find(exp.Div) is not None
        times100 = any(
            isinstance(node, exp.Mul)
            and any(isinstance(side, exp.Literal) and side.this in ("100", "100.0") for side in (node.this, node.expression))
            for node in expression.find_all(exp.Mul)
        )
        for column in expression.find_all(exp.Column):
            name = column.name
            if name in known:
                sources.add(name)
            elif name in aliases and depth < 4:
                inner, inner_div, inner_100 = resolve(aliases[name], depth + 1)
                sources |= inner
                divides = divides or inner_div
                times100 = times100 or inner_100
        return sources, divides, times100

    units: dict[str, str] = {}
    for name in columns:
        expression = aliases.get(name)
        if expression is None:
            if name in known:
                units[name] = UNIT_TR.get(known[name][1], known[name][1])
            continue
        sources, divides, times100 = resolve(expression)
        if divides or _RATIO_NAME.search(name):
            units[name] = "%" if (times100 or _RATIO_NAME.search(name)) else ""
            continue
        found = {known[s][1] for s in sources if known[s][1]}
        if len(found) == 1:
            unit = found.pop()
            units[name] = UNIT_TR.get(unit, unit)
    return units


def render_sql_answer_tr(execution, *, query: str, catalog: Iterable[object] | None) -> str:
    """The verified sentence for a sql result, in the reader's own terms."""

    if execution.row_count == 0:
        return "Sorgu hiç satır döndürmedi."
    known = catalog_columns(catalog)
    units = column_units(query, execution.columns, known)
    first = execution.rows[0]

    def render(row: dict[str, object]) -> str:
        parts: list[str] = []
        for column in execution.columns:
            value = row.get(column)
            if _is_period_column(column, first.get(column)):
                parts.append(str(value))
                continue
            label = known[column][0] if column in known and known[column][0] else column.replace("_", " ")
            unit = units.get(column, "")
            number = format_number_tr(value)
            parts.append(f"{label} {number}{(' ' + unit) if unit and unit != '%' else unit}".rstrip())
        return "; ".join(parts)

    if execution.row_count == 1:
        return f"Sorgu sonucu: {render(first)}."
    shown = execution.rows[:MAX_SQL_ANSWER_ROWS]
    lines = [f"Sorgu {execution.row_count} satır döndürdü:"]
    lines.extend(f"- {render(row)}" for row in shown)
    if execution.row_count > len(shown):
        lines.append(f"(ilk {len(shown)} satır gösterildi)")
    return "\n".join(lines)
