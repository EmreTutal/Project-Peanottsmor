"""Build the T04.3 semantic series index for the active core catalog.

One vector per indexable series (ready series; one default variant per
structured BDDK item), embedded with the model in
`config/catalog/embedding.v1.json` through the MIA endpoint, cropped and
normalised, and written to `data/catalog/embeddings/series_<digest>.npz`.
The digest binds the file to the exact text embedded: after a catalog change
the old index is simply not loaded, and this script is run again -- only the
series whose text changed are embedded again, the rest are reused from the
latest index. Ship the
file with the data bundle (`scripts/data_bundle.py pack`) so a fresh clone
never has to call the model to build it.

This makes billed calls against `MIA_API_KEY`; it is an explicit, offline
build step, never run by tests or by the app.

    .venv/bin/python scripts/build_embedding_index.py --dry-run   # count and digest only
    .venv/bin/python scripts/build_embedding_index.py
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from peanottsmor.catalog.bddk_structure import load_bddk_structure  # noqa: E402
from peanottsmor.catalog.embedding import (  # noqa: E402
    MiaEmbedder,
    build_index,
    catalog_digest,
    index_path,
    indexable_series,
    latest_index,
    load_embedding_settings,
    save_index,
)
from peanottsmor.catalog.loader import load_core_catalog  # noqa: E402
from peanottsmor.config import Settings  # noqa: E402
from peanottsmor.lakehouse.discovery import semantic_representatives  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    settings = Settings.from_env(repo_root=ROOT)
    embedding_settings = load_embedding_settings(ROOT)
    core = load_core_catalog(ROOT)
    representatives = semantic_representatives(core, load_bddk_structure(ROOT))
    series = indexable_series(core, lambda item: item.series_id in representatives)
    digest = catalog_digest(series, embedding_settings)
    target = index_path(ROOT, embedding_settings, digest)
    report: dict[str, object] = {
        "series": len(series),
        "digest": digest,
        "model": embedding_settings.model,
        "stored_dimension": embedding_settings.stored_dimension,
        "path": target.relative_to(ROOT).as_posix(),
        "exists": target.is_file(),
    }
    if args.dry_run or target.is_file():
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0

    embedder = MiaEmbedder(
        api_key=settings.require_mia_key(),
        base_url=settings.mia_base_url,
        model=settings.mia_embedding_model or embedding_settings.model,
        timeout=120.0,
    )
    started = time.monotonic()

    def progress(done: int, total: int) -> None:
        print(f"[embedding] {done}/{total} ({time.monotonic() - started:.0f}s)", flush=True)

    previous = latest_index(ROOT, embedding_settings)
    index = build_index(
        series, embedder, embedding_settings, progress=progress, previous=previous
    )
    report["reused_from_previous"] = previous is not None and bool(previous.text_sha256)
    report["written"] = save_index(ROOT, index, embedding_settings).relative_to(ROOT).as_posix()
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
