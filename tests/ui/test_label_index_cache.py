"""The label index survives Streamlit reruns, and a changed catalog rebuilds it (TICKET-PERF-003)."""

from __future__ import annotations

from pathlib import Path

from peanottsmor.catalog import load_catalog
from peanottsmor.catalog.labels import catalog_label_index, label_index

ROOT = Path(__file__).resolve().parents[2]


def test_the_cached_index_equals_a_freshly_built_one() -> None:
    catalog = load_catalog(ROOT)

    assert catalog_label_index(catalog) == label_index(catalog)


def test_the_same_catalog_revision_reuses_the_index() -> None:
    catalog = load_catalog(ROOT)

    assert catalog_label_index(catalog) is catalog_label_index(tuple(catalog))


def test_a_different_catalog_revision_gets_its_own_index() -> None:
    catalog = load_catalog(ROOT)
    first = catalog_label_index(catalog)
    changed = tuple(
        series.model_copy(update={"catalog_revision": "changed@000000000000"})
        for series in catalog[:3]
    )

    rebuilt = catalog_label_index(changed)

    assert rebuilt is not first
    assert rebuilt == label_index(changed)
