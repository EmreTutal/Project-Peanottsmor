"""Turkish word matching for series resolution (Goal_Uygulama_Plani.md T04.1).

The resolver compares words, and Turkish puts case and possession on the end
of them: "konut kredilerinin" names the same series as the alias "konut
kredisi". This module turns text into tokens that carry both the literal folded
word and its Turkish Snowball stems, and decides when two tokens are the same
word. It also recognises the two kinds of words stemming must not swallow: a
calculation asked of a series ("oranı", "reel") and a dimension the series has
to carry ("TL", "kısa vadeli").

Snowball does not map an inflected form and its bare form to one stem every
time (`kredisi -> kredis`, `kredisinin -> kredi`), so two stems also match when
one is a short prefix of the other. The thresholds, the words that must only
match literally, and both vocabularies come from
`config/catalog/series_matching.v1.json`.

Aliases are stored folded to ASCII, and Snowball cannot strip a suffix it cannot
read (`kartlari` stays `kartlari`). An alias word is therefore stemmed through
the Turkish spelling of the same folded word in the series' own name when there
is one, and as ASCII otherwise.
"""

from __future__ import annotations

import re
import threading
import unicodedata
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import snowballstemmer
from pydantic import BaseModel, ConfigDict, Field

from ..contracts import SeriesMeta

SERIES_MATCHING_RELATIVE = Path("config") / "catalog" / "series_matching.v1.json"
_REPO_ROOT = Path(__file__).resolve().parents[3]

#: Turkish letters that must fold before any other comparison. `I`/`İ` are the
#: pair that breaks naive `.lower()`, so they are handled before it runs.
_PRE_LOWER = str.maketrans({"İ": "i", "I": "ı"})
_FOLD = str.maketrans(
    {
        "ı": "i",
        "ş": "s",
        "ğ": "g",
        "ü": "u",
        "ö": "o",
        "ç": "c",
        "â": "a",
        "î": "i",
        "û": "u",
    }
)
_NON_WORD = re.compile(r"[^0-9a-z]+")
_WORD = re.compile(r"\w+")
#: Parenthetical text in a reviewed series name is a qualifier or an exclusion,
#: never the thing the series is. Counting it as evidence inverts its meaning:
#: "Tuketici kredileri toplam (kredi kartlari haric)" would otherwise match a
#: question about credit cards on the strength of the words excluding them.
PARENTHETICAL = re.compile(r"\([^)]*\)")


def fold(text: str) -> str:
    """Normalise Turkish text to the form aliases are stored in."""

    lowered = text.translate(_PRE_LOWER).lower().translate(_FOLD)
    return _NON_WORD.sub(" ", lowered).strip()


def _turkish_lower(text: str) -> str:
    return unicodedata.normalize("NFC", text).translate(_PRE_LOWER).lower()


class StemSettings(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    min_common_prefix: int = Field(ge=1)
    max_suffix_difference: int = Field(ge=0)
    literal_only: tuple[str, ...] = ()


class DerivedQualifier(BaseModel):
    """A calculation asked of a series, and what a series answering it looks like."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    qualifier_id: str = Field(min_length=1)
    label_tr: str = Field(min_length=1)
    prefixes: tuple[str, ...] = Field(min_length=1)
    #: The qualifier means nothing without the word before it ("dolar
    #: bazında" is not "il bazında"); a series satisfies it only with the pair.
    with_preceding_word: bool = False
    measure_types: tuple[str, ...] = ()
    units: tuple[str, ...] = ()
    price_bases: tuple[str, ...] = ()


class Dimension(BaseModel):
    """A currency or maturity a phrase can name and a series has to carry."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    dimension_id: str = Field(min_length=1)
    label_tr: str = Field(min_length=1)
    surfaces: tuple[str, ...] = Field(min_length=1)


class SeriesMatchingDocument(BaseModel):
    model_config = ConfigDict(frozen=True, extra="ignore")

    schema_version: str
    stem: StemSettings
    derived_qualifiers: tuple[DerivedQualifier, ...] = ()
    dimensions: tuple[Dimension, ...] = ()


@dataclass(frozen=True)
class Token:
    """One word: its folded literal, and the keys a stem match looks up.

    `stems` holds the folded Snowball stems and the literal itself;
    `truncations` holds each stem shortened by up to the allowed suffix
    difference, never below the common-prefix floor. Two tokens match when
    their literals are equal, their stems meet, or one's stem is a truncation
    of the other's -- exactly "equal, or one a short prefix of the other".
    A literal-only word has neither set.
    """

    literal: str
    surface: str
    stems: frozenset[str]
    truncations: frozenset[str]


@dataclass(frozen=True)
class Intent:
    """A qualifier or dimension the phrase named, which a series must satisfy."""

    kind: str
    key: str
    label_tr: str
    #: The phrase word before a `with_preceding_word` qualifier.
    preceding: str = ""


class _Stemmer(threading.local):
    """A Snowball stemmer per thread: the stemmer object keeps state per call."""

    def __init__(self) -> None:
        try:
            self.stemmer = snowballstemmer.stemmer("turkish")
        except KeyError as error:  # pragma: no cover - depends on the install
            raise RuntimeError(
                "snowballstemmer kurulu ama 'turkish' algoritmasi yok; "
                "seri cozumu Turkce kokleme olmadan calismaz"
            ) from error


_STEMMER = _Stemmer()


@lru_cache(maxsize=65536)
def _stem(word: str) -> str:
    return _STEMMER.stemmer.stemWord(word)


@lru_cache(maxsize=131072)
def _fold_word(word: str) -> tuple[str, ...]:
    return tuple(fold(word).split())


class SeriesMatching:
    """Tokenisation and word matching under one reviewed configuration."""

    def __init__(self, document: SeriesMatchingDocument) -> None:
        self.document = document
        stem = document.stem
        self._min_common = stem.min_common_prefix
        self._max_diff = stem.max_suffix_difference
        self._literal_only = frozenset(stem.literal_only)
        # A catalog repeats the same few thousand words across twenty thousand
        # series; caching per word keeps the first resolution from stemming
        # and folding each occurrence again.
        self._token = lru_cache(maxsize=262144)(self._token_uncached)
        self._words = lru_cache(maxsize=131072)(self._words_uncached)
        self._text_tokens = lru_cache(maxsize=262144)(self._text_tokens_uncached)

    # -- tokens ---------------------------------------------------------------

    def _token_uncached(self, surface: str, literal: str, spellings: tuple[str, ...]) -> Token:
        if literal in self._literal_only or not surface.isalpha():
            return Token(literal, surface, frozenset(), frozenset())
        stems = {literal}
        for spelling in spellings:
            stemmed = fold(_stem(spelling))
            if stemmed:
                stems.add(stemmed)
        truncations = {
            stem[:size]
            for stem in stems
            for size in range(max(self._min_common, len(stem) - self._max_diff), len(stem))
        }
        return Token(literal, surface, frozenset(stems), frozenset(truncations))

    def _words_uncached(self, text: str) -> tuple[tuple[str, str], ...]:
        """(Turkish surface, folded literal) per word; a word folding to two is split."""

        words: list[tuple[str, str]] = []
        for surface in _WORD.findall(_turkish_lower(text)):
            parts = _fold_word(surface)
            if len(parts) == 1:
                words.append((surface, parts[0]))
            else:
                words.extend((part, part) for part in parts)
        return tuple(words)

    def phrase_tokens(self, phrase: str) -> tuple[Token, ...]:
        """The phrase's words, stemmed from its own Turkish spelling."""

        return tuple(
            self._token(surface, literal, (surface,))
            for surface, literal in self._words(phrase)
        )

    def text_tokens(self, text: str, name_tr: str) -> tuple[Token, ...]:
        """A series' alias or name, stemmed through `name_tr`'s Turkish spelling.

        `text` may be folded already (aliases are stored that way, and the
        bank-group path passes folded text); each of its words is stemmed via
        the name's word with the same fold, and as itself otherwise.
        """

        return self._text_tokens(text, name_tr)

    def _text_tokens_uncached(self, text: str, name_tr: str) -> tuple[Token, ...]:
        spellings: dict[str, set[str]] = {}
        for surface, literal in self._words(name_tr):
            spellings.setdefault(literal, set()).add(surface)
        return tuple(
            self._token(
                surface,
                literal,
                tuple(sorted(spellings.get(literal, set()) | {surface})),
            )
            for surface, literal in self._words(text)
        )

    # -- matching -------------------------------------------------------------

    def matches(self, left: Token, right: Token) -> bool:
        """Whether two tokens are the same word, literally or by stem."""

        if left.literal == right.literal:
            return True
        return bool(
            left.stems & right.stems
            or left.stems & right.truncations
            or left.truncations & right.stems
        )

    # -- intents --------------------------------------------------------------

    def intents(self, tokens: tuple[Token, ...]) -> tuple[Intent, ...]:
        """The qualifiers and dimensions a phrase names, in configuration order."""

        literals = [token.literal for token in tokens]
        found: list[Intent] = []
        for qualifier in self.document.derived_qualifiers:
            for index, literal in enumerate(literals):
                if not literal.startswith(qualifier.prefixes):
                    continue
                if qualifier.with_preceding_word and index > 0:
                    preceding = literals[index - 1]
                    found.append(
                        Intent(
                            "qualifier",
                            qualifier.qualifier_id,
                            f"{preceding} {qualifier.label_tr}",
                            preceding,
                        )
                    )
                else:
                    found.append(Intent("qualifier", qualifier.qualifier_id, qualifier.label_tr))
                break
        padded = f" {' '.join(literals)} "
        for dimension in self.document.dimensions:
            if any(f" {surface} " in padded for surface in dimension.surfaces):
                found.append(Intent("dimension", dimension.dimension_id, dimension.label_tr))
        return tuple(found)

    def satisfies(self, series: SeriesMeta, intent: Intent) -> bool:
        """Whether `series` is itself what the intent asks for.

        Parenthetical name text never counts: "(TL+YP)" says the series is not
        split by currency, and "(%)" alone would make every ratio an answer.
        """

        texts = [fold(PARENTHETICAL.sub(" ", series.name_tr)), *(fold(a) for a in series.aliases)]
        if intent.kind == "dimension":
            dimension = next(
                item for item in self.document.dimensions if item.dimension_id == intent.key
            )
            return any(
                f" {surface} " in f" {text} " for text in texts for surface in dimension.surfaces
            )
        qualifier = next(
            item for item in self.document.derived_qualifiers if item.qualifier_id == intent.key
        )
        if series.measure_type.value in qualifier.measure_types:
            return True
        if series.unit in qualifier.units:
            return True
        if series.price_basis.value in qualifier.price_bases:
            return True
        for text in texts:
            words = text.split()
            for index, word in enumerate(words):
                if not word.startswith(qualifier.prefixes):
                    continue
                if not intent.preceding:
                    return True
                if index > 0 and words[index - 1] == intent.preceding:
                    return True
        return False


@lru_cache(maxsize=4)
def _load(path: str, mtime_ns: int) -> SeriesMatching:
    del mtime_ns  # part of the cache key only: an edited file is read again
    document = SeriesMatchingDocument.model_validate_json(
        Path(path).read_text(encoding="utf-8")
    )
    return SeriesMatching(document)


def load_series_matching(repo_root: Path | None = None) -> SeriesMatching:
    """The reviewed configuration. A missing file is an error, not literal matching."""

    path = (repo_root or _REPO_ROOT) / SERIES_MATCHING_RELATIVE
    if not path.is_file():
        raise FileNotFoundError(f"Seri eslesme ayarlari bulunamadi: {path}")
    return _load(str(path.resolve()), path.stat().st_mtime_ns)
