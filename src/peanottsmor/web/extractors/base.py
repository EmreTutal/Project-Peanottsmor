"""Extractor base: domain recognition on top of a generic parsed document."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Sequence
from dataclasses import dataclass

from ...contracts import ArtifactRef, ScriptRef, SourceLocation, WebDataset
from ..errors import WebError
from ..parsers import ParsedDocument


@dataclass(frozen=True)
class ExtractorSpec:
    script_ref: ScriptRef
    accepted_kinds: frozenset[str]
    accepted_media_types: frozenset[str]
    schema_id: str
    expected_fields: tuple[str, ...] = ()
    source_policy_id: str | None = None
    min_rows: int | None = None
    max_rows: int | None = None
    verifier_ids: tuple[str, ...] = ()


class Extractor(ABC):
    """One versioned extractor. Failure raises; it never returns a partial dataset."""

    spec: ExtractorSpec

    def require_labels(self, text: str, labels: Sequence[str]) -> None:
        missing = [label for label in labels if label not in text]
        if missing:
            raise WebError(
                "extraction_schema_mismatch",
                "Belgede beklenen etiketler bulunamadı",
            )

    def extract(
        self,
        parsed: ParsedDocument,
        *,
        document_artifact: ArtifactRef,
        source: SourceLocation,
    ) -> WebDataset:
        if parsed.kind not in self.spec.accepted_kinds:
            raise WebError("arguments_invalid", "Extractor bu belge türünü kabul etmez")
        if self.spec.expected_fields:
            self.require_labels(parsed.text, self.spec.expected_fields)
        dataset = self._extract(
            parsed, document_artifact=document_artifact, source=source
        )
        if not isinstance(dataset, WebDataset):
            raise WebError("extraction_schema_mismatch", "Extractor veri kümesi üretmedi")
        row_count = len(dataset.values)
        if self.spec.min_rows is not None and row_count < self.spec.min_rows:
            raise WebError(
                "extraction_schema_mismatch",
                "Extractor beklenen satır sayısının altında kaldı",
            )
        if self.spec.max_rows is not None and row_count > self.spec.max_rows:
            raise WebError(
                "extraction_schema_mismatch",
                "Extractor beklenen satır sayısını aştı",
            )
        return dataset

    @abstractmethod
    def _extract(
        self,
        parsed: ParsedDocument,
        *,
        document_artifact: ArtifactRef,
        source: SourceLocation,
    ) -> WebDataset:
        raise NotImplementedError
