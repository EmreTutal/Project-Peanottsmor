"""Property checks for the lagged_association result.

`causality.recompute` walks the whole method again from the published rows:
the recorded transforms, the three guards in order, the cross-correlation
and Granger p at every lag, the two robustness reruns and the verdict table.
`causality.table_unchanged` proves the tool added nothing and changed nothing.
`causality.vocabulary` proves nothing the user will read states a cause.

Nothing here imports the recipe or the shared primitives; `statsmodels` and
`numpy` are the oracles both sides call.
"""

from __future__ import annotations

import contextlib
import io
import math
import warnings as _warnings

import numpy as np
from statsmodels.tsa.stattools import adfuller, grangercausalitytests

from ..contracts import EvidenceGrade
from ..contracts.orchestration import VerificationCheck
from .base import VerificationInput, failed, passed


RECOMPUTE_ID = "causality.recompute"
TABLE_UNCHANGED_ID = "causality.table_unchanged"
VOCABULARY_ID = "causality.vocabulary"

FORBIDDEN_TR = ("neden olur", "nedeniyle", "yol açar", "sebep olur")
MIN_OVERLAP = 36
ALPHA = 0.05
ADF_ALPHA = 0.05
BAND_Z = 1.96
DROP_FIRST = 6
DROP_OUTLIERS = 2
CCF_TOLERANCE = 1e-3
P_TOLERANCE = 1e-4
MAD_TO_SIGMA = 1.4826
GRADES = {grade.value for grade in EvidenceGrade}


def verify_recompute(data: VerificationInput) -> VerificationCheck:
    """Re-run guards, lags, reruns and the verdict from the published columns."""
    rule = (
        "Kayıtlı dönüşümlerle korelasyon, Granger p, kararlılık ve hüküm yeniden "
        "hesaplandığında özetle aynı çıkmalı"
    )
    try:
        spec = _summary_spec(data.summary)
    except ValueError as exc:
        return failed(RECOMPUTE_ID, rule, failure_code="summary_incomplete", observed=str(exc))

    try:
        span = _span(
            data.table_rows, spec["cause"], spec["effect"],
            data.arguments.get("start_month"), data.arguments.get("end_month"),
        )
    except ValueError as exc:
        return failed(RECOMPUTE_ID, rule, failure_code="window_unreadable", observed=str(exc))
    months = [month for month, _, _ in span]
    cause_base, cause_kind = _base(spec["transforms"]["cause"])
    effect_base, effect_kind = _base(spec["transforms"]["effect"])
    cause = _series(months, [c for _, c, _ in span], cause_base)
    effect = _series(months, [e for _, _, e in span], effect_base)
    if cause is None or effect is None:
        return failed(
            RECOMPUTE_ID, rule, failure_code="window_unreadable",
            observed="dönüşüm pencere içinde tanımsız",
        )

    # Guards in the recorded order, deciding the final transforms as the recipe did.
    failed_guard: str | None = None
    aligned = _align(cause, effect)
    if len(aligned[0]) < MIN_OVERLAP:
        failed_guard = "overlap"
    elif _variance(aligned[1]) == 0.0 or _variance(aligned[2]) == 0.0:
        failed_guard = "constant"
    else:
        final: dict[str, tuple[dict[str, float], str]] = {}
        for name, item, kind in (("cause", cause, cause_kind), ("effect", effect, effect_kind)):
            if _adf_p(list(item.values())) >= ADF_ALPHA:
                item = _difference(item)
                kind = f"{kind}+diff"
                if _adf_p(list(item.values())) >= ADF_ALPHA:
                    failed_guard = "stationarity"
            final[name] = (item, kind)
        cause, cause_kind = final["cause"]
        effect, effect_kind = final["effect"]
        aligned = _align(cause, effect)
    if {"cause": cause_kind, "effect": effect_kind} != spec["transforms"]:
        return failed(
            RECOMPUTE_ID, rule, failure_code="transforms_mismatch",
            observed=f"hesaplanan {cause_kind}/{effect_kind}, özet {spec['transforms']}",
        )
    if failed_guard != spec["failed_guard"]:
        return failed(
            RECOMPUTE_ID, rule, failure_code="guard_mismatch",
            observed=f"hesaplanan {failed_guard!r}, özet {spec['failed_guard']!r}",
        )
    n = len(aligned[0])
    if n != spec["n"]:
        return failed(
            RECOMPUTE_ID, rule, failure_code="observation_count_mismatch",
            observed=f"{n} ortak ay hesaplandı, {spec['n']} iddia edildi",
        )

    max_lag = spec["max_lag"]
    alpha = ALPHA / max_lag
    if abs(alpha - spec["alpha"]) > P_TOLERANCE:
        return failed(RECOMPUTE_ID, rule, failure_code="alpha_mismatch", observed=str(spec["alpha"]))
    lags: list[dict[str, object]] = []
    best_lag: int | None = None
    robust = False
    if failed_guard is None:
        lags = _scan(list(aligned[1]), list(aligned[2]), max_lag, (aligned[2], aligned[1]))
        if len(lags) != len(spec["lags"]):
            return failed(
                RECOMPUTE_ID, rule, failure_code="lags_mismatch",
                observed=f"{len(lags)} gecikme hesaplandı, {len(spec['lags'])} listelendi",
            )
        for mine, theirs in zip(lags, spec["lags"]):
            if mine["k"] != theirs["k"] or abs(float(mine["ccf"]) - float(theirs["ccf"])) > CCF_TOLERANCE:
                return failed(
                    RECOMPUTE_ID, rule, failure_code="lags_mismatch",
                    observed=f"gecikme {theirs['k']}: ccf {theirs['ccf']} / hesaplanan {mine['ccf']}",
                )
            p_mine, p_theirs = mine["granger_p"], theirs["granger_p"]
            if (p_mine is None) != (p_theirs is None) or (
                p_mine is not None and abs(float(p_mine) - float(p_theirs)) > P_TOLERANCE
            ):
                return failed(
                    RECOMPUTE_ID, rule, failure_code="lags_mismatch",
                    observed=f"gecikme {theirs['k']}: p {p_theirs} / hesaplanan {p_mine}",
                )
        notable = [item["k"] for item in lags if item["notable"]]
        significant = [item["k"] for item in lags if item["significant"]]
        if notable != spec["notable_lags"] or significant != spec["significant_lags"]:
            return failed(
                RECOMPUTE_ID, rule, failure_code="flags_mismatch",
                observed=f"kayda değer {notable}, anlamlı {significant}",
            )
        best_lag = _best_lag(lags)
        if best_lag != spec["best_lag"]:
            return failed(
                RECOMPUTE_ID, rule, failure_code="best_lag_mismatch",
                observed=f"hesaplanan {best_lag}, özet {spec['best_lag']}",
            )
        best = lags[best_lag]
        reruns = (
            _rerun_drop_first(aligned, max_lag, best_lag),
            _rerun_drop_outliers(aligned, max_lag, best_lag),
        )
        robust = all(
            item is not None
            and item["notable"] == best["notable"]
            and item["significant"] == best["significant"]
            for item in reruns
        )
        if robust != spec["robust"]:
            return failed(
                RECOMPUTE_ID, rule, failure_code="robustness_mismatch",
                observed=f"hesaplanan {robust}, özet {spec['robust']}",
            )
    elif spec["lags"] or spec["best_lag"] is not None or spec["robust"]:
        return failed(
            RECOMPUTE_ID, rule, failure_code="lags_mismatch",
            observed="koruma başarısızken gecikme sonucu listelenmiş",
        )

    grade = _verdict(failed_guard, lags, best_lag, robust, spec["claim_level"])
    if grade.value != spec["grade"]:
        return failed(
            RECOMPUTE_ID, rule, failure_code="grade_mismatch",
            observed=f"hesaplanan {grade.value}, özet {spec['grade']}",
        )
    return passed(
        RECOMPUTE_ID, rule,
        observed=f"{n} ortak ay, en iyi gecikme {best_lag}, hüküm {grade.value}",
    )


def verify_table_unchanged(data: VerificationInput) -> VerificationCheck:
    """The published table is the parent table, cell for cell and column for column."""
    rule = "Tablo önceki sürümle sütun sırası ve her hücre dahil birebir aynı olmalı"
    if data.parent_rows is None:
        return failed(
            TABLE_UNCHANGED_ID, rule, failure_code="missing_active_artifact",
            observed="devam edilecek tablo yok",
        )
    if len(data.parent_rows) != len(data.table_rows):
        return failed(
            TABLE_UNCHANGED_ID, rule, failure_code="row_count_changed",
            observed=f"{len(data.table_rows)} satır, önceki {len(data.parent_rows)} satır",
        )
    if data.columns != data.parent_columns:
        return failed(
            TABLE_UNCHANGED_ID, rule, failure_code="columns_changed",
            observed=f"{len(data.columns)} sütun, önceki {len(data.parent_columns)} sütun",
        )
    for index, (original, produced) in enumerate(zip(data.parent_rows, data.table_rows)):
        for name in data.parent_columns:
            if _cell_text(original[name]) != _cell_text(produced.get(name)):
                return failed(
                    TABLE_UNCHANGED_ID, rule, failure_code="cell_changed",
                    observed=f"{index}. satırda {name} değeri değişti",
                )
    return passed(TABLE_UNCHANGED_ID, rule, observed=f"{len(data.table_rows)} satır aynı")


def verify_vocabulary(data: VerificationInput) -> VerificationCheck:
    """No causal phrase in what the user will read; the grade is a registered one."""
    rule = (
        "Uyarılar nedensellik ifadesi içermemeli; hüküm yalnız EvidenceGrade "
        "değerlerinden biri olmalı"
    )
    grade = data.summary.get("grade")
    if grade not in GRADES:
        return failed(
            VOCABULARY_ID, rule, failure_code="grade_not_registered", observed=str(grade)
        )
    if data.summary.get("claim_level") not in {"association", "causal"}:
        return failed(
            VOCABULARY_ID, rule, failure_code="claim_level_invalid",
            observed=str(data.summary.get("claim_level")),
        )
    for text in data.warnings_tr:
        lowered = text.casefold()
        hit = next((phrase for phrase in FORBIDDEN_TR if phrase in lowered), None)
        if hit is not None:
            return failed(
                VOCABULARY_ID, rule, failure_code="causal_vocabulary",
                observed=f"yasaklı ifade: {hit!r}",
            )
    return passed(VOCABULARY_ID, rule, observed=f"hüküm {grade}, {len(data.warnings_tr)} uyarı temiz")


def _summary_spec(summary: dict[str, object]) -> dict[str, object]:
    def text(name: str) -> str:
        value = summary.get(name)
        if not isinstance(value, str) or not value:
            raise ValueError(f"{name} eksik")
        return value

    def count(name: str) -> int:
        value = summary.get(name)
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise ValueError(f"{name} eksik")
        return value

    transforms = summary.get("transforms")
    if not isinstance(transforms, dict) or set(transforms) != {"cause", "effect"}:
        raise ValueError("transforms eksik")
    for value in transforms.values():
        _base(str(value))
    failed_guard = summary.get("failed_guard")
    if failed_guard is not None and failed_guard not in {"overlap", "constant", "stationarity"}:
        raise ValueError("failed_guard tanınmadı")
    lags = summary.get("lags")
    if not isinstance(lags, list) or any(
        not isinstance(item, dict) or any(key not in item for key in ("k", "ccf", "granger_p"))
        for item in lags
    ):
        raise ValueError("lags biçimi bozuk")
    for name in ("notable_lags", "significant_lags"):
        if not isinstance(summary.get(name), list):
            raise ValueError(f"{name} eksik")
    best_lag = summary.get("best_lag")
    if best_lag is not None and (isinstance(best_lag, bool) or not isinstance(best_lag, int)):
        raise ValueError("best_lag eksik")
    if not isinstance(summary.get("robust"), bool):
        raise ValueError("robust eksik")
    alpha = summary.get("alpha")
    if isinstance(alpha, bool) or not isinstance(alpha, (int, float)):
        raise ValueError("alpha eksik")
    return {
        "cause": text("cause_column"),
        "effect": text("effect_column"),
        "transforms": {"cause": str(transforms["cause"]), "effect": str(transforms["effect"])},
        "n": count("n"),
        "max_lag": count("max_lag"),
        "alpha": float(alpha),
        "failed_guard": failed_guard,
        "lags": lags,
        "notable_lags": list(summary["notable_lags"]),  # type: ignore[arg-type]
        "significant_lags": list(summary["significant_lags"]),  # type: ignore[arg-type]
        "best_lag": best_lag,
        "robust": bool(summary["robust"]),
        "grade": text("grade"),
        "claim_level": text("claim_level"),
    }


def _base(transform: str) -> tuple[str, str]:
    """`"pct_change+diff"` -> base kind `"pct_change"`, recorded label as given."""
    base = transform.split("+")[0]
    if base not in {"none", "pct_change", "log_diff", "diff"}:
        raise ValueError(f"bilinmeyen dönüşüm {transform!r}")
    extra = transform[len(base):]
    if extra not in {"", "+diff"}:
        raise ValueError(f"bilinmeyen dönüşüm {transform!r}")
    return base, base


def _span(
    rows: tuple[dict[str, object], ...],
    cause: str,
    effect: str,
    start: object,
    end: object,
) -> list[tuple[str, float, float]]:
    """Window rows trimmed to the months where both columns are observed.

    Leading and trailing months with only one side present are dropped, as
    the recipe does; a hole inside that span is unreadable, never filled.
    """
    cells: list[tuple[str, str, str]] = []
    for row in rows:
        month = _month_key(row)
        if isinstance(start, str) and month < start:
            continue
        if isinstance(end, str) and month > end:
            continue
        for column in (cause, effect):
            if column not in row:
                raise ValueError(f"{column} sütunu yok")
        cells.append((month, _cell_text(row[cause]), _cell_text(row[effect])))
    present = [index for index, (_, c, e) in enumerate(cells) if c != "" and e != ""]
    if not present:
        raise ValueError("iki serinin ortak gözlemi yok")
    out: list[tuple[str, float, float]] = []
    for month, c_text, e_text in cells[present[0]:present[-1] + 1]:
        values: list[float] = []
        for column, text in ((cause, c_text), (effect, e_text)):
            if text == "":
                raise ValueError(f"{month} için {column} boş")
            try:
                value = float(text)
            except ValueError as exc:
                raise ValueError(f"{month} için {column} sayı değil") from exc
            if math.isnan(value):
                raise ValueError(f"{month} için {column} boş")
            values.append(value)
        out.append((month, values[0], values[1]))
    return out


def _series(months: list[str], values: list[float], kind: str) -> dict[str, float] | None:
    if kind == "none":
        return dict(zip(months, values))
    out: dict[str, float] = {}
    for month, previous, current in zip(months[1:], values, values[1:]):
        if kind == "diff":
            out[month] = current - previous
        elif kind == "pct_change":
            if previous == 0:
                return None
            out[month] = (current - previous) / previous * 100.0
        else:
            if previous <= 0 or current <= 0:
                return None
            out[month] = math.log(current) - math.log(previous)
    return out


def _difference(series: dict[str, float]) -> dict[str, float]:
    months = list(series)
    values = list(series.values())
    return dict(zip(months[1:], [b - a for a, b in zip(values, values[1:])]))


def _align(cause: dict[str, float], effect: dict[str, float]) -> tuple[list[str], list[float], list[float]]:
    months = [month for month in cause if month in effect]
    return months, [cause[m] for m in months], [effect[m] for m in months]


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


def _granger(effect: list[float], cause: list[float], max_lag: int) -> dict[int, float]:
    ceiling = min(max_lag, (len(effect) - 2) // 3)
    if ceiling < 1:
        return {}
    # statsmodels 0.15 dropped `verbose` and prints every lag's table to
    # stdout unconditionally. The CLI's `--json` output is stdout, so the
    # tables must be swallowed here or the answer document is not JSON.
    with _warnings.catch_warnings(), contextlib.redirect_stdout(io.StringIO()):
        _warnings.simplefilter("ignore")
        results = grangercausalitytests(
            np.column_stack([np.asarray(effect), np.asarray(cause)]), maxlag=ceiling
        )
    return {int(k): float(results[k][0]["ssr_ftest"][1]) for k in results}


def _scan(
    cause: list[float | None], effect: list[float | None], max_lag: int,
    granger_series: tuple[list[float], list[float]],
) -> list[dict[str, object]]:
    p_values = _granger(list(granger_series[0]), list(granger_series[1]), max_lag)
    alpha = ALPHA / max_lag
    lags: list[dict[str, object]] = []
    for k in range(max_lag + 1):
        pairs = [
            (cause[t], effect[t + k])
            for t in range(len(cause) - k)
            if cause[t] is not None and effect[t + k] is not None
        ]
        r = _pearson([a for a, _ in pairs], [b for _, b in pairs])  # type: ignore[misc]
        band = BAND_Z / math.sqrt(len(pairs)) if pairs else float("inf")
        p_value = p_values.get(k)
        lags.append({
            "k": k, "ccf": round(r, 3), "notable": abs(r) > band,
            "granger_p": None if p_value is None else round(p_value, 4),
            "significant": p_value is not None and p_value < alpha,
        })
    return lags


def _best_lag(lags: list[dict[str, object]]) -> int:
    pool = [item for item in lags if item["notable"]] or lags
    return int(max(pool, key=lambda item: (abs(float(item["ccf"])), -int(item["k"])))["k"])


def _rerun_drop_first(aligned, max_lag: int, best_lag: int) -> dict[str, object] | None:
    _, cause, effect = aligned
    if len(cause) - DROP_FIRST < MIN_OVERLAP:
        return None
    c, e = list(cause[DROP_FIRST:]), list(effect[DROP_FIRST:])
    return _scan(c, e, max_lag, (e, c))[best_lag]


def _rerun_drop_outliers(aligned, max_lag: int, best_lag: int) -> dict[str, object] | None:
    _, cause, effect = aligned
    centre = _median(effect)
    scale = MAD_TO_SIGMA * _median([abs(v - centre) for v in effect])
    scores = [0.0 if scale == 0 else (v - centre) / scale for v in effect]
    order = sorted(range(len(effect)), key=lambda i: (-abs(scores[i]), i))
    dropped = set(order[:DROP_OUTLIERS])
    keep = [i for i in range(len(effect)) if i not in dropped]
    if len(keep) < MIN_OVERLAP:
        return None
    run = _longest_run(keep)
    if (len(run) - 2) // 3 < 1:
        return None
    holed_cause = [cause[i] if i in keep else None for i in range(len(cause))]
    holed_effect = [effect[i] if i in keep else None for i in range(len(effect))]
    return _scan(
        holed_cause, holed_effect, max_lag, ([effect[i] for i in run], [cause[i] for i in run])
    )[best_lag]


def _longest_run(indices: list[int]) -> list[int]:
    best: list[int] = []
    current: list[int] = []
    for index in indices:
        current = [*current, index] if current and index == current[-1] + 1 else [index]
        if len(current) > len(best):
            best = current
    return best


def _verdict(failed_guard, lags, best_lag, robust, claim_level) -> EvidenceGrade:
    if failed_guard is not None:
        return EvidenceGrade.NOT_TESTABLE
    if not any(item["notable"] for item in lags) and not any(item["significant"] for item in lags):
        return EvidenceGrade.INCONCLUSIVE
    best = lags[best_lag] if best_lag is not None else {}
    if best.get("notable") and best.get("significant") and robust:
        if claim_level == "association":
            return EvidenceGrade.HYPOTHESIS_SUPPORTED
        return EvidenceGrade.CAUSAL_CLAIM_NOT_IDENTIFIED
    return EvidenceGrade.WEAK_ASSOCIATION


def _median(values: list[float]) -> float:
    ordered = sorted(values)
    middle = len(ordered) // 2
    return ordered[middle] if len(ordered) % 2 else (ordered[middle - 1] + ordered[middle]) / 2


def _cell_text(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and math.isnan(value):
        return ""
    return str(value)


def _month_key(row: dict[str, object]) -> str:
    """`2021-01-01` or `2021-01` -> `2021-01`, from `month_start` or `period`."""
    for key in ("month_start", "period"):
        raw = row.get(key)
        if isinstance(raw, str) and len(raw) >= 7:
            return raw[:7]
    raise ValueError(f"ay anahtarı okunamadı: {row.get('month_start', row.get('period'))!r}")
