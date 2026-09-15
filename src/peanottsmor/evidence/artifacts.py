"""Small atomic artifact store for the verified continuation runtime."""

from __future__ import annotations

import csv
import os
import shutil
import tempfile
import uuid
from dataclasses import dataclass
from pathlib import Path
from pydantic import BaseModel

from ..contracts import (
    ActiveArtifactRef,
    AnswerResponse,
    ArtifactRef,
    RecipePayload,
    ScriptRef,
)
from ..scripts.registry import canonical_json
from ..validation.dataset import file_sha256


class ArtifactStoreError(RuntimeError):
    def __init__(self, error_code: str, message: str) -> None:
        super().__init__(message)
        self.error_code = error_code


@dataclass(frozen=True)
class LoadedArtifact:
    ref: ActiveArtifactRef
    producer: ScriptRef
    rows: tuple[dict[str, str], ...]
    columns: tuple[str, ...]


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

    def load(self, ref: ActiveArtifactRef) -> LoadedArtifact:
        version_dir = self.root / ref.artifact_id / f"v{ref.version:04d}"
        result_path = version_dir / "result.json"
        table_path = version_dir / "table.csv"
        if not result_path.is_file() or not table_path.is_file():
            raise ArtifactStoreError("missing_context", "Active artifact does not exist")
        answer = AnswerResponse.model_validate_json(result_path.read_text(encoding="utf-8"))
        if answer.selected_script is None:
            raise ArtifactStoreError("data_precondition_failed", "Artifact producer is missing")
        table_refs = [artifact for artifact in answer.artifacts if artifact.kind == "table"]
        if len(table_refs) != 1 or table_refs[0].sha256 != file_sha256(table_path):
            raise ArtifactStoreError("data_precondition_failed", "Artifact table hash failed")
        with table_path.open("r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            rows = tuple(reader)
            columns = tuple(reader.fieldnames or ())
        return LoadedArtifact(
            ref=ref,
            producer=answer.selected_script,
            rows=rows,
            columns=columns,
        )

    def publish(
        self,
        *,
        run_id: str,
        selection: BaseModel,
        payload: RecipePayload,
        parent: ActiveArtifactRef | None = None,
        artifact_id: str | None = None,
    ) -> AnswerResponse:
        if not payload.table_rows:
            raise ArtifactStoreError("execution_failed", "Recipe produced no table rows")
        if parent is None:
            identity = artifact_id or f"artifact_{uuid.uuid4().hex}"
            version = 1
        else:
            identity = parent.artifact_id
            version = parent.version + 1
        artifact_dir = self.root / identity
        target = artifact_dir / f"v{version:04d}"
        if target.exists():
            raise ArtifactStoreError("execution_failed", "Artifact version already exists")

        artifact_dir.mkdir(parents=True, exist_ok=True)
        self.temp_root.mkdir(parents=True, exist_ok=True)
        temp = Path(tempfile.mkdtemp(prefix=f"{identity}_v{version:04d}_", dir=self.temp_root))
        try:
            table_path = temp / "table.csv"
            evidence_path = temp / "evidence.json"
            selection_path = temp / "selection.json"
            result_path = temp / "result.json"
            fieldnames = list(payload.table_rows[0])
            with table_path.open("w", encoding="utf-8", newline="") as handle:
                writer = csv.DictWriter(handle, fieldnames=fieldnames, lineterminator="\n")
                writer.writeheader()
                writer.writerows(payload.table_rows)
            evidence_path.write_text(
                canonical_json(payload.evidence), encoding="utf-8", newline="\n"
            )
            selection_path.write_text(
                canonical_json(selection.model_dump(mode="json")),
                encoding="utf-8",
                newline="\n",
            )

            final_relative = Path("data") / "artifacts" / identity / f"v{version:04d}"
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
                status=payload.result.status,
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
