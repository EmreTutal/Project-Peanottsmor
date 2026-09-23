"""Promote quality-passed core Silver snapshots to native-frequency Gold.

Run in resumable batches when the bundle is large:

    .venv/bin/python scripts/promote_core_gold.py --offset 0 --limit 1000

Only ``quality.status in {pass, ok}`` snapshots are promoted.  A native Gold
publication keeps its source cadence; an aggregation is a different curation
rule and must be requested explicitly.
"""

from __future__ import annotations

import argparse
import json
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from peanottsmor.curation import promote_native_silver  # noqa: E402


# Session/dynamic data (e.g. `data/normalized/web/`, where externally-ingested
# series land) must never enter the core Gold store -- Goal.md §3. Only these
# top-level source directories under data/normalized/ are eligible.
CORE_SOURCES = frozenset({"evds", "bddk"})


def _eligible_silver(repo_root: Path) -> list[Path]:
    normalized_root = repo_root / "data" / "normalized"
    candidates: list[Path] = []
    for quality_path in sorted(normalized_root.rglob("quality.json")):
        if quality_path.parent.relative_to(normalized_root).parts[0] not in CORE_SOURCES:
            continue
        try:
            quality = json.loads(quality_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError):
            continue
        if quality.get("status") in {"pass", "ok"} and (quality_path.parent / "normalization_manifest.json").is_file():
            candidates.append(quality_path.parent)
    return candidates


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--offset", type=int, default=0)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--workers", type=int, default=8)
    args = parser.parse_args(argv)
    if args.offset < 0 or args.limit is not None and args.limit < 1 or not 1 <= args.workers <= 16:
        parser.error("offset >= 0, limit >= 1 ve workers 1..16 olmalı")

    all_candidates = _eligible_silver(ROOT)
    selected = all_candidates[args.offset:] if args.limit is None else all_candidates[args.offset:args.offset + args.limit]
    errors: list[dict[str, str]] = []
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = {pool.submit(promote_native_silver, ROOT, directory): directory for directory in selected}
        for future in as_completed(futures):
            directory = futures[future]
            try:
                future.result()
            except Exception as exc:
                errors.append({"silver": directory.relative_to(ROOT).as_posix(), "error": str(exc)})
    print(json.dumps({
        "eligible_total": len(all_candidates),
        "offset": args.offset,
        "selected": len(selected),
        "promoted": len(selected) - len(errors),
        "errors": sorted(errors, key=lambda item: item["silver"]),
    }, ensure_ascii=False, indent=2))
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
