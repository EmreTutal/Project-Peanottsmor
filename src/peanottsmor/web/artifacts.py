"""Immutable raw-document publication through the existing artifact root."""

from __future__ import annotations

import os
import shutil
import tempfile
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from ..contracts import ArtifactRef, SourceLocation
from ..evidence.artifacts import ArtifactStore, ArtifactStoreError
from ..scripts.registry import canonical_json
from ..validation.dataset import file_sha256
from .fetch import redact_url_for_storage
from .parsers import ParsedDocument
from .tls import TlsTrace


@dataclass(frozen=True)
class PublishedWebDocument:
    ref: ArtifactRef
    source: SourceLocation
    extraction_sha256: str


def _tls_metadata(tls: TlsTrace | Mapping[str, object] | None) -> dict[str, object] | None:
    if tls is None:
        return None
    if isinstance(tls, TlsTrace):
        return {
            "hostname_verified": tls.hostname_verified,
            "ca_bundle_sha256": tls.ca_bundle_sha256,
        }
    return dict(tls)


def publish_web_document(
    store: ArtifactStore,
    *,
    content: bytes,
    media_type: str,
    parsed: ParsedDocument,
    source: SourceLocation,
    run_id: str,
    artifact_id: str | None = None,
    redirect_chain: Sequence[str] = (),
    tls: TlsTrace | Mapping[str, object] | None = None,
) -> PublishedWebDocument:
    identity = artifact_id or f"artifact_{uuid.uuid4().hex}"
    target = store.root / identity / "v0001"
    if target.exists():
        raise ArtifactStoreError("execution_failed", "Document artifact already exists")
    target.parent.mkdir(parents=True, exist_ok=True)
    store.temp_root.mkdir(parents=True, exist_ok=True)
    temp = Path(tempfile.mkdtemp(prefix=f"{identity}_v0001_", dir=store.temp_root))
    try:
        raw_path = temp / "document.bin"
        extraction_path = temp / "extraction.json"
        metadata_path = temp / "metadata.json"
        raw_path.write_bytes(content)
        raw_sha256 = file_sha256(raw_path)
        if raw_sha256 != source.sha256:
            raise ArtifactStoreError(
                "data_precondition_failed", "Source hash does not match document bytes"
            )
        extraction_path.write_text(
            canonical_json(parsed.to_dict()), encoding="utf-8", newline="\n"
        )
        final_relative = Path("data") / "artifacts" / identity / "v0001"
        ref = ArtifactRef(
            artifact_id=identity,
            version=1,
            kind="document",
            relative_path=(final_relative / "document.bin").as_posix(),
            media_type=media_type,
            sha256=raw_sha256,
        )
        extraction_sha256 = file_sha256(extraction_path)
        source_metadata = source.model_dump(mode="json", exclude_none=True)
        source_metadata["url"] = redact_url_for_storage(str(source.url))
        metadata: dict[str, object] = {
            "artifact": ref.model_dump(mode="json", exclude_none=True),
            "source": source_metadata,
            "extraction_sha256": extraction_sha256,
            "run_id": run_id,
            "producer": "web_url",
            "redirect_chain": [redact_url_for_storage(url) for url in redirect_chain],
        }
        tls_meta = _tls_metadata(tls)
        if tls_meta is not None:
            metadata["tls"] = tls_meta
        metadata_path.write_text(
            canonical_json(metadata),
            encoding="utf-8",
            newline="\n",
        )
        os.replace(temp, target)
        return PublishedWebDocument(
            ref=ref, source=source, extraction_sha256=extraction_sha256
        )
    except Exception:
        if temp.exists():
            shutil.rmtree(temp)
        raise
