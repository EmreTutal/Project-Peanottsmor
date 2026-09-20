"""Minimal execution context shared by the agent's analytics tools."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from ..contracts import ActiveArtifactRef, ScriptRef


@dataclass(frozen=True)
class AnalysisContext:
    """Immutable input supplied to one analytics tool implementation."""

    repo_root: Path
    active_artifact: ActiveArtifactRef | None = None
    active_rows: tuple[dict[str, str], ...] | None = None
    active_producer: ScriptRef | None = None
    active_evidence: dict[str, object] | None = None


class AnalysisError(RuntimeError):
    """A typed refusal raised by an analytics implementation."""

    def __init__(self, error_code: str, message: str) -> None:
        super().__init__(message)
        self.error_code = error_code
