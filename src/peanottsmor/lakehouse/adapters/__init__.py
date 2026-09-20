"""Source adapters package (C1)."""

from .bddk_adapter import BddkSourceAdapter
from .evds_adapter import EvdsSourceAdapter
from .protocol import (
    BronzeRef,
    QualityReport,
    SilverRef,
    SourceAdapter,
    SourceDescriptor,
    SourceFetchRequest,
    SourcePolicy,
)
from .registry import (
    SourceAdapterRegistry,
    build_default_adapter_registry,
    get_source_adapter,
)

__all__ = [
    "BddkSourceAdapter",
    "BronzeRef",
    "EvdsSourceAdapter",
    "QualityReport",
    "SilverRef",
    "SourceAdapter",
    "SourceAdapterRegistry",
    "SourceDescriptor",
    "SourceFetchRequest",
    "SourcePolicy",
    "build_default_adapter_registry",
    "get_source_adapter",
]
