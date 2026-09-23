"""Bind a phrase to exactly one registered series, or refuse with a reason.

The rule this enforces is the one the whole catalog exists for: **a series whose
status is not `ready` may not stand behind a published number, and no model may
overrule that.** `evds.consumer_loans_and_cards.total` is the example worth
keeping in mind — an authoritative EVDS series that includes credit card
balances, so answering a consumer-loans question with it yields a number that is
sourced and wrong. Sourced and wrong is worse than no answer, because it
survives review.

Matching is deterministic and reads only registry text: the alias vocabulary we
maintain, and the reviewed `series_name` as a weaker fallback. No model is
consulted, so the same phrase always resolves the same way and the resolution
can be replayed from the two CSV files alone.

Ties are not broken, with one exception that says so in its reason: variants of
one BDDK item (bank group, column) fall to the reviewed default when the phrase
named neither (Goal_Uygulama_Plani.md T04.2). Two equally good different series
produce `ambiguous`, which routes into the clarification machinery that already
exists — asking is cheap, and picking one silently is how a plausible wrong
series gets published.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from ..contracts import CatalogStatus, SeriesCandidate, SeriesMeta, SeriesResolution
from .matching import PARENTHETICAL, Intent, SeriesMatching, Token, fold, load_series_matching

if TYPE_CHECKING:
    from .bank_groups import BankGroupVocabulary
    from .bddk_structure import BddkStructure

__all__ = ["fold", "rank_series", "resolve_series", "usable_series"]

#: An alias match is worth more than a name overlap of the same size: the alias
#: file was written for matching, the series name was written for a human.
#: A stem match weighs the same as a literal one; the difference is recorded in
#: `why_matched`, never in the score, so it cannot break a tie that keeps a
#: phrase `ambiguous` (Goal_Uygulama_Plani.md T04.1).
_ALIAS_WEIGHT = 1.0
_NAME_WEIGHT = 0.5
#: One shared generic word ("konut", "toplam") is not grounding.
_MIN_NAME_OVERLAP = 2
#: How many scored series a qualifier or dimension refusal shows.
_NEAR_UNSATISFIED = 5


@dataclass(frozen=True)
class _Scored:
    """A series that scored, why, and which phrase words the evidence used."""

    series: SeriesMeta
    score: float
    why: str
    matched: frozenset[str]


@dataclass(frozen=True)
class _Context:
    """What the verdict and the candidate order need besides the scores."""

    phrase: tuple[Token, ...]
    matching: SeriesMatching
    structure: "BddkStructure | None"
    named_dimensions: frozenset[str]
    party_named: bool
    #: The whole phrase folded, or None where only part of the phrase is
    #: evidence (the bank-group path takes the group words out).
    folded_phrase: str | None = None


def _distinct(tokens: tuple[Token, ...]) -> tuple[Token, ...]:
    seen: dict[str, Token] = {}
    for token in tokens:
        seen.setdefault(token.literal, token)
    return tuple(seen.values())


def _find(token: Token, phrase: tuple[Token, ...], matching: SeriesMatching) -> Token | None:
    """The phrase word `token` matches, preferring the literal one."""

    for candidate in phrase:
        if candidate.literal == token.literal:
            return candidate
    for candidate in phrase:
        if matching.matches(candidate, token):
            return candidate
    return None


def _pairs(pairs: list[str]) -> str:
    return f" ({', '.join(pairs)})" if pairs else ""


def _score(
    series: SeriesMeta,
    phrase: tuple[Token, ...],
    matching: SeriesMatching,
    text: Callable[[str], str] | None = None,
) -> tuple[float, str, frozenset[str]]:
    """Best evidence that `series` is what the phrase named, why, and the words it answers.

    The words are every phrase word any alias or the name answers, not only
    the best evidence's: "Tüketici kredileri toplam" answers "toplam" through
    its name even when its alias wins the score. `phrase` holds distinct
    phrase words. `text`, when given, rewrites each
    alias and the name before comparison (the bank-group path takes the
    series' own group label out of them).
    """

    view = text or (lambda value: value)
    # (score, all literal, reason): at an equal score a literal reason is shown.
    best: tuple[float, bool, str] = (0.0, False, "")
    answered: set[str] = set()
    for alias in series.aliases:
        alias_tokens = _distinct(matching.text_tokens(view(alias), series.name_tr))
        if not alias_tokens:
            continue
        # Every word of the alias must appear. A partial alias hit is not a hit:
        # "ipotekli konut satisi" must not match on "konut satisi" alone, or the
        # narrower series would never win against the broader one.
        pairs: list[str] = []
        used: set[str] = set()
        for token in alias_tokens:
            hit = _find(token, phrase, matching)
            if hit is None:
                break
            used.add(hit.literal)
            if hit.literal != token.literal:
                pairs.append(f"{hit.literal}->{token.literal}")
        else:
            why = f"kok esanlamli: {alias}{_pairs(pairs)}" if pairs else f"esanlamli: {alias}"
            best = max(best, (_ALIAS_WEIGHT * len(alias_tokens), not pairs, why))
            answered |= used

    name_tokens = _distinct(
        matching.text_tokens(view(PARENTHETICAL.sub(" ", series.name_tr)), series.name_tr)
    )
    # One phrase word counts for one name word only ("kredisi" against a name
    # holding both "kredi" and "krediler"). Literal pairs are taken first, so a
    # stem pair never claims a phrase word a literal pair needed.
    shared: list[str] = []
    pairs = []
    free = list(phrase)
    for literal_pass in (True, False):
        for token in name_tokens:
            if token.literal in shared:
                continue
            hit = next(
                (
                    candidate
                    for candidate in free
                    if (candidate.literal == token.literal)
                    or (not literal_pass and matching.matches(candidate, token))
                ),
                None,
            )
            if hit is None:
                continue
            free.remove(hit)
            shared.append(token.literal)
            if hit.literal != token.literal:
                pairs.append(f"{hit.literal}->{token.literal}")
    overlap = len(shared)
    if overlap >= _MIN_NAME_OVERLAP:
        words = " ".join(sorted(shared))
        why = (
            f"kok ad ortusmesi: {words}{_pairs(pairs)}" if pairs else f"ad ortusmesi: {words}"
        )
        best = max(best, (_NAME_WEIGHT * overlap, not pairs, why))
    if best[0] <= 0:
        return 0.0, "", frozenset()
    answered |= {token.literal for token in phrase if token not in free}
    return best[0], best[2], frozenset(answered)


def _score_all(
    catalog: Sequence[SeriesMeta], phrase: tuple[Token, ...], matching: SeriesMatching
) -> list[_Scored]:
    scored: list[_Scored] = []
    for series in catalog:
        score, why, matched = _score(series, phrase, matching)
        if score > 0:
            scored.append(_Scored(series, score, why, matched))
    return scored


def _satisfies(
    item: _Scored, intent: Intent, matching: SeriesMatching, structure: "BddkStructure | None"
) -> bool:
    if matching.satisfies(item.series, intent):
        return True
    # A column label does not always say it ("Kısa Toplam" never says
    # "vadeli"); the column dictionary does.
    return (
        intent.kind == "dimension"
        and structure is not None
        and structure.satisfies(item.series.series_id, intent.key)
    )


def _gate(
    scored: list[_Scored],
    intents: tuple[Intent, ...],
    matching: SeriesMatching,
    structure: "BddkStructure | None",
) -> tuple[list[_Scored], str | None]:
    """Only series that satisfy every qualifier and dimension may win.

    Stemming makes subset matches stronger, and a subset match that leaves a
    calculation ("oranı", "reel") or a dimension ("TL", "kısa vadeli") of the
    phrase unanswered is a plausible wrong series. When no scored series
    satisfies them, the verdict is `none` with the reason, never the stock or
    the undivided total the phrase was built on.
    """

    if not intents or not scored:
        return scored, None
    eligible = [
        item
        for item in scored
        if all(_satisfies(item, intent, matching, structure) for intent in intents)
    ]
    if eligible:
        return eligible, None
    unmet = [
        intent
        for intent in intents
        if not any(_satisfies(item, intent, matching, structure) for item in scored)
    ] or list(intents)
    qualifiers = [intent.label_tr for intent in unmet if intent.kind == "qualifier"]
    if qualifiers:
        return [], (
            f"Ifade dogrudan bir seri degil, turetme gerektiriyor ({', '.join(qualifiers)}); "
            "gosterilen seriler yalniz bilesen olabilir"
        )
    labels = ", ".join(intent.label_tr for intent in unmet)
    return [], f"Sorgudaki boyutu ({labels}) tasiyan kayitli seri yok"


def _refuse_unsatisfied(scored: list[_Scored], reason: str, digest: str) -> SeriesResolution:
    near = sorted(
        scored, key=lambda item: (-item.score, not item.series.status.usable, item.series.series_id)
    )
    return SeriesResolution(
        verdict="none",
        phrase_sha256=digest,
        candidates=tuple(_candidate(item) for item in near[:_NEAR_UNSATISFIED]),
        reason_tr=reason,
    )


def _covers(series: SeriesMeta, period: tuple[str, str]) -> bool:
    start, end = period
    if series.coverage_start is None or series.coverage_end is None:
        return False
    return series.coverage_start <= start and series.coverage_end >= end


def _candidate(item: _Scored) -> SeriesCandidate:
    series = item.series
    return SeriesCandidate(
        series_id=series.series_id,
        name_tr=series.name_tr,
        source=series.source,
        frequency=series.frequency,
        measure_type=series.measure_type,
        cumulation=series.cumulation,
        reset_frequency=series.reset_frequency,
        unit=series.unit,
        coverage_start=series.coverage_start,
        coverage_end=series.coverage_end,
        score=item.score,
        trust=series.trust,
        status=series.status,
        why_matched=item.why,
    )


def _blocked_reason(series: SeriesMeta) -> str:
    note = f" ({series.notes[0]})" if series.notes else ""
    return (
        f"{series.name_tr} kayitli, ancak durumu {series.status.value}; "
        f"yayimlanan bir sayiya baglanamaz{note}"
    )


def _item_key(item: _Scored, context: _Context) -> str:
    if context.structure is None:
        return item.series.series_id
    return context.structure.item_key(item.series.series_id)


def _unmatched_words(item: _Scored, context: _Context) -> int:
    """Words of the item's own name the phrase did not ask for, parentheses included.

    "Konut" is what "konut kredileri" asked for; "Konut (Dövize Endeksli)"
    and "Takipteki Konut Kredileri" each add words it did not.
    """

    variant = context.structure.variant(item.series.series_id) if context.structure else None
    leaf = variant.leaf_name if variant is not None else item.series.name_tr
    tokens = _distinct(context.matching.text_tokens(leaf, item.series.name_tr))
    return sum(
        1
        for token in tokens
        if not any(context.matching.matches(word, token) for word in context.phrase)
    )


def _variant_rank(item: _Scored, context: _Context) -> tuple[bool, bool]:
    structure = context.structure
    variant = structure.variant(item.series.series_id) if structure is not None else None
    if structure is None or variant is None:
        return (False, False)
    return (variant.party != structure.default_party, not structure.is_default_column(variant))


def _order(items: Sequence[_Scored], context: _Context) -> list[_Scored]:
    """Best first; an item's variants together, its default variant first.

    Among equally scored items the one naming least beyond the phrase comes
    first, so a reader that shows only the first few sees the plain item.
    This only orders -- it never makes a verdict.
    """

    return sorted(
        items,
        key=lambda item: (
            not item.series.status.usable,
            -item.score,
            _unmatched_words(item, context),
            _item_key(item, context),
            _variant_rank(item, context),
            item.series.series_id,
        ),
    )


def _default(usable: list[_Scored], context: _Context) -> tuple[_Scored, str] | None:
    """The default variant when every tied usable series is one item's variant."""

    structure = context.structure
    if structure is None:
        return None
    variants = [structure.variant(item.series.series_id) for item in usable]
    if any(variant is None for variant in variants):
        return None
    chosen = structure.choose_default(
        [variant for variant in variants if variant is not None],
        named_dimensions=context.named_dimensions,
        party_named=context.party_named,
    )
    if chosen is None:
        return None
    variant, note = chosen
    winner = next(item for item in usable if item.series.series_id == variant.series_id)
    return winner, note


def _whole_phrase_alias(usable: list[_Scored], context: _Context) -> tuple[_Scored, str] | None:
    """The one tied series with an alias that *is* the whole phrase.

    A literal alias equal to the entire phrase outranks stem and name evidence
    of the same score (Goal_Uygulama_Plani.md T04: "birebir alias eşleşmesi
    her zaman kökten ... önce gelir"). Generated aliases of raw catalog items
    ("toplam krediler toplam") reach the same score through stems; the alias a
    reviewer wrote for exactly this wording must not be tied by them. Two
    series both carrying the phrase as an alias stay `ambiguous`.
    """

    target = context.folded_phrase
    if not target:
        return None
    # Literal first; only when no alias is literally the phrase does an
    # inflected one ("toplam kredilerin" for "toplam krediler") count.
    for literal in (True, False):
        hits = [
            item
            for item in usable
            if any(
                _alias_is_whole_phrase(alias, item.series, context, literal=literal)
                for alias in item.series.aliases
            )
        ]
        if len(hits) == 1:
            return hits[0], f"birebir esanlamli: '{target}' ifadenin tamami"
        if hits:
            return None
    return None


def _alias_is_whole_phrase(
    alias: str, series: SeriesMeta, context: _Context, *, literal: bool
) -> bool:
    """The alias says exactly what the phrase says, inflection aside.

    Literally equal, or (second tier) word for word in the same order, each
    alias word matched literally or by a T04.1 stem. "toplam kredilerin" is
    the whole of the alias "toplam krediler"; "takipteki toplam krediler"
    and "krediler toplam" are not.
    """

    if literal:
        return " ".join(fold(alias).split()) == context.folded_phrase
    # Counted with repeats: a generated raw-item alias such as "toplam
    # krediler toplam" names three words, not the two the phrase has.
    alias_tokens = tuple(context.matching.text_tokens(alias, series.name_tr))
    if not alias_tokens or len(alias_tokens) != len(context.phrase):
        return False
    # Word for word and in order: "krediler toplam" is not "toplam krediler".
    return all(
        word.literal == token.literal or context.matching.matches(word, token)
        for word, token in zip(context.phrase, alias_tokens)
    )


def _supersets(winner: _Scored, rivals: Sequence[_Scored], context: _Context) -> list[_Scored]:
    """Other items answering every phrase word the winner does, and more.

    Compared item against item: variants of the winner's own item match the
    same words and never count against it.
    """

    own = _item_key(winner, context)
    return [
        item
        for item in rivals
        if item.series.status.usable
        and _item_key(item, context) != own
        and winner.matched < item.matched
    ]


def resolve_series(
    phrase: str,
    *,
    catalog: tuple[SeriesMeta, ...],
    period: tuple[str, str] | None = None,
    bank_groups: "BankGroupVocabulary | None" = None,
    matching: SeriesMatching | None = None,
    structure: "BddkStructure | None" = None,
) -> SeriesResolution:
    """Resolve `phrase` against the catalog.

    `exact` means one usable series won outright. `ambiguous` means several did
    and the user has to say which. `blocked` means the best match is registered
    but a reviewer ruled it out, or it does not cover the requested months.
    `none` means nothing matched at all, or nothing matched that carries the
    calculation or dimension the phrase asked for.

    `matching` defaults to the reviewed `config/catalog/series_matching.v1.json`.
    `structure` is opt-in: it is built from generated inventory data, so a
    caller passes `load_bddk_structure(repo_root)` explicitly; without it every
    BDDK series resolves unstructured.

    A blocked sibling stays in `candidates` even when the verdict is `exact`, so
    the trace shows what was considered and set aside, not only what won.
    """

    digest = hashlib.sha256(fold(phrase).encode("utf-8")).hexdigest()
    matching = matching or load_series_matching()
    all_tokens = matching.phrase_tokens(phrase)
    phrase_tokens = _distinct(all_tokens)
    intents = matching.intents(all_tokens)
    named_dimensions = frozenset(intent.key for intent in intents if intent.kind == "dimension")
    scored = _score_all(catalog, phrase_tokens, matching)
    if bank_groups is not None:
        mention = bank_groups.detect(phrase)
        if mention.groups:
            content = _content(phrase_tokens, mention.content_tokens)
            return _resolve_for_groups(
                mention.groups,
                content,
                scored,
                catalog=catalog,
                period=period,
                digest=digest,
                bank_groups=bank_groups,
                intents=intents,
                context=_Context(content, matching, structure, named_dimensions, party_named=True),
            )
    eligible, unmet = _gate(scored, intents, matching, structure)
    if unmet is not None:
        return _refuse_unsatisfied(scored, unmet, digest)
    context = _Context(
        phrase_tokens,
        matching,
        structure,
        named_dimensions,
        party_named=False,
        folded_phrase=" ".join(fold(phrase).split()),
    )
    return _conclude(eligible, period=period, digest=digest, context=context)


def _content(phrase: tuple[Token, ...], content_literals: frozenset[str]) -> tuple[Token, ...]:
    """The phrase words left once the bank-group words are taken out.

    The detector works on folded words; the tokens keep the phrase's own
    Turkish spelling, so the words left are stemmed as the user wrote them.
    """

    return tuple(token for token in phrase if token.literal in content_literals)


def _conclude(
    scored: list[_Scored],
    *,
    period: tuple[str, str] | None,
    digest: str,
    context: _Context,
) -> SeriesResolution:
    """The verdict over already scored matches -- the rules `resolve_series` names."""

    if not scored:
        return SeriesResolution(
            verdict="none",
            phrase_sha256=digest,
            reason_tr="Bu ifadeye karsilik gelen kayitli bir seri yok",
        )

    top = max(item.score for item in scored)
    tied = [item for item in scored if item.score == top]
    usable = [item for item in tied if item.series.status.usable]

    uncovered: list[_Scored] = []
    if period is not None:
        uncovered = [item for item in usable if not _covers(item.series, period)]
        usable = [item for item in usable if _covers(item.series, period)]

    ordered = _order(tied, context)
    candidates = tuple(_candidate(item) for item in ordered)

    if not usable:
        if uncovered and period is not None:
            series = uncovered[0].series
            reason = (
                f"{series.name_tr} kapsami {series.coverage_start}..{series.coverage_end}; "
                f"istenen donem {period[0]}..{period[1]} disinda kaliyor"
            )
        else:
            reason = _blocked_reason(ordered[0].series)
        return SeriesResolution(
            verdict="blocked",
            phrase_sha256=digest,
            candidates=candidates,
            reason_tr=reason,
        )

    note = ""
    if len(usable) > 1:
        chosen = _whole_phrase_alias(usable, context) or _default(usable, context)
        if chosen is None:
            names = ", ".join(sorted(item.series.name_tr for item in usable))
            return SeriesResolution(
                verdict="ambiguous",
                phrase_sha256=digest,
                candidates=candidates,
                reason_tr=f"Birden fazla kayitli seri esit derecede uyuyor: {names}",
            )
        winner, note = chosen
    else:
        winner = usable[0]

    rivals = [
        item for item in scored if period is None or _covers(item.series, period)
    ]
    wider = _supersets(winner, rivals, context)
    if wider:
        extra = sorted(set().union(*(item.matched for item in wider)) - winner.matched)
        return SeriesResolution(
            verdict="ambiguous",
            phrase_sha256=digest,
            candidates=tuple(_candidate(item) for item in [winner, *_order(wider, context)]),
            reason_tr=(
                f"{winner.series.name_tr} sorgudaki '{' '.join(extra)}' kelimesini karsilamiyor; "
                "bunu da karsilayan baska kalemler var"
            ),
        )

    if note:
        winner = replace(winner, why=f"{winner.why}; {note}")
    # The winner leads the list so `series_id` reads off candidates[0]; the
    # rejected siblings follow it.
    rest = [item for item in ordered if item.series.series_id != winner.series.series_id]
    return SeriesResolution(
        verdict="exact",
        phrase_sha256=digest,
        candidates=tuple(_candidate(item) for item in [winner, *rest]),
    )


#: How many near series a group refusal names -- enough to show where the
#: phrase would have gone without the group, not a catalogue listing.
_NEAR_WITHOUT_GROUP = 3


def _resolve_for_groups(
    groups: tuple[str, ...],
    content_tokens: tuple[Token, ...],
    unfiltered: list[_Scored],
    *,
    catalog: tuple[SeriesMeta, ...],
    period: tuple[str, str] | None,
    digest: str,
    bank_groups: "BankGroupVocabulary",
    intents: tuple[Intent, ...],
    context: _Context,
) -> SeriesResolution:
    """Resolve within the bank groups the phrase named, never outside them.

    The group words are not evidence of what is measured: they are taken out
    of the phrase, and each series' own group label out of its name and
    aliases, so "kamu" cannot make every Kamu series look like a match. One
    group resolves as usual inside that group. Several groups each keep their
    best match and the verdict is `ambiguous` -- one series cannot answer for
    two groups, and choosing one would drop the other silently. A named group
    with no match is `none`, with the nearest series of other groups shown so
    the answer can say what does exist.
    """

    in_groups = _scored_in_groups(
        groups, content_tokens, catalog=catalog, bank_groups=bank_groups, matching=context.matching
    )
    flat = [item for _, item in in_groups]
    eligible, unmet = _gate(flat, intents, context.matching, context.structure)
    if unmet is not None:
        return _refuse_unsatisfied(flat, unmet, digest)
    kept = {item.series.series_id for item in eligible}
    by_group: dict[str, list[_Scored]] = {group: [] for group in groups}
    for group_id, item in in_groups:
        if item.series.series_id in kept:
            by_group.setdefault(group_id, []).append(item)

    labels = ", ".join(groups)
    missing = [group for group in groups if not by_group.get(group)]
    if len(groups) == 1:
        if not missing:
            return _conclude(by_group[groups[0]], period=period, digest=digest, context=context)
        near = sorted(unfiltered, key=lambda item: (-item.score, item.series.series_id))
        return SeriesResolution(
            verdict="none",
            phrase_sha256=digest,
            candidates=tuple(_candidate(item) for item in near[:_NEAR_WITHOUT_GROUP]),
            reason_tr=f"Sorgudaki banka grubu ({labels}) icin eslesen kayitli seri yok",
        )

    per_group: list[list[SeriesCandidate]] = []
    for group in groups:
        items = by_group.get(group) or []
        if not items:
            continue
        top = max(item.score for item in items)
        best = _order([item for item in items if item.score == top], context)
        per_group.append([_candidate(item) for item in best])
    # Round-robin, so a reader that can show only the first few candidates
    # still sees every named group before a second candidate of any one.
    candidates: list[SeriesCandidate] = [
        group_candidates[rank]
        for rank in range(max((len(items) for items in per_group), default=0))
        for group_candidates in per_group
        if rank < len(group_candidates)
    ]
    if not candidates:
        return SeriesResolution(
            verdict="none",
            phrase_sha256=digest,
            reason_tr=f"Sorgudaki banka gruplari ({labels}) icin eslesen kayitli seri yok",
        )
    reason = (
        f"Sorgu birden fazla banka grubunu adlandiriyor ({labels}); "
        "her grup icin ayri seri secilmeli"
    )
    if missing:
        reason += f"; {', '.join(missing)} icin eslesen seri yok"
    return SeriesResolution(
        verdict="ambiguous",
        phrase_sha256=digest,
        candidates=tuple(candidates),
        reason_tr=reason,
    )


def _scored_in_groups(
    groups: tuple[str, ...],
    content_tokens: tuple[Token, ...],
    *,
    catalog: tuple[SeriesMeta, ...],
    bank_groups: "BankGroupVocabulary",
    matching: SeriesMatching,
) -> list[tuple[str, _Scored]]:
    """Every series of the named groups that scores, with the group it counts for."""

    scored: list[tuple[str, _Scored]] = []
    for series in catalog:
        if not bank_groups.matches(series, groups):
            continue

        def view(value: str, series: SeriesMeta = series) -> str:
            return bank_groups.without_label(value, series)

        score, why, matched = _score(series, content_tokens, matching, view)
        if score <= 0:
            continue
        group_id = bank_groups.group_of(series) or bank_groups.document.system_wide_group
        scored.append((group_id, _Scored(series, score, why, matched)))
    return scored


def rank_series(
    phrase: str,
    *,
    catalog: tuple[SeriesMeta, ...],
    bank_groups: "BankGroupVocabulary | None" = None,
    matching: SeriesMatching | None = None,
) -> tuple[SeriesCandidate, ...]:
    """Every series that scored for `phrase`, best first. Read-only.

    This is the measurement view of `resolve_series`, not a second resolver:
    it scores exactly as `resolve_series` does (bank-group phrases score only
    inside the named groups) but returns the whole ranking instead of a
    verdict, so top-k hit rates can be computed. It never decides anything --
    a series ranked first here is not thereby `exact`.

    Order is fixed: higher score first, then usable before not usable, then
    `series_id`. Coverage is not considered; a period narrows a verdict, not
    a ranking. Qualifiers, dimensions and BDDK defaults are not applied either:
    a ranking stays at series level and keeps showing the components a derived
    phrase would combine.
    """

    matching = matching or load_series_matching()
    phrase_tokens = _distinct(matching.phrase_tokens(phrase))

    scored: list[_Scored]
    mention = bank_groups.detect(phrase) if bank_groups is not None else None
    if bank_groups is not None and mention is not None and mention.groups:
        scored = [
            item
            for _, item in _scored_in_groups(
                mention.groups,
                _content(phrase_tokens, mention.content_tokens),
                catalog=catalog,
                bank_groups=bank_groups,
                matching=matching,
            )
        ]
    else:
        scored = _score_all(catalog, phrase_tokens, matching)
    ordered = sorted(
        scored,
        key=lambda item: (-item.score, not item.series.status.usable, item.series.series_id),
    )
    return tuple(_candidate(item) for item in ordered)


def usable_series(catalog: tuple[SeriesMeta, ...]) -> dict[str, SeriesMeta]:
    """Every series that may back a claim, keyed by id."""

    return {
        series.series_id: series
        for series in catalog
        if series.status is CatalogStatus.READY
    }
