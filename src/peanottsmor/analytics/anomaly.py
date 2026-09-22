"""Implementation behind the agent's ``anomaly`` tool.

The tool scores every month of one column against the rest of the column:
transform according to confirmed column semantics, remove the seasonal component for flows,
then a robust z-score (median and MAD) and a threshold. A flag means
"unusual for this series". It never means "error" and never means "cause".

If change_point already labelled the table with `regime_<column>`, scores are
computed inside each regime, so a level shift is not read as a run of
anomalies. Without that label the run says so and recommends change_point.
"""

from __future__ import annotations

from typing import Literal

import numpy as np
from pydantic import BaseModel, ConfigDict, Field
from statsmodels.tsa.seasonal import STL

from ..contracts import AnalysisPayload, ExecutionStatus, ScriptRef, ScriptResult
from ..policy.frequency import load_frequency_policy
from .primitives import (
    TransformKind,
    auto_transform_for,
    robust_zscore_with_zero_mad_fallback,
)
from .runtime import AnalysisContext as ExecutionContext
from .runtime import AnalysisError as ScriptExecutionError
from ._series import (
    MONTH_PATTERN,
    active_dataset_sha256,
    choose_transform,
    column_values,
    evidence_binding,
    inherited_runtime_evidence,
    period_keys,
    require_no_gaps,
    require_series_column,
    resolve_semantics,
    resolve_window,
    runtime_semantics,
    table_frequency,
    table_sha256,
    transformed_series,
)


SCRIPT_REF = ScriptRef(script_id="anomaly", version="1.0.0")
METHOD = "robust_mad"
#: Fallback floor when the active table's frequency has no calendar-derived
#: season (`policy.seasonal_period` returns `None`) -- weekly/daily never
#: reach this tool today (T02's lakehouse conversion turns them into monthly
#: before they do), but the floor stays instead of crashing if one ever does.
_DEFAULT_MIN_OBSERVATIONS = 24
#: Below this many points, a group's median/MAD has too few order statistics
#: to be a meaningful outlier estimate -- ties become likely (a handful of
#: repeated or barely-moving values), which makes MAD exactly 0 and
#: `robust_zscore` map every value in the group to 0.0 (its own documented,
#: correct behaviour for a zero-MAD group). Without a floor here, that reads
#: as "nothing unusual" instead of "too few points to score", silently
#: hiding a real outlier inside a small change_point regime rather than
#: saying scoring was skipped. Matches `change_point`'s own default
#: `min_segment_months` (change_point.py), rather than picking an unrelated
#: number.
MIN_REGIME_GROUP_SIZE = 6
#: The summary lists at most this many anomalies, largest |score| first.
MAX_SUMMARY_ANOMALIES = 14
SCORE_DECIMALS = 3
FLAG_PREFIX = "anomaly_"
SCORE_PREFIX = "anomaly_score_"
REGIME_PREFIX = "regime_"
DISCLAIMER_TR = "Aykırı değer tek başına hata veya neden anlamına gelmez."
PER_REGIME_WARNING_TR = "Aykırılık puanları change_point rejimleri içinde ayrı ayrı hesaplandı."
NO_REGIME_WARNING_TR = (
    "Yapısal kırılma kontrolü yapılmadı; önce change_point çalıştırılması önerilir."
)
UNLABELLED_REGIME_WARNING_TR = (
    "Bazı pencere ayları change_point rejim etiketi taşımıyor; bu aylar ayrı bir "
    "grup olarak puanlandı."
)
SMALL_REGIME_SKIPPED_WARNING_TR = (
    f"{MIN_REGIME_GROUP_SIZE} aydan kısa bazı rejimler güvenilir bir aykırılık "
    "puanı vermek için yetersiz gözlem içeriyor; bu aylar puanlanmadı, "
    "normal sayılmadı."
)
NO_ANOMALY_WARNING_TR = "Eşik değerinde aykırı ay bulunamadı."
ZERO_MAD_FALLBACK_WARNING_TR = (
    "Sağlam sapma sıfır olduğu halde seri sabit değildi; aykırılık puanları "
    "bu grup için açık standart z-puanı alternatifiyle hesaplandı."
)
DESEASONALIZED_WARNING_TR = (
    "Mevsimsellik STL ile ayrıştırıldı; puanlar mevsimsel bileşen çıkarıldıktan "
    "sonraki kalıntıya aittir."
)
DROPPED_FIRST_ROW_WARNING_TR = (
    "Dönüşüm nedeniyle pencerenin ilk ayı analiz dışı bırakıldı; bu satır için "
    "aykırılık değeri boş bırakıldı."
)
TRUNCATED_SUMMARY_WARNING_TR = (
    "Aykırı ay sayısı özet sınırını aştı; özet yalnız en belirgin olanları listeler, "
    "tamamı kanıt dosyasındadır."
)


def transform_warning_tr(column: str, kind: TransformKind) -> str:
    labels = {
        "pct_change": "aylık yüzde değişim",
        "log_diff": "logaritmik fark",
        "diff": "aylık fark",
    }
    return (
        f"{column} sütunu seviye yerine {labels[kind]} olarak puanlandı; aykırılıklar "
        "aylık değişimdeki sıçramaları gösterir."
    )


class AnomalyParams(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    column: str = Field(
        min_length=1, description="Aktif tablodaki tek bir sayısal sütunun adı."
    )
    transform: Literal["auto", "none", "pct_change", "log_diff"] = Field(
        default="auto",
        description=(
            "Yalnızca seri kayıtta yoksa açıkça verilir; 'auto' kayıttaki "
            "stok/akım bilgisinden çözülür."
        ),
    )
    threshold: float = Field(
        default=3.5, ge=2.0, le=6.0,
        description="Sağlam z-puanı eşiği; |puan| bu değere ulaşan aylar işaretlenir.",
    )
    deseasonalize: Literal["auto", "yes", "no"] = Field(
        default="auto",
        description="'auto' yalnız akım serilerinde ve yeterli gözlemde mevsimsellik ayrıştırır.",
    )
    start_month: str | None = Field(default=None, pattern=MONTH_PATTERN)
    end_month: str | None = Field(default=None, pattern=MONTH_PATTERN)


def detect_anomalies(params: BaseModel, context: ExecutionContext) -> AnalysisPayload:
    if not isinstance(params, AnomalyParams):
        raise TypeError("AnomalyParams is required")
    if context.active_artifact is None or context.active_rows is None:
        raise ScriptExecutionError("missing_context", "anomaly requires an active table to score")
    rows = context.active_rows
    if not rows:
        raise ScriptExecutionError("missing_context", "Active table is empty")

    column = params.column
    flag_column = f"{FLAG_PREFIX}{column}"
    score_column = f"{SCORE_PREFIX}{column}"
    regime_column = f"{REGIME_PREFIX}{column}"
    require_series_column(rows, column)
    for produced in (flag_column, score_column):
        if produced in rows[0]:
            raise ScriptExecutionError(
                "arguments_invalid",
                f"Active table already carries {produced}; run on a fresh version",
            )

    frequency = table_frequency(context)
    policy = load_frequency_policy(context.repo_root)
    seasonal_period = policy.seasonal_period(frequency)
    min_observations = 2 * seasonal_period if seasonal_period else _DEFAULT_MIN_OBSERVATIONS

    months = period_keys(rows, frequency)
    start, end, window = resolve_window(
        months, params.start_month, params.end_month, frequency=frequency
    )
    values = column_values(rows, months, window, column)
    require_no_gaps(values, months, window, column)
    if len(values) < min_observations:
        raise ScriptExecutionError(
            "insufficient_data",
            f"{column} has {len(values)} observations in the window; "
            f"at least {min_observations} are required",
        )

    runtime = runtime_semantics(context)
    semantics = resolve_semantics(column, context.repo_root, runtime)
    transform, transform_origin = choose_transform(
        column, params.transform, semantics, auto_transform_for
    )
    window_months = [months[index] for index in window]
    series, _, analysed_months, offsets = transformed_series(
        [float(value) for value in values],  # type: ignore[misc]
        window_months, column, transform,
    )
    n_observations = len(series)

    warnings_tr: list[str] = []
    if transform != "none":
        warnings_tr.append(transform_warning_tr(column, transform))
        warnings_tr.append(DROPPED_FIRST_ROW_WARNING_TR)

    if params.deseasonalize == "yes" and seasonal_period is None:
        raise ScriptExecutionError(
            "arguments_invalid",
            f"{frequency.value} icin takvimden turetilen bir mevsim donemi yok; "
            "deseasonalize='yes' bu frekansta kullanilamaz",
        )
    if params.deseasonalize == "auto":
        deseasonalized = (
            semantics is not None
            and semantics.stock_or_flow == "flow"
            and seasonal_period is not None
            and n_observations >= 2 * seasonal_period
        )
    elif params.deseasonalize == "yes":
        if n_observations < 2 * seasonal_period:
            raise ScriptExecutionError(
                "insufficient_data",
                f"Deseasonalising needs at least {2 * seasonal_period} observations; "
                f"{column} has {n_observations} after the transform",
            )
        deseasonalized = True
    else:
        deseasonalized = False
    base = series
    if deseasonalized:
        residual = STL(np.asarray(series, dtype=float), period=seasonal_period, robust=True).fit().resid
        base = [float(value) for value in residual]
        warnings_tr.append(DESEASONALIZED_WARNING_TR)

    per_regime = regime_column in rows[0]
    if per_regime:
        keys = [
            _regime_key(rows[window[offset]].get(regime_column)) for offset in offsets
        ]
        warnings_tr.append(PER_REGIME_WARNING_TR)
        if any(key is None for key in keys):
            warnings_tr.append(UNLABELLED_REGIME_WARNING_TR)
    else:
        keys = [None for _ in offsets]
        warnings_tr.append(NO_REGIME_WARNING_TR)

    scores: list[float | None] = [0.0] * n_observations
    skipped_small_regime = False
    zero_mad_fallback = False
    for key in dict.fromkeys(keys):
        positions = [position for position, item in enumerate(keys) if item == key]
        if len(positions) < MIN_REGIME_GROUP_SIZE:
            # Too few points for MAD to be a meaningful estimate (see
            # MIN_REGIME_GROUP_SIZE's docstring) -- leave unscored rather
            # than silently reporting "not anomalous" via a 0.0 that a
            # near-certain zero MAD would produce anyway.
            for position in positions:
                scores[position] = None
            skipped_small_regime = True
            continue
        group_scores, score_method = robust_zscore_with_zero_mad_fallback(
            [base[position] for position in positions]
        )
        zero_mad_fallback = zero_mad_fallback or score_method != METHOD
        for position, score in zip(positions, group_scores):
            scores[position] = round(float(score), SCORE_DECIMALS)  # type: ignore[arg-type]
    if skipped_small_regime:
        warnings_tr.append(SMALL_REGIME_SKIPPED_WARNING_TR)
    if zero_mad_fallback:
        warnings_tr.append(ZERO_MAD_FALLBACK_WARNING_TR)
    flags = [
        0 if score is None else (1 if abs(score) >= params.threshold else 0)
        for score in scores
    ]

    anomalies = sorted(
        (
            {
                "month": analysed_months[position],
                "score": scores[position],
                "direction": "up" if scores[position] > 0 else "down",
                "regime": keys[position],
            }
            for position in range(n_observations)
            if flags[position]
        ),
        key=lambda item: (-abs(float(item["score"])), str(item["month"])),
    )
    status = ExecutionStatus.OK if anomalies else ExecutionStatus.INCONCLUSIVE
    if status is ExecutionStatus.INCONCLUSIVE:
        warnings_tr.append(NO_ANOMALY_WARNING_TR)
    if len(anomalies) > MAX_SUMMARY_ANOMALIES:
        warnings_tr.append(TRUNCATED_SUMMARY_WARNING_TR)

    score_by_offset = {offsets[position]: scores[position] for position in range(n_observations)}
    flag_by_offset = {offsets[position]: flags[position] for position in range(n_observations)}
    output: list[dict[str, str | float | int | bool | None]] = []
    for index, row in enumerate(rows):
        enriched: dict[str, str | float | int | bool | None] = dict(row)
        offset = index - window[0] if window[0] <= index <= window[-1] else None
        enriched[flag_column] = flag_by_offset.get(offset) if offset is not None else None
        enriched[score_column] = score_by_offset.get(offset) if offset is not None else None
        output.append(enriched)

    summary: dict[str, object] = {
        "column": column,
        "unit": semantics.unit if semantics else "",
        "frequency": frequency.value,
        "transform": transform,
        "deseasonalized": deseasonalized,
        "per_regime": per_regime,
        "threshold": params.threshold,
        "method": (
            "robust_mad+standard_zscore_zero_mad_fallback"
            if zero_mad_fallback
            else METHOD
        ),
        "n_observations": n_observations,
        "n_anomalies": len(anomalies),
        "anomalies": [
            {"month": item["month"], "score": item["score"], "direction": item["direction"]}
            for item in anomalies[:MAX_SUMMARY_ANOMALIES]
        ],
        "start_month": start,
        "end_month": end,
    }
    series_ids, sources = evidence_binding([column], context.repo_root, runtime)
    evidence_id = f"anomaly-{column}-v1"
    evidence: dict[str, object] = {
        "evidence_id": evidence_id,
        "dataset_sha256": active_dataset_sha256(context),
        "input_table_sha256": table_sha256(rows),
        "parent": context.active_artifact.model_dump(mode="json"),
        "series_ids": series_ids,
        "column": column,
        "unit": semantics.unit if semantics else "",
        "frequency": frequency.value,
        "transform": transform,
        "transform_origin": transform_origin,
        "method": (
            "robust_mad+standard_zscore_zero_mad_fallback"
            if zero_mad_fallback
            else METHOD
        ),
        "threshold": params.threshold,
        "deseasonalized": deseasonalized,
        "per_regime": per_regime,
        "params": {
            "threshold": params.threshold,
            "mad_scale": 1.4826,
            "score_decimals": SCORE_DECIMALS,
            **({"seasonal_period": seasonal_period, "stl_robust": True} if deseasonalized else {}),
        },
        "window": {"start": start, "end": end},
        "n_observations": n_observations,
        "n_anomalies": len(anomalies),
        "anomalies": anomalies,
        "flag_column": flag_column,
        "score_column": score_column,
        **inherited_runtime_evidence(context),
    }
    if deseasonalized:
        evidence["seasonal_period"] = seasonal_period
    return AnalysisPayload(
        result=ScriptResult(
            status=status,
            script_ref=SCRIPT_REF,
            summary=summary,
            evidence_ids=[evidence_id],
            sources=sources,
            warnings_tr=warnings_tr,
        ),
        # The user-facing sentence is composed by the renderer from verified
        # values only; the tool supplies just the fixed disclaimer.
        answer_tr=DISCLAIMER_TR,
        table_rows=output,
        evidence=evidence,
    )


def _regime_key(raw: object) -> int | None:
    text = "" if raw is None else str(raw).strip()
    if text == "":
        return None
    try:
        return int(float(text))
    except ValueError as exc:
        raise ScriptExecutionError(
            "data_precondition_failed", f"regime label is not an integer: {text!r}"
        ) from exc
