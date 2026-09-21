"""Web search, safe URL retrieval and document extraction."""

from .candidates import CandidateStore, PersistentSearchBackend, candidate_store_at
from .fetch import FetchLimits, FetchedResource, SafeFetcher
from .monthly_series import (
    ExtractedMonthlySeries,
    ExtractedObservation,
    MonthlySeriesExtractionRequest,
    MonthlySeriesFetch,
    extract_monthly_series,
    fetch_monthly_series,
)
from .parsers import ParsedDocument, ParserRegistry
from .search import (
    FixtureSearchBackend,
    SearchBackend,
    UnavailableSearchBackend,
    search_backend_from_settings,
)
from .search_searxng import SearxngSearchBackend
from .source_policy import apply_source_policy

__all__ = [
    "CandidateStore",
    "FetchLimits",
    "FetchedResource",
    "FixtureSearchBackend",
    "ExtractedMonthlySeries",
    "ExtractedObservation",
    "MonthlySeriesExtractionRequest",
    "MonthlySeriesFetch",
    "ParsedDocument",
    "ParserRegistry",
    "PersistentSearchBackend",
    "SafeFetcher",
    "SearchBackend",
    "SearxngSearchBackend",
    "UnavailableSearchBackend",
    "apply_source_policy",
    "candidate_store_at",
    "extract_monthly_series",
    "fetch_monthly_series",
    "search_backend_from_settings",
]
