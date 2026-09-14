"""Answer templates for the analytics tools, built only from verified values.

`claims.py` owns the policy: which scripts may render, which verifiers must
have passed, and that no unverified number reaches the user. This module owns
the wording for the analytics scripts so that the policy file stays short as
tools are added. It raises `ValueError` for a value it needs but was not
given; the caller turns that into `UnsafeSynthesis`.
"""

from __future__ import annotations

import re

from ..contracts import EvidenceGrade, ExecutionStatus, ScriptResult, VerifiedValue


#: Scripts whose `inconclusive` result is a finding, not a failure.
ANALYTICS_SCRIPT_IDS: frozenset[str] = frozenset({"change_point"})

CHANGE_POINT_REQUIREMENT_ID = "R_change_points"
CHANGE_POINT_REQUIRED_VERIFIERS: frozenset[str] = frozenset(
    {
        "change_point.recompute",
        "change_point.parent_columns_unchanged",
        "change_point.regime_column_wellformed",
        "common.evidence_binding",
    }
)
CHANGE_POINT_CAUSE_CAVEAT_TR = "Kırılma tarihi tek başına neden göstermez."
CHANGE_POINT_TRUNCATED_CAVEAT_TR = (
    "Kırılma adayı sayısı özet sınırını aştı; dönem ortalamaları burada listelenmedi, "
    "tam liste kanıt dosyasındadır."
)

_MONTH = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")


def render_change_point(
    values: dict[str, VerifiedValue],
    result: ScriptResult,
    grade_caveats: dict[EvidenceGrade, str],
) -> tuple[str, tuple[str, ...], list[str], EvidenceGrade]:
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
        if n_stable == 0 or len(stable_months) != n_stable and not truncated:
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


def _number(values: dict[str, VerifiedValue], name: str) -> str:
    """Render a verified float exactly as the policy layer will look for it."""
    item = values.get(name)
    if item is None or isinstance(item.value, (bool, str)):
        raise ValueError(f"Doğrulanmış sayı eksik: {name}")
    return str(item.value)
