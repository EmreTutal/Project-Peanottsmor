"""Revision-scoped metadata index for deterministic catalog filters."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from threading import Lock

from ..contracts import CatalogStatus, Frequency, SeriesMeta
from .matching import PARENTHETICAL, SeriesMatching


@dataclass(frozen=True)
class CatalogSearchIndex:
    revision: str
    by_source: dict[str, frozenset[str]]
    by_frequency: dict[Frequency, frozenset[str]]
    by_datagroup: dict[str, frozenset[str]]
    by_status: dict[CatalogStatus, frozenset[str]]
    all_ids: frozenset[str]

    def select(
        self, *, source: str | None = None, frequency: Frequency | None = None,
        datagroup: str | None = None, statuses: tuple[CatalogStatus, ...] | None = None,
    ) -> frozenset[str]:
        choices = [self.all_ids]
        if source is not None:
            choices.append(self.by_source.get(source, frozenset()))
        if frequency is not None:
            choices.append(self.by_frequency.get(frequency, frozenset()))
        if datagroup is not None:
            choices.append(self.by_datagroup.get(datagroup, frozenset()))
        if statuses is not None:
            choices.append(frozenset().union(*(self.by_status.get(s, frozenset()) for s in statuses)))
        return frozenset.intersection(*choices)


_lock = Lock()
_current: CatalogSearchIndex | None = None
_lexical_current: tuple[str, SeriesMatching, dict[str, frozenset[str]]] | None = None


def search_index(catalog: tuple[SeriesMeta, ...]) -> CatalogSearchIndex:
    """Rebuild when the registry, EVDS audit or inventory revision changes."""
    global _current
    revision = catalog[0].catalog_revision if catalog else ""
    with _lock:
        if _current is not None and _current.revision == revision and len(_current.all_ids) == len(catalog):
            return _current
        source: dict[str, set[str]] = defaultdict(set)
        frequency: dict[Frequency, set[str]] = defaultdict(set)
        group: dict[str, set[str]] = defaultdict(set)
        status: dict[CatalogStatus, set[str]] = defaultdict(set)
        for item in catalog:
            source[item.source].add(item.series_id)
            frequency[item.frequency].add(item.series_id)
            if item.datagroup_code:
                group[item.datagroup_code].add(item.series_id)
            status[item.status].add(item.series_id)
        _current = CatalogSearchIndex(
            revision,
            {k: frozenset(v) for k, v in source.items()},
            {k: frozenset(v) for k, v in frequency.items()},
            {k: frozenset(v) for k, v in group.items()},
            {k: frozenset(v) for k, v in status.items()},
            frozenset(item.series_id for item in catalog),
        )
        return _current


def lexical_candidates(
    catalog: tuple[SeriesMeta, ...], query: str, matching: SeriesMatching, *, require_all: bool = False
) -> frozenset[str]:
    """Return a safe superset of resolver matches using its own token rules."""
    global _lexical_current
    revision = catalog[0].catalog_revision if catalog else ""
    with _lock:
        if (_lexical_current is None or _lexical_current[0] != revision
                or _lexical_current[1] is not matching):
            postings: dict[str, set[str]] = defaultdict(set)
            for item in catalog:
                texts = (PARENTHETICAL.sub(" ", item.name_tr), *item.aliases)
                for value in texts:
                    for token in matching.text_tokens(value, item.name_tr):
                        for key in token.stems | token.truncations | {token.literal}:
                            postings[key].add(item.series_id)
            _lexical_current = (
                revision, matching, {key: frozenset(ids) for key, ids in postings.items()}
            )
        index = _lexical_current[2]
    per_word = [
        frozenset().union(*(index.get(key, frozenset())
                            for key in token.stems | token.truncations | {token.literal}))
        for token in matching.phrase_tokens(query)
    ]
    if not per_word:
        return frozenset()
    return (frozenset.intersection(*per_word) if require_all
            else frozenset.union(*per_word))
