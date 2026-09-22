"""Shared enforcement for artifacts that contain native-only source values."""

from __future__ import annotations

from collections.abc import Mapping

from ..evidence.artifacts import LoadedArtifact


NATIVE_ONLY_ERROR = "native_only_transformation_forbidden"


def native_only_columns(
    evidence: Mapping[str, object] | None,
) -> tuple[str, ...]:
    """Return columns whose catalog review permits raw reads only."""

    if not evidence:
        return ()
    raw = evidence.get("runtime_column_semantics")
    if not isinstance(raw, dict):
        return ()
    return tuple(
        sorted(
            str(column)
            for column, semantics in raw.items()
            if isinstance(semantics, dict)
            and semantics.get("status") == "native_only"
        )
    )


def _strings(value: object) -> set[str]:
    if isinstance(value, str):
        return {value}
    if isinstance(value, Mapping):
        return {item for nested in value.values() for item in _strings(nested)}
    if isinstance(value, (list, tuple, set, frozenset)):
        return {item for nested in value for item in _strings(nested)}
    return set()


def native_only_refusal(
    active: LoadedArtifact, requested: object | None = None
) -> tuple[str, ...]:
    """Native-only columns selected by one operation, or all when unspecified."""

    columns = native_only_columns(active.evidence)
    if requested is None:
        return columns
    named = _strings(requested)
    return tuple(column for column in columns if column in named)


def native_only_warning(columns: tuple[str, ...]) -> str:
    names = ", ".join(columns[:5])
    omitted = len(columns) - min(len(columns), 5)
    suffix = f" (+{omitted} sütun)" if omitted else ""
    return (
        f"{names}{suffix} yalnız kaynağın yayımladığı ham değerlerle "
        "kullanılabilir; ölçü tipi incelenmeden dönüşüm, özet istatistik "
        "ve semantik analiz yapılamaz."
    )
