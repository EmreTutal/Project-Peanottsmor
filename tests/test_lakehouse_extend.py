"""Extending the active table: the Acilis demo's third column, and a URL series.

One `lakehouse` call joins at most two datasets, one series each when they
differ, so housing loans + loan rate + house price index was refused and a
series admitted from a URL (always its own dataset) could never join a table
of more than one other series. `extend_active` adds columns one validated
two-sided join at a time instead.
"""

from __future__ import annotations

from pathlib import Path

from peanottsmor.catalog import load_catalog
from peanottsmor.contracts import ActiveArtifactRef, ExecutionStatus
from peanottsmor.evidence import ArtifactStore
from peanottsmor.evidence.artifacts import load_table
from peanottsmor.tools import LakehouseToolRequest
from peanottsmor.tools.lakehouse import run_lakehouse

ROOT = Path(__file__).resolve().parents[1]
LOANS = "bddk.housing_loans.total"
RATE = "evds.housing_loan_rate"
HPI = "evds.housing_price_index"


def _store(tmp_path: Path) -> ArtifactStore:
    return ArtifactStore(ROOT, artifact_root=tmp_path / "artifacts", temp_root=tmp_path / "tmp")


def _run(store: ArtifactStore, series: list[str], *, parent=None, extend=False, window=("2021-01", "2025-12")):
    return run_lakehouse(
        LakehouseToolRequest(
            series_ids=tuple(series),
            start_month=window[0],
            end_month=window[1],
            extend_active=extend,
        ),
        catalog=load_catalog(ROOT),
        repo_root=ROOT,
        store=store,
        run_id="run_extend",
        parent=parent,
    )


def _ref(call) -> ActiveArtifactRef:
    return ActiveArtifactRef(artifact_id=call.artifact.artifact_id, version=call.artifact.version)


def test_three_series_across_two_datasets_are_still_refused_in_one_call(tmp_path: Path) -> None:
    call = _run(_store(tmp_path), [LOANS, HPI, RATE])

    assert call.result.status is ExecutionStatus.INVALID
    assert call.result.error_code == "multi_series_cross_dataset_unsupported"


def test_the_acilis_table_is_built_by_extending_the_active_one(tmp_path: Path) -> None:
    store = _store(tmp_path)
    base = _run(store, [LOANS, RATE])
    assert base.result.status is ExecutionStatus.OK
    before = load_table(store, _ref(base))

    # Any window may be sent: an extension always uses the active table's.
    extended = _run(store, [HPI], parent=_ref(base), extend=True, window=("2024-01", "2024-02"))

    assert extended.result.status is ExecutionStatus.OK, extended.result.warnings_tr
    summary = extended.result.summary
    assert summary["added_columns"] == ["evds_housing_price_index"]
    assert summary["series_count"] == 3
    assert summary["row_count"] == len(before.rows)
    # The same artifact, one version on: a follow-up keeps working on "the" table.
    assert extended.artifact.artifact_id == base.artifact.artifact_id
    assert extended.artifact.version == base.artifact.version + 1

    after = load_table(store, _ref(extended))
    for old, new in zip(before.rows, after.rows, strict=True):
        assert {key: new[key] for key in old} == old
        assert new["evds_housing_price_index"] is not None
    assert set(after.metadata.series_ids) == {LOANS, RATE, HPI}


def test_a_series_from_its_own_dataset_joins_a_two_dataset_table(tmp_path: Path) -> None:
    """A URL-ingested series is admitted as its own dataset -- the same shape
    as a backfilled monthly series, used here as its stand-in."""

    acquired = next(
        item.series_id for item in load_catalog(ROOT) if item.series_id.startswith("bddk.monthly.")
    )
    store = _store(tmp_path)
    base = _run(store, [LOANS, RATE])

    extended = _run(store, [acquired], parent=_ref(base), extend=True)

    assert extended.result.status is ExecutionStatus.OK, extended.result.warnings_tr
    assert extended.result.summary["series_count"] == 3


def test_a_series_already_in_the_table_is_refused_not_overwritten(tmp_path: Path) -> None:
    store = _store(tmp_path)
    base = _run(store, [LOANS, RATE])

    again = _run(store, [RATE], parent=_ref(base), extend=True)

    assert again.result.status is ExecutionStatus.INVALID
    assert again.result.error_code == "column_already_exists"


def test_extending_without_an_active_table_is_missing_context(tmp_path: Path) -> None:
    call = _run(_store(tmp_path), [HPI], extend=True)

    assert call.result.error_code == "missing_context"


def test_evidence_records_what_was_added_and_from_which_version(tmp_path: Path) -> None:
    store = _store(tmp_path)
    base = _run(store, [LOANS, RATE])

    extended = _run(store, [HPI], parent=_ref(base), extend=True)

    evidence = store.load(_ref(extended)).evidence
    assert evidence["extended_from"] == {
        "artifact_id": base.artifact.artifact_id,
        "version": base.artifact.version,
    }
    assert evidence["added_series_ids"] == [HPI]
    assert evidence["alignment"] == "left_join_on_month"


def test_an_agent_extends_after_compute_and_keeps_the_derived_column_usable(tmp_path: Path) -> None:
    """lakehouse -> delta -> extend -> compute on the new column: the parent's
    derived column and its semantics must survive the extension."""

    from peanottsmor.agent.context import active_metadata
    from peanottsmor.agent.contracts import AgentBudget, ToolAgentAction
    from peanottsmor.agent.loop import run_agent
    from support.agent import ScriptedPlanner, make_runtime

    def step(action: str, step_id: str, deliverable: str, arguments: dict) -> ToolAgentAction:
        return ToolAgentAction(
            action=action,
            thought_tr="Adım",
            goal_tr="Adım",
            planned_step_id=step_id,
            outputs_for=(deliverable,),
            arguments=arguments,
        )

    window = {"start_month": "2021-01", "end_month": "2025-12"}
    actions = [
        step("lakehouse", "s_table", "table", {"series_ids": [LOANS, RATE], **window}),
        step("compute", "s_delta", "rate_delta", {"operation": "delta", "column": "evds_housing_loan_rate"}),
        step("lakehouse", "s_extend", "hpi", {"series_ids": [HPI], "extend_active": True, **window}),
        step("compute", "s_hpi", "hpi_change", {"operation": "pct_change", "column": "evds_housing_price_index"}),
    ]
    runtime = make_runtime(tmp_path)

    result = run_agent(
        "Konut kredisi, faiz ve konut fiyat endeksi",
        planner=ScriptedPlanner(actions),
        runtime=runtime,
        budget=AgentBudget(),
    )

    statuses = {obs.planned_step_id: obs.status for obs in result.transcript if obs.planned_step_id}
    assert all(status is ExecutionStatus.OK for status in statuses.values()), result.transcript
    table = next(a for a in reversed(result.answer.artifacts) if a.kind == "table")
    loaded = runtime.artifact_store.load(ActiveArtifactRef(artifact_id=table.artifact_id, version=table.version))
    assert {"evds_housing_loan_rate_delta", "evds_housing_price_index"} <= set(loaded.columns)
    semantics = active_metadata(loaded, repo_root=ROOT)["column_semantics"]
    assert "evds_housing_loan_rate_delta" in semantics
    assert "evds_housing_price_index" in semantics
