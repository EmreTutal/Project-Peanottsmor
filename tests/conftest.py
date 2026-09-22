"""Shared pytest lifecycle fixtures.

Domain-specific builders remain in ``tests.support``; this module only owns
resources whose setup and cleanup should be identical across test areas.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from peanottsmor.evidence import ArtifactStore


REPO_ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def repo_root() -> Path:
    """Return the repository root used by catalog-backed tests."""

    return REPO_ROOT


@pytest.fixture
def artifact_store(tmp_path: Path, repo_root: Path) -> ArtifactStore:
    """Create an isolated artifact store backed by pytest's temp directory."""

    return ArtifactStore(
        repo_root,
        artifact_root=tmp_path / "artifacts",
        temp_root=tmp_path / "tmp",
    )
