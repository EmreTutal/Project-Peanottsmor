"""Explicit and deterministic SourceAdapter registry (C1).

No implicit discovery, no subclass scanning, no side-effects on import.
Unknown sources fail closed.
"""

from __future__ import annotations

from typing import Mapping

from ..datasets import LakehouseError
from .bddk_adapter import BddkSourceAdapter
from .evds_adapter import EvdsSourceAdapter
from .protocol import SourceAdapter


class SourceAdapterRegistry:
    """Registry mapping source identifiers to their deterministic SourceAdapter."""

    def __init__(self, adapters: Mapping[str, SourceAdapter] | None = None) -> None:
        self._adapters: dict[str, SourceAdapter] = dict(adapters or {})

    def register(self, source_id: str, adapter: SourceAdapter) -> None:
        key = source_id.strip().lower()
        if key in self._adapters:
            raise LakehouseError(
                "adapter_already_registered",
                f"{source_id} için adaptör zaten kayıtlı; üzerine yazılamaz",
            )
        self._adapters[key] = adapter

    def get(self, source_id: str) -> SourceAdapter:
        key = source_id.strip().lower()
        adapter = self._adapters.get(key)
        if adapter is None:
            supported = ", ".join(sorted(self._adapters.keys()))
            raise LakehouseError(
                "unknown_source_adapter",
                f"Bilinmeyen kaynak adaptörü: {source_id!r} (desteklenen: {supported})",
            )
        return adapter

    def list_sources(self) -> tuple[str, ...]:
        return tuple(sorted(self._adapters.keys()))


def build_default_adapter_registry() -> SourceAdapterRegistry:
    """Build the production SourceAdapter registry containing EVDS and BDDK."""
    registry = SourceAdapterRegistry()
    registry.register("evds", EvdsSourceAdapter())
    registry.register("bddk", BddkSourceAdapter())
    return registry


_DEFAULT_REGISTRY: SourceAdapterRegistry | None = None


def get_source_adapter(source_id: str) -> SourceAdapter:
    """Get the registered adapter for `source_id`, failing closed on unknown sources."""
    global _DEFAULT_REGISTRY
    if _DEFAULT_REGISTRY is None:
        _DEFAULT_REGISTRY = build_default_adapter_registry()
    return _DEFAULT_REGISTRY.get(source_id)
