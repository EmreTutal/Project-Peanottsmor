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
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from ..contracts import ActiveArtifactRef
from ..evidence import ArtifactStore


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

    @property
    def passed_check_count(self) -> int:
        return sum(1 for check in self.checks if check.status == "passed")


class TraceUnavailable(RuntimeError):
    """The run's published record could not be read."""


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
        sources=tuple(str(source) for source in result.get("sources", [])),
        checks=checks,
        grade=(
            str(evidence["grade"]) if isinstance(evidence.get("grade"), str) else None
        ),
        renderer_version=(
            str(evidence["renderer_version"])
            if isinstance(evidence.get("renderer_version"), str)
            else None
        ),
    )
