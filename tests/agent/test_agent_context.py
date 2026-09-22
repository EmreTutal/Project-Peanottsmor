"""`active_metadata`'s `column_semantics` enrichment: what the planner can see
about each column of the active table before it picks a `compute` operator.

Before this, the planner saw a derived column's *name*
(`evds_housing_loan_rate_delta`) but not its *measure* -- exactly the gap
behind the Q01 mistake, where a rate column was compared to its own delta
column instead of the delta being compared to a literal zero. Measured live
on Q1 (2026-09-20), every run also opened with a `pct_change` on a rate
column for the same reason: the model could not see a column's measure type
until the operator refused it.
"""

from __future__ import annotations

import tempfile
from pathlib import Path

from peanottsmor.agent.context import active_metadata
from peanottsmor.evidence import ArtifactStore

from tests.support.analytics import PUBLISHED_LOANS, PUBLISHED_RATE, ROOT, publish_lakehouse_table


def _active_lakehouse_table():
    with tempfile.TemporaryDirectory() as directory:
        store = ArtifactStore(
            ROOT, artifact_root=Path(directory) / "artifacts", temp_root=Path(directory) / "tmp"
        )
        _, active = publish_lakehouse_table(store)
    return active


def test_active_metadata_reports_measure_type_and_unit_per_column() -> None:
    active = _active_lakehouse_table()

    metadata = active_metadata(active, repo_root=ROOT)

    assert metadata is not None
    semantics = metadata["column_semantics"]
    assert semantics[PUBLISHED_LOANS] == {"olcu_tipi": "stock", "birim": "TRY_million"}
    assert semantics[PUBLISHED_RATE] == {"olcu_tipi": "rate", "birim": "percent"}
    # The period column carries no series semantics of its own.
    assert "period" not in semantics
    assert "month_start" not in semantics


def test_active_metadata_without_repo_root_omits_column_semantics() -> None:
    """`repo_root` is optional so existing callers (and any future one that
    has no catalog to resolve against) are not forced to supply it."""

    active = _active_lakehouse_table()

    metadata = active_metadata(active)

    assert metadata is not None
    assert "column_semantics" not in metadata


def test_active_metadata_with_no_active_table_is_none() -> None:
    assert active_metadata(None, repo_root=ROOT) is None
