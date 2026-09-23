"""T04.3: embedding candidates widen recall; they never make a verdict exact.

A deterministic concept embedder stands in for the MIA model, so these run
offline: each text is a one-hot vector over a few concepts found by keyword.

The no-word-match example is "hayat pahalılığı": "enflasyon" now reaches TÜFE
through the reviewed synonym dictionary (T04.4), so it is no longer a phrase
the words cannot settle.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

import peanottsmor.lakehouse.discovery as discovery_module
from peanottsmor.catalog.embedding import (
    EmbeddingSettings,
    EmbeddingUnavailable,
    SemanticSearch,
    build_index,
    catalog_digest,
    indexable_series,
    load_index,
    reciprocal_rank_fusion,
    save_index,
)
from peanottsmor.contracts import CatalogStatus
from peanottsmor.lakehouse.discovery import discover_series, semantic_representatives
from peanottsmor.tools.catalog import CatalogToolRequest, run_catalog
from tests.support.agent import ROOT
from tests.support.catalog import PhraseSlice, load_phrase_slice

SETTINGS = EmbeddingSettings(
    model="fake-embedding",
    native_dimension=8,
    stored_dimension=8,
    query_instruction="",
    index_relative_dir="runtime/test-embeddings",
    semantic_top_k=5,
    min_similarity=0.5,
    rrf_k=60,
    build_batch_size=16,
)

#: concept -> keywords (folded-ish); a text's vector is the concepts it mentions.
_CONCEPTS = (
    ("hayat pahalılığı", "tüketici fiyat", "tufe", "tüfe"),
    ("konut", "ipotek"),
    ("mevduat",),
)


class ConceptEmbedder:
    model_id = "fake-embedding"

    def __init__(self) -> None:
        self.calls = 0

    def embed(self, texts):
        self.calls += 1
        vectors = []
        for text in texts:
            lowered = text.casefold()
            vector = [0.0] * 8
            for position, words in enumerate(_CONCEPTS):
                if any(word in lowered for word in words):
                    vector[position] = 1.0
            vector[7] = 0.1  # never an all-zero vector
            vectors.append(vector)
        return vectors


class DownEmbedder(ConceptEmbedder):
    def embed(self, texts):
        raise EmbeddingUnavailable("service down")


@pytest.fixture(scope="module")
def phrase_slice() -> PhraseSlice:
    return load_phrase_slice()


@pytest.fixture
def search_on_slice(monkeypatch: pytest.MonkeyPatch, phrase_slice: PhraseSlice) -> None:
    monkeypatch.setattr(discovery_module, "load_catalog", lambda _root: phrase_slice.catalog)
    monkeypatch.setattr(
        discovery_module, "load_bddk_structure", lambda _root: phrase_slice.structure
    )


def _semantic(phrase_slice: PhraseSlice, embedder=None) -> SemanticSearch:
    representatives = semantic_representatives(phrase_slice.catalog, phrase_slice.structure)
    series = indexable_series(phrase_slice.catalog, lambda item: item.series_id in representatives)
    index = build_index(series, ConceptEmbedder(), SETTINGS)
    return SemanticSearch(index, embedder or ConceptEmbedder(), SETTINGS)


@pytest.mark.usefixtures("search_on_slice")
def test_a_phrase_with_no_word_match_gets_semantic_candidates_not_exact(
    phrase_slice: PhraseSlice,
) -> None:
    lexical = discover_series(ROOT, "hayat pahalılığı", status_filter=(CatalogStatus.READY,))
    assert lexical.verdict == "none"

    result = discover_series(
        ROOT, "hayat pahalılığı", status_filter=(CatalogStatus.READY,), semantic=_semantic(phrase_slice)
    )

    assert result.verdict == "ambiguous"
    ids = [candidate.series_id for candidate in result.candidates]
    assert "evds.cpi" in ids
    cpi = next(candidate for candidate in result.candidates if candidate.series_id == "evds.cpi")
    assert cpi.match_basis.startswith("anlamsal benzerlik")
    assert "doğrulanmış eşleşme değil" in result.reason_tr


@pytest.mark.usefixtures("search_on_slice")
def test_an_exact_verdict_is_never_touched_by_semantics(phrase_slice: PhraseSlice) -> None:
    embedder = ConceptEmbedder()
    result = discover_series(
        ROOT,
        "konut kredisi",
        status_filter=(CatalogStatus.READY,),
        semantic=_semantic(phrase_slice, embedder),
    )

    assert result.verdict == "exact"
    assert result.candidates[0].series_id == "bddk.housing_loans.total"
    assert embedder.calls == 0, "an exact search must not pay for an embedding call"


@pytest.mark.usefixtures("search_on_slice")
def test_a_derived_intent_refusal_is_not_overruled(phrase_slice: PhraseSlice) -> None:
    lexical = discover_series(ROOT, "reel konut kredisi", status_filter=(CatalogStatus.READY,))
    semantic = discover_series(
        ROOT,
        "reel konut kredisi",
        status_filter=(CatalogStatus.READY,),
        semantic=_semantic(phrase_slice),
    )

    assert semantic.verdict == lexical.verdict
    assert semantic.reason_tr == lexical.reason_tr


@pytest.mark.usefixtures("search_on_slice")
def test_an_unreachable_embedding_service_falls_back_and_says_so(
    phrase_slice: PhraseSlice,
) -> None:
    result = discover_series(
        ROOT,
        "hayat pahalılığı",
        status_filter=(CatalogStatus.READY,),
        semantic=_semantic(phrase_slice, DownEmbedder()),
    )

    assert result.verdict == "none"
    assert "anlamsal arama kullanılamadı" in result.reason_tr.casefold()


@pytest.mark.usefixtures("search_on_slice")
def test_the_catalog_tool_passes_semantics_through(phrase_slice: PhraseSlice) -> None:
    call = run_catalog(
        CatalogToolRequest(operation="search", query="hayat pahalılığı", limit=5),
        catalog=phrase_slice.catalog,
        repo_root=ROOT,
        semantic=_semantic(phrase_slice),
    )

    assert call.result.summary["verdict"] == "ambiguous"
    assert "evds.cpi" in {row["id"] for row in call.result.summary["results"]}
    # Not resolved, so no catalog entry is cited as evidence yet.
    assert call.result.sources == []


def test_an_index_round_trips_and_is_refused_for_a_different_catalog(
    tmp_path: Path, phrase_slice: PhraseSlice
) -> None:
    series = indexable_series(phrase_slice.catalog)[:12]
    index = build_index(series, ConceptEmbedder(), SETTINGS)
    save_index(tmp_path, index, SETTINGS)

    loaded = load_index(tmp_path, series, SETTINGS)
    assert loaded is not None
    assert loaded.series_ids == index.series_ids
    assert np.allclose(loaded.vectors, index.vectors)
    assert load_index(tmp_path, series[:-1], SETTINGS) is None
    assert catalog_digest(series, SETTINGS) != catalog_digest(series[:-1], SETTINGS)


def test_one_bddk_item_is_indexed_once(phrase_slice: PhraseSlice) -> None:
    representatives = semantic_representatives(phrase_slice.catalog, phrase_slice.structure)
    items = [
        phrase_slice.structure.item_key(series_id)
        for series_id in representatives
        if series_id.startswith("bddk.monthly.")
    ]
    assert items, "the slice holds structured BDDK items"
    assert len(items) == len(set(items))


def test_reciprocal_rank_fusion_rewards_agreement() -> None:
    fused = reciprocal_rank_fusion([["a", "b", "c"], ["b", "d"]], k=60)

    # "b" is second and first; "a" is only first once.
    assert fused[0] == "b"
    assert fused[1] == "a"
    assert set(fused) == {"a", "b", "c", "d"}


def test_a_rebuild_reembeds_only_series_whose_text_changed(
    tmp_path: Path, phrase_slice: PhraseSlice
) -> None:
    series = indexable_series(phrase_slice.catalog)[:10]
    first = build_index(series, ConceptEmbedder(), SETTINGS)
    save_index(tmp_path, first, SETTINGS)

    changed = series[3].model_copy(update={"aliases": [*series[3].aliases, "enflasyon"]})
    edited = [*series[:3], changed, *series[4:]]
    counting = ConceptEmbedder()
    texts_sent: list[str] = []
    original = counting.embed

    def recording(texts):
        texts_sent.extend(texts)
        return original(texts)

    counting.embed = recording  # type: ignore[method-assign]
    from peanottsmor.catalog.embedding import latest_index

    rebuilt = build_index(edited, counting, SETTINGS, previous=latest_index(tmp_path, SETTINGS))

    assert len(texts_sent) == 1 and "enflasyon" in texts_sent[0]
    assert np.allclose(rebuilt.vectors[0], first.vectors[0])
    assert rebuilt.digest != first.digest
    assert len(rebuilt.text_sha256) == len(edited)


def test_a_series_own_code_is_not_part_of_its_embedded_text(phrase_slice: PhraseSlice) -> None:
    """A source code ("TP.AB.A01") carries no meaning to embed; the lexical
    path still matches it as an alias."""

    from peanottsmor.catalog.embedding import series_text
    from peanottsmor.catalog.matching import fold

    base = indexable_series(phrase_slice.catalog)[0]
    coded = base.model_copy(
        update={"source_series_code": "TP.AB.A01", "aliases": [*base.aliases, fold("TP.AB.A01")]}
    )

    assert fold("TP.AB.A01") in coded.aliases
    assert "tp ab a01" not in series_text(coded)
    assert series_text(coded) == series_text(base.model_copy(update={"source_series_code": "TP.AB.A01"}))
