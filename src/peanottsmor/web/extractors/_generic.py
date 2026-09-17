"""Generic table-copy extractor used by registry tests. Not a domain extractor."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation

from ...contracts import (
    ArtifactRef,
    ExtractedValue,
    ScriptRef,
    SourceLocation,
    WebDataset,
)
from ..errors import WebError
from ..parsers import ParsedDocument
from .base import Extractor, ExtractorSpec

GENERIC_TABLE_COPY_REF = ScriptRef(script_id="generic_table_copy", version="1.0.0")


class GenericTableExtractor(Extractor):
    spec = ExtractorSpec(
        script_ref=GENERIC_TABLE_COPY_REF,
        accepted_kinds=frozenset({"excel", "html", "csv", "pdf", "text"}),
        accepted_media_types=frozenset(
            {
                "text/html",
                "text/csv",
                "text/plain",
                "application/pdf",
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            }
        ),
        schema_id="web.generic_table.v1",
        expected_fields=(),
        source_policy_id=None,
        min_rows=1,
        max_rows=10_000,
        verifier_ids=(),
    )

    def __init__(self, *, required_labels: tuple[str, ...] = ()) -> None:
        self.required_labels = required_labels

    def _extract(
        self,
        parsed: ParsedDocument,
        *,
        document_artifact: ArtifactRef,
        source: SourceLocation,
    ) -> WebDataset:
        if self.required_labels:
            self.require_labels(parsed.text, self.required_labels)
        values: list[ExtractedValue] = []
        for table in parsed.tables:
            for row in table.rows:
                for cell in row:
                    if cell.value is None or cell.value == "":
                        continue
                    raw_text = str(cell.value)
                    try:
                        if isinstance(cell.value, bool):
                            raise InvalidOperation
                        normalized: Decimal | str
                        if isinstance(cell.value, (int, float)):
                            normalized = Decimal(str(cell.value))
                        else:
                            normalized = raw_text
                    except (InvalidOperation, ValueError):
                        normalized = raw_text
                    sheet, cell_ref = _sheet_and_cell(cell.locator)
                    page = _page_from_locator(cell.locator)
                    values.append(
                        ExtractedValue(
                            value_id=f"v_{len(values) + 1}",
                            field_id="value",
                            raw_text=raw_text,
                            normalized_value=normalized,
                            source=SourceLocation(
                                url=source.url,
                                sha256=source.sha256,
                                fetched_at=source.fetched_at,
                                page=page,
                                sheet=sheet,
                                cell=cell_ref,
                                locator=cell.locator,
                                extraction_method=self.spec.script_ref.script_id,
                            ),
                            extractor_ref=self.spec.script_ref,
                        )
                    )
        if not values:
            raise WebError(
                "extraction_schema_mismatch",
                "Extractor beklenen alanları bulamadı",
            )
        return WebDataset(
            document_artifact=document_artifact,
            schema_id=self.spec.schema_id,
            values=tuple(values),
        )


def _sheet_and_cell(locator: str) -> tuple[str | None, str | None]:
    if "!" not in locator:
        return None, None
    sheet, cell = locator.split("!", 1)
    if cell.isascii() and cell[:1].isalpha() and cell[-1].isdigit():
        prefix = "".join(ch for ch in cell if ch.isalpha())
        suffix = "".join(ch for ch in cell if ch.isdigit())
        if prefix.isupper() and suffix and not suffix.startswith("0"):
            return sheet, f"{prefix}{suffix}"
    return sheet, None


def _page_from_locator(locator: str) -> int | None:
    if locator.startswith("page[") and "]" in locator:
        inner = locator[5 : locator.index("]")]
        if inner.isdigit() and int(inner) >= 1:
            return int(inner)
    return None
