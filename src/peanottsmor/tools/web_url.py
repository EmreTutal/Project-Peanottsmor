"""Public ``web_url`` handler: safe fetch, isolated parse, immutable publication."""

from __future__ import annotations

from dataclasses import dataclass

from ..contracts import ExecutionStatus, SourceLocation, ToolResult, WebUrlArgs
from ..evidence.artifacts import ArtifactStore
from ..web.artifacts import PublishedWebDocument, publish_web_document
from ..web.fetch import FetchedResource, SafeFetcher, redact_url_for_storage
from ..web.isolation import MAX_OCR_PDF_PAGES, parse_isolated, render_pdf_pages_isolated
from ..web.parsers import OcrEngine, ParsedDocument, tables_from_ocr_markup
from ..web.search import SearchBackend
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
        if args.url is not None:
            url = str(args.url)
        else:
            if search_backend is None:
                from ..web.errors import WebError

                raise WebError("candidate_not_found", "Aday çözücü sağlanmadı")
            url = str(search_backend.resolve(args.candidate_id or "").url)
        fetched = fetcher.fetch(url, expected_content_hint=args.expected_content_hint)
        held["fetched"] = fetched
        parsed = parse_isolated(
            fetched.content,
            media_type=fetched.media_type,
            source_url=fetched.final_url,
        )
        if parsed.kind == "image" and ocr_engine is not None:
            ocr_text = ocr_engine.extract(fetched.content, media_type=fetched.media_type)
            parsed = ParsedDocument(
                kind="image",
                text=ocr_text,
                tables=tables_from_ocr_markup(ocr_text, source_url=fetched.final_url),
                metadata={**parsed.metadata, "ocr_engine": ocr_engine.name},
            )
        if parsed.kind == "pdf" and ocr_engine is not None:
            required_pages = tuple(
                int(page) for page in parsed.metadata.get("ocr_required_pages", [])
            )
            if required_pages and len(required_pages) <= MAX_OCR_PDF_PAGES:
                rendered = render_pdf_pages_isolated(
                    fetched.content, page_numbers=required_pages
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
                        text, source_url=fetched.final_url, name_prefix=f"page_{page}_"
                    )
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
                    },
                    warnings=parsed.warnings,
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
