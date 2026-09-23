"""Public ``web_url`` handler: safe fetch, isolated parse, immutable publication."""

from __future__ import annotations

from dataclasses import dataclass

from ..contracts import ExecutionStatus, SourceLocation, ToolResult, WebUrlArgs
from ..evidence.artifacts import ArtifactStore
from ..web.artifacts import PublishedWebDocument, publish_web_document
from ..web.errors import WebError
from ..web.fetch import FetchedResource, SafeFetcher, redact_url_for_storage
from ..web.isolation import MAX_OCR_PDF_PAGES, parse_isolated, render_pdf_pages_isolated
from ..web.ocr import ocr_text_blocks
from ..web.parsers import (
    OcrEngine,
    ParsedDocument,
    bound_text_blocks,
    tables_from_ocr_markup,
)
from ..web.search import SearchBackend
from ..web.source_policy import classify_url
from .boundary import ToolOutcome, call_tool

TOOL_NAME = "web_url"


@dataclass(frozen=True)
class WebUrlCall:
    result: ToolResult
    fetched: FetchedResource | None = None
    parsed: ParsedDocument | None = None
    artifact: PublishedWebDocument | None = None


def _method(parsed: ParsedDocument) -> str:
    if parsed.kind == "image" and parsed.metadata.get("ocr_engine"):
        return str(parsed.metadata["ocr_engine"])
    if parsed.kind == "pdf" and parsed.metadata.get("ocr_pages"):
        return "pdf_text_table+mia_ocr"
    return {
        "html": "static_html",
        "text": "plain_text",
        "excel": "spreadsheet_cells",
        "pdf": "pdf_text",
        "image": "image_inspection",
    }.get(parsed.kind, "deterministic_parser")


def apply_ocr(
    parsed: ParsedDocument,
    *,
    content: bytes,
    media_type: str,
    source_url: str,
    ocr_engine: OcrEngine | None,
) -> ParsedDocument:
    """OCR an image, or the text-less pages of a PDF, into the parsed document.

    Shared by `web_url` and `tools/upload.py`: a fetched scan and an uploaded
    scan are read the same way, or not at all when no engine is configured.
    """

    if parsed.kind == "image" and ocr_engine is not None:
        ocr_text = ocr_engine.extract(content, media_type=media_type)
        # Published as `text_blocks` too, not only as the one opaque
        # `text` blob: `tools/document.py`'s `_text_parts` reads
        # `text_blocks` first and only falls back to splitting `text`
        # into lines when it is empty, so without this an image's OCR
        # content had real per-region locators only by accident of that
        # fallback, and lost them entirely the moment a document also
        # carried a (possibly unrelated) non-empty `text_blocks` list.
        image_blocks = [
            {"locator": f"ocr[{index}]", "text": piece}
            for index, piece in enumerate(ocr_text_blocks(ocr_text), start=1)
        ]
        parsed = ParsedDocument(
            kind="image",
            text=ocr_text,
            tables=tables_from_ocr_markup(ocr_text, source_url=source_url),
            metadata={
                **parsed.metadata,
                "ocr_engine": ocr_engine.name,
                "text_blocks": bound_text_blocks(image_blocks),
            },
        )
    if parsed.kind == "pdf" and ocr_engine is not None:
        required_pages = tuple(
            int(page) for page in parsed.metadata.get("ocr_required_pages", [])
        )
        if required_pages and len(required_pages) <= MAX_OCR_PDF_PAGES:
            rendered = render_pdf_pages_isolated(
                content, page_numbers=required_pages
            )
            ocr_pages = [
                (page, ocr_engine.extract(image, media_type="image/png"))
                for page, image in rendered
            ]
            ocr_parts = [f"[page:{page}][ocr]\n{text}" for page, text in ocr_pages]
            # Page-prefixed names keep `document.extract(pages=...)`
            # selecting OCR tables the same way as text-layer tables.
            ocr_tables = tuple(
                table
                for page, text in ocr_pages
                for table in tables_from_ocr_markup(
                    text, source_url=source_url, name_prefix=f"page_{page}_"
                )
            )
            # `ocr_required_pages` (now cleared below) only contains
            # pages whose text layer was empty, so these pages and the
            # ones already in `parsed.metadata["text_blocks"]` never
            # overlap -- merging is a page-order sort, never a
            # replacement. Without this, a mixed PDF (some pages with a
            # text layer, some scanned) published a non-empty
            # `text_blocks` from its text pages, and `_text_parts`
            # (`tools/document.py`) -- which falls back to splitting
            # `text` into lines only when `text_blocks` is empty -- then
            # never saw the OCR'd pages' content at all, silently.
            ocr_blocks = [
                {"locator": f"page[{page}]/ocr[{index}]", "text": piece, "page": page}
                for page, text in ocr_pages
                for index, piece in enumerate(ocr_text_blocks(text), start=1)
            ]
            merged_blocks = sorted(
                (*parsed.metadata.get("text_blocks", []), *ocr_blocks),
                key=lambda block: block.get("page") or 0,
            )
            parsed = ParsedDocument(
                kind="pdf",
                text="\n".join((parsed.text, *ocr_parts)),
                links=parsed.links,
                tables=(*parsed.tables, *ocr_tables),
                metadata={
                    **parsed.metadata,
                    "ocr_engine": ocr_engine.name,
                    "ocr_pages": list(required_pages),
                    "ocr_required_pages": [],
                    "text_blocks": bound_text_blocks(merged_blocks),
                },
                warnings=parsed.warnings,
            )
    return parsed


def run_web_url(
    args: WebUrlArgs,
    *,
    fetcher: SafeFetcher,
    store: ArtifactStore,
    run_id: str,
    search_backend: SearchBackend | None = None,
    ocr_engine: OcrEngine | None = None,
) -> WebUrlCall:
    held: dict[str, object] = {}

    def handler() -> ToolOutcome:
        official_candidate = False
        if args.url is not None:
            url = str(args.url)
        else:
            if search_backend is None:
                raise WebError("candidate_not_found", "Aday çözücü sağlanmadı")
            url = str(search_backend.resolve(args.candidate_id or "").url)
            official_candidate = classify_url(url) == "reviewed_official"
        fetched = fetcher.fetch(url, expected_content_hint=args.expected_content_hint)
        held["fetched"] = fetched
        if official_candidate and classify_url(fetched.final_url) != "reviewed_official":
            raise WebError(
                "source_policy_unresolved",
                "Resmî arama adayı resmî olmayan bir adrese yönlendi",
            )
        parsed = parse_isolated(
            fetched.content,
            media_type=fetched.media_type,
            source_url=fetched.final_url,
        )
        parsed = apply_ocr(
            parsed, content=fetched.content, media_type=fetched.media_type,
            source_url=fetched.final_url, ocr_engine=ocr_engine,
        )
        held["parsed"] = parsed
        location = SourceLocation(
            url=fetched.final_url,
            sha256=fetched.sha256,
            fetched_at=fetched.fetched_at,
            extraction_method=_method(parsed),
        )
        artifact = publish_web_document(
            store,
            content=fetched.content,
            media_type=fetched.media_type,
            parsed=parsed,
            source=location,
            run_id=run_id,
            redirect_chain=fetched.redirect_chain,
            tls=fetched.tls,
        )
        held["artifact"] = artifact
        needs_ocr = parsed.kind == "image" and not parsed.text
        if parsed.kind == "pdf" and parsed.metadata.get("ocr_required_pages"):
            needs_ocr = True
        status = ExecutionStatus.INCONCLUSIVE if needs_ocr else ExecutionStatus.OK
        return ToolOutcome(
            status=status,
            error_code="ocr_required" if needs_ocr else None,
            artifact_ids=(artifact.ref.artifact_id,),
            sources=(redact_url_for_storage(fetched.final_url),),
            warnings_tr=parsed.warnings,
            summary={
                "artifact_id": artifact.ref.artifact_id,
                "document_sha256": fetched.sha256,
                "media_type": fetched.media_type,
                "extraction_method": location.extraction_method,
                "table_count": len(parsed.tables),
                "link_count": len(parsed.links),
                "text_chars": len(parsed.text),
            },
        )

    result = call_tool(TOOL_NAME, handler)
    return WebUrlCall(
        result=result,
        fetched=held.get("fetched") if isinstance(held.get("fetched"), FetchedResource) else None,
        parsed=held.get("parsed") if isinstance(held.get("parsed"), ParsedDocument) else None,
        artifact=(
            held.get("artifact")
            if isinstance(held.get("artifact"), PublishedWebDocument)
            else None
        ),
    )
