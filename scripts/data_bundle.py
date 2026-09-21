"""Pack, publish, fetch and unpack the locally generated lakehouse data.

    python scripts/data_bundle.py pack [--tag data-YYYYMMDD] [--raw]
    python scripts/data_bundle.py publish --tag data-YYYYMMDD
    python scripts/data_bundle.py fetch [--tag data-YYYYMMDD] [--raw] [--force]
    python scripts/data_bundle.py unpack --tag data-YYYYMMDD [--raw] [--force]

`publish` and `fetch` use the GitHub CLI (`gh`, authenticated with
`gh auth login`) because the repository is private. Bundles are staged under
`runtime/data_bundle/<tag>/`, which Git ignores.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from peanottsmor.lakehouse.data_bundle import (  # noqa: E402
    BUNDLE_ROOT,
    CORE,
    RAW,
    DataBundleError,
    archive_name,
    ignored_data_files,
    manifest_name,
    pack_bundle,
    unpack_bundle,
)

TAG_PREFIX = "data-"


def _gh(*args: str) -> str:
    if shutil.which("gh") is None:
        raise DataBundleError(
            "GitHub CLI (gh) bulunamadı: `winget install --id GitHub.cli` ile kurup "
            "`gh auth login` ile giriş yapın."
        )
    result = subprocess.run(["gh", *args], cwd=ROOT, capture_output=True, text=True)
    if result.returncode != 0:
        raise DataBundleError(f"gh {' '.join(args[:2])} başarısız: {result.stderr.strip()}")
    return result.stdout


def _bundle_dir(tag: str) -> Path:
    return ROOT / BUNDLE_ROOT / tag


def _latest_tag() -> str:
    releases = json.loads(_gh("release", "list", "--limit", "100", "--json", "tagName,createdAt"))
    tags = sorted(
        (item for item in releases if item["tagName"].startswith(TAG_PREFIX)),
        key=lambda item: item["createdAt"],
        reverse=True,
    )
    if not tags:
        raise DataBundleError("Yayımlanmış bir veri paketi (data-* release) yok.")
    return tags[0]["tagName"]


def cmd_pack(args: argparse.Namespace) -> None:
    tag = args.tag or f"{TAG_PREFIX}{date.today():%Y%m%d}"
    commit = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout.strip()
    files = ignored_data_files(ROOT)
    manifest = pack_bundle(
        ROOT, files, tag=tag, out_dir=_bundle_dir(tag), include_raw=args.raw, commit=commit
    )
    record = json.loads(manifest.read_text(encoding="utf-8"))
    for name, spec in record["archives"].items():
        size = (manifest.parent / spec["name"]).stat().st_size / 1e6
        print(f"{name}: {spec['name']} - {spec['file_count']} dosya, {size:.1f} MB")
    print(f"manifest: {manifest.relative_to(ROOT)}")


def cmd_publish(args: argparse.Namespace) -> None:
    directory = _bundle_dir(args.tag)
    manifest = directory / manifest_name(args.tag)
    if not manifest.is_file():
        raise DataBundleError(f"Önce paketleyin: {manifest.relative_to(ROOT)} yok.")
    record = json.loads(manifest.read_text(encoding="utf-8"))
    assets = [str(manifest)] + [str(directory / spec["name"]) for spec in record["archives"].values()]
    counts = ", ".join(f"{name}: {spec['file_count']} dosya" for name, spec in record["archives"].items())
    notes = (
        "Yerelde üretilen lakehouse verisi (Git dışı `data/` dosyaları). "
        f"Kaynak commit: {record['commit']}. {counts}.\n\n"
        f"Kurulum: `python scripts/data_bundle.py fetch --tag {args.tag}`"
    )
    _gh(
        "release", "create", args.tag, *assets,
        "--title", f"Veri paketi {args.tag}",
        "--notes", notes,
        "--target", str(record["commit"]),
        "--latest=false",
    )
    print(f"Yayımlandı: {args.tag}")


def cmd_fetch(args: argparse.Namespace) -> None:
    tag = args.tag or _latest_tag()
    directory = _bundle_dir(tag)
    directory.mkdir(parents=True, exist_ok=True)
    patterns = [manifest_name(tag), archive_name(tag, CORE)]
    if args.raw:
        patterns.append(archive_name(tag, RAW))
    pattern_args = [item for pattern in patterns for item in ("--pattern", pattern)]
    _gh("release", "download", tag, "--dir", str(directory), "--clobber", *pattern_args)
    _unpack(tag, raw=args.raw, force=args.force)


def _unpack(tag: str, *, raw: bool, force: bool) -> None:
    report = unpack_bundle(
        ROOT, _bundle_dir(tag) / manifest_name(tag), include_raw=raw, force=force
    )
    print(f"{tag}: {report.written} dosya yazıldı, {report.unchanged} dosya zaten aynıydı.")


def cmd_unpack(args: argparse.Namespace) -> None:
    _unpack(args.tag, raw=args.raw, force=args.force)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)

    pack = commands.add_parser("pack", help="Git dışı data/ dosyalarını paketle")
    pack.add_argument("--tag")
    pack.add_argument("--raw", action="store_true", help="ham Bronze verisini ayrı arşive ekle")
    pack.set_defaults(func=cmd_pack)

    publish = commands.add_parser("publish", help="paketi GitHub release olarak yükle")
    publish.add_argument("--tag", required=True)
    publish.set_defaults(func=cmd_publish)

    for name, func, help_text in (
        ("fetch", cmd_fetch, "release'i indir, doğrula ve aç"),
        ("unpack", cmd_unpack, "indirilmiş paketi doğrula ve aç"),
    ):
        command = commands.add_parser(name, help=help_text)
        command.add_argument("--tag", required=name == "unpack")
        command.add_argument("--raw", action="store_true", help="ham veri arşivini de aç")
        command.add_argument("--force", action="store_true", help="farklı yerel dosyaların üzerine yaz")
        command.set_defaults(func=func)

    args = parser.parse_args()
    try:
        args.func(args)
    except DataBundleError as exc:
        print(f"Hata: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
