"""Web search, safe URL retrieval and document extraction."""

from .fetch import FetchLimits, FetchedResource, SafeFetcher
from .parsers import ParsedDocument, ParserRegistry
from .search import FixtureSearchBackend, SearchBackend, UnavailableSearchBackend

__all__ = [
    "FetchLimits",
    "FetchedResource",
    "FixtureSearchBackend",
    "ParsedDocument",
    "ParserRegistry",
    "SafeFetcher",
    "SearchBackend",
    "UnavailableSearchBackend",
]
