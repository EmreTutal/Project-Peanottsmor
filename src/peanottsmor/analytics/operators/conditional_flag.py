"""conditional_flag@1.0.0: evaluate a typed boolean predicate AST row-by-row on a table.

Produces a new boolean flag column without dropping or reordering rows.
Keyed strictly by a closed predicate AST (comparisons, boolean all/any, and not)
with an explicit null policy ('propagate', 'false', 'true').
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from decimal import Decimal, InvalidOperation
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from ...contracts import DerivedColumn, DerivedTable, Frequency, MeasureType, ScriptRef
from .base import (
    OperatorOutcome,
    append_derived_column,
    require_column,
    require_free_name,
)
from .measures import compare_columns, compare_literal

CONDITIONAL_FLAG_REF = ScriptRef(script_id="conditional_flag", version="1.0.0")
SCRIPT_REF = CONDITIONAL_FLAG_REF
PREDICATE_EVALUATION_ERROR = "predicate_evaluation_error"


class ColumnOperand(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    kind: Literal["column"] = "column"
    name: str = Field(min_length=1)


class LiteralOperand(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    kind: Literal["literal"] = "literal"
    value: int | float | str | bool


class ComparisonPredicate(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    kind: Literal["comparison"] = "comparison"
    op: Literal["lt", "lte", "gt", "gte", "eq", "ne"]
    left: ColumnOperand | LiteralOperand
    right: ColumnOperand | LiteralOperand


class BooleanPredicate(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    kind: Literal["all", "any"]
    items: tuple[Predicate, ...] = Field(min_length=1)


class NotPredicate(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    kind: Literal["not"] = "not"
    item: Predicate


Predicate = Annotated[
    ComparisonPredicate | BooleanPredicate | NotPredicate,
    Field(discriminator="kind"),
]


class ConditionalFlagParams(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    output_column: str = Field(min_length=1)
    predicate: Predicate
    null_policy: Literal["propagate", "false", "true"] = "propagate"


def extract_predicate_columns(predicate: Predicate) -> tuple[str, ...]:
    """Return all column names referenced across the predicate AST, in discovery order."""
    cols: list[str] = []

    def _walk(node: Predicate | ColumnOperand | LiteralOperand) -> None:
        if isinstance(node, ColumnOperand) or getattr(node, "kind", None) == "column":
            name = getattr(node, "name", None)
            if name and name not in cols:
                cols.append(name)
        elif isinstance(node, ComparisonPredicate) or getattr(node, "kind", None) == "comparison":
            _walk(node.left)
            _walk(node.right)
        elif isinstance(node, BooleanPredicate) or getattr(node, "kind", None) in ("all", "any"):
            for item in node.items:
                _walk(item)
        elif isinstance(node, NotPredicate) or getattr(node, "kind", None) == "not":
            _walk(node.item)

    _walk(predicate)
    return tuple(cols)


def iter_comparisons(predicate: Predicate) -> Iterator[ComparisonPredicate]:
    """Yield every comparison node in the predicate AST, in discovery order."""

    if isinstance(predicate, ComparisonPredicate):
        yield predicate
    elif isinstance(predicate, BooleanPredicate):
        for item in predicate.items:
            yield from iter_comparisons(item)
    elif isinstance(predicate, NotPredicate):
        yield from iter_comparisons(predicate.item)


def validate_predicate_measures(predicate: Predicate, table: DerivedTable) -> None:
    """Refuse a predicate that compares incommensurable quantities.

    Column vs column must share `measure_type` and `unit`; column vs literal
    must match the column's kind (a boolean literal for a FLAG column, a
    numeric literal otherwise). This runs before any row is evaluated, so a
    dimensionally meaningless predicate -- a rate compared to its own delta, a
    stock compared to a percentage change, a column compared to a stray string
    -- is refused rather than silently producing an all-false or all-null
    column that looks like a real (if boring) answer.

    Every referenced column is assumed present: the caller runs
    `require_column` over `extract_predicate_columns(predicate)` first.
    """

    for node in iter_comparisons(predicate):
        left_col = table.column(node.left.name) if node.left.kind == "column" else None
        right_col = table.column(node.right.name) if node.right.kind == "column" else None
        if left_col is not None and right_col is not None:
            compare_columns(left_col, right_col)
        elif left_col is not None:
            compare_literal(left_col, node.right.value)
        elif right_col is not None:
            compare_literal(right_col, node.left.value)


_OP_TR: dict[str, str] = {
    "lt": "<",
    "lte": "≤",
    "gt": ">",
    "gte": "≥",
    "eq": "=",
    "ne": "≠",
}


def _operand_tr(operand: ColumnOperand | LiteralOperand) -> str:
    if operand.kind == "column":
        return operand.name
    if isinstance(operand.value, bool):
        return "evet" if operand.value else "hayır"
    return str(operand.value)


def describe_predicate_tr(predicate: Predicate) -> str:
    """A deterministic Turkish rendering of the predicate AST.

    Built the same way `evaluate_predicate` reads it, so a reader -- and the
    answer composer -- sees exactly what condition was tested without
    re-deriving it from the raw AST. This is what would have made a predicate
    that compares a column to itself instead of to zero visible before
    publication, not just after independent verification confirmed it was
    faithfully (and uselessly) executed.
    """

    if isinstance(predicate, ComparisonPredicate):
        return (
            f"{_operand_tr(predicate.left)} {_OP_TR[predicate.op]} "
            f"{_operand_tr(predicate.right)}"
        )
    if isinstance(predicate, BooleanPredicate):
        joiner = " ve " if predicate.kind == "all" else " veya "
        parts = [describe_predicate_tr(item) for item in predicate.items]
        return parts[0] if len(parts) == 1 else joiner.join(f"({part})" for part in parts)
    return f"değil ({describe_predicate_tr(predicate.item)})"


def _to_comparable(val: Any) -> Any:
    if val is None or isinstance(val, bool):
        return val
    if isinstance(val, (int, float, Decimal)):
        return Decimal(str(val))
    if isinstance(val, str):
        try:
            return Decimal(val)
        except (InvalidOperation, ValueError):
            return val
    return val


def _resolve_operand(operand: ColumnOperand | LiteralOperand, row: dict[str, Any]) -> Any:
    if operand.kind == "literal":
        return operand.value
    raw = row.get(operand.name)
    if raw == "":
        return None
    return raw


def evaluate_predicate(
    predicate: Predicate,
    row: dict[str, Any],
    null_policy: Literal["propagate", "false", "true"] = "propagate",
) -> bool | None:
    """Evaluate predicate AST on one row using the declared null policy."""
    if predicate.kind == "comparison":
        raw_left = _resolve_operand(predicate.left, row)
        raw_right = _resolve_operand(predicate.right, row)

        if raw_left is None or raw_right is None:
            if null_policy == "propagate":
                return None
            return True if null_policy == "true" else False

        val_l = _to_comparable(raw_left)
        val_r = _to_comparable(raw_right)

        # Cross-type safety check
        if isinstance(val_l, Decimal) and not isinstance(val_r, Decimal):
            if null_policy == "propagate":
                return None
            return True if null_policy == "true" else False
        if not isinstance(val_l, Decimal) and isinstance(val_r, Decimal):
            if null_policy == "propagate":
                return None
            return True if null_policy == "true" else False

        op = predicate.op
        if op == "lt":
            return bool(val_l < val_r)
        if op == "lte":
            return bool(val_l <= val_r)
        if op == "gt":
            return bool(val_l > val_r)
        if op == "gte":
            return bool(val_l >= val_r)
        if op == "eq":
            return bool(val_l == val_r)
        if op == "ne":
            return bool(val_l != val_r)
        return False

    if predicate.kind == "all":
        has_none = False
        for item in predicate.items:
            res = evaluate_predicate(item, row, null_policy)
            if res is False:
                return False
            if res is None:
                has_none = True
        if has_none:
            if null_policy == "propagate":
                return None
            return True if null_policy == "true" else False
        return True

    if predicate.kind == "any":
        has_none = False
        for item in predicate.items:
            res = evaluate_predicate(item, row, null_policy)
            if res is True:
                return True
            if res is None:
                has_none = True
        if has_none:
            if null_policy == "propagate":
                return None
            return True if null_policy == "true" else False
        return False

    if predicate.kind == "not":
        res = evaluate_predicate(predicate.item, row, null_policy)
        if res is None:
            if null_policy == "propagate":
                return None
            return True if null_policy == "true" else False
        return not res

    return None


def apply_conditional_flag(params: ConditionalFlagParams, table: DerivedTable) -> OperatorOutcome:
    """Compute the boolean flag column from the predicate and append it to table."""
    require_free_name(table, params.output_column)

    inputs = extract_predicate_columns(params.predicate)
    for col_name in inputs:
        require_column(table, col_name)
    validate_predicate_measures(params.predicate, table)

    values: list[bool | None] = []
    for row in table.rows:
        val = evaluate_predicate(params.predicate, row, params.null_policy)
        values.append(val)

    # Serialize predicate as canonical JSON
    pred_dict = params.predicate.model_dump(mode="json")
    pred_json = json.dumps(pred_dict, sort_keys=True, ensure_ascii=False)

    frequency = (
        table.source_columns[0].frequency
        if table.source_columns
        else Frequency.MONTHLY
    )
    column = DerivedColumn(
        name=params.output_column,
        producer=CONDITIONAL_FLAG_REF,
        inputs=inputs if inputs else (table.period_column,),
        params={
            "predicate_json": pred_json,
            "null_policy": params.null_policy,
        },
        unit="boolean",
        measure_type=MeasureType.FLAG,
        frequency=frequency,
    )

    arguments = {
        "output_column": params.output_column,
        "predicate_json": pred_json,
        "null_policy": params.null_policy,
    }

    produced = append_derived_column(
        table,
        column=column,
        values=values,
        producer=CONDITIONAL_FLAG_REF,
        arguments=arguments,
    )

    null_count = sum(1 for v in values if v is None)
    warnings: list[str] = []
    if null_count > 0 and params.null_policy == "propagate":
        warnings.append(
            f"{params.output_column} sütununda {null_count} satır eksik veri nedeniyle boş (null) bırakıldı."
        )

    return OperatorOutcome(table=produced, warnings_tr=tuple(warnings))
