"""Delete superseded acquired-catalog bundle revisions.

Every catalog admission publish (`admit_acquired_series_batch`, used by
`scripts/gold_catalog_publish.py` and the BDDK monthly backfill) writes a
full immutable bundle directory under `data/catalog/acquired/<revision>/`
and only swaps the `current.json` pointer -- by design, a revision is never
deleted by the writers themselves (`_publish_bundle`'s docstring: a snapshot
can never be silently repointed). Chunked admission of a large corpus (the
core BDDK/EVDS series run in ~4,000-row batches) leaves one superseded
revision per batch, which adds up. Run this before packing a data bundle
(`scripts/data_bundle.py pack`) to keep that from shipping.

    .venv/bin/python scripts/prune_acquired_revisions.py           # keep 2
    .venv/bin/python scripts/prune_acquired_revisions.py --keep 5
    .venv/bin/python scripts/prune_acquired_revisions.py --dry-run
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from peanottsmor.catalog.registration import (  # noqa: E402
    ACQUIRED_POINTER_RELATIVE,
    ACQUIRED_ROOT_RELATIVE,
    prune_acquired_revisions,
)


def _dry_run_report(repo_root: Path, *, keep: int) -> dict[str, object]:
    root = repo_root / ACQUIRED_ROOT_RELATIVE
    pointer_path = repo_root / ACQUIRED_POINTER_RELATIVE
    current_revision = None
    if pointer_path.is_file():
        current_revision = json.loads(pointer_path.read_text(encoding="utf-8"))["revision"]
    if not root.is_dir():
        return {"current_revision": current_revision, "eligible_for_deletion": []}
    import re

    revisions = sorted(
        (entry for entry in root.iterdir() if entry.is_dir() and re.fullmatch(r"[0-9a-f]{64}", entry.name)),
        key=lambda entry: entry.stat().st_mtime,
        reverse=True,
    )
    others = [entry for entry in revisions if entry.name != current_revision]
    return {
        "current_revision": current_revision,
        "total_revisions": len(revisions),
        "eligible_for_deletion": [entry.name for entry in others[keep:]],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--repo-root", type=Path, default=ROOT, help="Overrides the anchored repo root (rare)"
    )
    parser.add_argument("--keep", type=int, default=2, help="Other revisions to keep besides the current one")
    parser.add_argument("--dry-run", action="store_true", help="Report what would be deleted, delete nothing")
    args = parser.parse_args(argv)
    if args.keep < 0:
        parser.error("--keep negatif olamaz")

    repo_root = args.repo_root.resolve()
    if args.dry_run:
        report = _dry_run_report(repo_root, keep=args.keep)
        print(json.dumps({"mode": "dry_run", "keep": args.keep, **report}, ensure_ascii=False, indent=2))
        return 0

    deleted = prune_acquired_revisions(repo_root, keep=args.keep)
    print(json.dumps({"mode": "apply", "keep": args.keep, "deleted_revisions": list(deleted)}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
