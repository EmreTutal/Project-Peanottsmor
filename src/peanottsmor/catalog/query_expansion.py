"""Resolve a phrase together with its reviewed synonyms and model alternatives.

`resolve_series()` reads one phrase literally (plus stems). Two gaps are left
on purpose for this layer (Goal_Uygulama_Plani.md T04.4): a word the catalog
never uses ("enflasyon" for TÜFE, "batık krediler" for takipteki alacaklar),
and a model that wants to try its own wording. Both become extra query forms;
the resolver's scoring and verdicts do not change.

Scores from different phrases are not comparable, so forms are never ranked
against each other. The merge is a rule instead: `exact` only when every form
that found anything agrees on one series; any disagreement is `ambiguous` with
the candidates of all forms, each labelled by the forms that found it. A form
that drops a qualifier or dimension the user named ("oran", "TL") is set
aside, because it would resolve a different question.

`catalog search` and the T04.0 evaluation call the same function, so the gate
measures what the planner sees.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from ..contracts import SeriesCandidate, SeriesResolution
from .matching import SeriesMatching, Token, fold, load_series_matching

__all__ = [
    "MergedResolution",
    "QueryForm",
    "SeriesSynonyms",
    "SynonymEntry",
    "expand_forms",
    "load_series_synonyms",
    "merge_resolutions",
    "resolve_forms",
]

SERIES_SYNONYMS_RELATIVE = Path("config") / "catalog" / "series_synonyms.v1.json"
_REPO_ROOT = Path(__file__).resolve().parents[3]

FormOrigin = Literal["user", "synonym", "alternative", "alternative_synonym"]
ExactOrigin = Literal["user", "synonym", "alternative"]
MeasureHint = Literal["yillik_degisim", "aylik_degisim"]

MERGE_REASON_TR = (
    "Sorgu bicimleri ayni seride birlesmiyor; gosterilen adaylardan biri gerekceyle secilmeli"
)
UNCOVERED_REASON_TR = "Esanlam bicimi sorgunun su kelimelerini karsilamiyor"


class SynonymEntry(BaseModel):
    """One reviewed mapping from everyday wording to the catalog's term."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    entry_id: str = Field(min_length=1)
    phrases: tuple[str, ...] = Field(min_length=1)
    catalog_term: str = Field(min_length=1)
    olcu_ipucu: MeasureHint | None = None
    note_tr: str = ""


class SeriesSynonymsDocument(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", populate_by_name=True)

    schema_version: Literal["1.0"]
    comment: str = Field(default="", alias="_comment")
    max_model_alternatives: int = Field(ge=0)
    max_forms: int = Field(ge=1)
    entries: tuple[SynonymEntry, ...]


@dataclass(frozen=True)
class QueryForm:
    """One phrase handed to the resolver, and where it came from."""

    text: str
    origin: FormOrigin
    #: Index of the form this one was expanded from; `None` for user/alternative.
    parent: int | None = None
    #: Applied synonym entries, as `(entry_id, "from->to")` in folded text.
    synonyms: tuple[tuple[str, str], ...] = ()
    #: Words of the parent that no synonym replaced (synonym forms only).
    carried: tuple[str, ...] = ()


@dataclass(frozen=True)
class MergedResolution:
    """The merged verdict, plus what each form contributed."""

    resolution: SeriesResolution
    forms: tuple[QueryForm, ...]
    form_verdicts: tuple[str, ...]
    #: series_id -> indices of the merged forms whose candidates included it.
    found_by: dict[str, tuple[int, ...]]
    #: Forms left out of the merge, with the reason.
    dropped: tuple[tuple[int, str], ...]
    #: Set only when the verdict is `exact`: the earliest form that won it.
    exact_origin: ExactOrigin | None
    #: `(entry_id, hint)` of synonym entries applied in the forms that were used.
    measure_hints: tuple[tuple[str, MeasureHint], ...]


class SeriesSynonyms:
    """The reviewed synonym dictionary."""

    def __init__(self, document: SeriesSynonymsDocument) -> None:
        self.document = document
        self.max_model_alternatives = document.max_model_alternatives
        self.max_forms = document.max_forms
        self._entries = {entry.entry_id: entry for entry in document.entries}
        if len(self._entries) != len(document.entries):
            raise ValueError("Esanlam sozlugunde tekrar eden entry_id var")

    def entry(self, entry_id: str) -> SynonymEntry:
        return self._entries[entry_id]

    def expand(
        self, text: str, matching: SeriesMatching
    ) -> tuple[str, tuple[tuple[str, str], ...], tuple[str, ...]] | None:
        """`text` with every matching entry applied, the applied pairs and the
        words left untouched; `None` if no entry matched.

        An entry matches when all words of one of its phrases occur in `text`
        in order (stem-equal; other words may sit between). The matched words
        are removed and the catalog term takes the first one's place. Entries
        apply in file order, each to words no earlier entry replaced.
        """

        tokens = matching.phrase_tokens(text)
        words = [token.surface for token in tokens]
        replaced = [False] * len(tokens)
        applied: list[tuple[str, str]] = []
        for entry in self.document.entries:
            for phrase in entry.phrases:
                positions = _subsequence(tokens, replaced, matching.phrase_tokens(phrase), matching)
                if positions is None:
                    continue
                source = " ".join(tokens[index].literal for index in positions)
                for index in positions:
                    replaced[index] = True
                    words[index] = ""
                words[positions[0]] = entry.catalog_term
                applied.append((entry.entry_id, f"{source}->{fold(entry.catalog_term)}"))
                break
        if not applied:
            return None
        carried = tuple(token.surface for token, done in zip(tokens, replaced) if not done)
        return " ".join(word for word in words if word), tuple(applied), carried


def _subsequence(
    tokens: Sequence[Token],
    replaced: Sequence[bool],
    phrase: Sequence[Token],
    matching: SeriesMatching,
) -> list[int] | None:
    positions: list[int] = []
    start = 0
    for wanted in phrase:
        for index in range(start, len(tokens)):
            if not replaced[index] and matching.matches(tokens[index], wanted):
                positions.append(index)
                start = index + 1
                break
        else:
            return None
    return positions or None


@lru_cache(maxsize=4)
def _load(path: str, mtime_ns: int) -> SeriesSynonyms:
    del mtime_ns  # part of the cache key only: an edited file is read again
    document = SeriesSynonymsDocument.model_validate_json(Path(path).read_text(encoding="utf-8"))
    return SeriesSynonyms(document)


def load_series_synonyms(repo_root: Path | None = None) -> SeriesSynonyms:
    """The reviewed dictionary. A missing file is an error, not an empty dictionary."""

    path = (repo_root or _REPO_ROOT) / SERIES_SYNONYMS_RELATIVE
    if not path.is_file():
        raise FileNotFoundError(f"Esanlam sozlugu bulunamadi: {path}")
    return _load(str(path.resolve()), path.stat().st_mtime_ns)


# -- forms -------------------------------------------------------------------


def expand_forms(
    phrase: str,
    alternatives: Sequence[str] = (),
    *,
    synonyms: SeriesSynonyms,
    matching: SeriesMatching,
) -> tuple[QueryForm, ...]:
    """The user's phrase, the model's alternatives, and each one's synonym form.

    Order is fixed: user, its synonym form, then each alternative followed by
    its synonym form. Forms folding to the same text are kept once.
    Alternatives beyond `max_model_alternatives` and forms beyond `max_forms`
    are cut; the user's phrase is always first.
    """

    forms: list[QueryForm] = []
    seen: set[str] = set()

    def add(form: QueryForm) -> int | None:
        key = " ".join(fold(form.text).split())
        if not key or key in seen or len(forms) >= synonyms.max_forms:
            return None
        seen.add(key)
        forms.append(form)
        return len(forms) - 1

    def add_with_synonyms(text: str, origin: FormOrigin, synonym_origin: FormOrigin) -> None:
        index = add(QueryForm(text, origin))
        if index is None:
            return
        expanded = synonyms.expand(text, matching)
        if expanded is not None:
            text_, applied, carried = expanded
            add(QueryForm(text_, synonym_origin, parent=index, synonyms=applied, carried=carried))

    add_with_synonyms(phrase, "user", "synonym")
    if not forms:
        raise ValueError("Bos ifade cozulemez")
    for alternative in alternatives[: synonyms.max_model_alternatives]:
        add_with_synonyms(alternative, "alternative", "alternative_synonym")
    return tuple(forms)


# -- merge -------------------------------------------------------------------


def _intent_keys(text: str, matching: SeriesMatching) -> frozenset[tuple[str, str]]:
    return frozenset(
        (intent.kind, intent.key) for intent in matching.intents(matching.phrase_tokens(text))
    )


def _tag(candidate: SeriesCandidate, form: QueryForm) -> SeriesCandidate:
    if not form.synonyms:
        return candidate
    note = "; ".join(f"esanlam sozlugu: {pair}" for _, pair in form.synonyms)
    why = f"{candidate.why_matched}; {note}" if candidate.why_matched else note
    return candidate.model_copy(update={"why_matched": why})


def _tagged(resolution: SeriesResolution, form: QueryForm) -> SeriesResolution:
    return resolution.model_copy(
        update={"candidates": tuple(_tag(candidate, form) for candidate in resolution.candidates)}
    )


def _round_robin(
    used: Sequence[int],
    forms: Sequence[QueryForm],
    resolutions: Sequence[SeriesResolution],
) -> tuple[SeriesCandidate, ...]:
    """Every used form's candidates, best-first across forms, each id once."""

    merged: list[SeriesCandidate] = []
    seen: set[str] = set()
    depth = max((len(resolutions[index].candidates) for index in used), default=0)
    for rank in range(depth):
        for index in used:
            candidates = resolutions[index].candidates
            if rank < len(candidates) and candidates[rank].series_id not in seen:
                seen.add(candidates[rank].series_id)
                merged.append(_tag(candidates[rank], forms[index]))
    return tuple(merged)


def _uncovered(form: QueryForm, winner: SeriesCandidate, matching: SeriesMatching) -> tuple[str, ...]:
    """Carried words of a synonym form that the winner's name does not contain.

    The resolver ignores query words no series matches, so "bankaların
    özkaynak kârlılığı" rewritten to "bilanço toplam özkaynaklar kârlılığı"
    wins the equity stock on the other three words. A synonym form's `exact`
    therefore needs every word it carried over from the user to appear in the
    winner's name; otherwise the dictionary answered a different question.
    """

    name = matching.phrase_tokens(winner.name_tr)
    return tuple(
        token.surface
        for token in matching.phrase_tokens(" ".join(form.carried))
        if not any(matching.matches(token, word) for word in name)
    )


def _agrees(series_id: str, resolution: SeriesResolution) -> bool:
    if resolution.verdict == "exact":
        return resolution.candidates[0].series_id == series_id
    if resolution.verdict == "ambiguous":
        return any(candidate.series_id == series_id for candidate in resolution.candidates)
    return False


def merge_resolutions(
    forms: Sequence[QueryForm],
    resolutions: Sequence[SeriesResolution],
    *,
    matching: SeriesMatching,
    synonyms: SeriesSynonyms,
) -> MergedResolution:
    """One verdict over the forms' verdicts, by rule.

    - A form (other than the user's) missing a qualifier or dimension the user
      named is dropped.
    - `exact` when some form's exact winner is exact or among the ambiguous
      candidates in every other form that found anything (not `none`). A
      synonym form's winner must also contain every word the form carried
      over from the user; if not, that form counts as `ambiguous`.
    - All forms `none`: the first `none` that carries component candidates,
      else the user's.
    - All non-`none` forms `blocked`: the first of them, unchanged.
    - Otherwise `ambiguous` over every non-`none` form's candidates.

    The merged resolution carries the user phrase's hash.
    """

    if not forms or len(forms) != len(resolutions) or forms[0].origin != "user":
        raise ValueError("Ilk bicim kullanicinin ifadesi olmali ve her bicimin bir sonucu olmali")

    digest = hashlib.sha256(fold(forms[0].text).encode("utf-8")).hexdigest()
    required = _intent_keys(forms[0].text, matching)
    dropped: list[tuple[int, str]] = []
    active: list[int] = [0]
    for index in range(1, len(forms)):
        missing = required - _intent_keys(forms[index].text, matching)
        if missing:
            labels = ", ".join(sorted(key for _, key in missing))
            dropped.append((index, f"kullanicinin adlandirdigi nitelik dusmus: {labels}"))
        else:
            active.append(index)
    found = [index for index in active if resolutions[index].verdict != "none"]

    def result(
        resolution: SeriesResolution, used: Sequence[int], origin: ExactOrigin | None = None
    ) -> MergedResolution:
        found_by: dict[str, list[int]] = {}
        for index in used:
            for candidate in resolutions[index].candidates:
                found_by.setdefault(candidate.series_id, []).append(index)
        hints = (
            (entry_id, hint)
            for index in used
            for entry_id, _ in forms[index].synonyms
            if (hint := synonyms.entry(entry_id).olcu_ipucu) is not None
        )
        return MergedResolution(
            resolution=resolution.model_copy(update={"phrase_sha256": digest}),
            forms=tuple(forms),
            form_verdicts=tuple(each.verdict for each in resolutions),
            found_by={key: tuple(value) for key, value in found_by.items()},
            dropped=tuple(dropped),
            exact_origin=origin,
            measure_hints=tuple(dict.fromkeys(hints)),
        )

    if not found:
        chosen = next((index for index in active if resolutions[index].candidates), 0)
        return result(_tagged(resolutions[chosen], forms[chosen]), [chosen])

    uncovered: dict[int, tuple[str, ...]] = {}
    for index in found:
        winner = resolutions[index]
        if winner.verdict != "exact":
            continue
        if forms[index].synonyms:
            missing = _uncovered(forms[index], winner.candidates[0], matching)
            if missing:
                uncovered[index] = missing
                continue
        series_id = winner.candidates[0].series_id
        if all(_agrees(series_id, resolutions[other]) for other in found):
            origin: ExactOrigin = (
                "user"
                if index == 0
                else "synonym" if forms[index].origin == "synonym" else "alternative"
            )
            return result(_tagged(winner, forms[index]), found, origin)

    if all(resolutions[index].verdict == "blocked" for index in found):
        return result(resolutions[found[0]], [found[0]])

    if len(found) == 1 and found[0] not in uncovered:
        return result(_tagged(resolutions[found[0]], forms[found[0]]), found)

    reason = MERGE_REASON_TR
    if uncovered:
        words = ", ".join(dict.fromkeys(word for missing in uncovered.values() for word in missing))
        reason = f"{UNCOVERED_REASON_TR}: {words}"

    merged = SeriesResolution(
        verdict="ambiguous",
        phrase_sha256=digest,
        candidates=_round_robin(found, forms, resolutions),
        reason_tr=reason,
    )
    return result(merged, found)


def resolve_forms(
    phrase: str,
    alternatives: Sequence[str] = (),
    *,
    resolve: Callable[[str], SeriesResolution],
    synonyms: SeriesSynonyms | None = None,
    matching: SeriesMatching | None = None,
) -> MergedResolution:
    """Expand, resolve each form with `resolve`, and merge.

    `resolve` is `resolve_series` with the caller's catalog, period, bank
    groups and structure bound, so this layer never re-implements its rules.
    """

    matching = matching or load_series_matching()
    synonyms = synonyms or load_series_synonyms()
    forms = expand_forms(phrase, alternatives, synonyms=synonyms, matching=matching)
    resolutions = tuple(resolve(form.text) for form in forms)
    return merge_resolutions(forms, resolutions, matching=matching, synonyms=synonyms)
