"""Read back what a finished run recorded about itself.

The UI has to show how an answer was produced, and the one thing that must not
happen is the screen telling a different story from the record. So nothing here
recomputes: every field is read from a file the run already wrote — the
published `result.json` and `evidence.json`, and the run's own checkpoint.

That makes "what the user sees equals what was recorded" true by construction
rather than by two implementations happening to agree. A test asserts it anyway,
because construction arguments have a way of drifting.

The checkpoint read is optional and lazily imported. LangGraph ships in the
`orchestration` extra, and a trace should degrade to the artifact record rather
than fail when the phase history cannot be opened.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from ..contracts import ActiveArtifactRef
from ..evidence import ArtifactStore
from ..lakehouse.medallion import MedallionLineage, medallion_lineage
from ..web.fetch import redact_url_for_storage

_PUBLIC_TOOL_NAMES = frozenset(
    {
        "lakehouse",
        "web_search",
        "web_url",
        "anomaly",
        "causality",
        "change_detection",
    }
)


class CheckSummary(BaseModel):
    """One verification check, as the record states it."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    verifier_id: str = Field(min_length=1)
    status: str = Field(min_length=1)
    expected_rule: str = ""


class RunTrace(BaseModel):
    """Everything the UI may show about how one answer came to exist.

    Read-only and derived entirely from the run's own files. A field that is
    absent from the record is absent here too rather than being filled in.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    run_id: str = Field(min_length=1)
    script_id: str | None = None
    script_version: str | None = None
    step_id: str | None = None
    context_package_id: str | None = None
    phases: tuple[str, ...] = ()

    artifact_id: str = Field(min_length=1)
    artifact_version: int = Field(ge=1)
    parent_version: int | None = None

    dataset_sha256: str | None = None
    sources: tuple[str, ...] = ()
    checks: tuple[CheckSummary, ...] = ()
    grade: str | None = None
    renderer_version: str | None = None
    last_tool_name: str | None = None
    search_backend_id: str | None = None
    document_sha256: str | None = None
    parser_version: str | None = None
    extractor_version: str | None = None
    elapsed_ms: int | None = None
    fetched_at: str | None = None
    extraction_method: str | None = None
    ocr_model: str | None = None
    #: Bronze → Silver → Gold for each cited snapshot that came through the
    #: medallion pipeline, quoted from its manifests (`lakehouse/medallion.py`).
    medallion: tuple[MedallionLineage, ...] = ()
    #: Set when this version is a step of a bounded workflow (Faz 2): the
    #: workflow id, this step's position, and the verified versions before it,
    #: exactly as the step recorded them in its evidence before verification.
    workflow_id: str | None = None
    workflow_step: str | None = None
    workflow_steps: tuple[str, ...] = ()
    step_lifecycle: str | None = None
    step_lifecycle_events: tuple[str, ...] = ()
    catalog_resolutions: tuple[dict[str, object], ...] = ()
    schema_capabilities: tuple[dict[str, object], ...] = ()
    join_capabilities: tuple[dict[str, object], ...] = ()

    @property
    def passed_check_count(self) -> int:
        return sum(1 for check in self.checks if check.status == "passed")


class TraceUnavailable(RuntimeError):
    """The run's published record could not be read."""


def redact_recorded_url(url: str) -> str:
    """Redact signed query values and userinfo before a URL is shown or logged."""

    return redact_url_for_storage(url)


def _optional_str(value: object) -> str | None:
    if isinstance(value, str) and value.strip():
        return value
    return None


def _optional_tool_name(value: object) -> str | None:
    name = _optional_str(value)
    if name in _PUBLIC_TOOL_NAMES:
        return name
    return None


def _optional_int(value: object) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.isdigit():
        return int(value)
    return None


def _script_ref_version(value: object) -> str | None:
    if isinstance(value, str) and value.strip():
        return value.strip()
    if isinstance(value, Mapping):
        script_id = _optional_str(value.get("script_id"))
        version = _optional_str(value.get("version"))
        if script_id and version:
            return f"{script_id}@{version}"
        return script_id or version
    return None


def _version_dir(store: ArtifactStore, ref: ActiveArtifactRef) -> Path:
    return store.root / ref.artifact_id / f"v{ref.version:04d}"


def _read_json(path: Path) -> dict[str, object]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise TraceUnavailable(f"Koşu kaydı okunamadı: {path.name}") from exc


def read_phase_trace(database_path: Path, run_id: str) -> tuple[str, ...]:
    """Return the phases this run passed through, oldest first.

    An unreadable or absent checkpoint yields an empty trace: the answer is
    still fully described by its artifact, and a missing phase history is not a
    reason to refuse to show it.
    """

    if not database_path.is_file():
        return ()
    try:
        from langgraph.checkpoint.sqlite import SqliteSaver

        with SqliteSaver.from_conn_string(str(database_path)) as saver:
            tuples = list(saver.list({"configurable": {"thread_id": run_id}}))
    except Exception:
        return ()

    phases: list[str] = []
    for item in reversed(tuples):
        phase = item.checkpoint.get("channel_values", {}).get("phase")
        # The checkpoint taken before any input carries no phase, and a node
        # that changed nothing else repeats the previous one.
        if isinstance(phase, str) and (not phases or phases[-1] != phase):
            phases.append(phase)
    return tuple(phases)


def read_checkpoint_pointers(database_path: Path, run_id: str) -> dict[str, str | None]:
    """Read the identifiers the checkpoint holds for this run."""

    if not database_path.is_file():
        return {}
    try:
        from langgraph.checkpoint.sqlite import SqliteSaver

        with SqliteSaver.from_conn_string(str(database_path)) as saver:
            snapshot = saver.get({"configurable": {"thread_id": run_id}})
    except Exception:
        return {}
    values = (snapshot or {}).get("channel_values", {})
    return {
        "context_package_id": values.get("context_package_id"),
        "step_id": values.get("step_id"),
        "last_tool_name": values.get("last_tool_name"),
        "candidate_set_id": values.get("candidate_set_id"),
    }


def build_run_trace(
    *,
    artifact_store: ArtifactStore,
    artifact: ActiveArtifactRef,
    database_path: Path,
) -> RunTrace:
    """Assemble the trace for one published artifact version.

    Every value comes from the record. `result.json` supplies what was answered
    and from which sources, `evidence.json` the verification that authorised it,
    and the checkpoint the route the run took.
    """

    version_dir = _version_dir(artifact_store, artifact)
    result = _read_json(version_dir / "result.json")
    evidence = _read_json(version_dir / "evidence.json")

    run_id = str(result.get("run_id", ""))
    if not run_id:
        raise TraceUnavailable("Koşu kaydında run_id yok")

    script = result.get("selected_script") or {}
    table_ref = next(
        (
            ref
            for ref in result.get("artifacts", [])
            if isinstance(ref, dict) and ref.get("kind") == "table"
        ),
        None,
    )
    if table_ref is None:
        raise TraceUnavailable("Koşu kaydında tablo referansı yok")
    parent = table_ref.get("parent") or None

    verification = evidence.get("verification") or {}
    checks = tuple(
        CheckSummary(
            verifier_id=str(check.get("verifier_id", "")),
            status=str(check.get("status", "")),
            expected_rule=str(check.get("expected_rule", "")),
        )
        for check in verification.get("checks", [])
        if isinstance(check, dict) and check.get("verifier_id")
    )
    pointers = read_checkpoint_pointers(database_path, run_id)
    document_sha256 = _optional_str(evidence.get("document_sha256")) or _optional_str(
        evidence.get("image_sha256")
    )
    elapsed = _optional_int(evidence.get("elapsed_ms"))
    if elapsed is None:
        elapsed = _optional_int(result.get("elapsed_ms"))

    return RunTrace(
        run_id=run_id,
        script_id=script.get("script_id"),
        script_version=script.get("version"),
        step_id=pointers.get("step_id"),
        context_package_id=pointers.get("context_package_id"),
        phases=read_phase_trace(database_path, run_id),
        artifact_id=str(table_ref["artifact_id"]),
        artifact_version=int(table_ref["version"]),
        parent_version=int(parent["version"]) if parent else None,
        dataset_sha256=(
            str(evidence["dataset_sha256"])
            if isinstance(evidence.get("dataset_sha256"), str)
            else None
        ),
        sources=tuple(
            redact_recorded_url(str(source)) for source in result.get("sources", [])
        ),
        checks=checks,
        grade=(
            str(evidence["grade"]) if isinstance(evidence.get("grade"), str) else None
        ),
        renderer_version=(
            str(evidence["renderer_version"])
            if isinstance(evidence.get("renderer_version"), str)
            else None
        ),
        last_tool_name=_optional_tool_name(pointers.get("last_tool_name"))
        or _optional_tool_name(evidence.get("producer"))
        or _optional_tool_name(result.get("tool_name")),
        search_backend_id=_optional_str(evidence.get("backend_id"))
        or _optional_str(evidence.get("search_backend_id")),
        document_sha256=document_sha256,
        parser_version=_script_ref_version(evidence.get("parser_ref"))
        or _script_ref_version(evidence.get("parser_version")),
        extractor_version=_script_ref_version(evidence.get("extractor_ref"))
        or _script_ref_version(evidence.get("extractor_version")),
        elapsed_ms=elapsed,
        fetched_at=_optional_str(evidence.get("fetched_at")),
        extraction_method=_optional_str(evidence.get("extraction_method")),
        ocr_model=_optional_str(evidence.get("ocr_model_id"))
        or _optional_str(evidence.get("ocr_model")),
        medallion=medallion_lineage(
            artifact_store.repo_root, evidence.get("snapshot_ids")
        ),
        step_lifecycle=_optional_str(evidence.get("lifecycle_state")),
        step_lifecycle_events=tuple(
            str(item) for item in (evidence.get("lifecycle_events") or ())
        ),
        catalog_resolutions=tuple(evidence.get("catalog_resolutions") or ()),
        schema_capabilities=tuple(evidence.get("schema_capabilities") or ()),
        join_capabilities=tuple(evidence.get("join_capabilities") or ()),
        **_workflow_fields(evidence.get("workflow"), int(table_ref["version"])),
    )


def _workflow_fields(record: object, version: int) -> dict[str, object]:
    """The workflow record as display fields, quoted, or nothing at all."""

    if not isinstance(record, Mapping):
        return {}
    previous = record.get("previous_steps")
    steps = [
        f"{item.get('step_id')} → v{item.get('version')}"
        for item in (previous if isinstance(previous, list) else [])
        if isinstance(item, Mapping)
    ]
    steps.append(f"{record.get('step_id')} → v{version}")
    return {
        "workflow_id": _optional_str(record.get("workflow")),
        "workflow_step": (
            f"{record.get('step_index')}/{record.get('step_count')}"
            if record.get("step_index") and record.get("step_count")
            else None
        ),
        "workflow_steps": tuple(steps),
    }
