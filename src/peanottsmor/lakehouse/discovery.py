"""Governed semantic discovery of catalog series (C2).

Binds natural language queries to bounded catalog candidates with explicit
origin, trust_level, catalog revision, and match basis.
"""

from __future__ import annotations

import hashlib
from collections.abc import Sequence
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
from ..catalog.search_index import search_index
from ..catalog.search_index import lexical_candidates
from ..catalog.matching import load_series_matching
from ..catalog.query_expansion import FormOrigin, load_series_synonyms, resolve_forms
from ..contracts import (
    CatalogResolutionRef,
    CatalogStatus,
    Frequency,
    MeasureType,
    SeriesMeta,
    SeriesResolution,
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
    datagroup_code: str | None = None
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
    #: T04.4: indices into `DiscoveryResult.forms` of the forms that found it.
    found_by: tuple[int, ...] = ()


class DiscoveryForm(BaseModel):
    """One phrase the search resolved: the user's, a synonym form or a model alternative."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    text: str
    origin: FormOrigin
    #: Why the merge set this form aside; `None` when it was used.
    dropped_tr: str | None = None


class DiscoveryResult(BaseModel):
    """Result of a governed semantic discovery query."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    query_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    verdict: Literal["exact", "ambiguous", "blocked", "none"]
    candidates: tuple[DiscoveryCandidate, ...] = ()
    requires_confirmation: bool = False
    reason_tr: str = ""
    #: T04.4: every form resolved, the user's phrase first.
    forms: tuple[DiscoveryForm, ...] = ()
    #: `user`, `synonym` or `alternative` when the verdict is `exact`.
    exact_origin: str | None = None
    #: Measure hints (`yillik_degisim`, ...) of the synonym entries used.
    measure_hints: tuple[str, ...] = ()
    #: Shown candidates differ in measure type, unit, frequency or source, so
    #: picking one is the user's call, not the model's.
    definition_differs: bool = False
    #: No word matched; every candidate is the semantic index's nearest
    #: neighbour. They are near in meaning, never a match to choose from.
    semantic_only: bool = False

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
    datagroup: str | None = None,
    status_filter: tuple[CatalogStatus, ...] | None = None,
    top_k: int = 5,
    catalog: tuple[SeriesMeta, ...] | None = None,
    alternatives: Sequence[str] = (),
    semantic: SemanticSearch | None = None,
) -> DiscoveryResult:
    """Discover registered catalog series matching a natural language query.

    Filters are deterministic:
    1. Scope filters: source, frequency, status.
    2. Exact alias & keyword token match via `resolve_series`, for the query,
       its reviewed synonym form and the model's `alternatives`. The forms'
       verdicts are merged by rule (`catalog/query_expansion.py`, T04.4).
    3. Trust level check on the merged winner:
       - AUTHORITATIVE & VERIFIED: can auto-proceed.
       - INFERRED: requires confirmation.
       - UNKNOWN: blocked.
    """
    repo_root = repo_root.resolve()
    query_digest = hashlib.sha256(fold(query).encode("utf-8")).hexdigest()

    all_catalog = catalog if catalog is not None else load_catalog(repo_root)
    bindings = load_bindings(repo_root)

    # 1. Apply deterministic filters
    scope_ids = search_index(all_catalog).select(
        source=source, frequency=frequency, datagroup=datagroup, statuses=status_filter
    )
    matching = load_series_matching(repo_root)
    # BDDK's variant vocabulary is irrelevant once an EVDS-only scope is set.
    bank_groups = None if source == "evds" else load_bank_groups(repo_root)
    structure = None if source == "evds" else load_bddk_structure(repo_root)
    #: Every series some form was resolved over, for the candidate rows below.
    searched: dict[str, SeriesMeta] = {}

    def resolve_one(text: str) -> SeriesResolution:
        """2. Resolve one form over the scope narrowed to its own words."""

        selected_ids = scope_ids & lexical_candidates(all_catalog, text, matching)
        filtered_catalog = [item for item in all_catalog if item.series_id in selected_ids]
        if not filtered_catalog:
            return SeriesResolution(
                verdict="none",
                phrase_sha256=hashlib.sha256(fold(text).encode("utf-8")).hexdigest(),
                reason_tr=_NO_SCOPE_MATCH_TR,
            )
        # Score the all-word candidates first. When the best candidate has a
        # full-length alias match, no one-word candidate can tie it. Otherwise
        # resolve the full safe superset so legacy ranking stays unchanged.
        words = {token.literal for token in matching.phrase_tokens(text)}
        all_word_ids = lexical_candidates(all_catalog, text, matching, require_all=True)
        narrowed = tuple(item for item in filtered_catalog if item.series_id in all_word_ids)
        if len(words) >= 2 and narrowed:
            candidate_result = resolve_series(
                text, catalog=narrowed, period=period, bank_groups=bank_groups,
                structure=structure, matching=matching,
            )
            if (candidate_result.verdict in {"exact", "ambiguous", "blocked"}
                    and candidate_result.candidates
                    and candidate_result.candidates[0].score >= len(words)):
                searched.update((item.series_id, item) for item in narrowed)
                return candidate_result
        searched.update((item.series_id, item) for item in filtered_catalog)
        return resolve_series(
            text, catalog=tuple(filtered_catalog), period=period,
            bank_groups=bank_groups, structure=structure, matching=matching,
        )

    merged = resolve_forms(
        query,
        alternatives,
        resolve=resolve_one,
        synonyms=load_series_synonyms(repo_root),
        matching=matching,
    )
    resolution = merged.resolution
    dropped = dict(merged.dropped)
    forms = tuple(
        DiscoveryForm(text=form.text, origin=form.origin, dropped_tr=dropped.get(index))
        for index, form in enumerate(merged.forms)
    )

    # Map catalog candidates to rich DiscoveryCandidate models. Variants of one
    # BDDK item collapse to their first (the resolver puts the default variant
    # first) before `top_k` cuts, so the few rows shown are different items. A
    # phrase naming several bank groups keeps one row per item and group.
    meta_by_id = searched
    named_groups = bank_groups.detect(query).groups if bank_groups is not None else ()
    variants = _item_variants(list(searched.values()), structure) if structure is not None else {}
    every_group = {party for parties, _ in variants.values() for party in parties}
    rich_candidates: list[DiscoveryCandidate] = []
    seen: set[tuple[str, str | None]] = set()
    for c in resolution.candidates:
        if len(rich_candidates) >= top_k:
            break
        meta = meta_by_id.get(c.series_id)
        if meta is None:
            continue
        variant = structure.variant(c.series_id) if structure is not None else None
        key = (
            structure.item_key(c.series_id) if structure is not None else c.series_id,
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
                datagroup_code=meta.datagroup_code,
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
                found_by=merged.found_by.get(c.series_id, ()),
            )
        )

    verdict = resolution.verdict
    reason = resolution.reason_tr
    requires_conf = False
    semantic_only = False
    word_matches = list(rich_candidates)

    # T04.3: semantic candidates widen recall where the words did not meet.
    # Never on an `exact` or `blocked` verdict, and never on a qualifier or
    # dimension refusal (a `none` that still names near series): semantic
    # evidence ranks candidates, it does not overrule a reviewed refusal.
    # The words narrowed `meta_by_id` to series sharing one of them; semantic
    # recall is for exactly the series that share none, so it draws on the
    # whole scope (source, frequency, data group, status filters still apply).
    if semantic is not None and (
        verdict == "ambiguous" or (verdict == "none" and not resolution.candidates)
    ):
        scope_meta = {item.series_id: item for item in all_catalog if item.series_id in scope_ids}
        try:
            ranked = semantic.rank(
                query,
                allowed=frozenset(scope_ids),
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
                meta_by_id=scope_meta,
                bindings=bindings,
                structure=structure,
                variants=variants,
                every_group=every_group,
                top_k=top_k,
                rrf_k=semantic.settings.rrf_k,
            )
            if verdict == "none":
                verdict = "ambiguous"
                semantic_only = True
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
        forms=forms,
        exact_origin=merged.exact_origin if verdict == "exact" else None,
        measure_hints=tuple(dict.fromkeys(hint for _, hint in merged.measure_hints)),
        # Whether the choice is the user's is judged on the series the words
        # matched; a semantic neighbour is not a match (it is shown as one
        # only when the words found nothing at all).
        definition_differs=verdict == "ambiguous"
        and _definitions_differ(word_matches or rich_candidates),
        semantic_only=semantic_only,
    )


_NO_SCOPE_MATCH_TR = "Belirtilen filtrelere uyan hiçbir kayıtlı seri bulunamadı"


def _unit_kind(unit: str) -> str | None:
    """What a unit measures, without its scale: `bin TL`, `milyon TL` and
    `TRY_million` are all TL amounts. `None` when the catalog has no unit.

    A unit with a slash (`TL/m2`, `USD/ons`) is a price or a rate and is its
    own kind.
    """

    text = fold(unit).replace("_", " ")
    if not text.strip():
        return None
    if "/" in text:
        return text
    if "=100" in text or "endeks" in text or "index" in text:
        return "index"
    if "yuzde" in text or "percent" in text or "oran" in text:
        return "percent"
    if "dolar" in text or "usd" in text:
        return "amount_usd"
    if "eur" in text:
        return "amount_eur"
    if any(word in text.split() for word in ("tl", "try")) or "turk lirasi" in text:
        return "amount_try"
    if any(word in text for word in ("adet", "count", "kisi", "person", "islem", "kez")):
        return "count"
    return text


def _definitions_differ(candidates: Sequence[DiscoveryCandidate]) -> bool:
    """Whether the shown candidates measure different things (T04.4 `tanim_farki`).

    Different items of one table are a choice the model may make with a
    reason. A stock against a ratio, TL against percent, monthly against
    weekly, or BDDK against EVDS changes what the answer means, so that
    choice is the user's. Scale is not a difference (`bin TL` against
    `milyon TL`), and neither is a field the catalog left unknown.
    """

    aspects = (
        lambda c: c.measure_type if c.measure_type is not MeasureType.UNKNOWN else None,
        lambda c: _unit_kind(c.unit),
        lambda c: c.frequency,
        lambda c: c.source,
    )
    return any(
        len({value for c in candidates if (value := aspect(c)) is not None}) > 1
        for aspect in aspects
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
    structure: BddkStructure | None,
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
        variant = structure.variant(series_id) if structure is not None else None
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
    # Semantics widen recall; they never push out a series the words matched.
    # Measured live (demo follow-up, 2026-09-23): two EVDS "Taşıt Kredisi (TL,
    # Stok, %)" rates tied on the words, the fusion let a nearer-in-meaning
    # stock series take one of the three slots, and the model saw a single
    # vehicle loan rate beside a series measuring something else.
    lexical_set = set(lexical_keys)
    order = [key for key in order if key in lexical_set] + [
        key for key in order if key not in lexical_set
    ]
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


def _family_key(series_id: str, structure: BddkStructure | None) -> str:
    """One BDDK item, or one EVDS data group: siblings shown once."""

    variant = structure.variant(series_id) if structure is not None else None
    return variant.item_key if variant is not None else series_family(series_id)

