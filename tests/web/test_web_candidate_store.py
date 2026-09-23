"""Run-scope candidate store: survives restart, isolates runs, is not evidence."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from peanottsmor.contracts import ExecutionStatus, WebSearchArgs, derive_candidate_id
from peanottsmor.tools import run_web_search
from peanottsmor.web.candidates import (
    CandidateStore,
    PersistentSearchBackend,
    candidate_store_at,
)
from peanottsmor.web.errors import WebError
from peanottsmor.web.search import FixtureSearchBackend

BDDK_URL = "https://www.bddk.org.tr/report"
OPEN_URL = "https://evil.example/x"
QUERY = "BDDK rapor"
SECRET_QUERY = "signed-token=supersecret-do-not-store"


def _fixture(*, run_id: str) -> FixtureSearchBackend:
    return FixtureSearchBackend(
        {
            QUERY: [{"title": "BDDK aylık bülten", "url": BDDK_URL}],
            SECRET_QUERY: [
                {"title": "açık web", "url": OPEN_URL},
                {"title": "BDDK", "url": BDDK_URL},
            ],
        },
        run_id=run_id,
    )


def test_put_survives_new_store_instance(tmp_path: Path) -> None:
    db_path = tmp_path / "search_candidates.sqlite"
    run_id = "run_restart"
    backend = _fixture(run_id=run_id)
    first = CandidateStore(db_path)
    wrapped = PersistentSearchBackend(backend, first, run_id)
    results = wrapped.search(WebSearchArgs(query=QUERY, source_policy="official_only"))
    assert len(results) == 1
    candidate_id = results[0].candidate_id
    assert len(candidate_id) == 64
    assert candidate_id == derive_candidate_id(run_id, "fixture", BDDK_URL)

    restarted = CandidateStore(db_path)
    resolved = restarted.resolve(run_id, candidate_id)
    assert str(resolved.url) == BDDK_URL
    assert resolved.title == "BDDK aylık bülten"
    assert resolved.source_class == "reviewed_official"
    assert resolved.rank == 1
    assert resolved.backend_id == "fixture"


def test_resolve_rejects_other_run_and_missing_id(tmp_path: Path) -> None:
    store = candidate_store_at(tmp_path)
    run_id = "run_a"
    other = "run_b"
    wrapped = PersistentSearchBackend(_fixture(run_id=run_id), store, run_id)
    results = wrapped.search(WebSearchArgs(query=QUERY))
    candidate_id = results[0].candidate_id

    with pytest.raises(WebError) as other_run:
        store.resolve(other, candidate_id)
    assert other_run.value.error_code == "candidate_not_found"

    with pytest.raises(WebError) as missing:
        store.resolve(run_id, "0" * 64)
    assert missing.value.error_code == "candidate_not_found"

    other_store = CandidateStore(tmp_path / "search_candidates.sqlite")
    with pytest.raises(WebError) as via_new_instance:
        other_store.resolve(other, candidate_id)
    assert via_new_instance.value.error_code == "candidate_not_found"


def test_mutated_url_is_refused(tmp_path: Path) -> None:
    db_path = tmp_path / "search_candidates.sqlite"
    run_id = "run_mutate"
    store = CandidateStore(db_path)
    wrapped = PersistentSearchBackend(_fixture(run_id=run_id), store, run_id)
    candidate_id = wrapped.search(WebSearchArgs(query=QUERY))[0].candidate_id
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            "UPDATE search_candidates SET url = ? WHERE candidate_id = ?",
            ("https://evil.example/mutated", candidate_id),
        )
        conn.commit()
    with pytest.raises(WebError) as mutated:
        CandidateStore(db_path).resolve(run_id, candidate_id)
    assert mutated.value.error_code == "candidate_not_found"


def test_put_replaces_that_run_only(tmp_path: Path) -> None:
    store = CandidateStore(tmp_path / "db.sqlite")
    first = PersistentSearchBackend(_fixture(run_id="run_1"), store, "run_1")
    second = PersistentSearchBackend(_fixture(run_id="run_2"), store, "run_2")
    id_one = first.search(WebSearchArgs(query=QUERY))[0].candidate_id
    id_two = second.search(WebSearchArgs(query=QUERY))[0].candidate_id
    first.search(WebSearchArgs(query=QUERY, source_policy="official_only"))
    assert store.resolve("run_2", id_two).run_id == "run_2"
    assert store.resolve("run_1", id_one).url is not None


def test_second_search_keeps_first_search_candidates_in_the_same_run(tmp_path: Path) -> None:
    backend = FixtureSearchBackend(
        {
            "ilk": [{"title": "first", "url": BDDK_URL}],
            "ikinci": [{"title": "second", "url": OPEN_URL}],
        },
        run_id="run_two_searches",
    )
    store = CandidateStore(tmp_path / "two_searches.sqlite")
    wrapped = PersistentSearchBackend(backend, store, "run_two_searches")
    first = wrapped.search(WebSearchArgs(query="ilk"))[0]
    second = wrapped.search(WebSearchArgs(query="ikinci"))[0]

    assert str(store.resolve("run_two_searches", first.candidate_id).url) == BDDK_URL
    assert str(store.resolve("run_two_searches", second.candidate_id).url) == OPEN_URL


def test_query_plaintext_is_not_persisted(tmp_path: Path) -> None:
    db_path = tmp_path / "search_candidates.sqlite"
    store = CandidateStore(db_path)
    wrapped = PersistentSearchBackend(
        _fixture(run_id="run_q"), store, "run_q"
    )
    wrapped.search(WebSearchArgs(query=SECRET_QUERY, source_policy="open_web"))
    blob = db_path.read_bytes()
    assert b"supersecret-do-not-store" not in blob
    assert SECRET_QUERY.encode() not in blob
    assert b"signed-token" not in blob


def test_candidate_url_with_credential_is_never_persisted(tmp_path: Path) -> None:
    secret_url = BDDK_URL + "?api_key=secret123"
    backend = FixtureSearchBackend(
        {QUERY: [{"title": "signed", "url": secret_url}]},
        run_id="run_secret_url",
    )
    candidate = backend.search(WebSearchArgs(query=QUERY))[0]
    db_path = tmp_path / "secret.sqlite"

    with pytest.raises(WebError) as caught:
        CandidateStore(db_path).put("run_secret_url", (candidate,))

    assert caught.value.error_code == "url_policy_denied"
    assert b"secret123" not in db_path.read_bytes()


def test_search_skips_credential_url_but_keeps_safe_candidates(tmp_path: Path) -> None:
    secret_url = BDDK_URL + "?api_key=secret123"
    backend = FixtureSearchBackend(
        {
            QUERY: [
                {"title": "signed", "url": secret_url},
                {"title": "public", "url": BDDK_URL},
            ]
        },
        run_id="run_mixed_urls",
    )
    db_path = tmp_path / "mixed.sqlite"
    wrapped = PersistentSearchBackend(backend, CandidateStore(db_path), "run_mixed_urls")

    results = wrapped.search(WebSearchArgs(query=QUERY))

    assert [str(candidate.url) for candidate in results] == [BDDK_URL]
    assert b"secret123" not in db_path.read_bytes()


def test_run_web_search_optional_store_and_in_memory_without_it(
    tmp_path: Path,
) -> None:
    backend = _fixture(run_id="run_mem")
    without_store = run_web_search(WebSearchArgs(query=QUERY), backend=backend)
    assert without_store.result.status is ExecutionStatus.OK
    assert without_store.result.evidence_ids == []
    assert without_store.result.sources == []

    store = CandidateStore(tmp_path / "c.sqlite")
    with_store = run_web_search(
        WebSearchArgs(query=QUERY),
        backend=backend,
        store=store,
        run_id="run_mem",
    )
    full_id = with_store.candidates[0].candidate_id
    assert len(full_id) == 64
    assert with_store.result.summary["candidates"][0]["candidate_id"] == full_id[:16]
    resolved = store.resolve("run_mem", full_id)
    assert str(resolved.url) == BDDK_URL
    restarted = CandidateStore(tmp_path / "c.sqlite")
    assert str(restarted.resolve("run_mem", full_id).url) == BDDK_URL


def test_persistent_resolve_uses_full_id_not_digest(tmp_path: Path) -> None:
    run_id = "run_full"
    wrapped = PersistentSearchBackend(
        _fixture(run_id=run_id), CandidateStore(tmp_path / "s.sqlite"), run_id
    )
    call = run_web_search(WebSearchArgs(query=QUERY), backend=wrapped)
    digest = call.result.summary["candidates"][0]["candidate_id"]
    full = call.candidates[0].candidate_id
    assert len(digest) == 16
    with pytest.raises(WebError):
        wrapped.resolve(digest)
    assert str(wrapped.resolve(full).url) == BDDK_URL


def test_candidate_id_uses_the_canonical_url_written_to_store(tmp_path: Path) -> None:
    root_url = "https://www.bddk.org.tr"
    run_id = "run_canonical"
    backend = FixtureSearchBackend(
        {QUERY: [{"title": "BDDK", "url": root_url}]},
        run_id=run_id,
    )
    candidate = backend.search(WebSearchArgs(query=QUERY))[0]
    canonical = str(candidate.url)
    assert canonical == "https://www.bddk.org.tr/"
    assert candidate.candidate_id == derive_candidate_id(run_id, "fixture", canonical)
    store = CandidateStore(tmp_path / "canonical.sqlite")
    store.put(run_id, (candidate,))
    assert store.resolve(run_id, candidate.candidate_id).candidate_id == candidate.candidate_id


def test_store_rejects_candidate_from_another_run(tmp_path: Path) -> None:
    candidate = _fixture(run_id="run_a").search(WebSearchArgs(query=QUERY))[0]
    with pytest.raises(WebError) as caught:
        CandidateStore(tmp_path / "mismatch.sqlite").put("run_b", (candidate,))
    assert caught.value.error_code == "arguments_invalid"
