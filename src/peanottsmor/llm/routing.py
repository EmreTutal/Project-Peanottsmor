"""Deterministic, fail-open narrowing for the one-call recipe selector.

The model still makes the semantic choice.  This module only removes candidates
when the request carries a high-confidence routing fact: an explicit public-tool
intent or an explicit continuation of an active table.  An empty result always
falls back to the full menu.
"""

from __future__ import annotations

from dataclasses import dataclass
import re
import unicodedata

from ..contracts import QuestionRequest, ToolName
from ..scripts.spec import ScriptSpec


_WEB_PATTERN = re.compile(
    r"https?://|\b(?:pdf|excel|xlsx|xls|csv|ocr|gorsel|web|url|dosya)\b"
)
_TOOL_PATTERNS: tuple[tuple[ToolName, re.Pattern[str]], ...] = (
    (
        "causality",
        re.compile(
            r"\b(?:nedensel|nedensellik|granger)\b|gecikmeli iliski|neden olur|etkisi nedir"
        ),
    ),
    (
        "change_detection",
        re.compile(r"kirilma|degisim noktasi|rejim degis"),
    ),
    (
        "anomaly",
        re.compile(r"aykiri|sira disi|olagan disi|anomali"),
    ),
)
_CONTINUATION_PATTERN = re.compile(
    r"\b(?:bu|mevcut|aktif|son|onceki)\s+(?:tablo\w*|sonuc\w*)\b"
)


def _fold(value: str) -> str:
    turkish_folded = value.casefold().translate(str.maketrans({"ı": "i"}))
    decomposed = unicodedata.normalize("NFKD", turkish_folded)
    return "".join(character for character in decomposed if not unicodedata.combining(character))


def _tool_hint(question: str) -> ToolName | None:
    matches: list[ToolName] = []
    if _WEB_PATTERN.search(question):
        matches.append("web_url")
    matches.extend(tool for tool, pattern in _TOOL_PATTERNS if pattern.search(question))
    return matches[0] if len(matches) == 1 else None


@dataclass(frozen=True)
class RoutingCandidateSet:
    descriptors: tuple[ScriptSpec, ...]
    original_count: int
    applied_filters: tuple[str, ...] = ()
    fell_back: bool = False

    @property
    def removed_count(self) -> int:
        return self.original_count - len(self.descriptors)


def narrow_routing_candidates(
    request: QuestionRequest,
    descriptors: tuple[ScriptSpec, ...],
    active_metadata: dict[str, object] | None,
) -> RoutingCandidateSet:
    """Return a stable subset without inventing a semantic route.

    ``active_metadata`` is accepted separately from ``request.active_artifact``
    because probe fixtures carry a synthetic active table rather than a stored
    artifact reference.  Presence is a server-owned fact in both cases.
    """

    has_active_context = (
        request.active_artifact is not None or active_metadata is not None
    )
    folded = _fold(request.question_tr)
    candidates = descriptors
    filters: list[str] = []

    if has_active_context and _CONTINUATION_PATTERN.search(folded):
        candidates = tuple(item for item in candidates if item.requires_active_artifact)
        filters.append("input_kind:active_artifact")

    tool = _tool_hint(folded)
    if tool is not None:
        matching_tool = tuple(item for item in candidates if item.public_tool == tool)
        # A public tool shared by recipes and workflows is not a narrow routing
        # fact.  Removing the rest of the menu in that situation makes a near
        # miss look like a forced workflow choice instead of an unsupported
        # question.
        if len({item.kind for item in matching_tool}) <= 1:
            candidates = matching_tool
            filters.append(f"public_tool:{tool}")

    if not candidates:
        return RoutingCandidateSet(
            descriptors=descriptors,
            original_count=len(descriptors),
            applied_filters=(*filters, "fallback:empty"),
            fell_back=True,
        )
    return RoutingCandidateSet(
        descriptors=candidates,
        original_count=len(descriptors),
        applied_filters=tuple(filters),
    )
