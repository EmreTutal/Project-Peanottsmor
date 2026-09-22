"""The data bundle moves generated `data/` files between machines intact."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

import pytest

from peanottsmor.lakehouse.data_bundle import (
    DataBundleError,
    archive_name,
    manifest_name,
    pack_bundle,
    unpack_bundle,
)

FILES = {
    "data/catalog/acquired/abc/series_registry_acquired_v1.csv": b"series_id\nbddk.x\n",
    "data/normalized/bddk/x/observations.parquet": b"PAR1\x00\x01binary",
    "data/raw/bddk/x/part-0001.bin": b"raw response",
}


def _source(tmp_path: Path) -> Path:
    root = tmp_path / "source"
    for path, content in FILES.items():
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
    return root


def _pack(tmp_path: Path, *, include_raw: bool = False) -> Path:
    return pack_bundle(
        _source(tmp_path),
        sorted(FILES),
        tag="data-test",
        out_dir=tmp_path / "bundle",
        include_raw=include_raw,
        commit="abc123",
    )


def test_round_trip_restores_every_core_file(tmp_path: Path) -> None:
    manifest = _pack(tmp_path)
    target = tmp_path / "clone"

    report = unpack_bundle(target, manifest)

    assert report.written == 2
    for path, content in FILES.items():
        if path.startswith("data/raw/"):
            assert not (target / path).exists()
        else:
            assert (target / path).read_bytes() == content


def test_raw_data_is_a_separate_opt_in_archive(tmp_path: Path) -> None:
    manifest = _pack(tmp_path, include_raw=True)
    record = json.loads(manifest.read_text(encoding="utf-8"))
    target = tmp_path / "clone"

    assert set(record["archives"]) == {"core", "raw"}
    unpack_bundle(target, manifest)
    assert not (target / "data/raw/bddk/x/part-0001.bin").exists()

    unpack_bundle(target, manifest, include_raw=True)
    assert (target / "data/raw/bddk/x/part-0001.bin").read_bytes() == b"raw response"


def test_asking_for_raw_from_a_core_only_bundle_is_refused(tmp_path: Path) -> None:
    manifest = _pack(tmp_path)

    with pytest.raises(DataBundleError, match="no raw archive"):
        unpack_bundle(tmp_path / "clone", manifest, include_raw=True)


def test_unpacking_twice_writes_nothing_new(tmp_path: Path) -> None:
    manifest = _pack(tmp_path)
    target = tmp_path / "clone"
    unpack_bundle(target, manifest)

    report = unpack_bundle(target, manifest)

    assert report.written == 0
    assert report.unchanged == 2


def test_a_differing_local_file_is_a_conflict_unless_forced(tmp_path: Path) -> None:
    manifest = _pack(tmp_path)
    target = tmp_path / "clone"
    local = target / "data/normalized/bddk/x/observations.parquet"
    local.parent.mkdir(parents=True)
    local.write_bytes(b"my own newer backfill")

    with pytest.raises(DataBundleError, match="differ from the bundle"):
        unpack_bundle(target, manifest)
    assert local.read_bytes() == b"my own newer backfill"
    # Nothing else was written either: the check runs before any write.
    assert not (target / "data/catalog/acquired/abc/series_registry_acquired_v1.csv").exists()

    unpack_bundle(target, manifest, force=True)
    assert local.read_bytes() == FILES["data/normalized/bddk/x/observations.parquet"]


def test_a_corrupted_archive_is_refused_before_writing(tmp_path: Path) -> None:
    manifest = _pack(tmp_path)
    archive = manifest.parent / archive_name("data-test", "core")
    archive.write_bytes(archive.read_bytes() + b"tampered")

    with pytest.raises(DataBundleError, match="archive checksum mismatch"):
        unpack_bundle(tmp_path / "clone", manifest)
    assert not (tmp_path / "clone").exists()


def test_an_entry_escaping_data_is_refused(tmp_path: Path) -> None:
    manifest = _pack(tmp_path)
    archive = manifest.parent / archive_name("data-test", "core")
    with zipfile.ZipFile(archive, "a") as bundle:
        bundle.writestr("../evil.txt", b"x")
    record = json.loads(manifest.read_text(encoding="utf-8"))
    from peanottsmor.lakehouse.data_bundle import sha256_file

    record["archives"]["core"]["sha256"] = sha256_file(archive)
    manifest.write_text(json.dumps(record), encoding="utf-8")

    with pytest.raises(DataBundleError, match="outside data/"):
        unpack_bundle(tmp_path / "clone", manifest)
    assert not (tmp_path / "evil.txt").exists()


def test_packing_refuses_paths_outside_data(tmp_path: Path) -> None:
    with pytest.raises(DataBundleError, match="outside data/"):
        pack_bundle(tmp_path, [".env"], tag="t", out_dir=tmp_path / "b")


def test_manifest_records_every_file_with_its_checksum(tmp_path: Path) -> None:
    manifest = _pack(tmp_path)
    record = json.loads(manifest.read_text(encoding="utf-8"))

    assert manifest.name == manifest_name("data-test")
    assert record["commit"] == "abc123"
    assert [entry["path"] for entry in record["files"]] == [
        "data/catalog/acquired/abc/series_registry_acquired_v1.csv",
        "data/normalized/bddk/x/observations.parquet",
    ]
    assert all(len(entry["sha256"]) == 64 for entry in record["files"])
