"""Explicit and deterministic SourceAdapter registry (C1).

No implicit discovery, no subclass scanning, no side-effects on import.
Unknown sources fail closed.

An adapter asked for with a `repo_root` is built under the policy
`config/sources` declares for it, so the dataset whitelist and the series code
pattern an acquisition runs under are the reviewed ones on disk rather than the
class defaults. The no-`repo_root` form keeps the bare defaults and exists for
callers that construct their own policy, such as the adapter tests.
"""

from __future__ import annotations

from pathlib import Path
from typing import Callable, Mapping

from ..datasets import LakehouseError
from ..source_config import load_source_config, policy_overrides
from .bddk_adapter import BddkSourceAdapter
from .evds_adapter import EvdsSourceAdapter
from .protocol import SourceAdapter

#: The adapter classes this build ships, keyed by the id a request names them
#: by. A source not listed here cannot be fetched from, whatever a config says.
_ADAPTER_FACTORIES: Mapping[str, Callable[..., SourceAdapter]] = {
    "evds": EvdsSourceAdapter,
    "bddk": BddkSourceAdapter,
}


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


def _build_adapter(
    adapter_id: str,
    factory: Callable[..., SourceAdapter],
    repo_root: Path | None,
) -> SourceAdapter:
    adapter = factory()
    if repo_root is None:
        return adapter
    config = load_source_config(repo_root, adapter_id)
    overrides = policy_overrides(config, adapter_id)
    return factory(policy=adapter.policy.model_copy(update=overrides))


def build_default_adapter_registry(
    repo_root: Path | None = None,
) -> SourceAdapterRegistry:
    """Build the production SourceAdapter registry containing EVDS and BDDK."""
    registry = SourceAdapterRegistry()
    for adapter_id, factory in _ADAPTER_FACTORIES.items():
        registry.register(adapter_id, _build_adapter(adapter_id, factory, repo_root))
    return registry


_DEFAULT_REGISTRY: SourceAdapterRegistry | None = None


def get_source_adapter(
    source_id: str, *, repo_root: Path | None = None
) -> SourceAdapter:
    """Get the adapter for `source_id`, failing closed on unknown sources.

    With `repo_root`, the adapter is built fresh under the policy declared in
    `config/sources`; the configs are read per call rather than cached, so an
    edited whitelist takes effect without a restart and a broken one refuses
    instead of serving a stale permissive copy.
    """
    key = source_id.strip().lower()
    if repo_root is None:
        global _DEFAULT_REGISTRY
        if _DEFAULT_REGISTRY is None:
            _DEFAULT_REGISTRY = build_default_adapter_registry()
        return _DEFAULT_REGISTRY.get(key)

    factory = _ADAPTER_FACTORIES.get(key)
    if factory is None:
        supported = ", ".join(sorted(_ADAPTER_FACTORIES))
        raise LakehouseError(
            "unknown_source_adapter",
            f"Bilinmeyen kaynak adaptörü: {source_id!r} (desteklenen: {supported})",
        )
    return _build_adapter(key, factory, repo_root)
