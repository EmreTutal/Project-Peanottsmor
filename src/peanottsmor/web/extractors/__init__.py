"""Source-specific extractors, including the Q17–Q19 domain extractors."""

from .base import Extractor, ExtractorSpec
from .bddk_monthly import BddkMonthlyExtractor
from .bist_gold import BistGoldTransactionsExtractor
from .ocr_credit import OcrCreditExtractor
from .registry import ExtractorRegistry
from ._generic import GenericTableExtractor

__all__ = [
    "BddkMonthlyExtractor",
    "BistGoldTransactionsExtractor",
    "Extractor",
    "ExtractorRegistry",
    "ExtractorSpec",
    "GenericTableExtractor",
    "OcrCreditExtractor",
    "default_extractor_registry",
]


def default_extractor_registry() -> ExtractorRegistry:
    """Exact-version registry of the generic copy extractor and Q17–Q19 extractors."""

    return ExtractorRegistry(
        (
            GenericTableExtractor(),
            BddkMonthlyExtractor(),
            BistGoldTransactionsExtractor(),
            OcrCreditExtractor(),
        )
    )
