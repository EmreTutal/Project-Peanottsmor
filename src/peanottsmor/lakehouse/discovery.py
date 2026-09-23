"""Governed semantic discovery of catalog series (C2).

Binds natural language queries to bounded catalog candidates with explicit
origin, trust_level, catalog revision, and match basis.
"""

from __future__ import annotations

import hashlib
from typing import Literal
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from ..catalog.bank_groups import load_bank_groups
from ..catalog.bddk_structure import BddkStructure, load_bddk_structure
from ..catalog.embedding import (
    EmbeddingUnavailable,
    SemanticSearch,
    reciprocal_rank_fusion,
    series_family,
)
from ..catalog.loader import load_catalog
from ..catalog.resolve import fold, resolve_series
from ..contracts import (
    CatalogResolutionRef,
    CatalogStatus,
    Frequency,
    MeasureType,
    SeriesMeta,
    TrustLevel,
)
from .binding import load_bindings
from .datasets import LakehouseError


class DiscoveryCandidate(BaseModel):
    """One governed candidate retrieved for a query."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    series_id: str
    name_tr: str
    description_tr: str = ""
    source: str
    dataset_id: str | None = None
    frequency: Frequency
    grain: Frequency
    unit: str
    measure_type: MeasureType
    coverage_start: str | None = None
    coverage_end: str | None = None
    status: CatalogStatus
    origin: str = "catalog"  # "catalog", "external", "synthetic"
    trust_level: TrustLevel = TrustLevel.AUTHORITATIVE
    catalog_revision: str
    match_basis: str
    score: float
    #: T04.2, BDDK items only: `Table - Item`, the bank groups and columns the
    #: item has in the searched catalog, and the default the resolver applied.
    item_tr: str | None = None
    groups: tuple[str, ...] = ()
    #: The item exists for every bank group of the searched catalog.
    all_groups: bool = False
    columns: tuple[str, ...] = ()
    default_tr: str | None = None


class DiscoveryResult(BaseModel):
    """Result of a governed semantic discovery query."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    query_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    verdict: Literal["exact", "ambiguous", "blocked", "none"]
    candidates: tuple[DiscoveryCandidate, ...] = ()
    requires_confirmation: bool = False
    reason_tr: str = ""

    @property
    def selected_candidate(self) -> DiscoveryCandidate | None:
        """Winner candidate if verdict is exact and usable."""
        return self.candidates[0] if self.verdict == "exact" and self.candidates else None


def discover_series(
    repo_root: Path,
    query: str,
    *,
    period: tuple[str, str] | None = None,
    source: str | None = None,
    frequency: Frequency | None = None,
    status_filter: tuple[CatalogStatus, ...] | None = None,
    top_k: int = 5,
    semantic: SemanticSearch | None = None,
) -> DiscoveryResult:
    """Discover registered catalog series matching a natural language query.

    Filters are deterministic:
    1. Scope filters: source, frequency, status.
    2. Exact alias & keyword token match via `resolve_series`.
    3. Trust level check:
       - AUTHORITATIVE & VERIFIED: can auto-proceed.
       - INFERRED: requires confirmation.
       - UNKNOWN: blocked.
    """
    repo_root = repo_root.resolve()
    query_digest = hashlib.sha256(fold(query).encode("utf-8")).hexdigest()

    all_catalog = load_catalog(repo_root)
    bindings = load_bindings(repo_root)

    # 1. Apply deterministic filters
    filtered_catalog = []
    for item in all_catalog:
        if source is not None and item.source != source:
            continue
        if frequency is not None and item.frequency is not frequency:
            continue
        if status_filter is not None and item.status not in status_filter:
            continue
        filtered_catalog.append(item)

    if not filtered_catalog:
        return DiscoveryResult(
            query_sha256=query_digest,
            verdict="none",
            reason_tr="Belirtilen filtrelere uyan hiçbir kayıtlı seri bulunamadı",
        )

    # 2. Resolve query against filtered catalog
    bank_groups = load_bank_groups(repo_root)
    structure = load_bddk_structure(repo_root)
    resolution = resolve_series(
        query,
        catalog=tuple(filtered_catalog),
        period=period,
        bank_groups=bank_groups,
        structure=structure,
    )

    # Map catalog candidates to rich DiscoveryCandidate models. Variants of one
    # BDDK item collapse to their first (the resolver puts the default variant
    # first) before `top_k` cuts, so the few rows shown are different items. A
    # phrase naming several bank groups keeps one row per item and group.
    meta_by_id = {item.series_id: item for item in filtered_catalog}
    named_groups = bank_groups.detect(query).groups if bank_groups is not None else ()
    variants = _item_variants(filtered_catalog, structure)
    every_group = {party for parties, _ in variants.values() for party in parties}
    rich_candidates: list[DiscoveryCandidate] = []
    seen: set[tuple[str, str | None]] = set()
    for c in resolution.candidates:
        if len(rich_candidates) >= top_k:
            break
        meta = meta_by_id.get(c.series_id)
        if meta is None:
            continue
        variant = structure.variant(c.series_id)
        key = (
            structure.item_key(c.series_id),
            variant.party if variant is not None and len(named_groups) > 1 else None,
        )
        if key in seen:
            continue
        seen.add(key)
        binding = bindings.get(c.series_id)
        dataset_id = binding.dataset_id if binding else None
        groups, columns = variants.get(variant.item_key, ((), ())) if variant else ((), ())
        rich_candidates.append(
            DiscoveryCandidate(
                series_id=meta.series_id,
                name_tr=meta.name_tr,
                description_tr=meta.description_tr,
                source=meta.source,
                dataset_id=dataset_id,
                frequency=meta.frequency,
                grain=meta.frequency,
                unit=meta.unit,
                measure_type=meta.measure_type,
                coverage_start=meta.coverage_start,
                coverage_end=meta.coverage_end,
                status=meta.status,
                origin="catalog",
                trust_level=meta.trust,
                catalog_revision=meta.catalog_revision,
                match_basis=c.why_matched,
                score=c.score,
                item_tr=f"{variant.table_name} - {variant.item_name}" if variant else None,
                groups=groups,
                all_groups=bool(groups) and set(groups) == every_group,
                columns=columns,
                default_tr=_default_note(c.why_matched),
            )
        )

    verdict = resolution.verdict
    reason = resolution.reason_tr
    requires_conf = False

    # T04.3: semantic candidates widen recall where the words did not meet.
    # Never on an `exact` or `blocked` verdict, and never on a qualifier or
    # dimension refusal (a `none` that still names near series): semantic
    # evidence ranks candidates, it does not overrule a reviewed refusal.
    if semantic is not None and (
        verdict == "ambiguous" or (verdict == "none" and not resolution.candidates)
    ):
        try:
            ranked = semantic.rank(
                query,
                allowed=frozenset(meta_by_id),
                family=lambda series_id: _family_key(series_id, structure),
            )
        except EmbeddingUnavailable:
            ranked = []
            reason = (
                f"{reason}; anlamsal arama kullanılamadı, yalnız kelime/kök eşleşmesi yapıldı"
                if reason
                else "Anlamsal arama kullanılamadı, yalnız kelime/kök eşleşmesi yapıldı"
            )
        if ranked:
            rich_candidates = _fuse_semantic(
                rich_candidates,
                ranked,
                meta_by_id=meta_by_id,
                bindings=bindings,
                structure=structure,
                variants=variants,
                every_group=every_group,
                top_k=top_k,
                rrf_k=semantic.settings.rrf_k,
            )
            if verdict == "none":
                verdict = "ambiguous"
                reason = "Kelime eşleşmesi yok; anlamca yakın adaylar (doğrulanmış eşleşme değil)."

    # 3. Check trust level rules
    if verdict == "exact" and rich_candidates:
        winner = rich_candidates[0]
        if winner.trust_level is TrustLevel.UNKNOWN:
            verdict = "blocked"
            reason = f"{winner.name_tr} serisi 'unknown' güven seviyesinde olduğu için kullanılamaz"
        elif winner.trust_level is TrustLevel.INFERRED:
            requires_conf = True

    return DiscoveryResult(
        query_sha256=query_digest,
        verdict=verdict,
        candidates=tuple(rich_candidates),
        requires_confirmation=requires_conf,
        reason_tr=reason,
    )


_DEFAULT_MARK = "varsayilan boyut: "


def _default_note(why: str) -> str | None:
    """The default the resolver applied, as it wrote it in the reason."""

    index = why.find(_DEFAULT_MARK)
    return why[index:] if index >= 0 else None


def _item_variants(
    catalog: list[SeriesMeta], structure: BddkStructure
) -> dict[str, tuple[tuple[str, ...], tuple[str, ...]]]:
    """item_hash -> (bank groups, columns) present in the searched catalog."""

    parties: dict[str, set[str]] = {}
    columns: dict[str, set[str]] = {}
    for item in catalog:
        variant = structure.variant(item.series_id)
        if variant is None:
            continue
        parties.setdefault(variant.item_key, set()).add(variant.party)
        columns.setdefault(variant.item_key, set()).add(variant.column)
    return {
        key: (tuple(sorted(parties[key])), tuple(sorted(columns[key]))) for key in parties
    }


def resolve_catalog_series(
    repo_root: Path,
    query: str,
    *,
    period: tuple[str, str] | None = None,
    catalog_revision: str = "1.0",
) -> CatalogResolutionRef:
    """Resolve a natural language query into an immutable CatalogResolutionRef (C2)."""
    result = discover_series(repo_root, query, period=period)
    if result.verdict != "exact" or not result.candidates:
        reason = result.reason_tr or f"Sorgu katalogda tekil bir seriye çözümlenemedi (karar: {result.verdict})"
        raise LakehouseError("series_not_registered", reason)

    candidate = result.candidates[0]
    if candidate.dataset_id is None:
        raise LakehouseError("dataset_not_found", f"{candidate.series_id} için kayıtlı veri kümesi bulunamadı")

    payload = f"{query}:{candidate.series_id}:{candidate.dataset_id}:{candidate.origin}:{candidate.trust_level.value}:{candidate.catalog_revision}:{candidate.match_basis}:{candidate.score:.4f}"
    res_sha = hashlib.sha256(payload.encode("utf-8")).hexdigest()

    return CatalogResolutionRef(
        query=query,
        matched_series_id=candidate.series_id,
        dataset_id=candidate.dataset_id,
        origin=candidate.origin,
        trust_level=candidate.trust_level,
        catalog_revision=candidate.catalog_revision,
        match_basis=candidate.match_basis,
        score=candidate.score,
        resolution_sha256=res_sha,
    )


def _fuse_semantic(
    lexical: list[DiscoveryCandidate],
    ranked: list[tuple[str, float]],
    *,
    meta_by_id: dict[str, SeriesMeta],
    bindings,
    structure: BddkStructure,
    variants: dict[str, tuple[tuple[str, ...], tuple[str, ...]]],
    every_group: set[str],
    top_k: int,
    rrf_k: int,
) -> list[DiscoveryCandidate]:
    """Lexical and semantic candidates in one list, by reciprocal rank fusion.

    A BDDK item appears once whichever list brought it; a semantic-only row
    says so in `match_basis` and carries its cosine as `score`.
    """

    by_key: dict[str, DiscoveryCandidate] = {}
    lexical_keys: list[str] = []
    for candidate in lexical:
        key = _family_key(candidate.series_id, structure)
        if key in by_key:
            continue
        by_key[key] = candidate
        lexical_keys.append(key)
    semantic_keys: list[str] = []
    for series_id, similarity in ranked:
        key = _family_key(series_id, structure)
        if key in semantic_keys:
            continue
        semantic_keys.append(key)
        if key in by_key:
            continue
        meta = meta_by_id.get(series_id)
        if meta is None:
            continue
        variant = structure.variant(series_id)
        groups, columns = variants.get(variant.item_key, ((), ())) if variant else ((), ())
        binding = bindings.get(series_id)
        by_key[key] = DiscoveryCandidate(
            series_id=meta.series_id,
            name_tr=meta.name_tr,
            description_tr=meta.description_tr,
            source=meta.source,
            dataset_id=binding.dataset_id if binding else None,
            frequency=meta.frequency,
            grain=meta.frequency,
            unit=meta.unit,
            measure_type=meta.measure_type,
            coverage_start=meta.coverage_start,
            coverage_end=meta.coverage_end,
            status=meta.status,
            origin="catalog",
            trust_level=meta.trust,
            catalog_revision=meta.catalog_revision,
            match_basis=f"anlamsal benzerlik {similarity:.2f}",
            score=similarity,
            item_tr=f"{variant.table_name} - {variant.item_name}" if variant else None,
            groups=groups,
            all_groups=bool(groups) and set(groups) == every_group,
            columns=columns,
        )
    order = reciprocal_rank_fusion([lexical_keys, semantic_keys], k=rrf_k)
    return [by_key[key] for key in order if key in by_key][:top_k]


def semantic_representatives(
    catalog: tuple[SeriesMeta, ...], structure: BddkStructure
) -> frozenset[str]:
    """One series per structured BDDK item (its default variant), every other series.

    The embedding index holds these; a BDDK item's other bank-group and
    column variants differ only in those labels and are reached through the
    candidate row's `gruplar`/`kolonlar`.
    """

    best: dict[str, tuple[tuple[bool, bool, str], str]] = {}
    plain: set[str] = set()
    for series in catalog:
        variant = structure.variant(series.series_id)
        if variant is None:
            plain.add(series.series_id)
            continue
        rank = (
            variant.party != structure.default_party,
            not structure.is_default_column(variant),
            series.series_id,
        )
        current = best.get(variant.item_key)
        if current is None or rank < current[0]:
            best[variant.item_key] = (rank, series.series_id)
    return frozenset(plain | {series_id for _rank, series_id in best.values()})


def _family_key(series_id: str, structure: BddkStructure) -> str:
    """One BDDK item, or one EVDS data group: siblings shown once."""

    variant = structure.variant(series_id)
    return variant.item_key if variant is not None else series_family(series_id)

