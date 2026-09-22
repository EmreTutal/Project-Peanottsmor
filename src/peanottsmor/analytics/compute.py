"""Implementation behind the agent's ``compute`` tool.

The model names the operation and the
columns, a registered operator does the arithmetic, and the result is the active
table with exactly one more column.

Three decisions shape it, and each one is a place where the easy version would
have been wrong.

* **The operation is closed.** It is a ``Literal`` validated at the public tool
  boundary, so the model cannot invent executable code or an operator name.
* **Provenance is the parent version, not an invented dataset.** Q02 re-reads
  its window through the lakehouse because an active table's columns have no
  `TableColumn` behind them. That works only for catalog columns; a confirmed
  external series or a column a previous turn derived has no lakehouse file to
  re-read. So an input column is lifted with the parent artifact version as its
  dataset and the parent table's hash as its snapshot -- the bytes the numbers
  actually came from -- and its meaning comes from the same semantics chain the
  analytics tools read. Evidence still binds to real series through `lineage`.
* **The new column's meaning travels with the table.** It is written into
  `runtime_column_semantics` with its `inputs`, so the next turn can analyse it
  with `transform=auto` or feed it to another operator, and `lineage` can reach
  both series behind a ratio.
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from ..contracts import (
    DerivedTable,
    ExecutionStatus,
    Frequency,
    MeasureType,
    AnalysisPayload,
    ScriptRef,
    ScriptResult,
    TableColumn,
)
from .column_semantics import ColumnSemantics, ColumnSemanticsError, lineage
from .operators import (
    CONDITIONAL_FLAG_REF,
    DEFLATE_REF,
    DELTA_REF,
    MEASURE_TYPE_UNSUPPORTED,
    PCT_CHANGE_REF,
    RATIO_REF,
    REBASE_INDEX_REF,
    ConditionalFlagParams,
    DeflateParams,
    DeltaParams,
    OperatorOutcome,
    PctChangeParams,
    Predicate,
    RatioParams,
    RebaseIndexParams,
    apply_conditional_flag,
    apply_deflate,
    apply_delta,
    apply_pct_change,
    apply_ratio,
    apply_rebase_index,
    describe_predicate_tr,
    extract_predicate_columns,
    iter_comparisons,
)
from .runtime import AnalysisContext as ExecutionContext
from .runtime import AnalysisError as ScriptExecutionError
from ._series import (
    active_dataset_sha256,
    inherited_runtime_evidence,
    resolve_semantics,
    runtime_semantics,
    table_sha256,
)
from ._operators import step

SCRIPT_REF = ScriptRef(script_id="apply_operator_to_active_table", version="1.0.0")
EVIDENCE_ID = "operator-continuation-v1"
REQUIREMENT_ID = "R_operator_continuation_column"
PLAN_VERIFIER_IDS = (
    "continuation.parent_preserved",
    "continuation.inputs_match_parent",
    "operator.ratio_recomputed",
    "operator.pct_change_recomputed",
    "operator.delta_recomputed",
    "operator.rebase_index_recomputed",
    "operator.deflate_recomputed",
    "operator.conditional_flag_recomputed",
    "continuation.matches_operator",
    "common.evidence_binding",
    "common.series_binding",
)

Operation = Literal["ratio", "pct_change", "delta", "rebase_index", "deflate", "conditional_flag"]

#: The flat request model below is deliberately easier for a small planner to
#: fill than a six-branch discriminated union. The trade-off is that its JSON
#: schema contains every operator's fields at once. Keep the per-operation
#: contract as data so the validator and the model-facing catalogue can share
#: one source of truth instead of teaching the planner a second, drifting
#: version of the rules.
OPERATION_REQUIRED_FIELDS: dict[str, tuple[str, ...]] = {
    "ratio": ("column", "other_column"),
    "pct_change": ("column",),
    "delta": ("column",),
    "rebase_index": ("column",),
    "deflate": ("column", "other_column"),
    "conditional_flag": ("output_column", "predicate"),
}
OPERATION_OPTIONAL_FIELDS: dict[str, tuple[str, ...]] = {
    "ratio": (),
    "pct_change": (),
    "delta": (),
    "rebase_index": ("base_period",),
    "deflate": ("base_period",),
    "conditional_flag": ("null_policy",),
}
_OPERATION_FIELDS = (
    "column",
    "other_column",
    "base_period",
    "output_column",
    "predicate",
    "null_policy",
)

OPERATOR_REFS: dict[str, ScriptRef] = {
    "ratio": RATIO_REF,
    "pct_change": PCT_CHANGE_REF,
    "delta": DELTA_REF,
    "rebase_index": REBASE_INDEX_REF,
    "deflate": DEFLATE_REF,
    "conditional_flag": CONDITIONAL_FLAG_REF,
}

#: Operations that need a base period.
_BASED = frozenset({"rebase_index", "deflate"})

_MONTH = r"^\d{4}-(0[1-9]|1[0-2])$"

#: Semantics kinds (the analytics vocabulary) that are also operator measures.
_MEASURE_FOR_KIND: dict[str, MeasureType] = {
    "stock": MeasureType.STOCK,
    "flow": MeasureType.FLOW,
    "rate": MeasureType.RATE,
    "price": MeasureType.PRICE,
    "index": MeasureType.INDEX,
    "ratio": MeasureType.RATIO,
    "flag": MeasureType.FLAG,
}

#: Units a `change` column is a proportion in. Its difference is then in
#: percentage points, which `measures.delta_output` decides from RATIO.
_PROPORTION_UNITS = frozenset({"percent", "percentage_point", "yüzde", "yüzde puan"})

UNKNOWN_SEMANTICS = "column_semantics_unknown"
NOT_MONTHLY = "data_precondition_failed"


class ApplyOperatorParams(BaseModel):
    """Flat on purpose: a small model fills named optional fields more reliably
    than it picks a branch of a union."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    operation: Operation = Field(
        description=(
            "ratio: column / other_column * 100; pct_change: aylık yüzde değişim; "
            "delta: aylık fark; rebase_index: base_period = 100; deflate: "
            "other_column fiyat endeksiyle base_period fiyatlarına çevirme; "
            "conditional_flag: predicate AST ile koşullu işaret"
        )
    )
    column: str | None = Field(
        default=None,
        min_length=1,
        description="Aktif tablodaki ana sütunun adı (oranda pay, deflate'te nominal seri).",
    )
    other_column: str | None = Field(
        default=None,
        min_length=1,
        description="Yalnız ratio (payda) ve deflate (fiyat endeksi) için; diğerlerinde boş.",
    )
    base_period: str | None = Field(
        default=None,
        pattern=_MONTH,
        description=(
            "Yalnız rebase_index ve deflate için, kullanıcı bir baz ay söylediyse (YYYY-MM)."
        ),
    )
    output_column: str | None = Field(
        default=None,
        min_length=1,
        description="Yalnız conditional_flag için üretilecek boolean sütunun adı.",
    )
    predicate: Predicate | None = Field(
        default=None,
        description="Yalnız conditional_flag için koşul ağacı (AST).",
    )
    null_policy: Literal["propagate", "false", "true"] | None = Field(
        default=None,
        description=(
            "Yalnız conditional_flag için eksik değer politikası; verilmezse "
            "propagate kullanılır. Diğer operasyonlarda gönderilmez."
        ),
    )

    @model_validator(mode="after")
    def _arguments_fit_the_operation(self) -> "ApplyOperatorParams":
        required = OPERATION_REQUIRED_FIELDS[self.operation]
        missing = [name for name in required if getattr(self, name) is None]
        if missing:
            raise ValueError(f"{self.operation} requires {', '.join(missing)}")

        allowed = set(required) | set(OPERATION_OPTIONAL_FIELDS[self.operation])
        unexpected = [
            name
            for name in _OPERATION_FIELDS
            if name not in allowed and getattr(self, name) is not None
        ]
        if unexpected:
            raise ValueError(f"{self.operation} takes no {', '.join(unexpected)}")

        if self.other_column is not None and self.other_column == self.column:
            raise ValueError("column and other_column must differ")
        return self


def row_period(row: dict[str, object]) -> str:
    """`YYYY-MM` of a row, whichever month column its producer wrote."""

    for name in ("month_start", "period"):
        raw = row.get(name)
        if isinstance(raw, str) and len(raw) >= 7:
            return raw[:7]
    raise ScriptExecutionError(
        NOT_MONTHLY, "Aktif tablonun satırlarında ay sütunu (month_start/period) yok"
    )


def _next_month(month: str) -> str:
    year, index = (int(part) for part in month.split("-"))
    return f"{year + index // 12:04d}-{index % 12 + 1:02d}"


def require_monthly(periods: list[str]) -> None:
    """Consecutive, unique months. A period-to-period operator across a gap
    would publish a two-month change labelled as a one-month change."""

    if len(set(periods)) != len(periods):
        raise ScriptExecutionError(NOT_MONTHLY, "Aktif tabloda tekrar eden ay var")
    for previous, current in zip(periods, periods[1:]):
        if current != _next_month(previous):
            raise ScriptExecutionError(
                NOT_MONTHLY,
                f"Aktif tablo ardışık aylık değil: {previous} ardından {current}",
            )


def lift_measure(semantics: ColumnSemantics) -> MeasureType:
    """The operator measure a semantics kind means.

    `change` is the one kind that is not a measure: a delta or growth column.
    A change in a proportion is treated as RATIO, so its own difference is
    reported in percentage points; anything else as FLOW, a change during the
    period.
    """

    kind = semantics.stock_or_flow
    if kind in _MEASURE_FOR_KIND:
        return _MEASURE_FOR_KIND[kind]
    if kind == "change":
        return MeasureType.RATIO if semantics.unit in _PROPORTION_UNITS else MeasureType.FLOW
    raise ScriptExecutionError(
        UNKNOWN_SEMANTICS,
        f"{semantics.column!r} sütununun ölçü türü ({kind!r}) bir operatöre verilemez",
    )


def output_kind(operation: str, inputs: tuple[ColumnSemantics, ...]) -> str:
    """The analytics kind of the produced column, for the next turn's `auto`."""

    if operation == "conditional_flag":
        return "flag"
    if operation in {"delta", "pct_change"}:
        return "change"
    if operation == "ratio":
        return "ratio"
    if operation == "rebase_index":
        return "index"
    return inputs[0].stock_or_flow


def _lifted_value(raw: object) -> str | None:
    if raw is None or raw == "":
        return None
    text = str(raw)
    try:
        Decimal(text)
    except (InvalidOperation, ValueError) as exc:
        raise ScriptExecutionError(
            "data_precondition_failed", f"Sayıya çevrilemeyen hücre: {raw!r}"
        ) from exc
    return text


def _semantics(
    column: str, context: ExecutionContext, runtime: dict[str, object]
) -> ColumnSemantics:
    rows = context.active_rows or ()
    if rows and column not in rows[0]:
        available = ", ".join(rows[0])
        raise ScriptExecutionError(
            "column_not_found", f"{column!r} aktif tabloda yok; mevcut: {available}"
        )
    try:
        semantics = resolve_semantics(column, context.repo_root, runtime)
    except ColumnSemanticsError as exc:
        raise ScriptExecutionError(UNKNOWN_SEMANTICS, str(exc)) from exc
    if semantics is None:
        raise ScriptExecutionError(
            UNKNOWN_SEMANTICS,
            f"{column!r} sütununun birimi ve ölçü türü kayıtlı değil; işlem uygulanamaz",
        )
    if semantics.status != "ready":
        raise ScriptExecutionError(
            "series_not_ready",
            f"{column!r} {semantics.status!r} durumunda; yalnız hazır seriler işlenir",
        )
    return semantics


def lineage_series(
    columns: tuple[str, ...], context: ExecutionContext, runtime: dict[str, object]
) -> tuple[ColumnSemantics, ...]:
    """Every registered or confirmed series behind the input columns, once each."""

    found = tuple(
        dict.fromkeys(
            item
            for column in columns
            for item in lineage(column, repo_root=context.repo_root, runtime=runtime)
        )
    )
    if not found:
        raise ScriptExecutionError(
            UNKNOWN_SEMANTICS, "Girdi sütunları kayıtlı bir seriye bağlanamadı"
        )
    return found


def lift_active_columns(
    context: ExecutionContext,
    columns: tuple[str, ...],
    runtime: dict[str, object],
) -> tuple[DerivedTable, tuple[ColumnSemantics, ...]]:
    """The named active columns as an operator table, provenance kept honest."""

    if context.active_artifact is None or not context.active_rows:
        raise ScriptExecutionError("missing_context", "İşlem için aktif tablo gerekiyor")
    rows = context.active_rows
    periods = [row_period(row) for row in rows]
    require_monthly(periods)

    ref = context.active_artifact
    dataset_id = f"artifact:{ref.artifact_id}@v{ref.version}"
    parent_sha = table_sha256(rows)
    semantics = tuple(_semantics(column, context, runtime) for column in columns)
    source_columns = tuple(
        TableColumn(
            name=column,
            series_id=f"{dataset_id}#{column}",
            source_column=column,
            dataset_id=dataset_id,
            snapshot_id=parent_sha,
            unit=item.unit or "unitless",
            measure_type=lift_measure(item),
            frequency=Frequency.MONTHLY,
            aggregation_rule=item.aggregation_rule or "as_published",
        )
        for column, item in zip(columns, semantics, strict=True)
    )
    lifted_rows = tuple(
        {"period": period, **{column: _lifted_value(row.get(column)) for column in columns}}
        for period, row in zip(periods, rows, strict=True)
    )
    series = lineage_series(columns, context, runtime)
    parent_snapshots = (context.active_evidence or {}).get("snapshot_ids")
    snapshot_ids = (
        tuple(str(item) for item in parent_snapshots)
        if isinstance(parent_snapshots, (list, tuple)) and parent_snapshots
        else (parent_sha,)
    )
    table = DerivedTable(
        periods=tuple(periods),
        source_columns=source_columns,
        rows=lifted_rows,
        snapshot_ids=snapshot_ids,
        series_ids=tuple(item.series_id for item in series),
    )
    return table, semantics


def _direct_inputs(column: str, runtime: dict[str, object]) -> tuple[str, ...]:
    """The columns `column` was itself computed from, per this run's own record."""

    raw = runtime.get(column)
    if not isinstance(raw, dict):
        return ()
    inputs = raw.get("inputs")
    if not isinstance(inputs, (list, tuple)):
        return ()
    return tuple(str(item) for item in inputs)


def reject_self_referential_comparisons(
    predicate: Predicate, runtime: dict[str, object]
) -> None:
    """Refuse comparing a column to something it was itself derived from.

    `evds_housing_loan_rate_delta` is computed from `evds_housing_loan_rate`;
    comparing the two is never a meaningful predicate. `measures.compare_columns`
    cannot see this on its own -- both sides can share a `measure_type` and
    `unit` by construction (a `delta` of a rate is percentage points, not the
    rate's own unit, so that particular pair is already caught there, but a
    ratio compared to one of its own two source columns would not be) -- so
    this checks the run's own lineage record instead: a column may not be
    compared to a column its `runtime_column_semantics` names as an input, in
    either direction.
    """

    for node in iter_comparisons(predicate):
        if node.left.kind != "column" or node.right.kind != "column":
            continue
        left, right = node.left.name, node.right.name
        if right in _direct_inputs(left, runtime) or left in _direct_inputs(right, runtime):
            raise ScriptExecutionError(
                MEASURE_TYPE_UNSUPPORTED,
                f"{left!r} sütunu {right!r} sütununun türevi (ya da tam tersi); "
                "bir sütun kendi kaynağıyla veya kendi türeviyle karşılaştırılamaz",
            )


def _run_operator(
    params: ApplyOperatorParams, table: DerivedTable, base_period: str | None
) -> tuple[DerivedTable, list[str]]:
    warnings: list[str] = []

    def outcome() -> OperatorOutcome:
        if params.operation == "ratio":
            return apply_ratio(
                RatioParams(numerator=params.column, denominator=str(params.other_column)),
                table,
            )
        if params.operation == "pct_change":
            return apply_pct_change(PctChangeParams(column=params.column), table)
        if params.operation == "delta":
            return apply_delta(DeltaParams(column=params.column), table)
        if params.operation == "rebase_index":
            return apply_rebase_index(
                RebaseIndexParams(column=params.column, base_period=str(base_period)),
                table,
            )
        if params.operation == "conditional_flag":
            assert params.output_column is not None and params.predicate is not None
            return apply_conditional_flag(
                ConditionalFlagParams(
                    output_column=params.output_column,
                    predicate=params.predicate,
                    null_policy=params.null_policy or "propagate",
                ),
                table,
            )
        return apply_deflate(
            DeflateParams(
                column=str(params.column),
                price_column=str(params.other_column),
                base_period=str(base_period),
            ),
            table,
        )

    return step(outcome, warnings), warnings


def default_base(operation: str, periods: tuple[str, ...]) -> str:
    """Rebasing defaults to the first month, deflation to the last -- the two
    readings a question that names no base most often means. Both are surfaced."""

    return periods[0] if operation == "rebase_index" else periods[-1]


def base_defaulted_warning(base_period: str) -> str:
    return (
        f"Soruda baz ay belirtilmediği için {base_period} baz alındı. "
        "Başka bir ay istiyorsanız ayı açıkça belirtin."
    )


def apply_operator_to_active_table(
    params: BaseModel, context: ExecutionContext
) -> AnalysisPayload:
    if not isinstance(params, ApplyOperatorParams):
        raise TypeError("ApplyOperatorParams is required")
    if context.active_artifact is None or context.active_rows is None:
        raise ScriptExecutionError("missing_context", "İşlem için aktif tablo gerekiyor")
    if not context.active_rows:
        raise ScriptExecutionError("missing_context", "Aktif tablo boş")

    runtime = runtime_semantics(context)
    if params.operation == "conditional_flag":
        assert params.predicate is not None
        inputs = extract_predicate_columns(params.predicate)
        reject_self_referential_comparisons(params.predicate, runtime)
    else:
        assert params.column is not None
        inputs = (params.column,) + (
            (params.other_column,) if params.other_column is not None else ()
        )
    table, semantics = lift_active_columns(context, inputs, runtime)

    base_period = params.base_period
    base_defaulted = params.operation in _BASED and base_period is None
    if base_defaulted:
        base_period = default_base(params.operation, table.periods)

    produced, operator_warnings = _run_operator(params, table, base_period)
    new_column = produced.derived_columns[-1]
    if new_column.name in context.active_rows[0]:
        raise ScriptExecutionError(
            "column_already_exists",
            f"{new_column.name!r} sütunu aktif tabloda zaten var; üzerine yazılmaz",
        )

    by_period = {str(row["period"]): row[new_column.name] for row in produced.rows}
    output: list[dict[str, object]] = []
    for row in context.active_rows:
        enriched: dict[str, object] = dict(row)
        enriched[new_column.name] = by_period[row_period(row)]
        output.append(enriched)
    empty = sum(1 for row in output if row[new_column.name] is None)

    series = lineage_series(inputs, context, runtime)
    sources = list(
        dict.fromkeys(
            item.source_url for item in series if item.source_url.startswith("https://")
        )
    )
    anchor = next((item for item in series if item.source_url.startswith("https://")), None)
    if anchor is None:
        raise ScriptExecutionError(
            UNKNOWN_SEMANTICS, "Girdi serilerinin yayımlanmış bir kaynağı yok"
        )
    operator_ref = OPERATOR_REFS[params.operation]
    operator_label = f"{operator_ref.script_id}@{operator_ref.version}"
    inherited = inherited_runtime_evidence(context)
    carried = dict(inherited.get("runtime_column_semantics") or {})
    carried[new_column.name] = {
        "series_id": anchor.series_id,
        "stock_or_flow": output_kind(params.operation, semantics),
        "unit": new_column.unit,
        "status": "ready",
        "source_url": anchor.source_url,
        "aggregation_rule": f"derived:{operator_label}",
        "inputs": list(inputs),
        "operator": operator_label,
    }

    periods = [row_period(row) for row in output]
    warnings_tr: list[str] = []
    if base_defaulted and base_period is not None:
        warnings_tr.append(base_defaulted_warning(base_period))
    # The operator's own warning is specific (which months a zero base or a
    # missing input left empty); a generic "N hücre boş" replacement threw that
    # detail away, so it is kept as the operator produced it.
    warnings_tr.extend(operator_warnings)

    summary: dict[str, object] = {
        "operation": params.operation,
        "operator": operator_label,
        "new_column": new_column.name,
        "unit": new_column.unit,
        "measure_type": new_column.measure_type.value,
        "row_count": len(output),
        "start_month": periods[0],
        "end_month": periods[-1],
        "empty_cell_count": empty,
        "base_period_defaulted": base_defaulted,
    }
    if params.column is not None:
        summary["column"] = params.column
    if params.other_column is not None:
        summary["other_column"] = params.other_column
    if base_period is not None:
        summary["base_period"] = base_period
    if params.operation == "conditional_flag":
        summary["null_policy"] = params.null_policy or "propagate"
        summary["output_column"] = params.output_column
        summary["input_columns"] = list(inputs)
        summary["predicate_tr"] = describe_predicate_tr(params.predicate)
        matching_periods = [
            row_period(row)
            for row in output
            if row.get(new_column.name) is True
        ]
        summary["matching_period_count"] = len(matching_periods)
        summary["matching_periods"] = matching_periods

    evidence: dict[str, object] = {
        **inherited,
        "evidence_id": EVIDENCE_ID,
        "dataset_sha256": active_dataset_sha256(context),
        "series_ids": [item.series_id for item in series],
        "snapshot_ids": list(produced.snapshot_ids),
        "operator": operator_label,
        "operation": params.operation,
        "operator_column": new_column.name,
        "input_columns": list(inputs),
        "base_period": base_period,
        "base_period_defaulted": base_defaulted,
        "parent": context.active_artifact.model_dump(mode="json"),
        "parent_table_sha256": table_sha256(context.active_rows),
        "runtime_column_semantics": carried,
    }
    if params.operation == "conditional_flag":
        evidence["null_policy"] = params.null_policy or "propagate"
        evidence["output_column"] = params.output_column
        if params.predicate is not None:
            evidence["predicate"] = params.predicate.model_dump(mode="json")
    return AnalysisPayload(
        result=ScriptResult(
            status=ExecutionStatus.OK,
            script_ref=SCRIPT_REF,
            summary=summary,
            warnings_tr=warnings_tr,
            evidence_ids=[EVIDENCE_ID],
            sources=sources,
        ),
        answer_tr=f"{new_column.name} sütunu aktif tabloya eklendi.",
        table_rows=output,
        derived_table=produced,
        evidence=evidence,
    )


def claim_verifiers(payload: AnalysisPayload) -> frozenset[str]:
    operation = str(payload.result.summary.get("operation", ""))
    return frozenset(
        {
            "continuation.parent_preserved",
            "continuation.inputs_match_parent",
            "continuation.matches_operator",
            f"operator.{operation}_recomputed",
            "common.evidence_binding",
            "common.series_binding",
        }
    )
