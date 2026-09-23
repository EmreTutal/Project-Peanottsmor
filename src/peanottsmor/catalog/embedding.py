"""Semantic series matching (Goal_Uygulama_Plani.md T04.3).

The rule-based resolver (`catalog/resolve.py`) stays the traceability core:
only it can make a verdict `exact`. This module adds recall where words do
not meet -- "enflasyon" against "Tüketici Fiyat Endeksi" -- by ranking
catalog series by embedding similarity. Its output is candidates, fused
with the lexical ranking by reciprocal rank fusion in `lakehouse/discovery.py`.

The index is built offline once (`scripts/build_embedding_index.py`), one
vector per indexable series, and bound to a digest of the exact text that
was embedded plus the model and stored dimension. A fresh clone gets it with
the data bundle and never calls the model to build it; a catalog that no
longer matches the digest simply has no index (reduced recall, not an
error). A query costs one embedding call.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Protocol

import numpy as np
from pydantic import BaseModel, ConfigDict, Field

from ..contracts import CatalogStatus, SeriesMeta

EMBEDDING_CONFIG_RELATIVE = Path("config") / "catalog" / "embedding.v1.json"
_SOURCE_ROOT = Path(__file__).resolve().parents[3]


class EmbeddingUnavailable(RuntimeError):
    """The embedding service could not answer; callers fall back to words."""


class EmbeddingSettings(BaseModel):
    model_config = ConfigDict(frozen=True, extra="ignore")

    model: str = Field(min_length=1)
    native_dimension: int = Field(ge=1)
    stored_dimension: int = Field(ge=8)
    query_instruction: str = ""
    index_relative_dir: str = Field(min_length=1)
    semantic_top_k: int = Field(ge=1, le=200)
    min_similarity: float = Field(ge=-1.0, le=1.0)
    rrf_k: int = Field(ge=1)
    build_batch_size: int = Field(ge=1, le=512)


def load_embedding_settings(repo_root: Path | None = None) -> EmbeddingSettings:
    """Product configuration: read from the source tree like the persona is."""

    for root in (repo_root, _SOURCE_ROOT):
        if root is None:
            continue
        path = root / EMBEDDING_CONFIG_RELATIVE
        if path.is_file():
            return EmbeddingSettings.model_validate_json(path.read_text(encoding="utf-8"))
    raise FileNotFoundError(EMBEDDING_CONFIG_RELATIVE.as_posix())


class Embedder(Protocol):
    """Anything that turns texts into vectors; tests pass a deterministic fake."""

    model_id: str

    def embed(self, texts: Sequence[str]) -> list[list[float]]: ...


class MiaEmbedder:
    """The Kloudeks/MIA embedding endpoint through the OpenAI-compatible client."""

    def __init__(
        self, *, api_key: str, base_url: str, model: str, timeout: float = 30.0, client=None
    ) -> None:
        if client is None:
            from openai import OpenAI

            client = OpenAI(api_key=api_key, base_url=base_url, timeout=timeout)
        self._client = client
        self.model_id = model

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        try:
            response = self._client.embeddings.create(model=self.model_id, input=list(texts))
        except Exception as exc:  # noqa: BLE001 - every provider failure means "no semantics"
            raise EmbeddingUnavailable(f"embedding request failed: {type(exc).__name__}") from exc
        data = sorted(response.data, key=lambda item: item.index)
        if len(data) != len(texts):
            raise EmbeddingUnavailable("embedding response size does not match the request")
        return [list(item.embedding) for item in data]


def series_text(series: SeriesMeta) -> str:
    """What one series is, in words: its name, aliases and unit.

    Only reviewed registry text goes in, never observations, so the vector
    describes the same thing the lexical resolver reads.
    """

    aliases = sorted({alias for alias in series.aliases if alias})[:8]
    parts = [series.name_tr]
    if aliases:
        parts.append("Eş anlamlılar: " + "; ".join(aliases))
    parts.append(f"Birim: {series.unit}. Kaynak: {series.source}. Frekans: {series.frequency.value}")
    return ". ".join(parts)


def indexable_series(
    catalog: Sequence[SeriesMeta], representative: Callable[[SeriesMeta], bool] | None = None
) -> list[SeriesMeta]:
    """Ready series worth a vector, in id order.

    `representative` lets the caller keep one variant of a structured item
    (a BDDK item exists for ten bank groups and several columns whose texts
    differ only in those labels); the lexical path and the candidate row
    already expose the other variants.
    """

    kept = [
        series
        for series in catalog
        if series.status is CatalogStatus.READY
        and (representative is None or representative(series))
    ]
    return sorted(kept, key=lambda series: series.series_id)


def catalog_digest(series: Sequence[SeriesMeta], settings: EmbeddingSettings) -> str:
    """Identity of an index: model, stored dimension and every embedded text."""

    digest = hashlib.sha256()
    digest.update(f"{settings.model}\0{settings.stored_dimension}\0".encode("utf-8"))
    for item in series:
        digest.update(f"{item.series_id}\0{series_text(item)}\0".encode("utf-8"))
    return digest.hexdigest()


def _normalise(vectors: np.ndarray, dimension: int) -> np.ndarray:
    """Crop to `dimension` (Matryoshka-style prefix) and L2-normalise."""

    cropped = np.asarray(vectors, dtype=np.float32)[:, :dimension]
    norms = np.linalg.norm(cropped, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    return cropped / norms


@dataclass(frozen=True)
class EmbeddingIndex:
    model_id: str
    digest: str
    series_ids: tuple[str, ...]
    #: (n, stored_dimension), unit length, float16 on disk.
    vectors: np.ndarray


def index_path(repo_root: Path, settings: EmbeddingSettings, digest: str) -> Path:
    return repo_root / settings.index_relative_dir / f"series_{digest[:16]}.npz"


def build_index(
    series: Sequence[SeriesMeta],
    embedder: Embedder,
    settings: EmbeddingSettings,
    *,
    progress: Callable[[int, int], None] | None = None,
) -> EmbeddingIndex:
    texts = [series_text(item) for item in series]
    chunks: list[np.ndarray] = []
    for start in range(0, len(texts), settings.build_batch_size):
        batch = texts[start : start + settings.build_batch_size]
        chunks.append(_normalise(np.asarray(embedder.embed(batch)), settings.stored_dimension))
        if progress is not None:
            progress(min(start + len(batch), len(texts)), len(texts))
    vectors = (
        np.vstack(chunks)
        if chunks
        else np.zeros((0, settings.stored_dimension), dtype=np.float32)
    )
    return EmbeddingIndex(
        model_id=embedder.model_id,
        digest=catalog_digest(series, settings),
        series_ids=tuple(item.series_id for item in series),
        vectors=vectors.astype(np.float16),
    )


def save_index(repo_root: Path, index: EmbeddingIndex, settings: EmbeddingSettings) -> Path:
    path = index_path(repo_root, settings, index.digest)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp.npz")
    np.savez_compressed(
        temporary,
        vectors=index.vectors,
        series_ids=np.asarray(index.series_ids),
        meta=np.asarray(
            json.dumps({"model": index.model_id, "digest": index.digest}, sort_keys=True)
        ),
    )
    temporary.replace(path)
    return path


@lru_cache(maxsize=4)
def _read_index(path: str, mtime_ns: int) -> EmbeddingIndex:
    with np.load(path, allow_pickle=False) as payload:
        meta = json.loads(str(payload["meta"]))
        return EmbeddingIndex(
            model_id=str(meta["model"]),
            digest=str(meta["digest"]),
            series_ids=tuple(str(item) for item in payload["series_ids"]),
            vectors=np.asarray(payload["vectors"]),
        )


def load_index(
    repo_root: Path, series: Sequence[SeriesMeta], settings: EmbeddingSettings
) -> EmbeddingIndex | None:
    """The index built for exactly this catalog text, or None."""

    digest = catalog_digest(series, settings)
    path = index_path(repo_root, settings, digest)
    if not path.is_file():
        return None
    index = _read_index(str(path), path.stat().st_mtime_ns)
    if (
        index.digest != digest
        or index.model_id != settings.model
        or index.vectors.shape != (len(index.series_ids), settings.stored_dimension)
    ):
        return None
    return index


class SemanticSearch:
    """One query embedding against a loaded index."""

    def __init__(
        self, index: EmbeddingIndex, embedder: Embedder, settings: EmbeddingSettings
    ) -> None:
        self.index = index
        self.embedder = embedder
        self.settings = settings
        self._matrix = index.vectors.astype(np.float32)

    def rank(
        self,
        query: str,
        *,
        allowed: frozenset[str] | None = None,
        family: Callable[[str], str] | None = None,
    ) -> list[tuple[str, float]]:
        """`(series_id, cosine)` best first, above `min_similarity`.

        `family` keeps only the best series of each family (one EVDS data
        group's many distribution buckets, one BDDK item's variants), so the
        few candidates shown are different concepts, not one concept twenty
        times. Raises `EmbeddingUnavailable` when the service does not answer.
        """

        vector = self.embedder.embed([f"{self.settings.query_instruction}{query}"])
        query_vector = _normalise(np.asarray(vector), self.settings.stored_dimension)[0]
        scores = self._matrix @ query_vector
        order = np.argsort(-scores, kind="stable")
        ranked: list[tuple[str, float]] = []
        seen_families: set[str] = set()
        for position in order:
            score = float(scores[position])
            if score < self.settings.min_similarity:
                break
            series_id = self.index.series_ids[int(position)]
            if allowed is not None and series_id not in allowed:
                continue
            if family is not None:
                key = family(series_id)
                if key in seen_families:
                    continue
                seen_families.add(key)
            ranked.append((series_id, round(score, 4)))
            if len(ranked) >= self.settings.semantic_top_k:
                break
        return ranked


def reciprocal_rank_fusion(
    rankings: Sequence[Sequence[str]], *, k: int
) -> list[str]:
    """Ids ordered by summed `1 / (k + rank)` over every ranking they appear in."""

    scores: dict[str, float] = {}
    first_seen: dict[str, int] = {}
    position = 0
    for ranking in rankings:
        for rank, item in enumerate(ranking, start=1):
            scores[item] = scores.get(item, 0.0) + 1.0 / (k + rank)
            if item not in first_seen:
                first_seen[item] = position
                position += 1
    return sorted(scores, key=lambda item: (-scores[item], first_seen[item]))


def series_family(series_id: str) -> str:
    """What groups sibling series of one source table: all but the last id part.

    `evds.TP.HANEBEKDAG.D01` .. `D11` are buckets of one EVDS data group;
    short curated ids (`evds.cpi`) are their own family.
    """

    parts = series_id.split(".")
    return ".".join(parts[:-1]) if len(parts) >= 4 else series_id
