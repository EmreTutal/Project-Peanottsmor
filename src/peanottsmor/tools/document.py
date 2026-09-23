"""Bounded inspection and extraction over immutable web-document artifacts."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import date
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
MAX_AMBIGUOUS_CELLS_SHOWN = 10
#: Above this many matching links, an unfiltered `inspect(section="links")`
#: gets a narrowing hint instead of silently paging forever. A landing page
#: routinely carries 100+ navigation links; without a hint, a model that
#: never learned `query` narrows a link search kept re-`inspect`ing 20 at a
#: time until the run's step budget ran out (measured live: 10 of one run's
#: 24 turns were spent this way, on one page).
LINK_NARROWING_HINT_THRESHOLD = 40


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


_QUERY_STOPWORDS = frozenset(
    {"ve", "veya", "ile", "için", "bir", "bu", "şu", "ne", "nedir", "nasıl", "hangi",
     "the", "and", "for", "what", "how", "which", "with"}
)


_I_VARIANTS = str.maketrans({"İ": "i", "I": "i", "ı": "i"})


def _fold(value: object) -> str:
    """Casefold for matching, treating every Turkish/Latin i variant alike
    (`BIST`, `bist`, `İşlem`, `işlem` must meet whichever way they are cased)."""

    return str(value).translate(_I_VARIANTS).casefold()


#: Characters `str.split()` does not treat as whitespace but a PDF text
#: layer routinely inserts around a number: zero-width space (U+200B) and
#: soft hyphen (U+00AD). `\xa0` (NBSP) and the narrow/thin spaces are not
#: listed here because Python's own `str.isspace()` already covers them --
#: `" ".join(text.split())` collapses those without help.
_INVISIBLE_CHARS = str.maketrans({"​": "", "­": ""})


def _comparable(value: object) -> str:
    """Fold case (Turkish I included) and collapse whitespace/invisible runs,
    so a value quoted back with different spacing or characters than its
    source (a PDF's zero-width space inside "1.234,56", a differently-cased
    quote) still compares equal. Used everywhere a model-extracted value or
    quote is checked against the document text it claims to come from."""

    return _fold(" ".join(str(value).translate(_INVISIBLE_CHARS).split()))


def _query_terms(query: str) -> tuple[str, ...]:
    """Significant query words, trimmed to a stem so inflections still match
    (`kapsamı` finds `kapsam`, `hesaplanır` finds `hesaplama`)."""

    words = re.findall(r"\w+", _fold(query))
    return tuple(
        dict.fromkeys(
            word[:5] if len(word) > 5 else word
            for word in words
            if word not in _QUERY_STOPWORDS and (len(word) >= 3 or word.isdigit())
        )
    )


def _match_score(value: object, query: str | None) -> int:
    """0 when `value` does not match; higher for closer matches.

    A natural-language query rarely occurs verbatim in a source, so a
    passage matches when it contains any significant query term and ranks by
    how many it contains; the exact phrase ranks above every partial match.
    """

    if query is None:
        return 1
    text = _fold(value)
    terms = _query_terms(query)
    if _fold(query) in text:
        return len(terms) + 1
    return sum(1 for term in terms if term in text)


def _inspect(request: DocumentToolRequest, document: LoadedWebDocument) -> dict[str, object]:
    offset = _parse_cursor(request.cursor, input_ref=request.input_ref, section=request.section)
    scored: list[tuple[int, dict[str, object]]] = []
    if request.section == "text":
        for ordinal, part in enumerate(_text_parts(document), start=1):
            if score := _match_score(part["text"], request.query):
                scored.append(
                    (score, {
                        "ref": f"{request.input_ref}:passage:{ordinal}",
                        "locator": part["locator"],
                        "text": str(part["text"])[:800],
                        **({"page": part["page"]} if "page" in part else {}),
                    })
                )
    elif request.section == "tables":
        for ordinal, table in enumerate(document.parsed.tables, start=1):
            rendered = " ".join(str(cell.value or "") for row in table.rows[:2] for cell in row)
            if score := _match_score(f"{table.name} {rendered}", request.query):
                scored.append(
                    (score, {
                        "ref": f"{request.input_ref}:table:{ordinal}",
                        "table_id": f"table{ordinal}",
                        "name": table.name,
                        "row_count": len(table.rows),
                        "preview": [
                            [str(cell.value or "")[:160] for cell in row]
                            for row in table.rows[:MAX_TABLE_PREVIEW_ROWS]
                        ],
                    })
                )
    else:
        labels = document.parsed.metadata.get("link_labels")
        labels = labels if isinstance(labels, dict) else {}
        for ordinal, link in enumerate(document.parsed.links, start=1):
            label = str(labels.get(link) or "")
            if score := _match_score(f"{label} {link}", request.query):
                scored.append(
                    (score, {
                        "ref": f"{request.input_ref}:link:{ordinal}",
                        "url": link,
                        **({"text": label} if label else {}),
                    })
                )
    # Best matches first; source order breaks ties, so paging stays stable.
    scored.sort(key=lambda pair: -pair[0])
    items = [item for _, item in scored]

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
    result: dict[str, object] = {
        "document_kind": document.parsed.kind,
        "section": request.section,
        "items": selected,
        "next_cursor": _cursor(request.input_ref, request.section, next_offset)
        if next_offset < len(items)
        else None,
        "total_matching": len(items),
    }
    if (
        request.section == "links"
        and request.query is None
        and len(items) > LINK_NARROWING_HINT_THRESHOLD
    ):
        result["ipucu"] = (
            f"{len(items)} bağlantı eşleşiyor; hepsini sayfalamak yerine aradığın "
            "bağlantının metnini/URL parçasını query alanına vererek daralt."
        )
    return result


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
    # A dash is how a table says "no value" (TCMB's "Borç Alma" column is
    # "-" in every row); kept as text, MAX() over it answered "-".
    if text in _EMPTY_MARKS:
        return None, "missing"
    # "20.05.2010" is a date, not a number with two separators; read as one
    # it could only ever be "ambiguous". ISO text keeps it sortable in sql,
    # and the raw spelling stays in the cell's provenance.
    iso_date = _full_date(text)
    if iso_date is not None:
        return iso_date, "parsed"
    candidate = text.replace("%", "").replace(" ", "")
    if not re.fullmatch(r"[+-]?[0-9][0-9.,]*", candidate):
        return text, "parsed"
    number = _locale_number(candidate, locale)
    if number is None:
        return None, "ambiguous"
    return number, "parsed"


_DECIMAL_SEPARATOR = {"tr_TR": ",", "en_US": "."}
_EMPTY_MARKS = frozenset({"-", "–", "—", "..", "...", "…"})
_FULL_DATE = re.compile(r"(\d{2})[./](\d{2})[./](\d{4})")


def _full_date(text: str) -> str | None:
    """A day-first `dd.mm.yyyy` / `dd/mm/yyyy` date as ISO text, else None."""

    match = _FULL_DATE.fullmatch(text)
    if match is None:
        return None
    day, month, year = (int(part) for part in match.groups())
    try:
        return date(year, month, day).isoformat()
    except ValueError:
        return None


def _grouped_thousands(digits: str, separator: str) -> bool:
    """Return whether ``digits`` is a well-formed thousands grouping."""

    unsigned = digits.lstrip("+-")
    return re.fullmatch(rf"[1-9][0-9]{{0,2}}(?:{re.escape(separator)}[0-9]{{3}})+", unsigned) is not None


def _locale_number(candidate: str, locale: str | None) -> float | None:
    """Parse a numeric string, or return ``None`` when separators are ambiguous.

    A separator is only read as a thousands mark when its digit grouping is
    valid; a lone separator is read according to ``locale`` and stays
    ambiguous without one if it could be either role.
    """

    decimal_for_locale = _DECIMAL_SEPARATOR.get(locale or "")
    separators = {char for char in candidate if char in ",."}
    if len(separators) == 2:
        decimal = "," if candidate.rfind(",") > candidate.rfind(".") else "."
        thousands = "." if decimal == "," else ","
        if candidate.count(decimal) != 1 or (decimal_for_locale not in (None, decimal)):
            return None
        whole, fraction = candidate.split(decimal)
        if not _grouped_thousands(whole, thousands):
            return None
        candidate = f"{whole.replace(thousands, '')}.{fraction}"
    elif separators:
        separator = separators.pop()
        grouped = _grouped_thousands(candidate, separator)
        if separator == decimal_for_locale:
            if candidate.count(separator) != 1:
                return None
            candidate = candidate.replace(separator, ".")
        elif decimal_for_locale is not None or candidate.count(separator) > 1:
            if grouped:
                candidate = candidate.replace(separator, "")
            elif candidate.count(separator) == 1 and not re.search(
                rf"{re.escape(separator)}[0-9]{{3}}$", candidate
            ):
                # "38.00" on a Turkish page: without three digits after it
                # the separator cannot be a thousands mark, so the value is
                # not ambiguous even though the locale writes decimals with
                # the other one (TCMB's own rate tables do exactly this).
                candidate = candidate.replace(separator, ".")
            else:
                return None
        elif grouped:
            return None
        else:
            candidate = candidate.replace(separator, ".")
    try:
        return float(candidate)
    except ValueError:
        return None


def _ambiguous_cell_summary(provenance: list[dict[str, object]]) -> dict[str, object]:
    """Name the cells whose value could not be read unambiguously.

    The planner sees the raw text and source of each such cell, so it can
    re-extract with an explicit locale or report the gap instead of treating
    an empty cell as a real value.
    """

    cells = [
        {"row": row_number, "column": column, "raw": source["raw"], "source_ref": source["source_ref"]}
        for row_number, row in enumerate(provenance, start=1)
        for column, source in row.items()
        if isinstance(source, dict) and source.get("status") == "ambiguous"
    ]
    if not cells:
        return {}
    return {"ambiguous_cells": cells[:MAX_AMBIGUOUS_CELLS_SHOWN]}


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
        # A table with no data row (only a header, or nothing at all) is the
        # same "nothing structural to parse" situation `_table_for_request`
        # itself raises for -- previously this check sat outside the `try`,
        # so it skipped the model fallback below every time, even though the
        # model extractor is exactly what a header-only/garbage table needs.
        # An explicit `table_id` is left alone: the model named a specific
        # table, and silently substituting a different extraction method for
        # it would answer a table the request never named.
        if len(table.rows) < 2 and request.table_id is None:
            raise DocumentError("structured_table_missing", "Seçilen tabloda başlık ve veri satırı yok")
    except DocumentError as exc:
        if exc.error_code != "structured_table_missing" or model_extractor is None:
            raise
        return _extract_model_fields(
            request, document, store=store, run_id=run_id, model_extractor=model_extractor
        )
    # Reached only when `request.table_id` was explicit and still names a
    # table with fewer than 2 rows: the check above deliberately skipped the
    # model fallback for that case, so this is a hard failure, not a retry.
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
    summary.update(_ambiguous_cell_summary(provenance))
    empty_columns = [
        column for column in columns if all(row[column] is None for row in output_rows)
    ]
    if empty_columns:
        # For the planner, not the asker: a column with no value cannot be
        # what the question asks about.
        summary["bos_sutunlar"] = empty_columns
        summary["bos_sutunlar_notu"] = (
            "Bu sütunlarda hiç değer yok (kaynakta '-' ya da boş); hesapta kullanma, "
            "istenen değer dolu sütunlardan birindedir."
        )
    totals = _total_rows(output_rows, columns)
    if totals:
        summary["toplam_satirlari"] = totals
    return summary, metadata.table


_TOTAL_LABEL = re.compile(r"\b(genel\s+)?(toplam|total|grand\s+total)\b", re.IGNORECASE)


def _total_rows(rows: list[dict[str, object]], columns: tuple[str, ...]) -> list[dict[str, object]]:
    """Rows the source itself labels as totals ("TOPLAM / TOTAL").

    Summing a column that already contains its own total counts every value
    twice (measured live: 517 618 kg reported for a year whose total row says
    258 809). The rows stay in the table -- they are source data -- and are
    named here so a later aggregate can leave them out.
    """

    found: list[dict[str, object]] = []
    for position, row in enumerate(rows, start=1):
        label = next(
            (value for column in columns for value in (row.get(column),) if isinstance(value, str) and value.strip()),
            None,
        )
        if label is not None and _TOTAL_LABEL.search(label):
            found.append({"satir": position, "etiket": label[:60]})
    return found[:5]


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
    normal_source = _comparable(source_text)
    valid_locators = {str(part["locator"]) for part in passages}

    # One bad candidate no longer discards every other one: each is checked
    # on its own (a dict `fields`, a quote that is really in the source, and
    # every field value inside that quote) and only the candidates that pass
    # all three contribute a row. A candidate that fails is recorded with why,
    # not silently dropped -- `rejected_candidates` in the summary and a
    # warning both say how many were excluded, so a run that quietly lost
    # two of three real values out of five candidates is still visible.
    accepted: list[dict[str, object]] = []
    rejected: list[dict[str, object]] = []
    for index, candidate in enumerate(candidates, start=1):
        fields = candidate.get("fields")
        if not isinstance(fields, dict):
            rejected.append({"candidate": index, "reason": "fields_alani_okunamadi"})
            continue
        quoted = str(candidate.get("source_text") or "")
        source_ref = str(candidate.get("source_ref") or "")
        normal_quote = _comparable(quoted)
        if not quoted or source_ref not in valid_locators or normal_quote not in normal_source:
            rejected.append(
                {"candidate": index, "source_ref": source_ref or None, "reason": "alinti_kaynakta_yok"}
            )
            continue
        if any(
            raw is not None and str(raw).strip() and _comparable(raw) not in normal_quote
            for raw in fields.values()
        ):
            rejected.append(
                {"candidate": index, "source_ref": source_ref, "reason": "alan_degeri_alintida_yok"}
            )
            continue
        accepted.append(candidate)

    if not accepted:
        raise DocumentError(
            "extraction_schema_mismatch",
            f"Çıkarım adaylarının hiçbiri doğrulanamadı ({len(rejected)} aday reddedildi).",
        )

    field_names: list[str] = []
    for candidate in accepted:
        for field in candidate["fields"]:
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
    for candidate in accepted:
        fields = candidate["fields"]
        quoted = str(candidate.get("source_text") or "")
        source_ref = str(candidate.get("source_ref") or "")
        row: dict[str, object] = {}
        row_sources: dict[str, object] = {}
        for original, column in zip(field_names, columns):
            raw = fields.get(original)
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
            "rejected_candidates": rejected,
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
    summary: dict[str, object] = {
        "columns": list(columns),
        "row_count": len(output_rows),
        "cell_status_counts": statuses,
        "source_document": document.ref.artifact_id,
        **_ambiguous_cell_summary(provenance),
    }
    if rejected:
        summary["rejected_candidates"] = len(rejected)
    return summary, metadata.table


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
        if validated.operation in ("inspect", "excerpt"):
            summary = (
                _inspect(validated, document)
                if validated.operation == "inspect"
                else _excerpt(validated, document)
            )
            # A read that returned nothing is not evidence from the source:
            # without a source it cannot verify an `evidence` deliverable.
            read_something = bool(summary.get("items") or summary.get("passages"))
            return ToolOutcome(summary=summary, sources=source if read_something else ())
        summary, table = _extract(
            validated, document, store=store, run_id=run_id, model_extractor=model_extractor
        )
        held["table"] = table
        rejected_warning = (
            (
                f"{summary['rejected_candidates']} model çıkarım adayı kaynakta doğrulanamadığı "
                "için alınmadı; kalan adaylardan yayımlanan tabloyu kullan.",
            )
            if summary.get("rejected_candidates")
            else ()
        )
        if summary.get("toplam_satirlari"):
            rejected_warning = rejected_warning + (
                "Tabloda kaynağın kendi toplam satırı var (toplam_satirlari); sütun "
                "toplarken bu satırları hariç tut, yoksa değerler iki kez sayılır.",
            )
        if summary.get("ambiguous_cells"):
            # The table stays published (partial analysis may still use its
            # unambiguous cells) but is not a verified extraction: an empty
            # cell standing in for an unreadable number is not a value.
            return ToolOutcome(
                status=ExecutionStatus.INCONCLUSIVE,
                error_code="uncertain_source_cells",
                summary=summary,
                artifact_ids=(table.artifact_id,),
                sources=source,
                warnings_tr=(
                    "Bazı hücrelerdeki sayılar ondalık/binlik ayırıcısı belirsiz olduğu için "
                    "okunamadı ve boş bırakıldı. Belgenin dilini locale ile belirterek "
                    "yeniden çıkarın veya bu hücreleri sonuçta eksik olarak bildirin.",
                )
                + rejected_warning,
            )
        return ToolOutcome(
            summary=summary,
            artifact_ids=(table.artifact_id,),
            sources=source,
            warnings_tr=rejected_warning,
        )

    result = call_tool(TOOL_NAME, handler)
    return DocumentCall(result=result, table=held.get("table"))
