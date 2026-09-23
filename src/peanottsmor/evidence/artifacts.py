"""Small atomic artifact store for the verified continuation runtime."""

from __future__ import annotations

import csv
import json
import os
import shutil
import tempfile
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from pydantic import BaseModel, ValidationError

from ..contracts import (
    ActiveArtifactRef,
    AnswerResponse,
    ArtifactRef,
    DocumentTableArtifactMetadata,
    DerivedTable,
    ExecutionStatus,
    PREVIEW_ROWS,
    PresentationArtifactMetadata,
    AnalysisPayload,
    ScriptRef,
    SeriesTable,
    SqlTableArtifactMetadata,
    TableArtifactMetadata,
    VERIFIED_LIMITATION_CODES,
)
from ..validation.dataset import file_sha256


def canonical_json(payload: object) -> str:
    """Stable, human-readable JSON for immutable artifact records."""

    return json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        indent=2,
        allow_nan=False,
        separators=(",", ": "),
    ) + "\n"


class ArtifactStoreError(RuntimeError):
    def __init__(self, error_code: str, message: str) -> None:
        super().__init__(message)
        self.error_code = error_code


@dataclass(frozen=True)
class LoadedArtifact:
    """A published table version, read back for the step that continues it.

    `producer` is the script that wrote the version, parsed from its record. A
    table a public tool published has no script behind it, so `producer` is
    `None` there and `tool` names the tool instead; the two are never both set.
    Recipes that insist on a particular parent compare `producer` and refuse a
    tool table as they would any other stranger.
    """

    ref: ActiveArtifactRef
    producer: ScriptRef | None
    rows: tuple[dict[str, str], ...]
    columns: tuple[str, ...]
    tool: str | None = None
    parent: ActiveArtifactRef | None = None
    #: The version's own `evidence.json`, hash-checked, when the record cites one.
    evidence: dict[str, object] | None = None

    @property
    def producer_label(self) -> str:
        """`script_id@version` or the tool name, for records and prompts."""

        if self.producer is not None:
            return f"{self.producer.script_id}@{self.producer.version}"
        return self.tool or ""


def _read_evidence(version_dir: Path, ref: ArtifactRef | None) -> dict[str, object] | None:
    """The version's evidence file, only if the record cites it and the bytes match.

    Continuations read confirmed runtime semantics and the bound dataset hash
    from here, so a file that moved since it was cited is refused rather than
    trusted, exactly as the table is.
    """

    if ref is None:
        return None
    evidence_path = version_dir / "evidence.json"
    if not evidence_path.is_file():
        raise ArtifactStoreError("data_precondition_failed", "Artifact evidence is missing")
    if ref.sha256 != file_sha256(evidence_path):
        raise ArtifactStoreError("data_precondition_failed", "Artifact evidence hash failed")
    try:
        raw = json.loads(evidence_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ArtifactStoreError("data_precondition_failed", "Artifact evidence is unreadable") from exc
    if not isinstance(raw, dict):
        raise ArtifactStoreError("data_precondition_failed", "Artifact evidence is not an object")
    return raw


def _table_producer(metadata: TableArtifactMetadata) -> tuple[ScriptRef | None, str | None]:
    """Turn a table record's producer field back into what wrote the version.

    `producer_kind` says which namespace the string came from, and this is the
    one place that reads it: `script` carries `script_id@version` and becomes a
    `ScriptRef`; `tool` carries a public tool name and stays a name. A script
    record that does not parse is a broken record, not a tool.
    """

    if metadata.producer_kind == "tool":
        return None, metadata.producer
    script_id, separator, version = metadata.producer.partition("@")
    if not separator:
        raise ArtifactStoreError(
            "data_precondition_failed", "Artifact producer record is malformed"
        )
    try:
        return ScriptRef(script_id=script_id, version=version), None
    except ValidationError as exc:
        raise ArtifactStoreError(
            "data_precondition_failed", "Artifact producer record is malformed"
        ) from exc


def _next_version(artifact_dir: Path, parent: ActiveArtifactRef) -> int:
    """The next free version under this id, which is not always parent + 1.

    It was parent + 1 until branching was tried. Two continuations of the same
    published table -- "show me this filtered" and then "no, go back and show
    me it indexed instead" -- both computed the same number and the second was
    refused as `execution_failed`, which told the reader something broke on our
    side when nothing had. The version picker supports exactly that branching
    shape.

    So version means publication order under this id, and lineage is read from
    the `parent` recorded on the artifact rather than inferred by subtracting
    one. Nothing derived depth from the number: no reader in the package scans
    for a latest version or walks the chain by arithmetic.

    The cost is named rather than hidden: numbers now depend on the order
    branches were published, so a replay that publishes them in another order
    numbers them differently. The parent pointer does not move, so what each
    version was computed from is unchanged either way.
    """

    existing = [
        int(child.name[1:])
        for child in artifact_dir.glob("v[0-9][0-9][0-9][0-9]")
        if child.is_dir() and child.name[1:].isdigit()
    ]
    return max([*existing, parent.version]) + 1


class ArtifactStore:
    def __init__(
        self,
        repo_root: Path,
        *,
        artifact_root: Path | None = None,
        temp_root: Path | None = None,
    ) -> None:
        self.repo_root = repo_root.resolve()
        self.root = (artifact_root or self.repo_root / "data" / "artifacts").resolve()
        self.temp_root = (temp_root or self.repo_root / "runtime" / "tmp").resolve()
        # Artifact records cite paths relative to the repository; a session's
        # store (`catalog/session.py`) lives under `runtime/sessions/<id>/`.
        try:
            self.relative_root = self.root.relative_to(self.repo_root)
        except ValueError:
            self.relative_root = Path("data") / "artifacts"

    def load(self, ref: ActiveArtifactRef) -> LoadedArtifact:
        """Read one version back as the table a follow-up question continues.

        A version carries one of two records beside its `table.csv`: a recipe
        run writes `result.json`, a tool or operator writes `metadata.json`.
        Both name the producer and pin the table's bytes, and both are accepted
        here; which one it was decides only how the producer is reported. The
        hash check is the same either way, so a table whose bytes moved since
        they were cited is refused whoever wrote it.
        """

        version_dir = self.root / ref.artifact_id / f"v{ref.version:04d}"
        result_path = version_dir / "result.json"
        metadata_path = version_dir / "metadata.json"
        sql_metadata_path = version_dir / "sql_metadata.json"
        document_table_metadata_path = version_dir / "document_table_metadata.json"
        table_path = version_dir / "table.csv"
        if not table_path.is_file():
            raise ArtifactStoreError("missing_context", "Active artifact does not exist")
        if sql_metadata_path.is_file():
            sql_metadata = SqlTableArtifactMetadata.model_validate_json(
                sql_metadata_path.read_text(encoding="utf-8")
            )
            if (sql_metadata.artifact_id, sql_metadata.version) != (ref.artifact_id, ref.version):
                raise ArtifactStoreError(
                    "data_precondition_failed", "Artifact record names a different version"
                )
            if sql_metadata.table.sha256 != file_sha256(table_path):
                raise ArtifactStoreError("data_precondition_failed", "Artifact table hash failed")
            with table_path.open("r", encoding="utf-8-sig", newline="") as handle:
                reader = csv.DictReader(handle)
                rows = tuple(reader)
                columns = tuple(reader.fieldnames or ())
            return LoadedArtifact(
                ref=ref,
                producer=None,
                rows=rows,
                columns=columns,
                tool=sql_metadata.producer,
                parent=sql_metadata.parent,
                evidence=_read_evidence(version_dir, sql_metadata.evidence),
            )
        if document_table_metadata_path.is_file():
            document_metadata = DocumentTableArtifactMetadata.model_validate_json(
                document_table_metadata_path.read_text(encoding="utf-8")
            )
            if (document_metadata.artifact_id, document_metadata.version) != (
                ref.artifact_id,
                ref.version,
            ):
                raise ArtifactStoreError(
                    "data_precondition_failed", "Artifact record names a different version"
                )
            if document_metadata.table.sha256 != file_sha256(table_path):
                raise ArtifactStoreError("data_precondition_failed", "Artifact table hash failed")
            with table_path.open("r", encoding="utf-8-sig", newline="") as handle:
                reader = csv.DictReader(handle)
                rows = tuple(reader)
                columns = tuple(reader.fieldnames or ())
            return LoadedArtifact(
                ref=ref,
                producer=None,
                rows=rows,
                columns=columns,
                tool=document_metadata.producer,
                parent=document_metadata.parent,
                evidence=_read_evidence(version_dir, document_metadata.evidence),
            )
        if result_path.is_file():
            answer = AnswerResponse.model_validate_json(result_path.read_text(encoding="utf-8"))
            if answer.error_code in VERIFIED_LIMITATION_CODES:
                raise ArtifactStoreError(
                    "missing_context",
                    "Doğrulanmış sınırlama tablosu aktif girdi olarak kullanılamaz",
                )
            if answer.selected_script is None:
                raise ArtifactStoreError("data_precondition_failed", "Artifact producer is missing")
            table_refs = [artifact for artifact in answer.artifacts if artifact.kind == "table"]
            if len(table_refs) != 1 or table_refs[0].sha256 != file_sha256(table_path):
                raise ArtifactStoreError("data_precondition_failed", "Artifact table hash failed")
            producer: ScriptRef | None = answer.selected_script
            tool: str | None = None
            parent = table_refs[0].parent
            evidence_refs = [artifact for artifact in answer.artifacts if artifact.kind == "evidence"]
            if len(evidence_refs) > 1:
                raise ArtifactStoreError("data_precondition_failed", "Artifact evidence is missing")
            evidence = _read_evidence(version_dir, evidence_refs[0] if evidence_refs else None)
        elif metadata_path.is_file():
            metadata = TableArtifactMetadata.model_validate_json(
                metadata_path.read_text(encoding="utf-8")
            )
            if (metadata.artifact_id, metadata.version) != (ref.artifact_id, ref.version):
                raise ArtifactStoreError(
                    "data_precondition_failed", "Artifact record names a different version"
                )
            if metadata.table.sha256 != file_sha256(table_path):
                raise ArtifactStoreError("data_precondition_failed", "Artifact table hash failed")
            producer, tool = _table_producer(metadata)
            parent = metadata.parent
            evidence = _read_evidence(version_dir, metadata.evidence)
        else:
            raise ArtifactStoreError("missing_context", "Active artifact does not exist")
        with table_path.open("r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            rows = tuple(reader)
            columns = tuple(reader.fieldnames or ())
        return LoadedArtifact(
            ref=ref,
            producer=producer,
            rows=rows,
            columns=columns,
            tool=tool,
            parent=parent,
            evidence=evidence,
        )

    def publish_analysis(
        self,
        *,
        run_id: str,
        invocation: BaseModel,
        payload: AnalysisPayload,
        parent: ActiveArtifactRef | None = None,
        artifact_id: str | None = None,
        answer_status: ExecutionStatus | None = None,
    ) -> AnswerResponse:
        """Write one immutable version and the answer that cites it.

        `answer_status` separates two questions a bounded workflow answers
        differently: did the run complete (the answer's status), and how strong
        is its finding (the evidence grade, left untouched in `evidence.json`).
        Only the workflow finalizer passes it; every other caller publishes the
        script's own status, as before.
        """

        if not payload.table_rows:
            raise ArtifactStoreError("execution_failed", "Recipe produced no table rows")
        if parent is None:
            identity = artifact_id or f"artifact_{uuid.uuid4().hex}"
            artifact_dir = self.root / identity
            version = 1
        else:
            identity = parent.artifact_id
            artifact_dir = self.root / identity
            version = _next_version(artifact_dir, parent)
        target = artifact_dir / f"v{version:04d}"
        if target.exists():
            # Not reachable through a branch any more; what is left is a race
            # between two publishes, and that really is our fault.
            raise ArtifactStoreError("execution_failed", "Artifact version already exists")

        artifact_dir.mkdir(parents=True, exist_ok=True)
        self.temp_root.mkdir(parents=True, exist_ok=True)
        temp = Path(tempfile.mkdtemp(prefix=f"{identity}_v{version:04d}_", dir=self.temp_root))
        try:
            table_path = temp / "table.csv"
            evidence_path = temp / "evidence.json"
            invocation_path = temp / "invocation.json"
            result_path = temp / "result.json"
            fieldnames = list(payload.table_rows[0])
            with table_path.open("w", encoding="utf-8", newline="") as handle:
                writer = csv.DictWriter(handle, fieldnames=fieldnames, lineterminator="\n")
                writer.writeheader()
                writer.writerows(payload.table_rows)
            evidence_path.write_text(
                canonical_json(payload.evidence), encoding="utf-8", newline="\n"
            )
            invocation_path.write_text(
                canonical_json(invocation.model_dump(mode="json")),
                encoding="utf-8",
                newline="\n",
            )

            final_relative = self.relative_root / identity / f"v{version:04d}"
            table_ref = ArtifactRef(
                artifact_id=identity,
                version=version,
                kind="table",
                relative_path=(final_relative / "table.csv").as_posix(),
                media_type="text/csv",
                sha256=file_sha256(table_path),
                parent=parent,
            )
            evidence_ref = ArtifactRef(
                artifact_id=identity,
                version=version,
                kind="evidence",
                relative_path=(final_relative / "evidence.json").as_posix(),
                media_type="application/json",
                sha256=file_sha256(evidence_path),
                parent=parent,
            )
            answer = AnswerResponse(
                run_id=run_id,
                status=answer_status or payload.result.status,
                selected_script=payload.result.script_ref,
                answer_tr=payload.answer_tr,
                artifacts=[table_ref, evidence_ref],
                sources=payload.result.sources,
                warnings_tr=payload.result.warnings_tr,
                error_code=payload.result.error_code,
            )
            result_path.write_text(
                canonical_json(answer.model_dump(mode="json", exclude_none=True)),
                encoding="utf-8",
                newline="\n",
            )
            os.replace(temp, target)
            return answer
        except Exception:
            if temp.exists():
                shutil.rmtree(temp)
            raise


@dataclass(frozen=True)
class LoadedTable:
    """A published table read back, with its own description beside it."""

    metadata: TableArtifactMetadata
    rows: tuple[dict[str, str | float | None], ...]


def _csv_cell(value: object) -> str:
    """`None` is written as an empty field, never as `0` and never as "None"."""

    return "" if value is None else str(value)


def _read_cell(raw: str) -> str | float | None:
    """Empty means the observation was absent, which is what NULL meant here.

    The tables this store holds carry a period string and numbers, so an empty
    field is unambiguous. A table that legitimately stored an empty string would
    need a different encoding, and this refuses to guess one into existence.
    """

    if raw == "":
        return None
    try:
        return float(raw)
    except ValueError:
        return raw


def publish_table(
    store: "ArtifactStore",
    *,
    run_id: str,
    producer_kind: str,
    producer: str,
    table: SeriesTable | DerivedTable,
    evidence: dict[str, object] | None = None,
    parent: ActiveArtifactRef | None = None,
    artifact_id: str | None = None,
    created_at_utc: str | None = None,
) -> TableArtifactMetadata:
    """Write one table version and describe it, for a producer that is not a recipe.

    Versioning is the recipe path's, unchanged: same `artifact_id`, the next
    free version, `parent` set, and an existing version directory is a refusal
    rather than an overwrite. A tool that changes a table writes a new version,
    so nothing that already cited v1 can find different bytes there later.

    That existing rule is also what an operator pipeline needs, which is why
    nothing here changed to accommodate one: each step passes the previous
    version as `parent` and gets the next version under the same id. A pipeline
    is a chain of versions, not a new kind of artifact.
    """

    if not table.rows:
        raise ArtifactStoreError("execution_failed", "Tablo bos; yayimlanacak satir yok")
    if parent is None:
        identity = artifact_id or f"artifact_{uuid.uuid4().hex}"
        artifact_dir = store.root / identity
        version = 1
    else:
        identity = parent.artifact_id
        artifact_dir = store.root / identity
        version = _next_version(artifact_dir, parent)

    target = artifact_dir / f"v{version:04d}"
    if target.exists():
        raise ArtifactStoreError("execution_failed", "Artifact version already exists")

    artifact_dir.mkdir(parents=True, exist_ok=True)
    store.temp_root.mkdir(parents=True, exist_ok=True)
    temp = Path(tempfile.mkdtemp(prefix=f"{identity}_v{version:04d}_", dir=store.temp_root))
    try:
        derived = table if isinstance(table, DerivedTable) else None
        stored_columns = derived.source_columns if derived else table.columns
        fieldnames = (
            list(derived.column_names)
            if derived
            else [table.period_column, *(column.name for column in table.columns)]
        )
        table_path = temp / "table.csv"
        with table_path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.writer(handle, lineterminator="\n")
            writer.writerow(fieldnames)
            for row in table.rows:
                writer.writerow([_csv_cell(row.get(name)) for name in fieldnames])

        final_relative = store.relative_root / identity / f"v{version:04d}"
        table_ref = ArtifactRef(
            artifact_id=identity,
            version=version,
            kind="table",
            relative_path=(final_relative / "table.csv").as_posix(),
            media_type="text/csv",
            sha256=file_sha256(table_path),
            parent=parent,
        )

        evidence_ref: ArtifactRef | None = None
        if evidence is not None:
            evidence_path = temp / "evidence.json"
            evidence_path.write_text(canonical_json(evidence), encoding="utf-8", newline="\n")
            evidence_ref = ArtifactRef(
                artifact_id=identity,
                version=version,
                kind="evidence",
                relative_path=(final_relative / "evidence.json").as_posix(),
                media_type="application/json",
                sha256=file_sha256(evidence_path),
                parent=parent,
            )

        metadata = TableArtifactMetadata(
            artifact_id=identity,
            version=version,
            created_at_utc=created_at_utc
            or datetime.now(timezone.utc).isoformat(timespec="seconds"),
            producer_kind=producer_kind,
            producer=producer,
            run_id=run_id,
            table=table_ref,
            evidence=evidence_ref,
            parent=parent,
            row_count=len(table.rows),
            period_column=table.period_column,
            start_period=table.periods[0] if table.periods else None,
            end_period=table.periods[-1] if table.periods else None,
            columns=stored_columns,
            derived_columns=derived.derived_columns if derived else (),
            lineage=derived.lineage if derived else (),
            series_ids=table.series_ids,
            snapshot_ids=table.snapshot_ids,
            preview=tuple(dict(row) for row in table.rows[:PREVIEW_ROWS]),
        )
        (temp / "metadata.json").write_text(
            canonical_json(metadata.model_dump(mode="json", exclude_none=True)),
            encoding="utf-8",
            newline="\n",
        )
        os.replace(temp, target)
        return metadata
    except Exception:
        if temp.exists():
            shutil.rmtree(temp)
        raise


def publish_sql_table(
    store: "ArtifactStore",
    *,
    run_id: str,
    columns: tuple[str, ...],
    rows: tuple[dict[str, object], ...],
    query: str,
    input_refs: tuple[str, ...],
    parent: ActiveArtifactRef | None = None,
    artifact_id: str | None = None,
    created_at_utc: str | None = None,
    inherited_evidence: dict[str, object] | None = None,
) -> SqlTableArtifactMetadata:
    """Write one `sql`-tool table version, exactly as it was returned.

    Versioning is the same rule every other table publisher in this module
    follows: same `artifact_id`, the next free version, `parent` set, and an
    existing version directory is a refusal rather than an overwrite.
    """

    if not rows:
        raise ArtifactStoreError("execution_failed", "Sorgu sonucu bos; yayimlanacak satir yok")
    if parent is None:
        identity = artifact_id or f"artifact_{uuid.uuid4().hex}"
        artifact_dir = store.root / identity
        version = 1
    else:
        identity = parent.artifact_id
        artifact_dir = store.root / identity
        version = _next_version(artifact_dir, parent)

    target = artifact_dir / f"v{version:04d}"
    if target.exists():
        raise ArtifactStoreError("execution_failed", "Artifact version already exists")

    artifact_dir.mkdir(parents=True, exist_ok=True)
    store.temp_root.mkdir(parents=True, exist_ok=True)
    temp = Path(tempfile.mkdtemp(prefix=f"{identity}_v{version:04d}_", dir=store.temp_root))
    try:
        table_path = temp / "table.csv"
        with table_path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.writer(handle, lineterminator="\n")
            writer.writerow(columns)
            for row in rows:
                writer.writerow([_csv_cell(row.get(name)) for name in columns])

        final_relative = store.relative_root / identity / f"v{version:04d}"
        table_ref = ArtifactRef(
            artifact_id=identity,
            version=version,
            kind="table",
            relative_path=(final_relative / "table.csv").as_posix(),
            media_type="text/csv",
            sha256=file_sha256(table_path),
            parent=parent,
        )

        evidence_ref: ArtifactRef | None = None
        if inherited_evidence is not None:
            evidence_path = temp / "evidence.json"
            evidence_path.write_text(
                canonical_json(inherited_evidence), encoding="utf-8", newline="\n"
            )
            evidence_ref = ArtifactRef(
                artifact_id=identity,
                version=version,
                kind="evidence",
                relative_path=(final_relative / "evidence.json").as_posix(),
                media_type="application/json",
                sha256=file_sha256(evidence_path),
                parent=parent,
            )

        metadata = SqlTableArtifactMetadata(
            artifact_id=identity,
            version=version,
            created_at_utc=created_at_utc
            or datetime.now(timezone.utc).isoformat(timespec="seconds"),
            run_id=run_id,
            table=table_ref,
            evidence=evidence_ref,
            parent=parent,
            row_count=len(rows),
            columns=columns,
            input_refs=input_refs,
            query=query,
            preview=tuple(dict(row) for row in rows[:PREVIEW_ROWS]),
        )
        (temp / "sql_metadata.json").write_text(
            canonical_json(metadata.model_dump(mode="json", exclude_none=True)),
            encoding="utf-8",
            newline="\n",
        )
        os.replace(temp, target)
        return metadata
    except Exception:
        if temp.exists():
            shutil.rmtree(temp)
        raise


def publish_document_table(
    store: "ArtifactStore",
    *,
    run_id: str,
    columns: tuple[str, ...],
    rows: tuple[dict[str, object], ...],
    source_document: ArtifactRef,
    extraction_method: str,
    evidence: dict[str, object],
    artifact_id: str | None = None,
    created_at_utc: str | None = None,
) -> DocumentTableArtifactMetadata:
    """Publish a document-derived table without inventing series semantics."""

    if not rows:
        raise ArtifactStoreError("extraction_empty", "Çıkarımdan yayımlanacak satır yok")
    identity = artifact_id or f"artifact_{uuid.uuid4().hex}"
    artifact_dir = store.root / identity
    version = 1
    target = artifact_dir / "v0001"
    if target.exists():
        raise ArtifactStoreError("execution_failed", "Artifact version already exists")
    artifact_dir.mkdir(parents=True, exist_ok=True)
    store.temp_root.mkdir(parents=True, exist_ok=True)
    temp = Path(tempfile.mkdtemp(prefix=f"{identity}_v0001_", dir=store.temp_root))
    try:
        table_path = temp / "table.csv"
        evidence_path = temp / "evidence.json"
        metadata_path = temp / "document_table_metadata.json"
        with table_path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.writer(handle, lineterminator="\n")
            writer.writerow(columns)
            for row in rows:
                writer.writerow([_csv_cell(row.get(column)) for column in columns])

        final_relative = store.relative_root / identity / "v0001"
        table_ref = ArtifactRef(
            artifact_id=identity,
            version=version,
            kind="table",
            relative_path=(final_relative / "table.csv").as_posix(),
            media_type="text/csv",
            sha256=file_sha256(table_path),
        )
        evidence_path.write_text(canonical_json(evidence), encoding="utf-8", newline="\n")
        evidence_ref = ArtifactRef(
            artifact_id=identity,
            version=version,
            kind="evidence",
            relative_path=(final_relative / "evidence.json").as_posix(),
            media_type="application/json",
            sha256=file_sha256(evidence_path),
        )
        metadata = DocumentTableArtifactMetadata(
            artifact_id=identity,
            version=version,
            created_at_utc=created_at_utc
            or datetime.now(timezone.utc).isoformat(timespec="seconds"),
            run_id=run_id,
            table=table_ref,
            evidence=evidence_ref,
            row_count=len(rows),
            columns=columns,
            source_document=source_document,
            extraction_method=extraction_method,
            preview=tuple(dict(row) for row in rows[:PREVIEW_ROWS]),
        )
        metadata_path.write_text(
            canonical_json(metadata.model_dump(mode="json", exclude_none=True)),
            encoding="utf-8",
            newline="\n",
        )
        os.replace(temp, target)
        return metadata
    except Exception:
        if temp.exists():
            shutil.rmtree(temp)
        raise


def publish_presentation_artifact(
    store: "ArtifactStore",
    *,
    run_id: str,
    input_table: ActiveArtifactRef,
    title_tr: str,
    columns: tuple[str, ...],
    kind: str,
    media_type: str,
    filename: str,
    content: bytes,
) -> ArtifactRef:
    """Publish a safe, standalone visual result linked to one table version."""

    if kind not in {"chart", "report"}:
        raise ValueError("presentation kind must be chart or report")
    identity = f"artifact_{uuid.uuid4().hex}"
    target = store.root / identity / "v0001"
    target.parent.mkdir(parents=True, exist_ok=True)
    store.temp_root.mkdir(parents=True, exist_ok=True)
    temp = Path(tempfile.mkdtemp(prefix=f"{identity}_v0001_", dir=store.temp_root))
    try:
        content_path = temp / filename
        content_path.write_bytes(content)
        final_relative = store.relative_root / identity / "v0001"
        artifact = ArtifactRef(
            artifact_id=identity,
            version=1,
            kind=kind,
            relative_path=(final_relative / filename).as_posix(),
            media_type=media_type,
            sha256=file_sha256(content_path),
            parent=input_table,
        )
        metadata = PresentationArtifactMetadata(
            artifact=artifact,
            run_id=run_id,
            input_table=input_table,
            title_tr=title_tr,
            columns=columns,
        )
        (temp / "metadata.json").write_text(
            canonical_json(metadata.model_dump(mode="json")), encoding="utf-8", newline="\n"
        )
        os.replace(temp, target)
        return artifact
    except Exception:
        if temp.exists():
            shutil.rmtree(temp)
        raise


def load_table(store: "ArtifactStore", ref: ActiveArtifactRef) -> LoadedTable:
    """Read a published table back, refusing bytes that moved since they were cited."""

    version_dir = store.root / ref.artifact_id / f"v{ref.version:04d}"
    metadata_path = version_dir / "metadata.json"
    table_path = version_dir / "table.csv"
    if not metadata_path.is_file() or not table_path.is_file():
        raise ArtifactStoreError("missing_context", "Published table does not exist")
    metadata = TableArtifactMetadata.model_validate_json(
        metadata_path.read_text(encoding="utf-8")
    )
    if metadata.table.sha256 != file_sha256(table_path):
        raise ArtifactStoreError("data_precondition_failed", "Artifact table hash failed")
    with table_path.open("r", encoding="utf-8-sig", newline="") as handle:
        rows = tuple(
            {key: _read_cell(value) for key, value in row.items()}
            for row in csv.DictReader(handle)
        )
    return LoadedTable(metadata=metadata, rows=rows)
