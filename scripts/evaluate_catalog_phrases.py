"""T04.0: measure series resolution on the full catalog.

Runs the reviewed phrase set (`tests/fixtures/catalog_phrases_v1.json`) against
the active acquired bundle and writes the metrics and every phrase's outcome to
`runtime/evaluations/catalog_phrases/`. Top-1/5/10 are only meaningful here; the
offline gate runs on a slice and does not measure them. Each later T04 step is
compared against the file this writes.

The bundle can be republished while this runs. The pointer is read before and
after, and a run that straddled two revisions writes nothing: its catalog and
its data bindings might not come from the same bundle.

Usage:
    python scripts/evaluate_catalog_phrases.py
    python scripts/evaluate_catalog_phrases.py --output runtime/evaluations/catalog_phrases/x.json
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from peanottsmor.catalog import load_catalog
from peanottsmor.catalog.acquired import ACQUIRED_POINTER_RELATIVE
from peanottsmor.catalog.bank_groups import load_bank_groups
from peanottsmor.catalog.bddk_structure import load_bddk_structure
from peanottsmor.catalog.evaluation import PhraseSuite, evaluate_suite
from peanottsmor.lakehouse.binding import load_bindings

ROOT = Path(__file__).resolve().parents[1]
PHRASES = ROOT / "tests" / "fixtures" / "catalog_phrases_v1.json"
SLICE = ROOT / "tests" / "fixtures" / "catalog_phrase_slice_v1.json"
OUTPUT_DIR = ROOT / "runtime" / "evaluations" / "catalog_phrases"


def _pointer() -> dict[str, str] | None:
    path = ROOT / ACQUIRED_POINTER_RELATIVE
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="JSON path (default: runtime/evaluations/catalog_phrases/<UTC time>_<revision>.json)",
    )
    return parser.parse_args()


def main() -> int:
    args = _parse_args()
    before = _pointer()
    if before is None:
        print("Acquired katalog yok; once `python scripts/data_bundle.py fetch`.", file=sys.stderr)
        return 1

    suite = PhraseSuite.model_validate_json(PHRASES.read_text(encoding="utf-8"))
    catalog = load_catalog(ROOT)
    bank_groups = load_bank_groups(ROOT)
    bindings = load_bindings(ROOT)
    structure = load_bddk_structure(ROOT)
    usable = {series.series_id for series in catalog if series.status.usable}

    def executable(series_id: str) -> bool:
        return series_id in usable and series_id in bindings

    known = {series.series_id for series in catalog}
    missing = {
        case.id: sorted(set(case.targets) - known)
        for case in suite.cases
        if set(case.targets) - known
    }
    outcomes, metrics = evaluate_suite(
        suite,
        catalog=catalog,
        bank_groups=bank_groups,
        executable=executable,
        structure=structure,
    )
    # BDDK series the inventory does not know resolve unstructured (T04.2).
    unjoined = structure.unjoined(catalog)

    after = _pointer()
    if after != before:
        print(
            "Olcum sirasinda acquired katalog yeniden yayimlandi "
            f"({before['revision'][:12]} -> {(after or {}).get('revision', '?')[:12]}); "
            "sonuc yazilmadi, tekrar calistirin.",
            file=sys.stderr,
        )
        return 2

    slice_revision = json.loads(SLICE.read_text(encoding="utf-8"))["bundle_revision"]
    now = datetime.now(timezone.utc)
    report = {
        "schema_version": "1.0",
        "suite_id": suite.suite_id,
        "generated_at": now.isoformat(timespec="seconds"),
        "bundle_revision": before["revision"],
        "bundle_manifest_sha256": before["manifest_sha256"],
        "catalog_revision": catalog[0].catalog_revision,
        "catalog_size": len(catalog),
        # The offline gate's known-failure lists describe the slice's revision;
        # a different one here means the two are not directly comparable.
        "slice_bundle_revision": slice_revision,
        "same_revision_as_slice": slice_revision == before["revision"],
        # Labelled targets absent from this catalog: those cases cannot hit.
        "targets_missing_from_catalog": missing,
        "bddk_unstructured_count": len(unjoined),
        "bddk_unstructured_sample": list(unjoined[:10]),
        "metrics": metrics.model_dump(mode="json"),
        "outcomes": [outcome.model_dump(mode="json") for outcome in outcomes],
    }
    output = args.output or OUTPUT_DIR / f"{now:%Y%m%dT%H%M%SZ}_{before['revision'][:12]}.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    single = metrics.single_target_cases
    hits = metrics.top_k_hits
    print(f"katalog {len(catalog)} seri, bundle {before['revision'][:12]}")
    print(
        f"top-1 {hits['top_1']}/{single}  top-5 {hits['top_5']}/{single}  "
        f"top-10 {hits['top_10']}/{single}"
    )
    print(
        f"dogru exact {metrics.correct_exact}  yanlis exact {metrics.false_exact}  "
        f"yurutulemez exact {metrics.exact_not_executable}  "
        f"beklenmeyen none {metrics.unexpected_none}  "
        f"none dogrulugu {metrics.none_correct}/{metrics.none_cases}"
    )
    if missing:
        print(f"katalogda olmayan hedefler: {missing}")
    if unjoined:
        print(f"envanterle eslesmeyen BDDK serisi: {len(unjoined)} (yapisiz cozuldu)")
    print(f"-> {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
