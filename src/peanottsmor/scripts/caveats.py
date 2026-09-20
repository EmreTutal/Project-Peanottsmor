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


def freshness_caveats_for_series(bound_series: object) -> tuple[str, ...]:
    """Extract freshness/staleness caveats from bound series."""
    from ..lakehouse.binding import table_freshness_caveats
    return table_freshness_caveats(bound_series)  # type: ignore[arg-type]
