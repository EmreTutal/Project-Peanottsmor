"""Provider-neutral search adapters. Search candidates are not evidence."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import TYPE_CHECKING, Protocol

from ..contracts import (
    FIXTURE_SEARCH_RUN_ID,
    SearchCandidate,
    SourceClass,
    WebSearchArgs,
    derive_candidate_id,
)
from .errors import WebError
from .source_policy import classify_url

MAX_SEARCH_CANDIDATES = 5

if TYPE_CHECKING:
    from ..config import Settings
    from .candidates import CandidateStore
    from .search_searxng import SearchTransport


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
    """Deterministic backend used by tests and offline acceptance fixtures.

    ``run_id`` defaults to ``FIXTURE_SEARCH_RUN_ID`` (``run_fixture``) when the
    search caller has not supplied a live run id. Product callers pass the real one.
    ``rank`` is 1-based. ``source_class`` comes from ``classify_url``, never
    from the result title.
    """

    backend_id = "fixture"

    def __init__(
        self,
        results: Mapping[str, Iterable[Mapping[str, object]]],
        *,
        run_id: str = FIXTURE_SEARCH_RUN_ID,
    ) -> None:
        self._results = {key: tuple(value) for key, value in results.items()}
        self._candidates: dict[str, SearchCandidate] = {}
        self._run_id = run_id

    def search(self, args: WebSearchArgs) -> tuple[SearchCandidate, ...]:
        rows = self._results.get(args.query, ())
        candidates: list[SearchCandidate] = []
        for rank, row in enumerate(rows, start=1):
            raw_url = str(row["url"])
            classified = classify_url(raw_url)
            source_class: SourceClass = (
                classified
                if classified in ("reviewed_official", "official_unreviewed", "open_web")
                else "open_web"
            )
            candidate = SearchCandidate(
                candidate_id="0" * 64,
                run_id=self._run_id,
                rank=rank,
                url=raw_url,
                title=str(row["title"]),
                published_at=row.get("published_at"),
                backend_id=self.backend_id,
                source_class=source_class,
            )
            candidate_id = derive_candidate_id(
                self._run_id,
                self.backend_id,
                str(candidate.url),
            )
            candidate = candidate.model_copy(update={"candidate_id": candidate_id})
            self._candidates[candidate_id] = candidate
            candidates.append(candidate)
        return tuple(candidates[:MAX_SEARCH_CANDIDATES])

    def resolve(self, candidate_id: str) -> SearchCandidate:
        try:
            return self._candidates[candidate_id]
        except KeyError as exc:
            raise WebError("candidate_not_found", "Arama adayı bulunamadı") from exc


def search_backend_from_settings(
    settings: Settings,
    *,
    run_id: str,
    transport: SearchTransport | None = None,
    store: CandidateStore | None = None,
) -> SearchBackend:
    """Fail-closed factory: missing/invalid SearXNG config is unavailable."""

    use_searxng = (
        settings.web_search_enabled
        and settings.web_search_backend == "searxng"
        and bool(settings.searxng_base_url)
    )
    if use_searxng:
        from .search_searxng import SearxngSearchBackend

        inner: SearchBackend = SearxngSearchBackend(
            settings.searxng_base_url or "",
            run_id=run_id,
            transport=transport,
        )
    else:
        inner = UnavailableSearchBackend()
    if store is None:
        return inner
    from .candidates import PersistentSearchBackend

    return PersistentSearchBackend(inner, store, run_id)
