"""Immutable raw-document publication through the existing artifact root."""

from __future__ import annotations

import json
import os
import shutil
import tempfile
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from ..contracts import ActiveArtifactRef, ArtifactRef, SourceLocation
from ..evidence.artifacts import ArtifactStore, ArtifactStoreError, canonical_json
from ..validation.dataset import file_sha256
from .fetch import redact_url_for_storage
from .parsers import ParsedDocument
from .tls import TlsTrace


@dataclass(frozen=True)
class PublishedWebDocument:
    ref: ArtifactRef
    source: SourceLocation
    extraction_sha256: str


@dataclass(frozen=True)
class LoadedWebDocument:
    """Raw document plus the parser result bound to the same publication."""

    ref: ArtifactRef
    source: SourceLocation
    parsed: ParsedDocument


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
    producer: str = "web_url",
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
            "producer": producer,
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


def load_web_document(store: ArtifactStore, ref: ArtifactRef | ActiveArtifactRef) -> LoadedWebDocument:
    """Load a published document and refuse tampered raw or extracted bytes."""

    version_dir = store.root / ref.artifact_id / f"v{ref.version:04d}"
    metadata_path = version_dir / "metadata.json"
    raw_path = version_dir / "document.bin"
    extraction_path = version_dir / "extraction.json"
    if not (metadata_path.is_file() and raw_path.is_file() and extraction_path.is_file()):
        raise ArtifactStoreError("missing_context", "Belge artifact'i bulunamadı")
    try:
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        artifact = ArtifactRef.model_validate(metadata["artifact"])
        source = SourceLocation.model_validate(metadata["source"])
    except (OSError, KeyError, ValueError) as exc:
        raise ArtifactStoreError("data_precondition_failed", "Belge kaydı okunamadı") from exc
    if artifact.kind != "document" or (artifact.artifact_id, artifact.version) != (
        ref.artifact_id,
        ref.version,
    ):
        raise ArtifactStoreError("data_precondition_failed", "Belge kaydı farklı bir sürümü gösteriyor")
    if artifact.sha256 != file_sha256(raw_path):
        raise ArtifactStoreError("data_precondition_failed", "Belge baytlarının özeti doğrulanamadı")
    extraction_sha256 = metadata.get("extraction_sha256")
    if not isinstance(extraction_sha256, str) or extraction_sha256 != file_sha256(extraction_path):
        raise ArtifactStoreError("data_precondition_failed", "Belge çıkarımı doğrulanamadı")
    try:
        parsed = ParsedDocument.from_dict(json.loads(extraction_path.read_text(encoding="utf-8")))
    except (OSError, ValueError, TypeError) as exc:
        raise ArtifactStoreError("data_precondition_failed", "Belge çıkarımı okunamadı") from exc
    return LoadedWebDocument(ref=artifact, source=source, parsed=parsed)
