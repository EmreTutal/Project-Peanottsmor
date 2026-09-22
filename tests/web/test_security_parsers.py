"""GUVENLIK_GUARDRAIL_PLANI.md section 12's attack-fixture suite, the document
parser slice (section 7, "Belge parser'ı"): zip path traversal and the PDF
page-count ceiling. Zip-bomb, image-bomb, worker network isolation and API-key
stripping already have dedicated coverage in tests/web/test_web_parsers.py; this
file fills the two gaps the 2026-09-19 audit found were untested, not
unimplemented -- `web/parsers.py::_safe_zip` already rejects a traversal path
and `parse_pdf` already caps page count, both confirmed here as regression
pins rather than fixes.
"""

from __future__ import annotations

import io
import zipfile

import pytest

from peanottsmor.web.errors import WebError
from peanottsmor.web.parsers import MAX_PDF_PAGES, parse_pdf, parse_xlsx


@pytest.mark.parametrize(
    "member_name",
    (
        "../../../../etc/passwd",
        "..\\..\\..\\windows\\system32\\config\\sam",
        "/etc/passwd",
    ),
)
def test_xlsx_archive_entry_escaping_the_package_root_is_refused(member_name: str) -> None:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("[Content_Types].xml", "<Types/>")
        archive.writestr(member_name, "not actually workbook data")
    with pytest.raises(WebError) as caught:
        parse_xlsx(buffer.getvalue())
    assert caught.value.error_code == "malformed_document"


def test_pdf_over_the_page_ceiling_is_refused_not_silently_truncated() -> None:
    pymupdf = pytest.importorskip("pymupdf")
    document = pymupdf.open()
    for _ in range(MAX_PDF_PAGES + 1):
        document.new_page()
    content = document.tobytes()
    document.close()

    with pytest.raises(WebError) as caught:
        parse_pdf(content)
    assert caught.value.error_code == "content_too_large"


def test_pdf_at_exactly_the_page_ceiling_is_still_accepted() -> None:
    """The limit is a ceiling on what's refused, not an off-by-one that
    rejects a legitimate document sitting right at the boundary.
    """

    pymupdf = pytest.importorskip("pymupdf")
    document = pymupdf.open()
    for _ in range(MAX_PDF_PAGES):
        document.new_page()
    content = document.tobytes()
    document.close()

    parsed = parse_pdf(content)
    assert f"[page:{MAX_PDF_PAGES}]" in parsed.text
