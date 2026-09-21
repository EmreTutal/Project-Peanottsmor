"""Exact-version lookup for extractors. Unknown id or version is a refusal."""

from __future__ import annotations

from collections.abc import Iterable

from ...contracts import ArtifactRef, ScriptRef, SourceLocation, WebDataset
from ..errors import WebError
from ..parsers import ParsedDocument
from .base import Extractor


class ExtractorRegistry:
    def __init__(self, extractors: Iterable[Extractor] = ()) -> None:
        self._by_key: dict[tuple[str, str], Extractor] = {}
        for extractor in extractors:
            self.register(extractor)

    def register(self, extractor: Extractor) -> None:
        key = (extractor.spec.script_ref.script_id, extractor.spec.script_ref.version)
        if key in self._by_key:
            raise ValueError("extractor already registered for this id and version")
        self._by_key[key] = extractor

    def get(self, script_ref: ScriptRef) -> Extractor:
        key = (script_ref.script_id, script_ref.version)
        extractor = self._by_key.get(key)
        if extractor is None:
            raise WebError("script_not_registered", "Kayıtlı extractor bulunamadı")
        return extractor

    def extract(
        self,
        script_ref: ScriptRef,
        parsed: ParsedDocument,
        *,
        document_artifact: ArtifactRef,
        source: SourceLocation,
    ) -> WebDataset:
        extractor = self.get(script_ref)
        return extractor.extract(
            parsed, document_artifact=document_artifact, source=source
        )
