"""Read-only summary of one numeric column of a published table.

One call answers the questions a model otherwise spends two or three free-form
`sql` turns on: first and last value with their periods, the highest and lowest
value with their periods, the mean, the median and the change across the window.
`arg_max`/`first`/`last` are outside the `sql` allowlist on purpose, so this is
the supported way to ask "when was it highest, and how much did it change".

Nothing is published and the table is never transformed, filled or reordered.
Every reported number is computed twice by two unrelated code paths (exact
`Decimal` arithmetic over the raw cells, then Arrow kernels over floats); a
disagreement ends the call as a verification failure rather than a sentence.
"""

from __future__ import annotations

import math
import statistics
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

import pyarrow as pa
import pyarrow.compute as pc
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from ..contracts import ExecutionStatus, ToolResult
from ..evidence.artifacts import LoadedArtifact
from .boundary import ToolOutcome, call_tool, invalid_arguments_summary
from .native_only import NATIVE_ONLY_ERROR, native_only_refusal, native_only_warning

TOOL_NAME = "describe"

#: Same key order every analytics tool reads (`analytics/_series.ROW_KEYS`).
PERIOD_KEYS = ("month_start", "period")
_MONTH = r"^\d{4}-(0[1-9]|1[0-2])$"
#: Relative tolerance between the Decimal path and the Arrow path.
RECHECK_TOLERANCE = 1e-9


class DescribeToolRequest(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    input_ref: str = Field(min_length=1, max_length=64, pattern=r"^t[1-9][0-9]*$")
    column: str = Field(min_length=1, max_length=160)
    start_month: str | None = Field(default=None, pattern=_MONTH)
    end_month: str | None = Field(default=None, pattern=_MONTH)

    @model_validator(mode="after")
    def _window_is_ordered(self) -> "DescribeToolRequest":
        if self.start_month and self.end_month and self.start_month > self.end_month:
            raise ValueError("start_month must not be after end_month")
        return self


@dataclass(frozen=True)
class DescribeCall:
    result: ToolResult
    answer_tr: str | None = None


def _decimal(value: object) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    text = str(value).strip()
    if text == "" or text.lower() == "nan":
        return None
    try:
        parsed = Decimal(text)
    except InvalidOperation:
        return None
    return parsed if parsed.is_finite() else None


def _label_column(active: LoadedArtifact) -> tuple[str, bool]:
    """(label column, is it a period key). A table without a period key is
    labelled by its first column -- a province panel, a ranked `sql` result."""

    for key in PERIOD_KEYS:
        if key in active.columns:
            return key, True
    return active.columns[0], False


def _number(value: Decimal) -> float:
    return round(float(value), 6)


def _text(value: object) -> str:
    """Plain decimal text with at most four decimals and no exponent."""

    text = f"{float(value):.4f}".rstrip("0").rstrip(".")  # type: ignore[arg-type]
    return "0" if text in ("", "-0") else text


def _close(left: float, right: float) -> bool:
    # The summary is rounded to six decimals, so the comparison allows that much.
    return math.isclose(left, right, rel_tol=RECHECK_TOLERANCE, abs_tol=1e-6)


def _recheck(labels: list[str], values: list[float], summary: dict[str, object]) -> list[str]:
    """Second, independent computation. Returns the names that disagree."""

    array = pa.array(values, type=pa.float64())
    bounds = pc.min_max(array).as_py()
    expected: dict[str, float] = {
        "min": bounds["min"],
        "max": bounds["max"],
        "mean": pc.mean(array).as_py(),
        "median": float(pc.quantile(array, q=0.5, interpolation="midpoint")[0].as_py()),
    }
    failed = [
        name
        for name, value in expected.items()
        if not _close(float(summary[name]), value)  # type: ignore[arg-type]
    ]
    # The reported label must really carry the reported extreme.
    for name in ("min", "max"):
        wanted = str(summary[f"{name}_label"])
        carried = [values[index] for index, label in enumerate(labels) if label == wanted]
        if not any(_close(value, expected[name]) for value in carried):
            failed.append(f"{name}_label")
    if "change" in summary:
        if not _close(float(summary["change"]), values[-1] - values[0]):  # type: ignore[arg-type]
            failed.append("change")
        if summary.get("change_pct") is not None and not _close(
            float(summary["change_pct"]),  # type: ignore[arg-type]
            (values[-1] - values[0]) / abs(values[0]) * 100.0,
        ):
            failed.append("change_pct")
    return failed


def run_describe(arguments: Mapping[str, object], *, active: LoadedArtifact) -> DescribeCall:
    """Summarise one column; never transforms, fills or publishes anything."""

    held: dict[str, str] = {}

    def handler() -> ToolOutcome:
        try:
            request = DescribeToolRequest.model_validate(arguments)
        except ValidationError as exc:
            return ToolOutcome(
                status=ExecutionStatus.INVALID,
                error_code="arguments_invalid",
                summary=invalid_arguments_summary(exc),
                warnings_tr=("describe parametreleri geçerli değil.",),
            )
        native_only = native_only_refusal(active, request.column)
        if native_only:
            return ToolOutcome(
                status=ExecutionStatus.INVALID,
                error_code=NATIVE_ONLY_ERROR,
                summary={"native_only_columns": list(native_only)},
                warnings_tr=(native_only_warning(native_only),),
            )
        if not active.rows or request.column not in active.columns:
            return ToolOutcome(
                status=ExecutionStatus.INVALID,
                error_code="column_not_found",
                summary={"columns": list(active.columns)},
                warnings_tr=("Seçilen sütun tabloda yok.",),
            )
        label_column, is_period = _label_column(active)
        if request.column == label_column:
            return ToolOutcome(
                status=ExecutionStatus.INVALID,
                error_code="arguments_invalid",
                summary={"columns": list(active.columns)},
                warnings_tr=("Seçilen sütun satır anahtarıdır, sayısal bir seri değildir.",),
            )
        if not is_period and (request.start_month or request.end_month):
            return ToolOutcome(
                status=ExecutionStatus.INVALID,
                error_code="arguments_invalid",
                summary={"label_column": label_column},
                warnings_tr=("Bu tabloda dönem sütunu yok; ay penceresi verilemez.",),
            )

        pairs: list[tuple[str, Decimal, Mapping[str, object]]] = []
        excluded = 0
        for row in active.rows:
            label = str(row.get(label_column) or "").strip()
            if is_period:
                # `label[:7]` so a weekly or daily label compares against YYYY-MM.
                if request.start_month and label[:7] < request.start_month:
                    continue
                if request.end_month and label[:7] > request.end_month:
                    continue
            value = _decimal(row.get(request.column))
            if value is None or not label:
                excluded += 1
            else:
                pairs.append((label, value, row))

        if len(pairs) < 2:
            return ToolOutcome(
                status=ExecutionStatus.INCONCLUSIVE,
                error_code="describe_insufficient_data",
                summary={"n": len(pairs), "excluded_n": excluded, "column": request.column},
                warnings_tr=("Özet için en az iki sayısal gözlem gerekir.",),
            )

        labels = [label for label, _, _ in pairs]
        decimals = [value for _, value, _ in pairs]
        if len(set(labels)) != len(labels):
            # A panel (period x entity): the period alone does not say which row
            # carries the extreme, so the row's other text keys join the label.
            keys = [
                name
                for name in active.columns
                if name not in (label_column, request.column)
                and all(_decimal(row.get(name)) is None for _, _, row in pairs)
            ]
            labels = [
                " / ".join([label, *(str(row.get(name) or "").strip() for name in keys)])
                for label, _, row in pairs
            ]
        # first/last/change mean something only on an ordered, unrepeated period axis.
        periods = [label for label, _, _ in pairs]
        ordered = is_period and periods == sorted(periods) and len(set(periods)) == len(periods)

        low = min(range(len(decimals)), key=lambda index: (decimals[index], index))
        high = min(range(len(decimals)), key=lambda index: (-decimals[index], index))
        mean = sum(decimals, Decimal(0)) / Decimal(len(decimals))
        summary: dict[str, object] = {
            "column": request.column,
            "label_column": label_column,
            "n": len(pairs),
            "excluded_n": excluded,
            "min": _number(decimals[low]),
            "min_label": labels[low],
            "max": _number(decimals[high]),
            "max_label": labels[high],
            "mean": _number(mean),
            "median": _number(statistics.median(decimals)),
        }
        if ordered:
            change = decimals[-1] - decimals[0]
            summary.update(
                first=_number(decimals[0]),
                first_label=labels[0],
                last=_number(decimals[-1]),
                last_label=labels[-1],
                change=_number(change),
                change_pct=(
                    _number(change / abs(decimals[0]) * Decimal(100)) if decimals[0] != 0 else None
                ),
            )

        disagreements = _recheck(labels, [float(value) for value in decimals], summary)
        if disagreements:
            return ToolOutcome(
                status=ExecutionStatus.ERROR,
                error_code="verification_failed",
                summary={"error_code": "verification_failed", "disagreements": disagreements},
                warnings_tr=("Özet değerleri bağımsız yeniden hesaplamayla uyuşmadı.",),
            )

        sentences = [
            f"{request.column} sütununda {len(pairs)} gözlem özetlendi: en yüksek değer "
            f"{_text(summary['max'])} ({labels[high]}), en düşük değer "
            f"{_text(summary['min'])} ({labels[low]}), ortalama {_text(summary['mean'])}, "
            f"ortanca {_text(summary['median'])}."
        ]
        if ordered:
            change_text = (
                f"İlk değer {_text(summary['first'])} ({labels[0]}), son değer "
                f"{_text(summary['last'])} ({labels[-1]}); dönem içi değişim "
                f"{_text(summary['change'])}"
            )
            if summary["change_pct"] is not None:
                change_text += f" (yüzde {_text(summary['change_pct'])})"
            sentences.append(change_text + ".")
        if excluded:
            sentences.append(
                f"{excluded} gözlem eksik veya sayısal olmadığı için dışarıda bırakıldı."
            )
        held["answer"] = " ".join(sentences)
        warnings: tuple[str, ...] = ()
        if is_period and not ordered:
            warnings = (
                "Dönemler tekrarlı veya sırasız olduğu için ilk/son değer ve değişim bildirilmedi.",
            )
        return ToolOutcome(summary=summary, warnings_tr=warnings)

    result = call_tool(TOOL_NAME, handler)
    return DescribeCall(result=result, answer_tr=held.get("answer"))
