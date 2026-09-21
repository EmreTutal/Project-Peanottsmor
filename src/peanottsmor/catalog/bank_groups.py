"""Which bank groups a phrase names, and which bank group a series belongs to.

BDDK publishes most items once per bank group (Sektör, Kamu, Yerli Özel,
Katılım, ...). With every group in the catalog, "kamu bankaları takipteki
alacaklar" must not resolve to the sector-wide series just because
"takipteki alacaklar" is its reviewed alias. `config/catalog/bank_groups.v1.json`
holds the vocabulary; this module reads it.

Detection looks at the whole phrase, never the first group it meets. A group
is named by a modifier in front of a `banka...` head ("kamu bankaları",
"özel sektör bankalarının"), and one head can carry several modifiers joined
by conjunctions ("kamu ve özel bankaların" names both). The longest modifier
wins and consumes its words, so the "sektör" inside "özel sektör bankaları"
is not read as the sector group. A few phrases name a group without a head
("bankacılık sektörü").
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from ..contracts import SeriesMeta
from .resolve import fold

BANK_GROUPS_RELATIVE = Path("config") / "catalog" / "bank_groups.v1.json"


class BankGroup(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    group_id: str = Field(min_length=1)
    series_slugs: tuple[str, ...]
    series_labels: tuple[str, ...]
    modifiers: tuple[str, ...]
    standalone: tuple[str, ...] = ()


class BankGroupDocument(BaseModel):
    model_config = ConfigDict(frozen=True, extra="ignore")

    schema_version: str
    head_prefix: str = Field(min_length=1)
    conjunctions: tuple[str, ...]
    default_group_by_source: dict[str, str]
    system_wide_group: str
    groups: tuple[BankGroup, ...]


@dataclass(frozen=True)
class GroupMention:
    """The groups a phrase names, in the order it names them, and the rest of it."""

    groups: tuple[str, ...]
    content_tokens: frozenset[str]


class BankGroupVocabulary:
    def __init__(self, document: BankGroupDocument) -> None:
        self.document = document
        self._head = document.head_prefix
        self._conjunctions = frozenset(document.conjunctions)
        self._modifiers: list[tuple[tuple[str, ...], str]] = sorted(
            (
                (tuple(fold(modifier).split()), group.group_id)
                for group in document.groups
                for modifier in group.modifiers
            ),
            key=lambda item: -len(item[0]),
        )
        self._standalone: list[tuple[tuple[str, ...], str]] = sorted(
            (
                (tuple(fold(phrase).split()), group.group_id)
                for group in document.groups
                for phrase in group.standalone
            ),
            key=lambda item: -len(item[0]),
        )
        self._slug_to_group = {
            slug: group.group_id for group in document.groups for slug in group.series_slugs
        }
        self._labels = {
            group.group_id: tuple(fold(label) for label in group.series_labels)
            for group in document.groups
        }

    def detect(self, phrase: str) -> GroupMention:
        tokens = fold(phrase).split()
        consumed = [False] * len(tokens)
        found: list[tuple[int, str]] = []

        def modifier_ending_at(end: int) -> tuple[int, str] | None:
            for words, group_id in self._modifiers:
                start = end - len(words)
                if start >= 0 and tuple(tokens[start:end]) == words and not any(
                    consumed[start:end]
                ):
                    return start, group_id
            return None

        for index, token in enumerate(tokens):
            if consumed[index] or not token.startswith(self._head):
                continue
            end = index
            named = False
            while True:
                hit = modifier_ending_at(end)
                if hit is None:
                    break
                start, group_id = hit
                for position in range(start, end):
                    consumed[position] = True
                found.append((start, group_id))
                named = True
                end = start
                while end > 0 and tokens[end - 1] in self._conjunctions:
                    end -= 1
                    consumed[end] = True
            if named:
                consumed[index] = True

        for words, group_id in self._standalone:
            size = len(words)
            for start in range(len(tokens) - size + 1):
                span = range(start, start + size)
                if tuple(tokens[start : start + size]) == words and not any(
                    consumed[position] for position in span
                ):
                    for position in span:
                        consumed[position] = True
                    found.append((start, group_id))

        ordered: list[str] = []
        for _, group_id in sorted(found):
            if group_id not in ordered:
                ordered.append(group_id)
        content = frozenset(token for token, used in zip(tokens, consumed) if not used)
        return GroupMention(groups=tuple(ordered), content_tokens=content)

    def group_of(self, series: SeriesMeta) -> str | None:
        """The bank group a series reports, `None` for a series with no such axis."""

        for segment in series.series_id.split(".")[1:]:
            group_id = self._slug_to_group.get(segment)
            if group_id is not None:
                return group_id
        return self.document.default_group_by_source.get(series.source)

    def matches(self, series: SeriesMeta, groups: tuple[str, ...]) -> bool:
        """Whether `series` can answer for one of the named groups.

        A series without a bank-group axis (an EVDS aggregate) is system-wide,
        so it answers for the sector group and for no narrower one.
        """

        group_id = self.group_of(series)
        if group_id is None:
            return self.document.system_wide_group in groups
        return group_id in groups

    def without_label(self, text: str, series: SeriesMeta) -> str:
        """`text` folded, with the series' own group label taken out once.

        The label says which group a series is, not what it measures; left in,
        every series of the named group would share it as a matching word.
        """

        folded = f" {fold(text)} "
        for label in self._labels.get(self.group_of(series) or "", ()):
            folded = folded.replace(f" {label} ", " ", 1)
        return folded.strip()


@lru_cache(maxsize=8)
def _load(path: str, mtime_ns: int) -> BankGroupVocabulary:
    document = BankGroupDocument.model_validate(
        json.loads(Path(path).read_text(encoding="utf-8"))
    )
    return BankGroupVocabulary(document)


def load_bank_groups(repo_root: Path) -> BankGroupVocabulary | None:
    """The reviewed vocabulary, or `None` for a repository that has none."""

    path = repo_root / BANK_GROUPS_RELATIVE
    if not path.is_file():
        return None
    return _load(str(path.resolve()), path.stat().st_mtime_ns)
