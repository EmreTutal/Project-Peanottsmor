"""Evidence ledger: binds every finding to data, transform and method."""
"""Evidence and immutable result artifacts."""

from .artifacts import ArtifactStore, ArtifactStoreError, LoadedArtifact
from .projection import (
    ArtifactProjection, ColumnProjection, MonthCoverage, build_projection,
    project_artifact,
)
from .claims import (
    UnsafeSynthesis, add_required_caveats, enforce_grade_language,
    render_verified_payload,
)

__all__ = [
    "ArtifactProjection",
    "ArtifactStore",
    "ArtifactStoreError",
    "ColumnProjection",
    "LoadedArtifact",
    "MonthCoverage",
    "UnsafeSynthesis",
    "build_projection",
    "add_required_caveats",
    "enforce_grade_language",
    "project_artifact",
    "render_verified_payload",
]
