from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from peanottsmor.contracts import ActiveArtifactRef, DocumentToolRequest, ExecutionStatus, WebUrlArgs
from peanottsmor.evidence.artifacts import ArtifactStore
from peanottsmor.tools.document import run_document
from peanottsmor.tools.web_url import run_web_url
from peanottsmor.web.fetch import SafeFetcher, TransportResponse


@dataclass
class _Transport:
    body: bytes

    def get(self, url: str, **kwargs: object) -> TransportResponse:
        del url, kwargs
        return TransportResponse(
            status=200, headers={"content-type": "text/html"}, body=self.body
        )


def _published_document(tmp_path: Path, html: bytes):
    url = "https://fixture.test/document"
    store = ArtifactStore(
        tmp_path, artifact_root=tmp_path / "artifacts", temp_root=tmp_path / "tmp"
    )
    call = run_web_url(
        WebUrlArgs(url=url),
        fetcher=SafeFetcher(
            transport=_Transport(html), test_allowed_urls=frozenset({url})
        ),
        store=store,
        run_id="document-test",
    )
    assert call.artifact is not None
    return store, call.artifact.ref


def test_document_inspect_is_paged_and_table_extract_publishes_provenance(tmp_path: Path) -> None:
    paragraphs = "".join(f"<p>Satır {index}</p>" for index in range(25))
    html = (
        f"<html><body>{paragraphs}<table>"
        "<tr><th>Ay</th><th>Toplam</th></tr>"
        "<tr><td>2024-01</td><td>1.234,56</td></tr>"
        "</table></body></html>"
    ).encode()
    store, ref = _published_document(tmp_path, html)

    inspected = run_document(
        DocumentToolRequest(operation="inspect", input_ref="doc1", section="text"),
        document_ref=ref,
        store=store,
        run_id="document-test",
    )
    assert inspected.result.status is ExecutionStatus.OK
    assert len(inspected.result.summary["items"]) == 20
    assert inspected.result.summary["next_cursor"] == "doc1:text:20"

    extracted = run_document(
        DocumentToolRequest(
            operation="extract",
            input_ref="doc1",
            target="aylık toplamlar",
            table_id="table1",
            locale="tr_TR",
        ),
        document_ref=ref,
        store=store,
        run_id="document-test",
    )
    assert extracted.result.status is ExecutionStatus.OK
    assert extracted.table is not None
    loaded = store.load(
        ActiveArtifactRef(artifact_id=extracted.table.artifact_id, version=extracted.table.version)
    )
    assert loaded.columns == ("ay", "toplam")
    assert loaded.rows[0]["toplam"] == "1234.56"
    assert loaded.evidence is not None
    extraction = loaded.evidence["document_extraction"]
    assert extraction["cell_status_counts"]["parsed"] == 2
    assert extraction["cell_status_counts"]["model_extracted"] == 0


class _Extractor:
    def extract_fields(self, *, target: str, passages, locale):
        assert target == "toplam kredi"
        assert locale == "tr_TR"
        assert passages
        return (
            {
                "fields": {"toplam kredi": "1.234,56"},
                "source_ref": "html/p[1]",
                "source_text": "Toplam kredi 1.234,56 TL",
                "notes": "OCR metninden alan eşlemesi",
            },
        )


def test_model_extracted_cells_require_a_source_quote_and_keep_their_label(tmp_path: Path) -> None:
    store, ref = _published_document(
        tmp_path, b"<html><body><p>Toplam kredi 1.234,56 TL</p></body></html>"
    )

    call = run_document(
        DocumentToolRequest(
            operation="extract", input_ref="doc1", target="toplam kredi", locale="tr_TR"
        ),
        document_ref=ref,
        store=store,
        run_id="document-test",
        model_extractor=_Extractor(),
    )

    assert call.result.status is ExecutionStatus.OK
    assert call.table is not None
    loaded = store.load(
        ActiveArtifactRef(artifact_id=call.table.artifact_id, version=call.table.version)
    )
    assert loaded.rows[0]["toplam_kredi"] == "1234.56"
    assert loaded.evidence is not None
    extraction = loaded.evidence["document_extraction"]
    assert extraction["cell_status_counts"]["model_extracted"] == 1
    assert extraction["cells"][0]["toplam_kredi"]["source_text"] == "Toplam kredi 1.234,56 TL"
