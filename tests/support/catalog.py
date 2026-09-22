"""The reviewed T04.0 phrase set and the offline catalog slice it runs on."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from peanottsmor.catalog.bddk_structure import BddkItem, BddkStructure, structure_from_items
from peanottsmor.catalog.evaluation import PhraseSuite
from peanottsmor.contracts import SeriesMeta

ROOT = Path(__file__).resolve().parents[2]
PHRASES = ROOT / "tests" / "fixtures" / "catalog_phrases_v1.json"
SLICE = ROOT / "tests" / "fixtures" / "catalog_phrase_slice_v1.json"


@dataclass(frozen=True)
class PhraseSlice:
    """Catalog rows cut from one bundle revision, and which of them have data."""

    bundle_revision: str
    catalog: tuple[SeriesMeta, ...]
    bound_series_ids: frozenset[str]
    #: The T04.2 item structure, from the slice's own `bddk_items`, never
    #: from the generated inventory a clone may not have.
    structure: BddkStructure

    def executable(self, series_id: str) -> bool:
        """`ready` and bound to data: what a correct `exact` must be."""

        series = next((s for s in self.catalog if s.series_id == series_id), None)
        return (
            series is not None
            and series.status.usable
            and series_id in self.bound_series_ids
        )


def load_phrase_suite() -> PhraseSuite:
    return PhraseSuite.model_validate_json(PHRASES.read_text(encoding="utf-8"))


def load_phrase_slice() -> PhraseSlice:
    payload = json.loads(SLICE.read_text(encoding="utf-8"))
    revision = payload["catalog_revision"]
    return PhraseSlice(
        bundle_revision=payload["bundle_revision"],
        catalog=tuple(
            SeriesMeta.model_validate({**row, "catalog_revision": revision})
            for row in payload["series"]
        ),
        bound_series_ids=frozenset(payload["bound_series_ids"]),
        structure=structure_from_items(
            {
                item_hash: BddkItem(table_name=table, item_name=item)
                for item_hash, (table, item) in payload.get("bddk_items", {}).items()
            }
        ),
    )
