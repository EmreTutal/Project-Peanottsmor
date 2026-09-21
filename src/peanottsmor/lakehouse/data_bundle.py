"""Share the locally generated lakehouse data without committing it.

`.gitignore` keeps everything a backfill produces under `data/` out of Git:
tens of thousands of Silver files would make the repository slow for
everyone, and they are regenerated rather than authored. The price is that a
fresh clone sees only the small tracked sample, so the agent works fully only
on the machine that ran the backfills. Re-running them elsewhere takes hours
and hundreds of requests to BDDK and EVDS.

A data bundle closes that gap. `pack_bundle` zips every Git-ignored file
under `data/` and writes a manifest with each file's size and SHA-256;
`unpack_bundle` verifies the archive, refuses any path outside `data/` and any
existing file whose content differs, and checks every file it writes. The
bundle travels as a GitHub release asset of this (private) repository.

Raw Bronze responses are only needed to rebuild Silver, not to run the agent,
so they go into a separate, optional archive.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import zipfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

BUNDLE_ROOT = Path("runtime") / "data_bundle"
CORE = "core"
RAW = "raw"
_RAW_PREFIX = "data/raw/"
#: Fixed zip timestamp: the archive's bytes depend on the files, not the clock.
_ZIP_EPOCH = (1980, 1, 1, 0, 0, 0)
_CHUNK = 1 << 20


class DataBundleError(RuntimeError):
    """A bundle that cannot be built, trusted or applied as asked."""


@dataclass(frozen=True)
class BundleFile:
    path: str
    size: int
    sha256: str
    archive: str


def archive_name(tag: str, archive: str) -> str:
    suffix = "" if archive == CORE else f"-{archive}"
    return f"peanottsmor-{tag}{suffix}.zip"


def manifest_name(tag: str) -> str:
    return f"peanottsmor-{tag}.manifest.json"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(_CHUNK), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _git(repo_root: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", *args], cwd=repo_root, capture_output=True, check=True
    )
    return result.stdout.decode("utf-8")


def ignored_data_files(repo_root: Path) -> list[str]:
    """Every Git-ignored file under `data/`, as sorted repo-relative paths."""

    listing = _git(
        repo_root, "ls-files", "-z", "--others", "--ignored", "--exclude-standard", "--", "data"
    )
    return sorted(path for path in listing.split("\0") if path)


def _safe_relative(path: str) -> PurePosixPath:
    """A bundle path must stay inside `data/`: no absolute path, no `..`."""

    candidate = PurePosixPath(path)
    if (
        candidate.is_absolute()
        or ".." in candidate.parts
        or "\\" in path
        or not candidate.parts
        or candidate.parts[0] != "data"
        or len(candidate.parts) < 2
    ):
        raise DataBundleError(f"bundle path outside data/: {path!r}")
    return candidate


def pack_bundle(
    repo_root: Path,
    files: list[str],
    *,
    tag: str,
    out_dir: Path,
    include_raw: bool = False,
    commit: str | None = None,
) -> Path:
    """Write the core (and optionally raw) archive plus the manifest; return
    the manifest path."""

    out_dir.mkdir(parents=True, exist_ok=True)
    groups: dict[str, list[str]] = {CORE: [], RAW: []}
    for path in files:
        _safe_relative(path)
        groups[RAW if path.startswith(_RAW_PREFIX) else CORE].append(path)
    if not include_raw:
        groups[RAW] = []
    if not groups[CORE]:
        raise DataBundleError("no generated data to bundle under data/")

    entries: list[BundleFile] = []
    archives: dict[str, dict[str, object]] = {}
    for archive, paths in groups.items():
        if not paths:
            continue
        archive_path = out_dir / archive_name(tag, archive)
        with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_DEFLATED) as bundle:
            for path in sorted(paths):
                data = (repo_root / path).read_bytes()
                info = zipfile.ZipInfo(path, date_time=_ZIP_EPOCH)
                info.compress_type = zipfile.ZIP_DEFLATED
                bundle.writestr(info, data)
                entries.append(
                    BundleFile(path, len(data), hashlib.sha256(data).hexdigest(), archive)
                )
        archives[archive] = {
            "name": archive_path.name,
            "sha256": sha256_file(archive_path),
            "file_count": len(paths),
        }

    manifest = {
        "record_kind": "data_bundle",
        "schema_version": "1.0",
        "tag": tag,
        "commit": commit,
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "archives": archives,
        "files": [entry.__dict__ for entry in sorted(entries, key=lambda e: e.path)],
    }
    manifest_path = out_dir / manifest_name(tag)
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return manifest_path


@dataclass(frozen=True)
class UnpackReport:
    written: int
    unchanged: int


def _load_manifest(manifest_path: Path) -> dict[str, object]:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("record_kind") != "data_bundle":
        raise DataBundleError(f"not a data bundle manifest: {manifest_path}")
    return manifest


def unpack_bundle(
    repo_root: Path,
    manifest_path: Path,
    *,
    include_raw: bool = False,
    force: bool = False,
) -> UnpackReport:
    """Verify and extract the bundle next to `manifest_path` into `repo_root`.

    Nothing is written unless every archive's checksum matches and no
    existing file would be silently replaced: a local file whose content
    differs from the bundle is a conflict unless `force` is given.
    """

    manifest = _load_manifest(manifest_path)
    tag = str(manifest["tag"])
    archives: dict[str, dict[str, object]] = manifest["archives"]  # type: ignore[assignment]
    expected = {
        entry["path"]: BundleFile(**entry)
        for entry in manifest["files"]  # type: ignore[union-attr]
    }
    if include_raw and RAW not in archives:
        raise DataBundleError(f"bundle {tag} has no raw archive")
    wanted = [CORE] + ([RAW] if include_raw else [])

    plan: list[tuple[zipfile.ZipFile, zipfile.ZipInfo, BundleFile]] = []
    opened: list[zipfile.ZipFile] = []
    try:
        for archive in wanted:
            spec = archives[archive]
            archive_path = manifest_path.parent / str(spec["name"])
            if not archive_path.is_file():
                raise DataBundleError(f"missing archive: {archive_path.name}")
            if sha256_file(archive_path) != spec["sha256"]:
                raise DataBundleError(f"archive checksum mismatch: {archive_path.name}")
            bundle = zipfile.ZipFile(archive_path)
            opened.append(bundle)
            for info in bundle.infolist():
                if info.is_dir():
                    continue
                _safe_relative(info.filename)
                entry = expected.get(info.filename)
                if entry is None or entry.archive != archive:
                    raise DataBundleError(f"archive entry not in manifest: {info.filename}")
                plan.append((bundle, info, entry))

        conflicts = []
        unchanged: set[str] = set()
        for _, info, entry in plan:
            target = repo_root / info.filename
            if not target.exists():
                continue
            if target.stat().st_size == entry.size and sha256_file(target) == entry.sha256:
                unchanged.add(info.filename)
            else:
                conflicts.append(info.filename)
        if conflicts and not force:
            shown = ", ".join(conflicts[:5])
            more = f" (+{len(conflicts) - 5} more)" if len(conflicts) > 5 else ""
            raise DataBundleError(
                f"{len(conflicts)} local file(s) differ from the bundle: {shown}{more}; "
                "rerun with --force to replace them"
            )

        written = 0
        for bundle, info, entry in plan:
            if info.filename in unchanged:
                continue
            data = bundle.read(info)
            if len(data) != entry.size or hashlib.sha256(data).hexdigest() != entry.sha256:
                raise DataBundleError(f"file checksum mismatch: {info.filename}")
            target = repo_root / info.filename
            target.parent.mkdir(parents=True, exist_ok=True)
            partial = target.with_name(target.name + ".partial")
            partial.write_bytes(data)
            os.replace(partial, target)
            written += 1
    finally:
        for bundle in opened:
            bundle.close()
    return UnpackReport(written=written, unchanged=len(unchanged))
