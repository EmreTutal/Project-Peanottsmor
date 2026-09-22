"""Pearson/Spearman correlation over an explicitly selected artifact table."""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from scipy import stats

from ..contracts import ExecutionStatus, ToolResult
from ..evidence.artifacts import LoadedArtifact
from .boundary import ToolOutcome, call_tool, invalid_arguments_summary
from .native_only import NATIVE_ONLY_ERROR, native_only_refusal, native_only_warning

TOOL_NAME = "correlation"


class CorrelationToolRequest(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    input_ref: str = Field(min_length=1, max_length=64, pattern=r"^t[1-9][0-9]*$")
    x: str = Field(min_length=1, max_length=160)
    y: str = Field(min_length=1, max_length=160)
    method: Literal["pearson", "spearman"] = "pearson"


@dataclass(frozen=True)
class CorrelationCall:
    result: ToolResult
    answer_tr: str | None = None


def _number(value: object) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        parsed = float(str(value))
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def run_correlation(
    arguments: Mapping[str, object],
    *,
    active: LoadedArtifact,
) -> CorrelationCall:
    """Calculate one transparent association; never transforms or imputes values."""

    held: dict[str, str] = {}

    def handler() -> ToolOutcome:
        try:
            request = CorrelationToolRequest.model_validate(arguments)
        except ValidationError as exc:
            return ToolOutcome(
                status=ExecutionStatus.INVALID,
                error_code="arguments_invalid",
                summary=invalid_arguments_summary(exc),
                warnings_tr=("correlation parametreleri geçerli değil.",),
            )
        native_only = native_only_refusal(active, (request.x, request.y))
        if native_only:
            return ToolOutcome(
                status=ExecutionStatus.INVALID,
                error_code=NATIVE_ONLY_ERROR,
                summary={"native_only_columns": list(native_only)},
                warnings_tr=(native_only_warning(native_only),),
            )
        if request.x not in active.columns or request.y not in active.columns:
            return ToolOutcome(
                status=ExecutionStatus.INVALID,
                error_code="column_not_found",
                summary={"columns": list(active.columns)},
                warnings_tr=("Seçilen korelasyon sütunu aktif tabloda yok.",),
            )
        pairs: list[tuple[float, float]] = []
        excluded = 0
        for row in active.rows:
            x = _number(row.get(request.x))
            y = _number(row.get(request.y))
            if x is None or y is None:
                excluded += 1
            else:
                pairs.append((x, y))
        if len(pairs) < 3:
            return ToolOutcome(
                status=ExecutionStatus.INCONCLUSIVE,
                error_code="correlation_insufficient_data",
                summary={"matched_n": len(pairs), "excluded_n": excluded, "method": request.method},
                warnings_tr=("Korelasyon için en az üç eşleşmiş sayısal gözlem gerekir.",),
            )
        xs, ys = zip(*pairs)
        if len(set(xs)) < 2 or len(set(ys)) < 2:
            return ToolOutcome(
                status=ExecutionStatus.INCONCLUSIVE,
                error_code="correlation_constant_series",
                summary={"matched_n": len(pairs), "excluded_n": excluded, "method": request.method},
                warnings_tr=("Sabit seriyle korelasyon katsayısı tanımsızdır.",),
            )
        try:
            statistic = (
                stats.pearsonr(xs, ys).statistic
                if request.method == "pearson"
                else stats.spearmanr(xs, ys).statistic
            )
        except Exception:
            return ToolOutcome(
                status=ExecutionStatus.INCONCLUSIVE,
                error_code="correlation_insufficient_data",
                summary={"matched_n": len(pairs), "excluded_n": excluded, "method": request.method},
                warnings_tr=("Korelasyon katsayısı mevcut gözlemlerden tanımlanamadı.",),
            )
        coefficient = round(float(statistic), 6)
        label = "Pearson" if request.method == "pearson" else "Spearman"
        answer = (
            f"{label} korelasyonu {request.x} ile {request.y} arasında "
            f"{len(pairs)} eşleşmiş gözlemde {coefficient:.3f} bulundu; "
            f"{excluded} gözlem eksik veya sayısal olmadığı için dışarıda bırakıldı."
        )
        held["answer"] = answer
        return ToolOutcome(
            summary={
                "x": request.x,
                "y": request.y,
                "method": request.method,
                "coefficient": coefficient,
                "matched_n": len(pairs),
                "excluded_n": excluded,
                "assumption_tr": "Pearson doğrusal, Spearman sıralı tekdüze ilişkiyi ölçer; nedenselliği göstermez.",
            }
        )

    result = call_tool(TOOL_NAME, handler)
    return CorrelationCall(result=result, answer_tr=held.get("answer"))

