"""Cut the offline catalog slice the T04.0 phrase gate runs on.

The full catalog lives in the acquired bundle, which Git ignores, so the
offline gate cannot read it. This script keeps the part of it that decides the
verdicts of the reviewed phrases in `tests/fixtures/catalog_phrases_v1.json`
and writes it, pinned to the bundle revision it came from, to
`tests/fixtures/catalog_phrase_slice_v1.json`.

What is kept, per phrase, from the full catalog:
* the top-score tie block, capped at `TIE_CAP` rows -- enough to keep an
  `ambiguous` verdict ambiguous without carrying thousands of tied rows;
* the first `TOP_N` ranked series;
* every labelled target and component, with every bank-group/currency/maturity
  variant of a raw BDDK target's item, so later structure work (T04.2) has the
  siblings it must choose between;
and every series that is neither a raw BDDK variant nor a raw EVDS series
(`evds.TP.*`) -- the hand-maintained ones. Raw EVDS series are kept only by
the ranking rules above; the bundle carries tens of thousands of them.
The header also carries `bddk_items` -- table and item name per BDDK item
hash, from the source inventory -- so the T04.2 structure is available offline.

The script then re-resolves each phrase on the slice and stops if any verdict
differs from the full catalog: a slice that changes an answer is not a fixture
of that answer.

Usage:
    python scripts/build_catalog_phrase_slice.py
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from peanottsmor.catalog import load_catalog, rank_series, resolve_series
from peanottsmor.catalog.acquired import ACQUIRED_POINTER_RELATIVE
from peanottsmor.catalog.bank_groups import load_bank_groups
from peanottsmor.catalog.bddk_structure import load_bddk_structure
from peanottsmor.catalog.evaluation import PhraseSuite
from peanottsmor.lakehouse.binding import load_bindings

ROOT = Path(__file__).resolve().parents[1]
PHRASES = ROOT / "tests" / "fixtures" / "catalog_phrases_v1.json"
OUTPUT = ROOT / "tests" / "fixtures" / "catalog_phrase_slice_v1.json"
TOP_N = 20
TIE_CAP = 40
_RAW_BDDK = re.compile(r"^bddk\.(monthly|weekly)\.")
_RAW_EVDS = re.compile(r"^evds\.TP\.")


def _item(series_id: str) -> str:
    """`bddk.monthly.<item hash>` -- the part every variant of one item shares."""

    return ".".join(series_id.split(".")[:3])


def _bddk_items(sliced: tuple) -> dict[str, list[str]]:
    """`item_hash -> [table_name, item_name]` for every BDDK item in the slice."""

    structure = load_bddk_structure(ROOT)
    items: dict[str, list[str]] = {}
    for series in sliced:
        variant = structure.variant(series.series_id)
        if variant is not None:
            items[variant.item_key] = [variant.table_name, variant.item_name]
    return dict(sorted(items.items()))


def main() -> int:
    pointer_path = ROOT / ACQUIRED_POINTER_RELATIVE
    if not pointer_path.is_file():
        print("Acquired katalog yok; once `python scripts/data_bundle.py fetch`.", file=sys.stderr)
        return 1
    pointer = json.loads(pointer_path.read_text(encoding="utf-8"))

    suite = PhraseSuite.model_validate_json(PHRASES.read_text(encoding="utf-8"))
    catalog = load_catalog(ROOT)
    bank_groups = load_bank_groups(ROOT)
    bindings = load_bindings(ROOT)
    known = {series.series_id for series in catalog}

    structure = load_bddk_structure(ROOT)
    keep = {
        series.series_id
        for series in catalog
        if not _RAW_BDDK.match(series.series_id) and not _RAW_EVDS.match(series.series_id)
    }
    targets: set[str] = set()
    for case in suite.cases:
        missing = set(case.targets) - known
        if missing:
            print(f"{case.id}: katalogda olmayan hedef {sorted(missing)}", file=sys.stderr)
            return 1
        targets |= set(case.targets)
        ranked = rank_series(case.phrase, catalog=catalog, bank_groups=bank_groups)
        if ranked:
            tied = [c.series_id for c in ranked if c.score == ranked[0].score]
            keep |= set(tied[:TIE_CAP])
            keep |= {c.series_id for c in ranked[:TOP_N]}
    items = {_item(target) for target in targets if _RAW_BDDK.match(target)}
    keep |= targets | {s.series_id for s in catalog if _item(s.series_id) in items}
    sliced = tuple(series for series in catalog if series.series_id in keep)

    for case in suite.cases:
        full = resolve_series(
            case.phrase, catalog=catalog, bank_groups=bank_groups, structure=structure
        )
        cut = resolve_series(case.phrase, catalog=sliced, bank_groups=bank_groups, structure=structure)
        full_exact = full.candidates[0].series_id if full.verdict == "exact" else None
        cut_exact = cut.candidates[0].series_id if cut.verdict == "exact" else None
        if (full.verdict, full_exact) != (cut.verdict, cut_exact):
            print(
                f"{case.id}: dilim karari degistiriyor ({full.verdict} -> {cut.verdict})",
                file=sys.stderr,
            )
            return 1

    rows = [
        json.dumps(
            series.model_dump(mode="json", exclude_defaults=True, exclude={"catalog_revision"}),
            ensure_ascii=False,
            sort_keys=True,
        )
        for series in sliced
    ]
    header = {
        "schema_version": "1.0",
        "generated_by": "scripts/build_catalog_phrase_slice.py",
        "phrase_suite": suite.suite_id,
        "bundle_revision": pointer["revision"],
        "bundle_manifest_sha256": pointer["manifest_sha256"],
        "catalog_revision": catalog[0].catalog_revision,
        "top_n": TOP_N,
        "tie_cap": TIE_CAP,
        "bound_series_ids": sorted(s.series_id for s in sliced if s.series_id in bindings),
        "bddk_items": _bddk_items(sliced),
    }
    # One series per line keeps a regenerated slice reviewable as a diff.
    head = json.dumps(header, ensure_ascii=False, indent=1)
    text = head[: head.rindex("}")].rstrip() + ',\n "series": [\n' + ",\n".join(rows) + "\n ]\n}\n"
    OUTPUT.write_text(text, encoding="utf-8", newline="\n")
    print(f"{len(sliced)} seri -> {OUTPUT.relative_to(ROOT).as_posix()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
