"""Pre-verification caveats referenced by recipe definitions."""

from __future__ import annotations

from ..contracts import ExecutionStatus, RecipePayload

DESCRIPTIVE = "Bu betimsel karşılaştırma nedensellik kanıtı değildir."
INCONCLUSIVE = "Analiz bu iddia için yeterli kanıt üretmedi."
NOMINAL = "Konut kredisi değerleri nominal TL'dir; enflasyondan arındırılmamıştır."


def descriptive_caveats(payload: RecipePayload) -> tuple[str, ...]:
    return (DESCRIPTIVE,)


def finding_caveats(payload: RecipePayload) -> tuple[str, ...]:
    return (INCONCLUSIVE if payload.result.status is ExecutionStatus.INCONCLUSIVE else DESCRIPTIVE,)


def nominal_housing_caveats(payload: RecipePayload) -> tuple[str, ...]:
    return (NOMINAL, DESCRIPTIVE)
