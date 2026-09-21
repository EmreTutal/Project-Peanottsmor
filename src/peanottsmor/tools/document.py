"""Bounded inspection and extraction over immutable web-document artifacts."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Literal, Protocol

from pydantic import ValidationError

from ..contracts import ArtifactRef, DocumentToolRequest, ExecutionStatus, ToolResult
from ..evidence.artifacts import ArtifactStore, publish_document_table
from ..web.artifacts import LoadedWebDocument, load_web_document
from ..web.parsers import ExtractedTable
from .boundary import ToolOutcome, call_tool, invalid_arguments_summary

TOOL_NAME = "document"
MAX_INSPECT_PARTS = 20
MAX_INSPECT_BYTES = 12 * 1024
MAX_TABLE_PREVIEW_ROWS = 5


class DocumentError(RuntimeError):
    def __init__(self, error_code: str, message: str) -> None:
        super().__init__(message)
        self.error_code = error_code


@dataclass(frozen=True)
class DocumentCall:
    result: ToolResult
    table: ArtifactRef | None = None


class DocumentExtractor(Protocol):
    """Optional MIA-backed extractor used only when parser cells are absent."""

    def extract_fields(
        self, *, target: str, passages: tuple[dict[str, object], ...], locale: str | None
    ) -> tuple[dict[str, object], ...]: ...


def _text_parts(document: LoadedWebDocument) -> list[dict[str, object]]:
    raw = document.parsed.metadata.get("text_blocks")
    parts: list[dict[str, object]] = []
    if isinstance(raw, list):
        for item in raw:
            if not isinstance(item, dict) or not item.get("text"):
                continue
            parts.append(
                {
                    "locator": str(item.get("locator", f"text[{len(parts) + 1}]")),
                    "text": str(item["text"]),
                    **({"page": item["page"]} if isinstance(item.get("page"), int) else {}),
                }
            )
    if parts:
        return parts
    lines = [line.strip() for line in document.parsed.text.splitlines() if line.strip()]
    return [
        {"locator": f"text[{index}]", "text": line}
        for index, line in enumerate(lines, start=1)
    ]


def _cursor(input_ref: str, section: str, offset: int) -> str:
    return f"{input_ref}:{section}:{offset}"


def _parse_cursor(cursor: str | None, *, input_ref: str, section: str) -> int:
    if cursor is None:
        return 0
    prefix = f"{input_ref}:{section}:"
    if not cursor.startswith(prefix):
        raise DocumentError("document_cursor_invalid", "Belge devam imleci bu incelemeye ait değil")
    try:
        offset = int(cursor.removeprefix(prefix))
    except ValueError as exc:
        raise DocumentError("document_cursor_invalid", "Belge devam imleci okunamadı") from exc
    if offset < 0:
        raise DocumentError("document_cursor_invalid", "Belge devam imleci geçersiz")
    return offset


def _matches(value: object, query: str | None) -> bool:
    return query is None or query.casefold() in str(value).casefold()


def _inspect(request: DocumentToolRequest, document: LoadedWebDocument) -> dict[str, object]:
    offset = _parse_cursor(request.cursor, input_ref=request.input_ref, section=request.section)
    items: list[dict[str, object]] = []
    if request.section == "text":
        for ordinal, part in enumerate(_text_parts(document), start=1):
            if _matches(part["text"], request.query):
                items.append(
                    {
                        "ref": f"{request.input_ref}:passage:{ordinal}",
                        "locator": part["locator"],
                        "text": str(part["text"])[:800],
                        **({"page": part["page"]} if "page" in part else {}),
                    }
                )
    elif request.section == "tables":
        for ordinal, table in enumerate(document.parsed.tables, start=1):
            rendered = " ".join(str(cell.value or "") for row in table.rows[:2] for cell in row)
            if _matches(f"{table.name} {rendered}", request.query):
                items.append(
                    {
                        "ref": f"{request.input_ref}:table:{ordinal}",
                        "table_id": f"table{ordinal}",
                        "name": table.name,
                        "row_count": len(table.rows),
                        "preview": [
                            [str(cell.value or "")[:160] for cell in row]
                            for row in table.rows[:MAX_TABLE_PREVIEW_ROWS]
                        ],
                    }
                )
    else:
        for ordinal, link in enumerate(document.parsed.links, start=1):
            if _matches(link, request.query):
                items.append({"ref": f"{request.input_ref}:link:{ordinal}", "url": link})

    selected: list[dict[str, object]] = []
    used = 0
    for item in items[offset:]:
        encoded = str(item).encode("utf-8")
        if selected and (len(selected) >= MAX_INSPECT_PARTS or used + len(encoded) > MAX_INSPECT_BYTES):
            break
        if len(encoded) > MAX_INSPECT_BYTES:
            continue
        selected.append(item)
        used += len(encoded)
    next_offset = offset + len(selected)
    return {
        "document_kind": document.parsed.kind,
        "section": request.section,
        "items": selected,
        "next_cursor": _cursor(request.input_ref, request.section, next_offset)
        if next_offset < len(items)
        else None,
        "total_matching": len(items),
    }


def _excerpt(request: DocumentToolRequest, document: LoadedWebDocument) -> dict[str, object]:
    parts = _text_parts(document)
    selected: list[dict[str, object]] = []
    for ref in request.passage_refs:
        prefix = f"{request.input_ref}:passage:"
        if not ref.startswith(prefix):
            raise DocumentError("document_ref_invalid", "Pasaj referansı seçilen belgeye ait değil")
        try:
            ordinal = int(ref.removeprefix(prefix))
        except ValueError as exc:
            raise DocumentError("document_ref_invalid", "Pasaj referansı okunamadı") from exc
        if ordinal < 1 or ordinal > len(parts):
            raise DocumentError("document_ref_invalid", "Pasaj referansı belgede bulunamadı")
        part = parts[ordinal - 1]
        selected.append(
            {
                "ref": ref,
                "locator": part["locator"],
                "text": str(part["text"])[:1200],
                **({"page": part["page"]} if "page" in part else {}),
            }
        )
    return {"document_kind": document.parsed.kind, "passages": selected}


def _normalised_name(value: object, *, position: int, seen: set[str]) -> str:
    raw = unicodedata.normalize("NFKD", str(value or "")).encode("ascii", "ignore").decode()
    name = re.sub(r"[^a-z0-9]+", "_", raw.casefold()).strip("_") or f"column_{position}"
    if name[0].isdigit():
        name = f"column_{name}"
    candidate = name
    suffix = 2
    while candidate in seen:
        candidate = f"{name}_{suffix}"
        suffix += 1
    seen.add(candidate)
    return candidate


def _normalise_value(
    raw: object, locale: str | None
) -> tuple[object | None, Literal["parsed", "ambiguous", "missing"]]:
    if raw is None or not str(raw).strip():
        return None, "missing"
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        return raw, "parsed"
    text = " ".join(str(raw).split())
    candidate = text.replace("%", "").replace(" ", "")
    if not re.fullmatch(r"[+-]?[0-9][0-9.,]*", candidate):
        return text, "parsed"
    if "," in candidate and "." in candidate:
        decimal = "," if candidate.rfind(",") > candidate.rfind(".") else "."
        thousands = "." if decimal == "," else ","
        candidate = candidate.replace(thousands, "").replace(decimal, ".")
    elif "," in candidate:
        if locale == "en_US" or (locale is None and len(candidate.rsplit(",", 1)[1]) == 3):
            if locale is None:
                return None, "ambiguous"
            candidate = candidate.replace(",", "")
        else:
            candidate = candidate.replace(",", ".")
    try:
        return float(candidate), "parsed"
    except ValueError:
        return None, "ambiguous"


def _table_for_request(request: DocumentToolRequest, document: LoadedWebDocument) -> ExtractedTable:
    tables = list(document.parsed.tables)
    if request.pages is not None:
        wanted = {f"page_{page}_" for page in request.pages}
        tables = [table for table in tables if any(table.name.startswith(prefix) for prefix in wanted)]
    if request.table_id is not None:
        match = re.fullmatch(r"table([1-9][0-9]*)", request.table_id)
        if match is None:
            raise DocumentError("document_table_not_found", "Tablo referansı inspect sonucundaki biçimde değil")
        index = int(match.group(1)) - 1
        if index < 0 or index >= len(document.parsed.tables):
            raise DocumentError("document_table_not_found", "Seçilen tablo belgede yok")
        return document.parsed.tables[index]
    if not tables:
        raise DocumentError("structured_table_missing", "Belgede seçilebilecek yapısal tablo yok")
    return tables[0]


def _extract(
    request: DocumentToolRequest,
    document: LoadedWebDocument,
    *,
    store: ArtifactStore,
    run_id: str,
    model_extractor: DocumentExtractor | None,
) -> tuple[dict[str, object], ArtifactRef]:
    try:
        table = _table_for_request(request, document)
    except DocumentError as exc:
        if exc.error_code != "structured_table_missing" or model_extractor is None:
            raise
        return _extract_model_fields(
            request, document, store=store, run_id=run_id, model_extractor=model_extractor
        )
    if len(table.rows) < 2:
        raise DocumentError("structured_table_missing", "Seçilen tabloda başlık ve veri satırı yok")
    width = max(len(row) for row in table.rows)
    seen: set[str] = set()
    columns = tuple(
        _normalised_name(
            table.rows[0][index].value if index < len(table.rows[0]) else None,
            position=index + 1,
            seen=seen,
        )
        for index in range(width)
    )
    output_rows: list[dict[str, object]] = []
    provenance: list[dict[str, object]] = []
    statuses: dict[str, int] = {"parsed": 0, "model_extracted": 0, "ambiguous": 0, "missing": 0}
    for row_number, source_row in enumerate(table.rows[1:], start=2):
        row: dict[str, object] = {}
        row_sources: dict[str, object] = {}
        for index, column in enumerate(columns):
            cell = source_row[index] if index < len(source_row) else None
            value, status = _normalise_value(cell.value if cell is not None else None, request.locale)
            row[column] = value
            statuses[status] += 1
            row_sources[column] = {
                "status": status,
                "raw": None if cell is None or cell.value is None else str(cell.value),
                "source_ref": cell.locator if cell is not None else f"{table.name}/r{row_number}c{index + 1}",
            }
        output_rows.append(row)
        provenance.append(row_sources)
    source_artifact = document.ref
    evidence = {
        "source_document": source_artifact.model_dump(mode="json"),
        "document_extraction": {
            "target": request.target,
            "table_name": table.name,
            "method": "parsed_table_cells",
            "cell_status_counts": statuses,
            "cells": provenance,
            "has_model_extracted_values": False,
            "has_ambiguous_or_missing_values": bool(statuses["ambiguous"] or statuses["missing"]),
        },
    }
    metadata = publish_document_table(
        store,
        run_id=run_id,
        columns=columns,
        rows=tuple(output_rows),
        source_document=source_artifact,
        extraction_method="parsed_table_cells",
        evidence=evidence,
    )
    summary = {
        "table_id": request.table_id or "table1",
        "columns": list(columns),
        "row_count": len(output_rows),
        "cell_status_counts": statuses,
        "source_document": source_artifact.artifact_id,
    }
    return summary, metadata.table


def _extract_model_fields(
    request: DocumentToolRequest,
    document: LoadedWebDocument,
    *,
    store: ArtifactStore,
    run_id: str,
    model_extractor: DocumentExtractor,
) -> tuple[dict[str, object], ArtifactRef]:
    """Accept only model candidates traceable to the supplied parser text."""

    passages = tuple(_text_parts(document))
    if request.pages is not None:
        pages = set(request.pages)
        passages = tuple(part for part in passages if part.get("page") in pages)
    if not passages:
        raise DocumentError("structured_table_missing", "Seçilen sayfalarda okunabilir metin yok")
    bounded: list[dict[str, object]] = []
    used = 0
    for passage in passages:
        clipped = {**passage, "text": str(passage["text"])[:800]}
        size = len(str(clipped).encode("utf-8"))
        if bounded and (len(bounded) >= MAX_INSPECT_PARTS or used + size > MAX_INSPECT_BYTES):
            break
        if size <= MAX_INSPECT_BYTES:
            bounded.append(clipped)
            used += size
    passages = tuple(bounded)
    candidates = model_extractor.extract_fields(
        target=request.target or "", passages=passages, locale=request.locale
    )
    if not candidates:
        raise DocumentError("extraction_empty", "Model destekli çıkarım satır döndürmedi")
    source_text = " ".join(str(part["text"]) for part in passages)
    normal_source = " ".join(source_text.split()).casefold()
    field_names: list[str] = []
    for candidate in candidates:
        fields = candidate.get("fields")
        if not isinstance(fields, dict):
            raise DocumentError("extraction_schema_mismatch", "Çıkarım adayı alanları okunamadı")
        for field in fields:
            if isinstance(field, str) and field not in field_names:
                field_names.append(field)
    if not field_names:
        raise DocumentError("extraction_empty", "Çıkarım adayında alan yok")
    seen: set[str] = set()
    columns = tuple(
        _normalised_name(field, position=index, seen=seen)
        for index, field in enumerate(field_names, start=1)
    )
    output_rows: list[dict[str, object]] = []
    provenance: list[dict[str, object]] = []
    statuses: dict[str, int] = {"parsed": 0, "model_extracted": 0, "ambiguous": 0, "missing": 0}
    for candidate in candidates:
        fields = candidate["fields"]
        quoted = str(candidate.get("source_text") or "")
        source_ref = str(candidate.get("source_ref") or "")
        valid_locators = {str(part["locator"]) for part in passages}
        normal_quote = " ".join(quoted.split()).casefold()
        if (
            not quoted
            or source_ref not in valid_locators
            or normal_quote not in normal_source
        ):
            raise DocumentError("extraction_schema_mismatch", "Çıkarım alıntısı kaynak metinde yok")
        row: dict[str, object] = {}
        row_sources: dict[str, object] = {}
        for original, column in zip(field_names, columns):
            raw = fields.get(original) if isinstance(fields, dict) else None
            if raw is not None and str(raw).strip() and str(raw).casefold() not in normal_quote:
                raise DocumentError(
                    "extraction_schema_mismatch",
                    "Çıkarım alan değeri kaynak alıntısında yok",
                )
            value, status = _normalise_value(raw, request.locale)
            status = "model_extracted" if status == "parsed" else status
            row[column] = value
            statuses[status] += 1
            row_sources[column] = {
                "status": status,
                "raw": raw,
                "source_ref": source_ref,
                "source_text": quoted,
            }
        output_rows.append(row)
        provenance.append(row_sources)
    evidence = {
        "source_document": document.ref.model_dump(mode="json"),
        "document_extraction": {
            "target": request.target,
            "method": "model_extracted_fields",
            "cell_status_counts": statuses,
            "cells": provenance,
            "has_model_extracted_values": bool(statuses["model_extracted"]),
            "has_ambiguous_or_missing_values": bool(statuses["ambiguous"] or statuses["missing"]),
        },
    }
    metadata = publish_document_table(
        store,
        run_id=run_id,
        columns=columns,
        rows=tuple(output_rows),
        source_document=document.ref,
        extraction_method="model_extracted_fields",
        evidence=evidence,
    )
    return (
        {
            "columns": list(columns),
            "row_count": len(output_rows),
            "cell_status_counts": statuses,
            "source_document": document.ref.artifact_id,
        },
        metadata.table,
    )


def run_document(
    request: DocumentToolRequest | dict[str, object],
    *,
    document_ref: ArtifactRef,
    store: ArtifactStore,
    run_id: str,
    model_extractor: DocumentExtractor | None = None,
) -> DocumentCall:
    """Inspect, excerpt, or deterministically publish one selected table."""

    held: dict[str, ArtifactRef] = {}

    def handler() -> ToolOutcome:
        try:
            validated = (
                request if isinstance(request, DocumentToolRequest) else DocumentToolRequest.model_validate(request)
            )
        except ValidationError as exc:
            return ToolOutcome(
                status=ExecutionStatus.INVALID,
                error_code="arguments_invalid",
                summary=invalid_arguments_summary(exc),
                warnings_tr=("document parametreleri geçerli değil.",),
            )
        document = load_web_document(store, document_ref)
        source = (str(document.source.url),)
        if validated.operation == "inspect":
            return ToolOutcome(summary=_inspect(validated, document), sources=source)
        if validated.operation == "excerpt":
            return ToolOutcome(summary=_excerpt(validated, document), sources=source)
        summary, table = _extract(
            validated, document, store=store, run_id=run_id, model_extractor=model_extractor
        )
        held["table"] = table
        return ToolOutcome(summary=summary, artifact_ids=(table.artifact_id,), sources=source)

    result = call_tool(TOOL_NAME, handler)
    return DocumentCall(result=result, table=held.get("table"))
