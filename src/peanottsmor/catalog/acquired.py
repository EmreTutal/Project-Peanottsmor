"""Resolve the atomically published acquired-catalog bundle."""

from __future__ import annotations

import json
import re
from pathlib import Path

from ..validation.dataset import file_sha256
from .loader import CatalogError

ACQUIRED_ROOT_RELATIVE = Path("data") / "catalog" / "acquired"
ACQUIRED_POINTER_RELATIVE = ACQUIRED_ROOT_RELATIVE / "current.json"

SERIES_REGISTRY_NAME = "series_registry_acquired_v1.csv"
DATASETS_NAME = "datasets_acquired.csv"
BINDINGS_NAME = "series_bindings_acquired.csv"
ALIASES_NAME = "series_aliases_acquired.csv"
MANIFEST_NAME = "manifest.json"

_NAMES = (SERIES_REGISTRY_NAME, DATASETS_NAME, BINDINGS_NAME, ALIASES_NAME)
_REVISION = re.compile(r"^[0-9a-f]{64}$")


def active_acquired_paths(
    repo_root: Path, root_relative: Path = ACQUIRED_ROOT_RELATIVE
) -> dict[str, Path]:
    """Return one complete acquired bundle, or fail before exposing any of it.

    `root_relative` names which bundle root: the core acquired catalog by
    default, or a session's temporary catalog (`catalog/session.py`).
    """

    pointer_path = repo_root / root_relative / "current.json"
    if not pointer_path.is_file():
        return {}
    try:
        pointer = json.loads(pointer_path.read_text(encoding="utf-8"))
        revision = str(pointer["revision"])
        manifest_sha256 = str(pointer["manifest_sha256"])
    except (OSError, UnicodeError, json.JSONDecodeError, KeyError, TypeError) as exc:
        raise CatalogError("Acquired katalog işaretçisi okunamadı") from exc
    if not _REVISION.fullmatch(revision):
        raise CatalogError("Acquired katalog revizyonu geçersiz")

    bundle = repo_root / root_relative / revision
    manifest_path = bundle / MANIFEST_NAME
    if not manifest_path.is_file() or file_sha256(manifest_path) != manifest_sha256:
        raise CatalogError("Acquired katalog manifesti eksik veya değiştirilmiş")
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        files = manifest["files"]
    except (OSError, UnicodeError, json.JSONDecodeError, KeyError, TypeError) as exc:
        raise CatalogError("Acquired katalog manifesti okunamadı") from exc

    resolved: dict[str, Path] = {}
    for name in _NAMES:
        path = bundle / name
        expected = str(files.get(name, ""))
        if len(expected) != 64 or not path.is_file() or file_sha256(path) != expected:
            raise CatalogError(f"Acquired katalog dosyası eksik veya bozuk: {name}")
        resolved[name] = path
    return resolved


def session_acquired_paths(repo_root: Path) -> dict[str, Path]:
    """The active session's bundle for `repo_root`, or nothing."""

    from .session import active_session

    scope = active_session(repo_root)
    if scope is None:
        return {}
    return active_acquired_paths(repo_root, scope.catalog_relative)


def session_layer_key(repo_root: Path) -> tuple[str, str] | None:
    """What identifies the session layer a cached catalog load included.

    The loaders cache per repository root; a session layer adds rows, so its
    root and current revision are part of the cache key. Reading the small
    pointer file per call is what keeps a newly admitted session series
    visible without a process restart.
    """

    from .session import active_session

    scope = active_session(repo_root)
    if scope is None:
        return None
    pointer = repo_root / scope.catalog_relative / "current.json"
    try:
        revision = str(json.loads(pointer.read_text(encoding="utf-8"))["revision"])
    except (OSError, UnicodeError, json.JSONDecodeError, KeyError, TypeError):
        revision = ""
    return scope.relative.as_posix(), revision
