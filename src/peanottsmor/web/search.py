"""Provider-neutral search adapters. Search candidates are not evidence."""

from __future__ import annotations

import hashlib
from collections.abc import Iterable, Mapping
from typing import Protocol

from ..contracts import SearchCandidate, WebSearchArgs
from .errors import WebError


class SearchBackend(Protocol):
    backend_id: str

    def search(self, args: WebSearchArgs) -> tuple[SearchCandidate, ...]: ...

    def resolve(self, candidate_id: str) -> SearchCandidate: ...


class UnavailableSearchBackend:
    backend_id = "unconfigured"

    def search(self, args: WebSearchArgs) -> tuple[SearchCandidate, ...]:
        del args
        raise WebError(
            "search_backend_unavailable",
            "Canlı arama backend'i açıkça yapılandırılmadı",
        )

    def resolve(self, candidate_id: str) -> SearchCandidate:
        del candidate_id
        raise WebError("candidate_not_found", "Arama adayı bulunamadı")


class FixtureSearchBackend:
    """Deterministic backend used by tests and offline acceptance fixtures."""

    backend_id = "fixture"

    def __init__(self, results: Mapping[str, Iterable[Mapping[str, object]]]) -> None:
        self._results = {key: tuple(value) for key, value in results.items()}
        self._candidates: dict[str, SearchCandidate] = {}

    def search(self, args: WebSearchArgs) -> tuple[SearchCandidate, ...]:
        rows = self._results.get(args.query, ())
        candidates: list[SearchCandidate] = []
        for row in rows:
            raw_url = str(row["url"])
            candidate_id = "cand_" + hashlib.sha256(
                f"{self.backend_id}\0{raw_url}".encode()
            ).hexdigest()[:16]
            candidate = SearchCandidate(
                candidate_id=candidate_id,
                url=raw_url,
                title=str(row["title"]),
                published_at=row.get("published_at"),
                backend_id=self.backend_id,
            )
            self._candidates[candidate_id] = candidate
            candidates.append(candidate)
        return tuple(candidates[: args.max_results])

    def resolve(self, candidate_id: str) -> SearchCandidate:
        try:
            return self._candidates[candidate_id]
        except KeyError as exc:
            raise WebError("candidate_not_found", "Arama adayı bulunamadı") from exc
