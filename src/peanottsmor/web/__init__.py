"""Web search, safe URL retrieval and document extraction."""

from .candidates import CandidateStore, PersistentSearchBackend, candidate_store_at
from .fetch import FetchLimits, FetchedResource, SafeFetcher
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
    "ParsedDocument",
    "ParserRegistry",
    "PersistentSearchBackend",
    "SafeFetcher",
    "SearchBackend",
    "SearxngSearchBackend",
    "UnavailableSearchBackend",
    "apply_source_policy",
    "candidate_store_at",
    "search_backend_from_settings",
]
