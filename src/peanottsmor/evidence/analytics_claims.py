"""Answer templates for the analytics tools, built only from verified values.

`claims.py` owns the policy: which scripts may render, which verifiers must
have passed, and that no unverified number reaches the user. This module owns
the wording for the analytics scripts so that the policy file stays short as
tools are added. It raises `ValueError` for a value it needs but was not
given; the caller turns that into `UnsafeSynthesis`.

`ANALYTICS_RENDERERS` maps a script id to its requirement id, the verifiers
that must have passed, and the template function. `claims.py` dispatches on
it, so registering a new analytics script here is the whole renderer change.
"""

from __future__ import annotations

import re
from collections.abc import Callable

from ..contracts import EvidenceGrade, ExecutionStatus, ScriptResult, VerifiedValue


Rendered = tuple[str, tuple[str, ...], list[str], EvidenceGrade]
Renderer = Callable[[dict[str, VerifiedValue], ScriptResult, dict[EvidenceGrade, str]], Rendered]

CHANGE_POINT_REQUIREMENT_ID = "R_change_points"
CHANGE_POINT_REQUIRED_VERIFIERS: frozenset[str] = frozenset(
    {
        "change_point.recompute",
        "change_point.parent_columns_unchanged",
        "change_point.regime_column_wellformed",
        "common.evidence_binding",
        "common.series_binding",
    }
)
CHANGE_POINT_CAUSE_CAVEAT_TR = "Kırılma tarihi tek başına neden göstermez."
CHANGE_POINT_TRUNCATED_CAVEAT_TR = (
    "Kırılma adayı sayısı özet sınırını aştı; dönem ortalamaları burada listelenmedi, "
    "tam liste kanıt dosyasındadır."
)

ANOMALY_REQUIREMENT_ID = "R_anomalies"
ANOMALY_REQUIRED_VERIFIERS: frozenset[str] = frozenset(
    {
        "anomaly.recompute",
        "anomaly.parent_columns_unchanged",
        "anomaly.flag_column_wellformed",
        "common.evidence_binding",
        "common.series_binding",
    }
)
ANOMALY_CAVEAT_TR = "Aykırı değer tek başına hata veya neden anlamına gelmez."
ANOMALY_TRUNCATED_CAVEAT_TR = (
    "Aykırı ay sayısı özet sınırını aştı; yalnız en belirgin olanlar listelendi, "
    "tam liste kanıt dosyasındadır."
)
_DIRECTION_TR = {"up": "yukarı", "down": "aşağı"}

LAGGED_REQUIREMENT_ID = "R_lagged_association"
LAGGED_REQUIRED_VERIFIERS: frozenset[str] = frozenset(
    {
        "causality.recompute",
        "causality.table_unchanged",
        "causality.vocabulary",
        "common.evidence_binding",
        "common.series_binding",
    }
)
LAGGED_CAVEAT_TR = "Bu sonuç gözlemsel bir ilişki taramasıdır; nedensellik kanıtı değildir."
#: Domain-neutral on purpose, matching analytics/causality.py::CONFOUNDER_WARNING_TR:
#: a general causality tool cannot name which control variables are the
#: relevant omitted ones for an arbitrary pair of columns.
LAGGED_NEED_TR = (
    "Daha güçlü bir hüküm için ilave kontrol değişkenleri ve daha uzun bir ortak "
    "dönem gerekir."
)
#: Phrases that may never reach the user from this tool, whatever the grade.
LAGGED_FORBIDDEN_TR = ("neden olur", "nedeniyle", "yol açar", "sebep olur")
_GRADE_SENTENCE_TR = {
    EvidenceGrade.NOT_TESTABLE: (
        "Varsayım kontrolleri geçilemediği için bu iddia mevcut veriyle test edilemedi."
    ),
    EvidenceGrade.INCONCLUSIVE: "Tarama tutarlı bir yön göstermedi; ilişki kurulamadı.",
    EvidenceGrade.WEAK_ASSOCIATION: (
        "Zayıf bir birliktelik var; anlamlılık veya sağlamlık koşulları tam sağlanmadı."
    ),
    EvidenceGrade.HYPOTHESIS_SUPPORTED: (
        "Bulgular hipotezle tutarlı; bu bir ilişki bulgusudur, etki tahmini değildir."
    ),
    EvidenceGrade.CAUSAL_CLAIM_NOT_IDENTIFIED: (
        "İlişki bulundu ancak gözlemsel veride nedensel etki tanımlanamadı."
    ),
}
_GUARD_TR = {
    "overlap": "iki serinin ortak gözlem sayısı asgari sınırın altında",
    "constant": "serilerden biri sabit",
    "stationarity": "seriler ek farklamadan sonra bile durağan değil",
}
_TRANSFORM_TR = {
    "none": "seviye",
    "pct_change": "aylık yüzde değişim",
    "log_diff": "logaritmik fark",
    "diff": "aylık fark",
}

_MONTH = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
_PERIOD = re.compile(r"^\d{4}-(0[1-9]|1[0-2])(?:-(0[1-9]|[12]\d|3[01]))?$")


def render_change_point(
    values: dict[str, VerifiedValue],
    result: ScriptResult,
    grade_caveats: dict[EvidenceGrade, str],
) -> Rendered:
    """Return `(answer_tr, used_value_names, caveats_tr, grade)` for change_point.

    Every number in the answer is the exact rendering of a verified value:
    the column name, the observation count, the breakpoint counts, each
    breakpoint month and each segment mean. Segment boundaries are described
    through the breakpoint months rather than their own start and end months,
    so no month appears that a verifier did not confirm.
    """

    column = _text(values, "column")
    n_observations = _count(values, "n_observations")
    n_breakpoints = _count(values, "n_breakpoints")
    n_stable = _count(values, "n_stable_breakpoints")
    summary_breakpoints = result.summary.get("breakpoints")
    if not isinstance(summary_breakpoints, list):
        raise ValueError("özet kırılma listesi eksik")
    listed = len(summary_breakpoints)
    months = [_month(values, f"breakpoint_{index}_month") for index in range(1, listed + 1)]
    stable_months = [
        month
        for month, item in zip(months, summary_breakpoints)
        if isinstance(item, dict) and item.get("stable") is True
    ]
    truncated = n_breakpoints > listed
    means = [
        _number(values, f"segment_{index}_mean_original")
        for index in range(1, listed + 2)
    ]
    used = [
        "column", "n_observations", "n_breakpoints", "n_stable_breakpoints",
        *(f"breakpoint_{index}_month" for index in range(1, listed + 1)),
        *(f"segment_{index}_mean_original" for index in range(1, listed + 2)),
    ]

    if result.status is ExecutionStatus.INCONCLUSIVE:
        grade = EvidenceGrade.INCONCLUSIVE
        if n_stable != 0:
            raise ValueError("inconclusive sonuçta kararlı kırılma olamaz")
        body = (
            f"{column} serisinde {n_observations} gözlem incelendi; hassasiyet "
            "kontrolünü geçen kararlı bir kırılma bulunamadı."
        )
        if months:
            body += (
                " Ceza değiştirildiğinde kaybolan kırılma adayları: "
                + ", ".join(months) + "."
            )
    else:
        grade = EvidenceGrade.DESCRIPTIVE
        if n_stable == 0 or (len(stable_months) != n_stable and not truncated):
            raise ValueError("kararlı kırılma sayısı özetle uyuşmuyor")
        body = (
            f"{column} serisinde {n_observations} gözlem üzerinde {n_stable} kararlı "
            f"kırılma bulundu: {', '.join(stable_months)}."
        )
    if months and not truncated:
        body += " Dönem ortalamaları: " + _segment_means(months, means) + "."
    answer = f"{body} {CHANGE_POINT_CAUSE_CAVEAT_TR}"

    caveats = [CHANGE_POINT_CAUSE_CAVEAT_TR, grade_caveats[grade]]
    if truncated:
        caveats.append(CHANGE_POINT_TRUNCATED_CAVEAT_TR)
    return answer, tuple(used), caveats, grade


def render_anomaly(
    values: dict[str, VerifiedValue],
    result: ScriptResult,
    grade_caveats: dict[EvidenceGrade, str],
) -> Rendered:
    """Return `(answer_tr, used_value_names, caveats_tr, grade)` for anomaly.

    The listed months and scores are verified values; the direction word comes
    from the summary, which the verifier checked against the score's sign.
    """

    column = _text(values, "column")
    n_observations = _count(values, "n_observations")
    n_anomalies = _count(values, "n_anomalies")
    listed = result.summary.get("anomalies")
    if not isinstance(listed, list):
        raise ValueError("özet aykırı ay listesi eksik")
    items: list[str] = []
    for index, entry in enumerate(listed, start=1):
        month = _period(values, f"anomaly_{index}_month")
        score = _number(values, f"anomaly_{index}_score")
        direction = _DIRECTION_TR.get(str(entry.get("direction")) if isinstance(entry, dict) else "")
        if direction is None:
            raise ValueError(f"aykırı ay yönü okunamadı: {month}")
        items.append(f"{month} ({direction}, {score})")
    truncated = n_anomalies > len(listed)
    used = [
        "column", "n_observations", "n_anomalies",
        *(f"anomaly_{index}_month" for index in range(1, len(listed) + 1)),
        *(f"anomaly_{index}_score" for index in range(1, len(listed) + 1)),
    ]

    if result.status is ExecutionStatus.INCONCLUSIVE:
        grade = EvidenceGrade.INCONCLUSIVE
        if n_anomalies != 0 or items:
            raise ValueError("inconclusive sonuçta aykırı ay olamaz")
        body = (
            f"{column} serisinde {n_observations} gözlem incelendi; eşik değerinde "
            "aykırı ay bulunamadı."
        )
    else:
        grade = EvidenceGrade.DESCRIPTIVE
        if n_anomalies == 0 or not items:
            raise ValueError("ok sonuçta en az bir aykırı ay olmalı")
        label = "en belirgin olanlar" if truncated else "aykırı aylar"
        body = (
            f"{column} serisinde {n_observations} gözlem üzerinde {n_anomalies} aykırı "
            f"ay bulundu; {label}: {', '.join(items)}."
        )
    answer = f"{body} {ANOMALY_CAVEAT_TR}"
    caveats = [ANOMALY_CAVEAT_TR, grade_caveats[grade]]
    if truncated:
        caveats.append(ANOMALY_TRUNCATED_CAVEAT_TR)
    return answer, tuple(used), caveats, grade


def render_lagged_association(
    values: dict[str, VerifiedValue],
    result: ScriptResult,
    grade_caveats: dict[EvidenceGrade, str],
) -> Rendered:
    """Return `(answer_tr, used_value_names, caveats_tr, grade)` for lagged_association.

    The grade is read back from a verified value and mapped to one fixed
    sentence; the only numbers are the verified overlap, best lag,
    cross-correlation and Granger p. Nothing here may state a cause, and the
    forbidden phrases are checked on the final text as well.
    """

    cause = _text(values, "cause_column")
    effect = _text(values, "effect_column")
    n = _count(values, "n")
    grade_value = _text(values, "grade")
    try:
        grade = EvidenceGrade(grade_value)
    except ValueError as exc:
        raise ValueError(f"Kayıtlı olmayan hüküm: {grade_value}") from exc
    if grade not in _GRADE_SENTENCE_TR:
        raise ValueError(f"Bu araç için hüküm cümlesi yok: {grade_value}")
    failed_guard = _optional_text(values, "failed_guard")
    transforms = result.summary.get("transforms")
    if not isinstance(transforms, dict):
        raise ValueError("özet dönüşümleri eksik")
    scale = ", ".join(
        _transform_label(str(transforms.get(name, ""))) for name in ("cause", "effect")
    )
    used = ["cause_column", "effect_column", "n", "grade", "failed_guard"]

    if failed_guard:
        if grade is not EvidenceGrade.NOT_TESTABLE or failed_guard not in _GUARD_TR:
            raise ValueError("koruma başarısızlığı hükümle uyuşmuyor")
        body = (
            f"{cause} serisindeki değişimler ile {effect} serisindeki sonraki değişimler "
            f"arasındaki ilişki {n} ortak ay üzerinde ({scale}) test edilemedi: "
            f"{_GUARD_TR[failed_guard]}."
        )
    else:
        if grade is EvidenceGrade.NOT_TESTABLE:
            raise ValueError("test edilemedi hükmü için başarısız koruma adı gerekir")
        best_lag = _count(values, "best_lag")
        ccf = _number(values, "best_lag_ccf")
        p_item = values.get("best_lag_granger_p")
        p_text = None if p_item is None else _number(values, "best_lag_granger_p")
        used += ["best_lag", "best_lag_ccf"] + (["best_lag_granger_p"] if p_text else [])
        robust = result.summary.get("robust") is True
        detail = f"çapraz korelasyon {ccf}" + (f", Granger p {p_text}" if p_text else "")
        body = (
            f"{cause} serisindeki değişimler ile {effect} serisindeki sonraki değişimler "
            f"arasındaki ilişki {n} ortak ay üzerinde ({scale}) tarandı. En güçlü ilişki "
            f"{best_lag} ay gecikmede ({detail}); sağlamlık yeniden çalıştırmalarında "
            f"{'korundu' if robust else 'korunmadı'}."
        )
    answer = " ".join([body, _GRADE_SENTENCE_TR[grade], LAGGED_NEED_TR, LAGGED_CAVEAT_TR])
    caveats = [LAGGED_CAVEAT_TR, grade_caveats[grade]]
    for text in (answer, *caveats):
        lowered = text.casefold()
        for phrase in LAGGED_FORBIDDEN_TR:
            if phrase in lowered:
                raise ValueError(f"Yasaklı nedensellik ifadesi: {phrase}")
    return answer, tuple(used), caveats, grade


def _transform_label(transform: str) -> str:
    base, _, extra = transform.partition("+")
    label = _TRANSFORM_TR.get(base, base)
    return f"{label} + ek fark" if extra else label


#: script id -> (requirement id, verifiers that must have passed, template).
ANALYTICS_RENDERERS: dict[str, tuple[str, frozenset[str], Renderer]] = {
    "change_point": (
        CHANGE_POINT_REQUIREMENT_ID, CHANGE_POINT_REQUIRED_VERIFIERS, render_change_point,
    ),
    "anomaly": (ANOMALY_REQUIREMENT_ID, ANOMALY_REQUIRED_VERIFIERS, render_anomaly),
    "lagged_association": (
        LAGGED_REQUIREMENT_ID, LAGGED_REQUIRED_VERIFIERS, render_lagged_association,
    ),
}

#: Scripts whose `inconclusive` result is a finding, not a failure.
ANALYTICS_SCRIPT_IDS: frozenset[str] = frozenset(ANALYTICS_RENDERERS)


def _segment_means(months: list[str], means: list[str]) -> str:
    parts = [f"{months[0]} öncesi {means[0]}"]
    for index in range(1, len(months)):
        parts.append(f"{months[index - 1]}–{months[index]} arası {means[index]}")
    parts.append(f"{months[-1]} sonrası {means[-1]}")
    return "; ".join(parts)


def _text(values: dict[str, VerifiedValue], name: str) -> str:
    item = values.get(name)
    if item is None or not isinstance(item.value, str) or not item.value:
        raise ValueError(f"Doğrulanmış metin eksik: {name}")
    return item.value


def _optional_text(values: dict[str, VerifiedValue], name: str) -> str:
    item = values.get(name)
    if item is None or not isinstance(item.value, str):
        raise ValueError(f"Doğrulanmış metin eksik: {name}")
    return item.value


def _count(values: dict[str, VerifiedValue], name: str) -> int:
    item = values.get(name)
    if item is None or isinstance(item.value, bool) or not isinstance(item.value, int):
        raise ValueError(f"Doğrulanmış sayaç eksik: {name}")
    if item.value < 0:
        raise ValueError(f"Doğrulanmış sayaç negatif: {name}")
    return item.value


def _month(values: dict[str, VerifiedValue], name: str) -> str:
    item = values.get(name)
    if item is None or not isinstance(item.value, str) or not _MONTH.match(item.value):
        raise ValueError(f"Doğrulanmış ay eksik: {name}")
    return item.value


def _period(values: dict[str, VerifiedValue], name: str) -> str:
    item = values.get(name)
    if item is None or not isinstance(item.value, str) or not _PERIOD.match(item.value):
        raise ValueError(f"Doğrulanmış dönem eksik: {name}")
    return item.value


def _number(values: dict[str, VerifiedValue], name: str) -> str:
    """Render a verified float exactly as the policy layer will look for it."""
    item = values.get(name)
    if item is None or isinstance(item.value, (bool, str)):
        raise ValueError(f"Doğrulanmış sayı eksik: {name}")
    return str(item.value)
