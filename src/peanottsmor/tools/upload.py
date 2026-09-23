"""User-uploaded files (PDF, CSV, XLSX, images) as agent artifacts.

An upload is the same thing as a fetched document with a different origin.
The bytes go through the sandboxed parser `web_url` uses, are published by
the same document publisher, and the `document` tool inspects and extracts
from them exactly as it does from a downloaded PDF. Nothing here is a second
document path; only the source record differs: its URL is
``upload://<sha256>/<safe name>``, which no fetcher will ever resolve.

A CSV is additionally turned into a table at upload time, through the same
deterministic `document extract` a model step would run, so a question about
it starts with the table already active and costs no model turn.

Uploaded bytes are untrusted. The media type is read from the content, never
from the file name; the name is reduced to a safe label and is never part of
a filesystem path; sizes and counts are capped; parsing happens in the
isolated worker with its timeout.
"""

from __future__ import annotations

import csv
import hashlib
import re
import unicodedata
from dataclasses import dataclass
from datetime import UTC, datetime

from ..contracts import ArtifactRef, ExecutionStatus, SourceLocation
from ..evidence.artifacts import ArtifactStore
from ..web.artifacts import publish_web_document
from ..web.errors import WebError
from ..web.fetch import _sniff_media_type
from ..web.isolation import parse_isolated
from ..web.parsers import OcrEngine
from .document import run_document
from .web_url import apply_ocr

MAX_UPLOAD_BYTES = 10 * 1024 * 1024
MAX_UPLOADS_PER_SESSION = 5
MAX_NAME_LENGTH = 80

XLSX_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
#: What an upload may be. HTML is deliberately absent: a saved web page has
#: no provenance a reader could check, and `web_url` is the way to cite one.
ACCEPTED_MEDIA_TYPES = frozenset(
    {
        "application/pdf",
        "text/csv",
        XLSX_MEDIA_TYPE,
        "image/png",
        "image/jpeg",
        "image/webp",
        "image/tiff",
    }
)
ACCEPTED_EXTENSIONS = ("pdf", "csv", "txt", "xlsx", "png", "jpg", "jpeg", "webp", "tif", "tiff")
#: Turkish text the deterministic extract needs as its `target`.
_CSV_EXTRACT_TARGET = "Yüklenen CSV dosyasının tablosu, bütün sütunlar"


class UploadError(RuntimeError):
    """A refusal with a stable code, in the same style as the web layer."""

    def __init__(self, error_code: str, message_tr: str) -> None:
        super().__init__(message_tr)
        self.error_code = error_code
        self.message_tr = message_tr


@dataclass(frozen=True)
class UploadedArtifact:
    name: str
    media_type: str
    sha256: str
    document: ArtifactRef
    #: Present for a CSV whose table extracted cleanly; the UI hands it to
    #: the loop as the initial active table.
    table: ArtifactRef | None
    kind: str
    summary: dict[str, object]
    warnings_tr: tuple[str, ...] = ()


def safe_name(name: str) -> str:
    """A label for the source record: base name only, ASCII, bounded.

    The result is never used to build a path; artifacts live under ids the
    store generates. It only has to be readable and free of anything a shell,
    a URL or a Markdown renderer could misread.
    """

    base = re.split(r"[\\/]", name or "")[-1]
    base = unicodedata.normalize("NFKD", base).encode("ascii", "ignore").decode("ascii")
    base = re.sub(r"[^A-Za-z0-9._-]+", "_", base).strip("._-")
    if not base:
        base = "dosya"
    if len(base) > MAX_NAME_LENGTH:
        stem, dot, suffix = base.rpartition(".")
        keep = MAX_NAME_LENGTH - (len(suffix) + 1 if dot else 0)
        base = (stem or suffix)[:keep] + (f".{suffix}" if dot and stem else "")
    return base


def upload_url(sha256: str, name: str) -> str:
    return f"upload://{sha256}/{safe_name(name)}"


def _looks_delimited(content: bytes) -> bool:
    """Does the text have one consistent delimiter across its first lines?"""

    sample = content[:8192].decode("utf-8", errors="replace")
    lines = [line for line in sample.splitlines() if line.strip()][:20]
    if len(lines) < 2:
        return False
    try:
        dialect = csv.Sniffer().sniff("\n".join(lines), delimiters=",;\t|")
    except csv.Error:
        return False
    counts = {line.count(dialect.delimiter) for line in lines}
    return len(counts) == 1 and counts != {0}


def detect_media_type(content: bytes, name: str) -> str:
    """The media type the bytes say they are; the name only decides CSV vs text."""

    sniffed = _sniff_media_type(content)
    if sniffed == "text/plain":
        suffix = safe_name(name).rpartition(".")[-1].lower()
        if suffix in ("csv", "tsv") or _looks_delimited(content):
            return "text/csv"
        raise UploadError("upload_type_unsupported", "Düz metin dosyası yüklenemez; CSV, PDF, XLSX veya görsel gönderin.")
    if sniffed is None:
        raise UploadError("upload_type_unsupported", "Dosya türü tanınamadı; CSV, PDF, XLSX veya görsel gönderin.")
    if sniffed not in ACCEPTED_MEDIA_TYPES:
        raise UploadError("upload_type_unsupported", f"Bu dosya türü desteklenmiyor: {sniffed}.")
    return sniffed


def _method(kind: str, media_type: str, metadata: dict[str, object]) -> str:
    if media_type == "text/csv":
        return "csv_rows"
    if kind == "image" and metadata.get("ocr_engine"):
        return str(metadata["ocr_engine"])
    if kind == "pdf" and metadata.get("ocr_pages"):
        return "pdf_text_table+mia_ocr"
    return {"excel": "spreadsheet_cells", "pdf": "pdf_text", "image": "image_inspection"}.get(
        kind, "deterministic_parser"
    )


def ingest_upload(
    *,
    name: str,
    content: bytes,
    store: ArtifactStore,
    run_id: str,
    document_ref_name: str = "doc1",
    ocr_engine: OcrEngine | None = None,
) -> UploadedArtifact:
    """Publish one uploaded file as a document artifact (and a CSV as a table).

    `document_ref_name` is only used to phrase the extract request for a CSV;
    the loop assigns the real short ref when the run starts.
    """

    if not content:
        raise UploadError("upload_empty", "Yüklenen dosya boş.")
    if len(content) > MAX_UPLOAD_BYTES:
        raise UploadError(
            "upload_too_large",
            f"Dosya {len(content) / (1024 * 1024):.1f} MB; sınır {MAX_UPLOAD_BYTES // (1024 * 1024)} MB.",
        )
    media_type = detect_media_type(content, name)
    sha256 = hashlib.sha256(content).hexdigest()
    label = safe_name(name)
    url = upload_url(sha256, label)

    try:
        parsed = parse_isolated(content, media_type=media_type, source_url=url)
    except WebError as exc:
        raise UploadError(exc.error_code, f"Dosya ayrıştırılamadı: {exc}") from exc
    parsed = apply_ocr(
        parsed, content=content, media_type=media_type, source_url=url, ocr_engine=ocr_engine
    )
    if media_type == "text/csv" and not parsed.tables:
        raise UploadError("upload_csv_unreadable", "CSV içinde okunabilir bir tablo bulunamadı.")

    source = SourceLocation(
        url=url,
        sha256=sha256,
        fetched_at=datetime.now(UTC),
        extraction_method=_method(parsed.kind, media_type, parsed.metadata),
    )
    published = publish_web_document(
        store,
        content=content,
        media_type=media_type,
        parsed=parsed,
        source=source,
        run_id=run_id,
        producer="upload",
    )

    summary: dict[str, object] = {
        "name": label,
        "media_type": media_type,
        "bytes": len(content),
        "kind": parsed.kind,
        "tables": len(parsed.tables),
        "text_chars": len(parsed.text),
    }
    for key in ("page_count", "pages", "sheets", "ocr_required_pages"):
        if key in parsed.metadata:
            summary[key] = parsed.metadata[key]
    warnings = tuple(parsed.warnings)
    table: ArtifactRef | None = None

    if media_type == "text/csv":
        call = run_document(
            {
                "operation": "extract",
                "input_ref": document_ref_name,
                "target": _CSV_EXTRACT_TARGET,
                "table_id": "table1",
            },
            document_ref=published.ref,
            store=store,
            run_id=run_id,
        )
        if call.table is not None and call.result.status in (
            ExecutionStatus.OK,
            ExecutionStatus.INCONCLUSIVE,
        ):
            table = call.table
            summary["rows"] = call.result.summary.get("row_count")
            summary["cell_status_counts"] = call.result.summary.get("cell_status_counts")
            summary["columns"] = call.result.summary.get("columns")
            warnings = (*warnings, *call.result.warnings_tr)
        else:
            warnings = (
                *warnings,
                "CSV belge olarak kaydedildi ama tabloya çevrilemedi; "
                "model document extract ile deneyebilir.",
                *call.result.warnings_tr,
            )

    return UploadedArtifact(
        name=label,
        media_type=media_type,
        sha256=sha256,
        document=published.ref,
        table=table,
        kind=parsed.kind,
        summary=summary,
        warnings_tr=warnings,
    )
