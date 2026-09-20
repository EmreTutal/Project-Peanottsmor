"""lagged_association@1.0.0: do changes in one column go with later changes in another?

The public tool name is `causality`; the recipe name says what it actually
does. It brings two columns onto change scales, checks three assumptions in a
fixed order (enough overlap, no constant series, stationarity), scans the
cross-correlation over lags 0..max_lag, runs a Granger test with a Bonferroni
threshold, re-runs both on two perturbed windows, and maps what it found onto
an `EvidenceGrade` through one deterministic table. It never states a cause:
there is no grade for that, and the answer is composed from verified values.
"""

from __future__ import annotations

import contextlib
import io
import math
import warnings as _warnings
from typing import Literal

import numpy as np
from pydantic import BaseModel, ConfigDict, Field
from statsmodels.tsa.stattools import adfuller, grangercausalitytests

from ...contracts import EvidenceGrade, ExecutionStatus, RecipePayload, ScriptRef, ScriptResult
from ...evidence.recipe_claims import analytics_claim
from ...scripts.spec import ExecutionContext, ScriptExecutionError, recipe_definition
from ...scripts.caveats import finding_caveats
from ...scripts.value_extractors import lagged_association_values
from ..primitives import (
    TransformKind,
    apply_transform,
    auto_transform_for_association,
    robust_zscore,
)
from ._common import (
    MONTH_PATTERN,
    active_dataset_sha256,
    choose_transform,
    column_values,
    evidence_binding,
    inherited_runtime_evidence,
    month_keys,
    require_series_column,
    resolve_semantics,
    runtime_semantics,
    resolve_window,
    table_sha256,
)


SCRIPT_REF = ScriptRef(script_id="lagged_association", version="1.0.0")
METHOD = "ccf_granger"
MIN_OVERLAP = 36
ALPHA = 0.05
ADF_ALPHA = 0.05
BAND_Z = 1.96
ROBUSTNESS_DROP_FIRST = 6
ROBUSTNESS_DROP_OUTLIERS = 2
CCF_DECIMALS = 3
P_DECIMALS = 4

DISCLAIMER_TR = "Bu sonuç gözlemsel bir ilişki taramasıdır; nedensellik kanıtı değildir."
CONFOUNDER_WARNING_TR = (
    "Gözlemsel veride nedensel etki tanımlanamadı; eksik kontrol değişkenleri: "
    "politika faizi, gelir, konut arzı."
)
EDGE_TRIM_WARNING_TR = (
    "Pencerenin başında veya sonunda yalnız bir serinin gözlemi olan aylar analiz "
    "dışı bırakıldı; hiçbir değer doldurulmadı."
)
EXTRA_DIFF_WARNING_TR = (
    "Durağanlık koşulu için en az bir serinin farkı bir kez daha alındı; kayıtlı "
    "dönüşümler özette yer alır."
)
GRANGER_LIMITED_WARNING_TR = (
    "Ortak gözlem sayısı istenen en uzun gecikme için yetersiz olduğundan Granger "
    "testi daha kısa gecikmelerle sınırlandı."
)
NOT_ROBUST_WARNING_TR = (
    "Sonuç sağlamlık yeniden çalıştırmalarında değişti; hüküm buna göre sınırlandı."
)
GUARD_FAILED_WARNING_TR = {
    "overlap": "Ortak gözlem sayısı ilişki testi için yetersiz; tarama yapılmadı.",
    "constant": "Serilerden biri sabit; ilişki tanımsız olduğundan tarama yapılmadı.",
    "stationarity": (
        "Seriler farkı bir kez daha alındıktan sonra bile durağan değil; sahte "
        "ilişki riski nedeniyle tarama yapılmadı."
    ),
}


def transform_warning_tr(column: str, kind: TransformKind) -> str:
    labels = {
        "pct_change": "aylık yüzde değişim",
        "log_diff": "logaritmik fark",
        "diff": "aylık fark",
    }
    return f"{column} sütunu seviye yerine {labels[kind]} olarak analiz edildi."


class LaggedAssociationParams(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    cause_column: str = Field(min_length=1, description="Önce değişmesi beklenen sütun.")
    effect_column: str = Field(min_length=1, description="Sonra değişmesi beklenen sütun.")
    hypothesis_tr: str = Field(
        min_length=1, max_length=500,
        description="Kullanıcının hipotezi; olduğu gibi saklanır, yorumlanmaz.",
    )
    claim_level: Literal["association", "causal"] = Field(
        description="Kullanıcının sorduğu iddia düzeyi; yalnız hüküm etiketini seçer.",
    )
    max_lag: int = Field(default=6, ge=1, le=12)
    transform: Literal["auto", "none", "pct_change", "log_diff", "diff"] = Field(
        default="auto",
        description="İki sütuna da uygulanır; 'auto' kayıttan çözülür (oran: fark, diğer: yüzde değişim).",
    )
    start_month: str | None = Field(default=None, pattern=MONTH_PATTERN)
    end_month: str | None = Field(default=None, pattern=MONTH_PATTERN)


class _Series:
    """One column brought to its analysed scale, keyed by month."""

    def __init__(self, months: list[str], values: list[float], transform: str) -> None:
        self.by_month = dict(zip(months, values))
        self.transform = transform

    def difference(self) -> "_Series":
        months = list(self.by_month)
        values = list(self.by_month.values())
        return _Series(months[1:], [b - a for a, b in zip(values, values[1:])], f"{self.transform}+diff")


def analyze_lagged_association(params: BaseModel, context: ExecutionContext) -> RecipePayload:
    if not isinstance(params, LaggedAssociationParams):
        raise TypeError("LaggedAssociationParams is required")
    if context.active_artifact is None or context.active_rows is None:
        raise ScriptExecutionError(
            "missing_context", "lagged_association requires an active table to analyse"
        )
    rows = context.active_rows
    if not rows:
        raise ScriptExecutionError("missing_context", "Active table is empty")
    cause, effect = params.cause_column, params.effect_column
    if cause == effect:
        raise ScriptExecutionError("arguments_invalid", "cause_column and effect_column must differ")
    for column in (cause, effect):
        require_series_column(rows, column)

    months = month_keys(rows)
    start, end, window = resolve_window(months, params.start_month, params.end_month)
    window_months = [months[index] for index in window]
    raw = {column: column_values(rows, months, window, column) for column in (cause, effect)}
    span = [
        offset for offset in range(len(window))
        if raw[cause][offset] is not None and raw[effect][offset] is not None
    ]
    if not span:
        raise ScriptExecutionError("insufficient_data", "The two columns share no observed month")
    first, last = span[0], span[-1]
    for column in (cause, effect):
        for offset in range(first, last + 1):
            if raw[column][offset] is None:
                raise ScriptExecutionError(
                    "missing_observation",
                    f"{column} has no observation for {window_months[offset]}; "
                    "the tool never fills gaps",
                )
    warnings_tr: list[str] = []
    if first > 0 or last < len(window) - 1:
        warnings_tr.append(EDGE_TRIM_WARNING_TR)
    span_months = window_months[first:last + 1]

    runtime = runtime_semantics(context)
    semantics = {
        column: resolve_semantics(column, context.repo_root, runtime)
        for column in (cause, effect)
    }
    for column, item in semantics.items():
        if item is None:
            raise ScriptExecutionError(
                "arguments_invalid",
                f"{column} is neither a registered series nor derived from one",
            )
    origins: dict[str, str] = {}
    series: dict[str, _Series] = {}
    for column in (cause, effect):
        kind, origin = choose_transform(
            column, params.transform, semantics[column], auto_transform_for_association
        )
        origins[column] = origin
        values = [float(raw[column][offset]) for offset in range(first, last + 1)]  # type: ignore[arg-type]
        transformed = apply_transform(values, kind)
        keep = [offset for offset in range(len(values)) if offset > 0 or kind == "none"]
        for offset in keep:
            if transformed[offset] is None:
                raise ScriptExecutionError(
                    "transform_undefined", f"{kind} is undefined for {column} at {span_months[offset]}"
                )
        series[column] = _Series(
            [span_months[offset] for offset in keep],
            [float(transformed[offset]) for offset in keep],  # type: ignore[arg-type]
            kind,
        )
        if kind != "none":
            warnings_tr.append(transform_warning_tr(column, kind))

    # Guards, in the fixed order. The first failure ends the analysis.
    guards: list[dict[str, object]] = []
    failed_guard: str | None = None
    aligned = _align(series[cause], series[effect])
    n = len(aligned[0])
    guards.append({"name": "overlap", "passed": n >= MIN_OVERLAP, "detail": {"n": n}})
    if n < MIN_OVERLAP:
        failed_guard = "overlap"
    else:
        constant = {
            column: _variance(values) == 0.0
            for column, values in ((cause, aligned[1]), (effect, aligned[2]))
        }
        guards.append({
            "name": "constant", "passed": not any(constant.values()),
            "detail": {"constant_columns": [column for column, flag in constant.items() if flag]},
        })
        if any(constant.values()):
            failed_guard = "constant"
    if failed_guard is None:
        adf: dict[str, list[float]] = {cause: [], effect: []}
        extra_diff = False
        for column in (cause, effect):
            p_value = _adf_p(list(series[column].by_month.values()))
            adf[column].append(p_value)
            if p_value >= ADF_ALPHA:
                series[column] = series[column].difference()
                extra_diff = True
                adf[column].append(_adf_p(list(series[column].by_month.values())))
        stationary = all(values[-1] < ADF_ALPHA for values in adf.values())
        guards.append({
            "name": "stationarity", "passed": stationary,
            "detail": {"adf_p_values": adf, "alpha": ADF_ALPHA},
        })
        if extra_diff:
            warnings_tr.append(EXTRA_DIFF_WARNING_TR)
        if not stationary:
            failed_guard = "stationarity"
        aligned = _align(series[cause], series[effect])
        n = len(aligned[0])
    final_transforms = {"cause": series[cause].transform, "effect": series[effect].transform}
    alpha = ALPHA / params.max_lag

    lags: list[dict[str, object]] = []
    best_lag: int | None = None
    robust = False
    robustness: dict[str, object] = {}
    if failed_guard is None:
        scan = _scan(aligned[1], aligned[2], params.max_lag)
        if scan["granger_max_lag"] < params.max_lag:
            warnings_tr.append(GRANGER_LIMITED_WARNING_TR)
        lags = scan["lags"]
        best_lag = _best_lag(lags)
        best = lags[best_lag]
        reruns = {
            "minus_first_6": _rerun_drop_first(aligned, params.max_lag, best_lag),
            "minus_top2_outliers": _rerun_drop_outliers(aligned, params.max_lag, best_lag),
        }
        robust = all(
            item["computable"]
            and item["best_lag_notable"] == best["notable"]
            and item["best_lag_significant"] == best["significant"]
            for item in reruns.values()
        )
        robustness = reruns
        if not robust:
            warnings_tr.append(NOT_ROBUST_WARNING_TR)
    else:
        warnings_tr.append(GUARD_FAILED_WARNING_TR[failed_guard])

    grade, verdict_rule = _verdict(failed_guard, lags, best_lag, robust, params.claim_level)
    if params.claim_level == "causal":
        warnings_tr.append(CONFOUNDER_WARNING_TR)
    status = (
        ExecutionStatus.INCONCLUSIVE
        if grade in (EvidenceGrade.NOT_TESTABLE, EvidenceGrade.INCONCLUSIVE)
        else ExecutionStatus.OK
    )

    summary: dict[str, object] = {
        "cause_column": cause,
        "effect_column": effect,
        "transforms": final_transforms,
        "n": n,
        "max_lag": params.max_lag,
        "alpha": round(alpha, P_DECIMALS),
        "guards": [{"name": item["name"], "passed": item["passed"]} for item in guards],
        "failed_guard": failed_guard,
        "lags": [
            {"k": item["k"], "ccf": item["ccf"], "granger_p": item["granger_p"]} for item in lags
        ],
        "notable_lags": [item["k"] for item in lags if item["notable"]],
        "significant_lags": [item["k"] for item in lags if item["significant"]],
        "best_lag": best_lag,
        "robust": robust,
        "grade": grade.value,
        "claim_level": params.claim_level,
    }
    series_ids, sources = evidence_binding(
        [cause, effect], context.repo_root, runtime
    )
    evidence_id = f"lagged-association-{cause}-{effect}-v1"
    evidence: dict[str, object] = {
        "evidence_id": evidence_id,
        "dataset_sha256": active_dataset_sha256(context),
        "input_table_sha256": table_sha256(rows),
        "parent": context.active_artifact.model_dump(mode="json"),
        "series_ids": series_ids,
        "cause_column": cause,
        "effect_column": effect,
        "hypothesis_tr": params.hypothesis_tr,
        "claim_level": params.claim_level,
        "transforms": final_transforms,
        "transform_origin": origins,
        "method": METHOD,
        "params": {
            "max_lag": params.max_lag,
            "alpha": alpha,
            "alpha_family": ALPHA,
            "band_z": BAND_Z,
            "adf_alpha": ADF_ALPHA,
            "min_overlap": MIN_OVERLAP,
            "robustness": {
                "drop_first_months": ROBUSTNESS_DROP_FIRST,
                "drop_effect_outliers": ROBUSTNESS_DROP_OUTLIERS,
            },
        },
        "window": {"start": start, "end": end},
        "analysed_span": {"start": span_months[0], "end": span_months[-1]},
        "n": n,
        "guards": guards,
        "failed_guard": failed_guard,
        "lags": lags,
        "best_lag": best_lag,
        "robustness": robustness,
        "robust": robust,
        "grade": grade.value,
        "verdict_rule": verdict_rule,
        **inherited_runtime_evidence(context),
    }
    return RecipePayload(
        result=ScriptResult(
            status=status,
            script_ref=SCRIPT_REF,
            summary=summary,
            evidence_ids=[evidence_id],
            sources=sources,
            warnings_tr=warnings_tr,
        ),
        answer_tr=DISCLAIMER_TR,
        # The table is passed through untouched; the version chain still advances.
        table_rows=[dict(row) for row in rows],
        evidence=evidence,
    )


def _align(cause: _Series, effect: _Series) -> tuple[list[str], list[float], list[float]]:
    months = [month for month in cause.by_month if month in effect.by_month]
    return months, [cause.by_month[m] for m in months], [effect.by_month[m] for m in months]


def _variance(values: list[float]) -> float:
    mean = sum(values) / len(values)
    return sum((value - mean) ** 2 for value in values) / len(values)


def _adf_p(values: list[float]) -> float:
    if _variance(values) == 0.0:
        return 1.0
    with _warnings.catch_warnings():
        _warnings.simplefilter("ignore")
        return float(adfuller(np.asarray(values, dtype=float), autolag="AIC")[1])


def _pearson(x: list[float], y: list[float]) -> float:
    if len(x) < 3 or _variance(x) == 0.0 or _variance(y) == 0.0:
        return 0.0
    return float(np.corrcoef(np.asarray(x), np.asarray(y))[0, 1])


def _ccf(
    cause: list[float | None], effect: list[float | None], max_lag: int
) -> list[tuple[int, float, int]]:
    """`(k, r, pairs)` for k = 0..max_lag over the pairs where both sides are present."""

    out: list[tuple[int, float, int]] = []
    for k in range(max_lag + 1):
        xs = [
            (cause[t], effect[t + k])
            for t in range(len(cause) - k)
            if cause[t] is not None and effect[t + k] is not None
        ]
        out.append((k, _pearson([a for a, _ in xs], [b for _, b in xs]), len(xs)))  # type: ignore[misc]
    return out


def _granger(effect: list[float], cause: list[float], max_lag: int) -> tuple[dict[int, float], int]:
    """`ssr_ftest` p per lag, with the lag ceiling statsmodels can afford at this n."""

    n = len(effect)
    ceiling = min(max_lag, (n - 2) // 3)
    if ceiling < 1:
        return {}, 0
    # statsmodels 0.15 dropped `verbose` and prints every lag's table to
    # stdout unconditionally. The CLI's `--json` output is stdout, so the
    # tables must be swallowed here or the answer document is not JSON.
    with _warnings.catch_warnings(), contextlib.redirect_stdout(io.StringIO()):
        _warnings.simplefilter("ignore")
        results = grangercausalitytests(
            np.column_stack([np.asarray(effect), np.asarray(cause)]), maxlag=ceiling
        )
    return {int(k): float(results[k][0]["ssr_ftest"][1]) for k in results}, ceiling


def _scan(
    cause: list[float | None], effect: list[float | None], max_lag: int,
    granger_series: tuple[list[float], list[float]] | None = None,
) -> dict[str, object]:
    """Cross-correlation and Granger p for every lag, with the decision flags."""

    if granger_series is None:
        granger_series = ([v for v in effect if v is not None], [v for v in cause if v is not None])
    p_values, ceiling = _granger(granger_series[0], granger_series[1], max_lag)
    alpha = ALPHA / max_lag
    lags: list[dict[str, object]] = []
    for k, r, pairs in _ccf(cause, effect, max_lag):
        band = BAND_Z / math.sqrt(pairs) if pairs else float("inf")
        p_value = p_values.get(k)
        lags.append({
            "k": k,
            "ccf": round(r, CCF_DECIMALS),
            "pairs": pairs,
            "band": round(band, CCF_DECIMALS),
            "notable": abs(r) > band,
            "granger_p": None if p_value is None else round(p_value, P_DECIMALS),
            "significant": p_value is not None and p_value < alpha,
        })
    return {"lags": lags, "granger_max_lag": ceiling}


def _best_lag(lags: list[dict[str, object]]) -> int:
    notable = [item for item in lags if item["notable"]]
    pool = notable or lags
    return int(max(pool, key=lambda item: (abs(float(item["ccf"])), -int(item["k"])))["k"])


def _rerun_drop_first(
    aligned: tuple[list[str], list[float], list[float]], max_lag: int, best_lag: int
) -> dict[str, object]:
    months, cause, effect = aligned
    cut = ROBUSTNESS_DROP_FIRST
    if len(months) - cut < MIN_OVERLAP:
        return {"computable": False, "n": len(months) - cut, "reason": "overlap_below_minimum"}
    scan = _scan(list(cause[cut:]), list(effect[cut:]), max_lag)
    best = scan["lags"][best_lag]
    return {
        "computable": True, "n": len(months) - cut, "dropped_months": months[:cut],
        "best_lag_notable": best["notable"], "best_lag_significant": best["significant"],
        "best_lag_ccf": best["ccf"], "best_lag_granger_p": best["granger_p"],
    }


def _rerun_drop_outliers(
    aligned: tuple[list[str], list[float], list[float]], max_lag: int, best_lag: int
) -> dict[str, object]:
    months, cause, effect = aligned
    scores = robust_zscore(list(effect))
    order = sorted(range(len(effect)), key=lambda i: (-abs(float(scores[i] or 0.0)), i))
    dropped = sorted(order[:ROBUSTNESS_DROP_OUTLIERS])
    keep = [i for i in range(len(effect)) if i not in dropped]
    if len(keep) < MIN_OVERLAP:
        return {"computable": False, "n": len(keep), "reason": "overlap_below_minimum"}
    holed_cause: list[float | None] = [cause[i] if i in keep else None for i in range(len(cause))]
    holed_effect: list[float | None] = [effect[i] if i in keep else None for i in range(len(effect))]
    run = _longest_run(keep)
    granger_ceiling_ok = (len(run) - 2) // 3 >= 1
    if not granger_ceiling_ok:
        return {"computable": False, "n": len(keep), "reason": "no_contiguous_run_for_granger"}
    scan = _scan(
        holed_cause, holed_effect, max_lag,
        granger_series=([effect[i] for i in run], [cause[i] for i in run]),
    )
    best = scan["lags"][best_lag]
    return {
        "computable": True, "n": len(keep), "dropped_months": [months[i] for i in dropped],
        "granger_run": {"start": months[run[0]], "end": months[run[-1]], "n": len(run)},
        "best_lag_notable": best["notable"], "best_lag_significant": best["significant"],
        "best_lag_ccf": best["ccf"], "best_lag_granger_p": best["granger_p"],
    }


def _longest_run(indices: list[int]) -> list[int]:
    best: list[int] = []
    current: list[int] = []
    for index in indices:
        if current and index == current[-1] + 1:
            current.append(index)
        else:
            current = [index]
        if len(current) > len(best):
            best = current
    return best


def _verdict(
    failed_guard: str | None,
    lags: list[dict[str, object]],
    best_lag: int | None,
    robust: bool,
    claim_level: str,
) -> tuple[EvidenceGrade, str]:
    """The one table that turns findings into a grade. Every path ends here."""

    if failed_guard is not None:
        return EvidenceGrade.NOT_TESTABLE, f"guard_failed:{failed_guard}"
    any_notable = any(item["notable"] for item in lags)
    any_significant = any(item["significant"] for item in lags)
    if not any_notable and not any_significant:
        return EvidenceGrade.INCONCLUSIVE, "no_notable_no_significant"
    best = lags[best_lag] if best_lag is not None else {}
    if best.get("notable") and best.get("significant") and robust:
        if claim_level == "association":
            return EvidenceGrade.HYPOTHESIS_SUPPORTED, "best_lag_notable_significant_robust:association"
        return EvidenceGrade.CAUSAL_CLAIM_NOT_IDENTIFIED, "best_lag_notable_significant_robust:causal"
    return EvidenceGrade.WEAK_ASSOCIATION, "association_without_robust_significance"


DEFINITION = recipe_definition(
    script_ref=SCRIPT_REF,
    name_tr="Gecikmeli ilişki taraması",
    description_tr=(
        "İki seri arasında gecikmeli ilişkiyi varsayım kontrolleriyle tarar ve "
        "dereceli bir hüküm verir. Nedensellik kanıtlamaz."
    ),
    params_model=LaggedAssociationParams,
    handler=analyze_lagged_association,
    requirement_ids=("R_lagged_association",),
    verifier_ids=(
        "causality.recompute", "causality.table_unchanged",
        "causality.vocabulary", "common.evidence_binding", "common.series_binding",
    ),
    verified_value_extractor=lagged_association_values,
    claim_renderer=analytics_claim,
    caveat_provider=finding_caveats,
    public_tool="causality",
    domain="core",
    input_kind="active_artifact",
    capability_categories=("zaman serileri arası ilişki",),
    claimable_statuses=frozenset({ExecutionStatus.OK, ExecutionStatus.INCONCLUSIVE}),
    requires_active_artifact=True,
)
