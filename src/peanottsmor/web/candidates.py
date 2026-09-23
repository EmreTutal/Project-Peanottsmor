"""Run-scope persistent search-candidate store.

Candidates are not evidence. The table lives on disk (SQLite) so
``web_url(candidate_id=...)`` still resolves after a process restart. Rows are
keyed by ``run_id``; another run cannot read them. The query string is never
stored.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

from ..contracts import SearchCandidate, WebSearchArgs, derive_candidate_id
from .errors import WebError
from .fetch import redact_url_for_storage
from .search import SearchBackend
from .source_policy import apply_source_policy

_SCHEMA = """
CREATE TABLE IF NOT EXISTS search_candidates (
    candidate_id TEXT NOT NULL,
    run_id TEXT NOT NULL,
    rank INTEGER NOT NULL,
    url TEXT NOT NULL,
    title TEXT NOT NULL,
    source_class TEXT NOT NULL,
    published_at TEXT,
    backend_id TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (run_id, candidate_id)
)
"""


def candidate_store_at(runtime_dir: Path) -> "CandidateStore":
    """SQLite store under an injected runtime/artifact directory."""

    return CandidateStore(Path(runtime_dir) / "search_candidates.sqlite")


class CandidateStore:
    """SQLite-backed run-scope candidate rows matching ``SearchCandidateRecord``."""

    def __init__(self, db_path: Path) -> None:
        self._db_path = Path(db_path)
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.execute(_SCHEMA)

    def put(self, run_id: str, candidates: Sequence[SearchCandidate]) -> None:
        """Add or refresh candidates without losing earlier searches in this run."""

        if any(candidate.run_id != run_id for candidate in candidates):
            raise WebError(
                "arguments_invalid",
                "Arama adayı farklı bir run kimliğine ait",
            )
        if any(
            redact_url_for_storage(str(candidate.url)) != str(candidate.url)
            for candidate in candidates
        ):
            raise WebError(
                "url_policy_denied",
                "Kimlik bilgisi içeren arama adayı kalıcı olarak saklanamaz",
            )
        created_at = datetime.now(UTC).isoformat()
        rows = [
            (
                candidate.candidate_id,
                run_id,
                candidate.rank,
                str(candidate.url),
                candidate.title,
                candidate.source_class,
                _dt_to_sql(candidate.published_at),
                candidate.backend_id,
                created_at,
            )
            for candidate in candidates
        ]
        with self._connect() as conn:
            conn.executemany(
                """
                INSERT OR REPLACE INTO search_candidates (
                    candidate_id, run_id, rank, url, title, source_class,
                    published_at, backend_id, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                rows,
            )
            conn.commit()

    def resolve(self, run_id: str, candidate_id: str) -> SearchCandidate:
        """Return the candidate for this run only.

        Missing, other-run, or URL/id mismatch rows become ``candidate_not_found``
        so one run cannot observe another.
        """

        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT candidate_id, run_id, rank, url, title, source_class,
                       published_at, backend_id, created_at
                FROM search_candidates
                WHERE run_id = ? AND candidate_id = ?
                """,
                (run_id, candidate_id),
            ).fetchone()
        if row is None:
            raise WebError("candidate_not_found", "Arama adayı bulunamadı")
        stored_url = str(row["url"])
        expected = derive_candidate_id(row["run_id"], row["backend_id"], stored_url)
        if expected != candidate_id:
            raise WebError("candidate_not_found", "Arama adayı bulunamadı")
        return SearchCandidate(
            candidate_id=row["candidate_id"],
            run_id=row["run_id"],
            rank=int(row["rank"]),
            url=stored_url,
            title=row["title"],
            published_at=_dt_from_sql(row["published_at"]),
            backend_id=row["backend_id"],
            source_class=row["source_class"],
        )

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self._db_path)
        connection.row_factory = sqlite3.Row
        return connection


class PersistentSearchBackend:
    """Wrap a ``SearchBackend``, apply source policy, and persist the ranked set."""

    def __init__(
        self,
        inner: SearchBackend,
        store: CandidateStore,
        run_id: str,
    ) -> None:
        self._inner = inner
        self._store = store
        self._run_id = run_id
        self.backend_id = inner.backend_id

    def search(self, args: WebSearchArgs) -> tuple[SearchCandidate, ...]:
        results = apply_source_policy(self._inner.search(args), args.source_policy)
        ranked = tuple(
            candidate
            for candidate in results
            if redact_url_for_storage(str(candidate.url)) == str(candidate.url)
        )[: args.max_results]
        self._store.put(self._run_id, ranked)
        return ranked

    def resolve(self, candidate_id: str) -> SearchCandidate:
        return self._store.resolve(self._run_id, candidate_id)


def _dt_to_sql(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.isoformat()


def _dt_from_sql(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.fromisoformat(value)
