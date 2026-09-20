"""Recompute every derived column, without calling the code that derived it.

Section 5d refused a query language on one argument: an expression invented at
run time has no reference oracle, so `verify_rate_counters` could not exist for
it. The counter-offer was named operators -- and that offer is only worth
anything if somebody actually redoes the arithmetic. This module is that
somebody.

So it imports nothing from `analytics/operators/`. The formulas are written out
here, from the record the column carries about itself: `producer` says which
rule, `inputs` says over which column, `params` says with which argument. If the
operator's implementation drifts, these disagree; if this file imported the
operator's helpers, they would drift together and agree the whole way down.

The rounding is written out for the same reason. `delta` publishes to two
decimals and the relative operators to four; stating those here rather than
importing `PLACES` means a change to an operator's rounding shows up as a failed
check rather than as a silently matching one.

`NOT_APPLICABLE` is the verdict when the table carries no column from that
operator -- the request genuinely has no such property. It is never the verdict
for a column this file could not read.
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation

from ..contracts import DerivedColumn, DerivedTable
from ..contracts.orchestration import VerificationCheck
from .base import VerificationInput, failed, not_applicable, not_testable, passed

DELTA_ID = "operator.delta_recomputed"
PCT_CHANGE_ID = "operator.pct_change_recomputed"
REBASE_INDEX_ID = "operator.rebase_index_recomputed"
RATIO_ID = "operator.ratio_recomputed"
DEFLATE_ID = "operator.deflate_recomputed"
CONDITIONAL_FLAG_ID = "operator.conditional_flag_recomputed"
FILTER_MONTHS_ID = "operator.filter_months_applied"
LINEAGE_ID = "operator.lineage_intact"

MISMATCH_CODE = "operator_value_mismatch"
LINEAGE_CODE = "operator_lineage_broken"
UNREADABLE_CODE = "operator_table_unreadable"
FILTER_CODE = "operator_filter_mismatch"

#: Published rounding, restated rather than imported. See the module docstring.
DELTA_PLACES = "0.01"
RELATIVE_PLACES = "0.0001"

_HUNDRED = Decimal("100")

NO_TABLE = "Operatör soy zinciri taşımayan bir sonuç"


def _columns_from(table: DerivedTable, script_id: str) -> tuple[DerivedColumn, ...]:
    return tuple(
        column
        for column in table.derived_columns
        if column.producer.script_id == script_id
    )


def _cell(row: dict[str, object], name: str) -> Decimal | None:
    raw = row.get(name)
    if raw is None or raw == "":
        return None
    try:
        return Decimal(str(raw))
    except (InvalidOperation, ValueError):
        raise ValueError(f"{name}: {raw!r}") from None


def _quantized(value: Decimal, places: str) -> Decimal:
    return value.quantize(Decimal(places))


def _period_to_period(
    table: DerivedTable,
    column: DerivedColumn,
    places: str,
    formula,
) -> tuple[int, str | None]:
    """Walk the rows once, comparing each published cell to a fresh computation.

    Returns how many cells were checked and the first disagreement, so a failure
    names the month rather than only the count. `formula` receives the previous
    and current input values and returns the expected cell, or `None` for a cell
    that has no defined value.
    """

    source = column.inputs[0]
    checked = 0
    previous: Decimal | None = None
    for row in table.rows:
        current = _cell(row, source)
        published = _cell(row, column.name)
        expected = (
            None if previous is None or current is None else formula(previous, current)
        )
        previous = current
        checked += 1
        if expected is None:
            if published is not None:
                return checked, (
                    f"{row.get(table.period_column)}: beklenen boş, yayımlanan "
                    f"{published}"
                )
            continue
        if published is None:
            return checked, f"{row.get(table.period_column)}: yayımlanan boş"
        if _quantized(expected, places) != _quantized(published, places):
            return checked, (
                f"{row.get(table.period_column)}: beklenen "
                f"{_quantized(expected, places)}, yayımlanan {published}"
            )
    return checked, None


def _verdict(
    verifier_id: str,
    rule: str,
    table: DerivedTable | None,
    script_id: str,
    check,
) -> VerificationCheck:
    """The shape every operator verifier shares: absent, unreadable, or checked."""

    if table is None or not _columns_from(table, script_id):
        return not_applicable(verifier_id, rule, observed=f"{script_id} kolonu yok")
    try:
        checked, mismatch = check(table)
    except ValueError as exc:
        # A cell that is not a number at all. The check did not run, and not
        # running is never the same as passing.
        return not_testable(
            verifier_id,
            rule,
            failure_code=UNREADABLE_CODE,
            observed=f"sayıya çevrilemeyen hücre: {exc}",
        )
    if mismatch is not None:
        return failed(verifier_id, rule, failure_code=MISMATCH_CODE, observed=mismatch)
    return passed(verifier_id, rule, observed=f"{checked} hücre yeniden hesaplandı")


DELTA_RULE = (
    "delta kolonundaki her hücre, kaynak kolonun o dönem ile bir önceki dönem "
    "değerinin farkına eşit olmalı; iki değerden biri yoksa hücre boş olmalı"
)


def verify_delta_recomputed(data: VerificationInput) -> VerificationCheck:
    def check(table: DerivedTable) -> tuple[int, str | None]:
        total = 0
        for column in _columns_from(table, "delta"):
            checked, mismatch = _period_to_period(
                table, column, DELTA_PLACES, lambda prev, cur: cur - prev
            )
            total += checked
            if mismatch is not None:
                return total, f"{column.name} -> {mismatch}"
        return total, None

    return _verdict(DELTA_ID, DELTA_RULE, data.derived_table, "delta", check)


PCT_CHANGE_RULE = (
    "pct_change kolonundaki her hücre, kaynak kolonun dönemlik farkının bir "
    "önceki döneme oranının yüzdesi olmalı; bir önceki değer sıfır veya boşsa "
    "hücre boş olmalı"
)


def verify_pct_change_recomputed(data: VerificationInput) -> VerificationCheck:
    def check(table: DerivedTable) -> tuple[int, str | None]:
        total = 0
        for column in _columns_from(table, "pct_change"):
            checked, mismatch = _period_to_period(
                table,
                column,
                RELATIVE_PLACES,
                # A zero base has no relative change. `None` here is the same
                # verdict the operator reaches, arrived at independently.
                lambda prev, cur: None if prev == 0 else (cur - prev) / prev * _HUNDRED,
            )
            total += checked
            if mismatch is not None:
                return total, f"{column.name} -> {mismatch}"
        return total, None

    return _verdict(
        PCT_CHANGE_ID, PCT_CHANGE_RULE, data.derived_table, "pct_change", check
    )


REBASE_INDEX_RULE = (
    "rebase_index kolonunda baz dönem tam olarak 100 olmalı ve her hücre "
    "kaynak değerin baz değere oranının yüzdesine eşit olmalı"
)


def verify_rebase_index_recomputed(data: VerificationInput) -> VerificationCheck:
    def check(table: DerivedTable) -> tuple[int, str | None]:
        total = 0
        for column in _columns_from(table, "rebase_index"):
            base_period = column.params.get("base_period")
            source = column.inputs[0]
            base_rows = [
                row for row in table.rows if row.get(table.period_column) == base_period
            ]
            if not base_rows:
                return total, f"{column.name}: {base_period} baz dönemi tabloda yok"
            base_value = _cell(base_rows[0], source)
            if base_value is None or base_value == 0:
                return total, f"{column.name}: baz değer boş veya sıfır"
            for row in table.rows:
                current = _cell(row, source)
                published = _cell(row, column.name)
                total += 1
                if current is None:
                    if published is not None:
                        return total, (
                            f"{column.name}: {row.get(table.period_column)} kaynak "
                            "boşken endeks dolu"
                        )
                    continue
                expected = _quantized(current / base_value * _HUNDRED, RELATIVE_PLACES)
                if published is None or expected != _quantized(
                    published, RELATIVE_PLACES
                ):
                    return total, (
                        f"{column.name}: {row.get(table.period_column)} beklenen "
                        f"{expected}, yayımlanan {published}"
                    )
            # Stated separately from the row loop: the base being exactly 100 is
            # what makes the column an index rather than a ratio, and a rounding
            # change that broke it would otherwise hide inside the general case.
            base_cell = _cell(base_rows[0], column.name)
            if base_cell is None or _quantized(base_cell, RELATIVE_PLACES) != _HUNDRED:
                return total, f"{column.name}: baz dönem {base_cell}, 100 değil"
        return total, None

    return _verdict(
        REBASE_INDEX_ID, REBASE_INDEX_RULE, data.derived_table, "rebase_index", check
    )


RATIO_RULE = (
    "ratio kolonundaki her hücre, pay kolonunun payda kolonuna oranının "
    "yüzdesi olmalı; paydanın değeri sıfır veya boşsa hücre boş olmalı"
)


def verify_ratio_recomputed(data: VerificationInput) -> VerificationCheck:
    def check(table: DerivedTable) -> tuple[int, str | None]:
        total = 0
        for column in _columns_from(table, "ratio"):
            numerator, denominator = column.inputs[0], column.inputs[1]
            for row in table.rows:
                top = _cell(row, numerator)
                bottom = _cell(row, denominator)
                published = _cell(row, column.name)
                total += 1
                if top is None or bottom is None or bottom == 0:
                    if published is not None:
                        return total, (
                            f"{column.name}: {row.get(table.period_column)} "
                            f"beklenen boş, yayımlanan {published}"
                        )
                    continue
                expected = _quantized(top / bottom * _HUNDRED, RELATIVE_PLACES)
                if published is None or expected != _quantized(
                    published, RELATIVE_PLACES
                ):
                    return total, (
                        f"{column.name}: {row.get(table.period_column)} beklenen "
                        f"{expected}, yayımlanan {published}"
                    )
        return total, None

    return _verdict(RATIO_ID, RATIO_RULE, data.derived_table, "ratio", check)


DEFLATE_RULE = (
    "deflate kolonundaki her hücre, nominal değerin baz dönem fiyat endeksiyle "
    "çarpılıp o dönemin endeksine bölünmesine eşit olmalı; nominal değer veya "
    "fiyat yoksa hücre boş olmalı"
)


def verify_deflate_recomputed(data: VerificationInput) -> VerificationCheck:
    def check(table: DerivedTable) -> tuple[int, str | None]:
        total = 0
        for column in _columns_from(table, "deflate"):
            source, price_column = column.inputs[0], column.inputs[1]
            base_period = column.params.get("base_period")
            base_rows = [
                row for row in table.rows if row.get(table.period_column) == base_period
            ]
            if not base_rows:
                return total, f"{column.name}: {base_period} baz dönemi tabloda yok"
            base_price = _cell(base_rows[0], price_column)
            if base_price is None or base_price == 0:
                return total, f"{column.name}: baz fiyat boş veya sıfır"
            for row in table.rows:
                nominal = _cell(row, source)
                price = _cell(row, price_column)
                published = _cell(row, column.name)
                total += 1
                if nominal is None or price is None or price == 0:
                    if published is not None:
                        return total, (
                            f"{column.name}: {row.get(table.period_column)} "
                            "nominal veya fiyat yokken reel değer dolu"
                        )
                    continue
                expected = _quantized(nominal * base_price / price, DELTA_PLACES)
                if published is None or expected != _quantized(
                    published, DELTA_PLACES
                ):
                    return total, (
                        f"{column.name}: {row.get(table.period_column)} beklenen "
                        f"{expected}, yayımlanan {published}"
                    )
            # The base period must come back as its own nominal value: at
            # t = base the factor is exactly one, and a rounding or ordering
            # mistake shows up here before it shows up anywhere subtle.
            nominal_base = _cell(base_rows[0], source)
            real_base = _cell(base_rows[0], column.name)
            if nominal_base is not None and (
                real_base is None
                or _quantized(nominal_base, DELTA_PLACES)
                != _quantized(real_base, DELTA_PLACES)
            ):
                return total, (
                    f"{column.name}: baz dönemde nominal {nominal_base}, "
                    f"reel {real_base}; eşit olmalıydı"
                )
        return total, None

    return _verdict(DEFLATE_ID, DEFLATE_RULE, data.derived_table, "deflate", check)


CONDITIONAL_FLAG_RULE = (
    "conditional_flag kolonundaki her hücre, parent tablodaki değerler ve "
    "kayıtlı predicate AST'sinin bağımsız olarak baştan hesaplanmasına eşit olmalıdır"
)


def _eval_ast_independent(node: dict[str, object], row: dict[str, object], null_policy: str) -> bool | None:
    kind = node.get("kind")
    if kind == "comparison":
        left = node.get("left", {})
        right = node.get("right", {})
        val_l = row.get(left.get("name")) if left.get("kind") == "column" else left.get("value")
        val_r = row.get(right.get("name")) if right.get("kind") == "column" else right.get("value")
        if val_l == "":
            val_l = None
        if val_r == "":
            val_r = None
        if val_l is None or val_r is None:
            if null_policy == "propagate":
                return None
            return True if null_policy == "true" else False

        comp_l = val_l
        comp_r = val_r
        if not isinstance(val_l, bool) and not isinstance(val_r, bool):
            if isinstance(val_l, (int, float, Decimal)):
                comp_l = Decimal(str(val_l))
            elif isinstance(val_l, str):
                try:
                    comp_l = Decimal(val_l)
                except (InvalidOperation, ValueError):
                    pass
            if isinstance(val_r, (int, float, Decimal)):
                comp_r = Decimal(str(val_r))
            elif isinstance(val_r, str):
                try:
                    comp_r = Decimal(val_r)
                except (InvalidOperation, ValueError):
                    pass

        # Cross-type safety check
        if isinstance(comp_l, Decimal) and not isinstance(comp_r, Decimal):
            if null_policy == "propagate":
                return None
            return True if null_policy == "true" else False
        if not isinstance(comp_l, Decimal) and isinstance(comp_r, Decimal):
            if null_policy == "propagate":
                return None
            return True if null_policy == "true" else False

        op = node.get("op")
        try:
            if op == "lt":
                return bool(comp_l < comp_r)
            if op == "lte":
                return bool(comp_l <= comp_r)
            if op == "gt":
                return bool(comp_l > comp_r)
            if op == "gte":
                return bool(comp_l >= comp_r)
            if op == "eq":
                return bool(comp_l == comp_r)
            if op == "ne":
                return bool(comp_l != comp_r)
        except TypeError:
            if null_policy == "propagate":
                return None
            return True if null_policy == "true" else False
        return False

    if kind == "all":
        has_none = False
        items = node.get("items", ())
        for item in items:
            res = _eval_ast_independent(item, row, null_policy)
            if res is False:
                return False
            if res is None:
                has_none = True
        if has_none:
            if null_policy == "propagate":
                return None
            return True if null_policy == "true" else False
        return True

    if kind == "any":
        has_none = False
        items = node.get("items", ())
        for item in items:
            res = _eval_ast_independent(item, row, null_policy)
            if res is True:
                return True
            if res is None:
                has_none = True
        if has_none:
            if null_policy == "propagate":
                return None
            return True if null_policy == "true" else False
        return False

    if kind == "not":
        res = _eval_ast_independent(node.get("item", {}), row, null_policy)
        if res is None:
            if null_policy == "propagate":
                return None
            return True if null_policy == "true" else False
        return not res

    return None


def verify_conditional_flag_recomputed(data: VerificationInput) -> VerificationCheck:
    import json

    def check(table: DerivedTable) -> tuple[int, str | None]:
        total = 0
        parent_map = (
            {str(row.get(table.period_column)): row for row in data.parent_rows}
            if data.parent_rows
            else None
        )
        for column in _columns_from(table, "conditional_flag"):
            pred_json = column.params.get("predicate_json")
            if not pred_json and isinstance(data.evidence.get("predicate"), dict):
                pred_dict = data.evidence["predicate"]
            elif pred_json:
                pred_dict = json.loads(str(pred_json))
            else:
                return total, f"{column.name}: predicate bilgisi bulunamadı"

            null_policy = str(column.params.get("null_policy", "propagate"))

            for row in table.rows:
                total += 1
                period = str(row.get(table.period_column))
                parent_row = parent_map.get(period, row) if parent_map else row
                expected = _eval_ast_independent(pred_dict, parent_row, null_policy)
                published = row.get(column.name)

                # Boolean normalization
                if published is not None and not isinstance(published, bool):
                    if published in (1, "1", "true", "True"):
                        published = True
                    elif published in (0, "0", "false", "False"):
                        published = False

                if expected != published:
                    return total, (
                        f"{column.name}: {period} döneminde beklenen {expected!r}, "
                        f"yayımlanan {published!r}"
                    )
        return total, None

    return _verdict(
        CONDITIONAL_FLAG_ID,
        CONDITIONAL_FLAG_RULE,
        data.derived_table,
        "conditional_flag",
        check,
    )


FILTER_RULE = (
    "filter_months adımından sonra kalan her dönem koşulu sağlamalı; ana tablo "
    "biliniyorsa koşulu sağlayan hiçbir dönem düşmüş olmamalı"
)

#: The predicates, restated. Importing `PREDICATES` would make this agree with
#: the operator whatever either of them does.
_PREDICATES = {
    "above": lambda value, threshold: value > threshold,
    "below": lambda value, threshold: value < threshold,
    "at_least": lambda value, threshold: value >= threshold,
    "at_most": lambda value, threshold: value <= threshold,
    "increased": lambda value, _threshold: value > 0,
    "decreased": lambda value, _threshold: value < 0,
}


def verify_filter_months_applied(data: VerificationInput) -> VerificationCheck:
    """Check the surviving periods, and -- given the parent -- the dropped ones.

    Kept rows alone can only prove nothing wrong survived. Whether something
    right was dropped needs the table before the filter, which is exactly what
    `parent_rows` is for; without it the check still runs and says which half it
    could establish, rather than claiming both.
    """

    table = data.derived_table
    steps = (
        []
        if table is None
        else [
            step
            for step in table.lineage
            if step.producer.script_id == "filter_months"
        ]
    )
    if table is None or not steps:
        return not_applicable(
            FILTER_MONTHS_ID, FILTER_RULE, observed="filter_months adımı yok"
        )

    try:
        for step in steps:
            column = str(step.arguments.get("column", ""))
            predicate_id = str(step.arguments.get("predicate_id", ""))
            predicate = _PREDICATES.get(predicate_id)
            if predicate is None:
                return not_testable(
                    FILTER_MONTHS_ID,
                    FILTER_RULE,
                    failure_code=UNREADABLE_CODE,
                    observed=f"tanınmayan koşul: {predicate_id!r}",
                )
            raw_threshold = step.arguments.get("threshold")
            threshold = None if raw_threshold is None else Decimal(str(raw_threshold))

            for row in table.rows:
                value = _cell(row, column)
                if value is None or not predicate(value, threshold):
                    return failed(
                        FILTER_MONTHS_ID,
                        FILTER_RULE,
                        failure_code=FILTER_CODE,
                        observed=(
                            f"{row.get(table.period_column)} koşulu sağlamıyor "
                            f"ama tabloda duruyor"
                        ),
                    )

            if data.parent_rows is not None:
                kept = {str(row.get(table.period_column)) for row in table.rows}
                for row in data.parent_rows:
                    value = _cell(row, column)
                    period = str(row.get(table.period_column))
                    if (
                        value is not None
                        and predicate(value, threshold)
                        and period not in kept
                    ):
                        return failed(
                            FILTER_MONTHS_ID,
                            FILTER_RULE,
                            failure_code=FILTER_CODE,
                            observed=f"{period} koşulu sağlıyor ama düşürülmüş",
                        )
    except ValueError as exc:
        return not_testable(
            FILTER_MONTHS_ID,
            FILTER_RULE,
            failure_code=UNREADABLE_CODE,
            observed=f"sayıya çevrilemeyen hücre: {exc}",
        )

    scope = "kalan ve düşen dönemler" if data.parent_rows else "yalnız kalan dönemler"
    return passed(
        FILTER_MONTHS_ID,
        FILTER_RULE,
        observed=f"{len(steps)} süzme adımı, {scope} kontrol edildi",
    )


LINEAGE_RULE = (
    "Üretilen tablo her kaynak kolonunu korumalı, her türetilmiş kolonu için "
    "soy zincirinde aynı sırada bir adım taşımalı ve yayımlanan satırlarla "
    "birebir aynı olmalı"
)


def verify_lineage_intact(data: VerificationInput) -> VerificationCheck:
    """The operator counterpart of Q02's `columns_preserved` + `row_keys` pair.

    An operator that dropped its input would leave a delta column whose values
    nothing in the table explains, and a lineage missing a step would let a
    published number come from an operator nobody recorded running.
    """

    table = data.derived_table
    if table is None:
        return not_applicable(LINEAGE_ID, LINEAGE_RULE, observed=NO_TABLE)
    if not table.derived_columns:
        return not_applicable(LINEAGE_ID, LINEAGE_RULE, observed="türetilmiş kolon yok")

    produced = [step.produced_column for step in table.lineage if step.produced_column]
    declared = [column.name for column in table.derived_columns]
    if produced != declared:
        return failed(
            LINEAGE_ID,
            LINEAGE_RULE,
            failure_code=LINEAGE_CODE,
            observed=f"soy zinciri {produced}, kolonlar {declared}",
        )

    for name in table.column_names:
        missing = [
            str(row.get(table.period_column)) for row in table.rows if name not in row
        ]
        if missing:
            return failed(
                LINEAGE_ID,
                LINEAGE_RULE,
                failure_code=LINEAGE_CODE,
                observed=f"{name} kolonu {len(missing)} satırda yok",
            )

    # The published rows and the table's own rows must be the same bytes. If they
    # ever differ, every other check in this module verified something other than
    # what was published.
    if tuple(dict(row) for row in table.rows) != tuple(
        dict(row) for row in data.table_rows
    ):
        return failed(
            LINEAGE_ID,
            LINEAGE_RULE,
            failure_code=LINEAGE_CODE,
            observed="yayımlanan satırlar tablo satırlarıyla aynı değil",
        )

    return passed(
        LINEAGE_ID,
        LINEAGE_RULE,
        observed=f"{len(declared)} türetilmiş kolon, {len(table.rows)} satır",
    )
