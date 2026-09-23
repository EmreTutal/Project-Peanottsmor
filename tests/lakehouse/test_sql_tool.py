"""The `sql` tool boundary, `verification/sql.py`'s wrapping, and the agent's
own `catalog`/`sql` wiring end to end -- real lakehouse reads, real DuckDB
execution, real artifact store, exactly the P01 tool-chain discipline P00's
scaffold set up.

Goal_Uygulama_Plani.md P02 kabul: G01-G05 ve G08 geçer; üç kaynak/bir
kaynaktan iki seri kullanılabilir; devam eden tabloda eski sütunlar korunur;
SQL üzerinden dış dosya/ağ erişimi ve çoklu statement reddedilir; hata
düzeltme model gözlemine döner.
"""

from __future__ import annotations

from pathlib import Path

import pyarrow as pa

from peanottsmor.agent.contracts import (
    AgentBudget,
    AnalysisPlan,
    AnswerAgentAction,
    DeliverableSpec,
    ExecutionStatus,
    PlanAgentAction,
    PlannedStep,
    StopAgentAction,
    ToolAgentAction,
)
from peanottsmor.agent.executor import execute_action
from peanottsmor.agent.loop import run_agent
from peanottsmor.catalog import load_catalog
from peanottsmor.contracts import ActiveArtifactRef, DocumentToolRequest, WebUrlArgs
from peanottsmor.tools.catalog import CatalogToolRequest, run_catalog
from peanottsmor.tools.document import run_document
from peanottsmor.tools.sql import SqlToolRequest, run_sql
from peanottsmor.tools.web_url import run_web_url
from peanottsmor.web.fetch import SafeFetcher, TransportResponse

from tests.support.agent import NPL, NPL_COL, ROOT, TOTAL_CREDIT, TOTAL_CREDIT_COL, make_runtime


def _table() -> pa.Table:
    return pa.table(
        {
            "period": ["2021-01", "2021-02", "2021-03", "2021-04", "2021-05", "2021-06"],
            "credit": [100.0, 110.0, 108.0, 108.0, 120.0, 118.0],
            "rate": [10.0, 9.0, 8.0, 8.0, 7.0, 6.0],
        }
    )


# =============================================================================
# tools/sql.py boundary
# =============================================================================


def test_run_sql_returns_ok_with_a_bounded_summary() -> None:
    call = run_sql(
        SqlToolRequest(inputs=("t1",), query="SELECT COUNT(*) AS n FROM t1"),
        tables={"t1": _table()},
    )
    assert call.result.status is ExecutionStatus.OK
    assert call.result.summary["row_count"] == 1
    assert call.result.summary["columns"] == ["n"]
    assert call.verified is not None
    assert call.verified.execution.rows == ({"n": 6},)


def test_run_sql_refuses_an_unknown_input_ref() -> None:
    call = run_sql(
        SqlToolRequest(inputs=("ghost",), query="SELECT * FROM ghost"),
        tables={"t1": _table()},
    )
    assert call.result.status is ExecutionStatus.INVALID
    assert call.result.error_code == "unknown_table_ref"


def test_run_sql_refuses_native_only_input() -> None:
    call = run_sql(
        SqlToolRequest(inputs=("t1",), query="SELECT AVG(credit) FROM t1"),
        tables={"t1": _table()},
        input_evidence={
            "t1": {
                "runtime_column_semantics": {
                    "credit": {"status": "native_only"}
                }
            }
        },
    )

    assert call.result.status is ExecutionStatus.INVALID
    assert call.result.error_code == "native_only_transformation_forbidden"



def test_run_sql_allows_an_aggregate_filter_clause() -> None:
    call = run_sql(
        SqlToolRequest(
            inputs=("t1",),
            query="SELECT COUNT(*) FILTER (WHERE rate < 9) AS n, MAX(rate) AS top FROM t1",
        ),
        tables={"t1": _table()},
    )
    assert call.result.status is ExecutionStatus.OK
    assert call.verified.execution.rows == ({"n": 4, "top": 10.0},)

def test_run_sql_refuses_a_policy_violation_through_the_boundary() -> None:
    call = run_sql(
        SqlToolRequest(inputs=("t1",), query="SELECT * FROM t1; SELECT * FROM t1"),
        tables={"t1": _table()},
    )
    assert call.result.status is ExecutionStatus.INVALID
    assert call.result.error_code == "sql_multiple_statements"


def test_run_sql_refuses_a_many_to_many_join() -> None:
    left = pa.table({"k": [1, 2], "v": [10, 20]})
    right = pa.table({"k": [1, 1], "w": [100, 200]})
    call = run_sql(
        SqlToolRequest(
            inputs=("t1", "t2"), query="SELECT * FROM t1 INNER JOIN t2 ON t1.k = t2.k"
        ),
        tables={"t1": left, "t2": right},
    )
    assert call.result.status is ExecutionStatus.INVALID
    assert call.result.error_code == "sql_join_many_to_many_unsupported"


# =============================================================================
# tools/catalog.py boundary
# =============================================================================


def test_catalog_search_is_bounded_and_ranked() -> None:
    catalog = load_catalog(ROOT)
    call = run_catalog(
        CatalogToolRequest(operation="search", query="kredi", limit=3), catalog=catalog, repo_root=ROOT
    )
    # A broad word ties several series: the search still answers, but as
    # candidates to narrow down rather than a single resolved series.
    assert call.result.status in (ExecutionStatus.OK, ExecutionStatus.INCONCLUSIVE)
    assert call.result.summary["result_count"] <= 3
    assert all("id" in row for row in call.rows)


def test_catalog_describe_returns_only_the_named_ids() -> None:
    catalog = load_catalog(ROOT)
    call = run_catalog(
        CatalogToolRequest(operation="describe", series_ids=(NPL, "ghost.series")),
        catalog=catalog,
        repo_root=ROOT,
    )
    assert call.result.status is ExecutionStatus.OK
    assert [row["id"] for row in call.rows] == [NPL]


# =============================================================================
# Agent integration: real lakehouse fetch, real sql tool, real artifact store
# =============================================================================


class _FetchThenCount:
    """Turn 1: plan (a table deliverable and a summary deliverable). Turn 2:
    `lakehouse` fetch. Turn 3: `sql` count over the table it just published,
    referenced by the `table_ref` that step's own observation carries.
    Turn 4+: answer."""

    def __init__(self, fetch: ToolAgentAction, column: str) -> None:
        self._fetch = fetch
        self._column = column
        self._stage = 0

    def plan(self, **kwargs: object):
        self._stage += 1
        if self._stage == 1:
            plan = AnalysisPlan(
                question_summary_tr="Kaç ay arttığını say",
                deliverables=(
                    DeliverableSpec(id="ham_tablo", description_tr="Ham tablo", kind="table"),
                    DeliverableSpec(id="sayim", description_tr="Kaç ay arttı", kind="summary"),
                ),
                steps=(
                    PlannedStep(id="s1", tool="lakehouse", purpose_tr="Getir", outputs_for=("ham_tablo",)),
                    PlannedStep(id="s2", tool="sql", purpose_tr="Sayım", outputs_for=("sayim",)),
                ),
            )
            return PlanAgentAction(thought_tr="Plan", goal_tr="Plan", plan=plan)
        if self._stage == 2:
            return self._fetch
        if self._stage == 3:
            observations = kwargs.get("observations", ())
            fetch_obs = next(o for o in observations if o.action == "lakehouse")
            ref = fetch_obs.table_ref
            return ToolAgentAction(
                action="sql",
                thought_tr="Artan ay sayısını sayıyorum",
                goal_tr="Sayım",
                planned_step_id="s2",
                outputs_for=("sayim",),
                arguments={
                    "inputs": [ref],
                    "query": (
                        f"WITH d AS (SELECT {self._column} - LAG({self._column}) "
                        f"OVER (ORDER BY period) AS delta FROM {ref}) "
                        "SELECT COUNT(*) AS increased FROM d WHERE delta > 0"
                    ),
                },
            )
        return AnswerAgentAction(thought_tr="Bitti", goal_tr="Cevapla")


def test_g02_sql_count_over_a_fetched_table_is_a_summary_that_leaves_the_table_untouched(
    tmp_path: Path,
) -> None:
    runtime = make_runtime(tmp_path)
    fetch = ToolAgentAction(
        action="lakehouse",
        thought_tr="Tabloyu getiriyorum",
        goal_tr="Ham tablo",
        planned_step_id="s1",
        outputs_for=("ham_tablo",),
        arguments={"series_ids": [NPL], "start_month": "2021-01", "end_month": "2021-06"},
    )
    result = run_agent(
        "npl kaç ay arttı", planner=_FetchThenCount(fetch, NPL_COL), runtime=runtime, budget=AgentBudget()
    )

    sql_obs = next(o for o in result.transcript if o.action == "sql")
    assert sql_obs.status is ExecutionStatus.OK
    assert sql_obs.table_ref is None  # summary query: no new table published
    assert sql_obs.verified_answer_tr is not None
    assert result.answer.status is ExecutionStatus.OK


def test_g03_g04_sql_append_preserves_prior_columns_across_two_extensions(
    tmp_path: Path,
) -> None:
    """G03/G04: a `sql` step that adds a column to the working table (a
    stand-in for TÜFE-deflation, then a further KFE-style column) must keep
    every earlier column and row exactly as published."""

    runtime = make_runtime(tmp_path)
    fetch = ToolAgentAction(
        action="lakehouse",
        thought_tr="Tabloyu getiriyorum",
        goal_tr="Ham tablo",
        planned_step_id="s1",
        outputs_for=("ham_tablo",),
        arguments={"series_ids": [NPL], "start_month": "2021-01", "end_month": "2021-06"},
    )
    result = run_agent(
        "npl tablosunu genişlet", planner=_AppendTwice(fetch, NPL_COL), runtime=runtime, budget=AgentBudget()
    )

    sql_obs = [o for o in result.transcript if o.action == "sql"]
    assert len(sql_obs) == 2
    assert all(o.status is ExecutionStatus.OK for o in sql_obs)
    assert sql_obs[0].table_ref is not None
    assert sql_obs[1].table_ref is not None
    assert result.answer.status is ExecutionStatus.OK

    table_refs = [a for a in result.answer.artifacts if a.kind == "table"]
    latest = runtime.artifact_store.load(
        ActiveArtifactRef(artifact_id=table_refs[-1].artifact_id, version=table_refs[-1].version)
    )
    assert NPL_COL in latest.columns
    assert f"{NPL_COL}_delta" in latest.columns
    assert f"{NPL_COL}_delta_sq" in latest.columns


class _AppendTwice:
    def __init__(self, fetch: ToolAgentAction, column: str) -> None:
        self._fetch = fetch
        self._column = column
        self._stage = 0

    def plan(self, **kwargs: object):
        self._stage += 1
        if self._stage == 1:
            plan = AnalysisPlan(
                question_summary_tr="Tabloyu iki adımda genişlet",
                deliverables=(
                    DeliverableSpec(id="ham_tablo", description_tr="Ham tablo", kind="table"),
                    DeliverableSpec(id="delta_tablo", description_tr="Fark eklendi", kind="table"),
                    DeliverableSpec(id="sq_tablo", description_tr="Kare eklendi", kind="table"),
                ),
                steps=(
                    PlannedStep(id="s1", tool="lakehouse", purpose_tr="Getir", outputs_for=("ham_tablo",)),
                    PlannedStep(id="s2", tool="sql", purpose_tr="Fark ekle", outputs_for=("delta_tablo",)),
                    PlannedStep(id="s3", tool="sql", purpose_tr="Kare ekle", outputs_for=("sq_tablo",)),
                ),
            )
            return PlanAgentAction(thought_tr="Plan", goal_tr="Plan", plan=plan)
        if self._stage == 2:
            return self._fetch
        if self._stage == 3:
            observations = kwargs.get("observations", ())
            fetch_obs = next(o for o in observations if o.action == "lakehouse")
            ref = fetch_obs.table_ref
            return ToolAgentAction(
                action="sql",
                thought_tr="Fark sütunu ekliyorum",
                goal_tr="Fark",
                planned_step_id="s2",
                outputs_for=("delta_tablo",),
                arguments={
                    "inputs": [ref],
                    "query": (
                        f"SELECT *, {self._column} - LAG({self._column}) "
                        f"OVER (ORDER BY period) AS {self._column}_delta FROM {ref}"
                    ),
                    "preserve_current_table": True,
                },
            )
        if self._stage == 4:
            observations = kwargs.get("observations", ())
            sql_obs = next(o for o in observations if o.action == "sql")
            ref = sql_obs.table_ref
            return ToolAgentAction(
                action="sql",
                thought_tr="Kare sütunu ekliyorum",
                goal_tr="Kare",
                planned_step_id="s3",
                outputs_for=("sq_tablo",),
                arguments={
                    "inputs": [ref],
                    "query": f"SELECT *, {self._column}_delta * {self._column}_delta AS {self._column}_delta_sq FROM {ref}",
                    "preserve_current_table": True,
                },
            )
        return AnswerAgentAction(thought_tr="Bitti", goal_tr="Cevapla")


def test_g05_sql_joins_two_separately_fetched_sources_without_key_duplication(
    tmp_path: Path,
) -> None:
    """G05: three sources / two series from one source, no key duplication --
    exercised here with two separate `lakehouse` fetches joined by `sql`."""

    runtime = make_runtime(tmp_path)
    fetch_a = ToolAgentAction(
        action="lakehouse",
        thought_tr="Birinci seriyi getiriyorum",
        goal_tr="Tablo A",
        planned_step_id="s1",
        outputs_for=("tablo_a",),
        arguments={"series_ids": [NPL], "start_month": "2021-01", "end_month": "2021-06"},
    )
    fetch_b = ToolAgentAction(
        action="lakehouse",
        thought_tr="İkinci seriyi getiriyorum",
        goal_tr="Tablo B",
        planned_step_id="s2",
        outputs_for=("tablo_b",),
        arguments={"series_ids": [TOTAL_CREDIT], "start_month": "2021-01", "end_month": "2021-06"},
    )

    class JoinTwoFetches:
        def __init__(self) -> None:
            self._stage = 0

        def plan(self, **kwargs: object):
            self._stage += 1
            if self._stage == 1:
                plan = AnalysisPlan(
                    question_summary_tr="İki kaynağı birleştir",
                    deliverables=(
                        DeliverableSpec(id="tablo_a", description_tr="A", kind="table"),
                        DeliverableSpec(id="tablo_b", description_tr="B", kind="table"),
                        DeliverableSpec(id="birlesik", description_tr="Birleşik", kind="table"),
                    ),
                    steps=(
                        PlannedStep(id="s1", tool="lakehouse", purpose_tr="A", outputs_for=("tablo_a",)),
                        PlannedStep(id="s2", tool="lakehouse", purpose_tr="B", outputs_for=("tablo_b",)),
                        PlannedStep(id="s3", tool="sql", purpose_tr="Birleştir", outputs_for=("birlesik",)),
                    ),
                )
                return PlanAgentAction(thought_tr="Plan", goal_tr="Plan", plan=plan)
            if self._stage == 2:
                return fetch_a
            if self._stage == 3:
                return fetch_b
            if self._stage == 4:
                observations = kwargs.get("observations", ())
                refs = [o.table_ref for o in observations if o.action == "lakehouse"]
                return ToolAgentAction(
                    action="sql",
                    thought_tr="İki tabloyu period üzerinden birleştiriyorum",
                    goal_tr="Birleşik tablo",
                    planned_step_id="s3",
                    outputs_for=("birlesik",),
                    arguments={
                        "inputs": refs,
                        "query": (
                            f"SELECT a.period, a.{NPL_COL}, b.{TOTAL_CREDIT_COL} "
                            f"FROM {refs[0]} a INNER JOIN {refs[1]} b ON a.period = b.period"
                        ),
                        # The join keeps every row/column `fetch_b`'s table
                        # (the currently active one) already had, so it may
                        # legitimately become the new working table.
                        "preserve_current_table": True,
                    },
                )
            return AnswerAgentAction(thought_tr="Bitti", goal_tr="Cevapla")

    result = run_agent(
        "iki seriyi birleştir", planner=JoinTwoFetches(), runtime=runtime, budget=AgentBudget()
    )
    sql_obs = next(o for o in result.transcript if o.action == "sql")
    assert sql_obs.status is ExecutionStatus.OK
    assert result.answer.status is ExecutionStatus.OK


def test_sql_step_referencing_an_unpublished_ref_is_refused_and_the_run_continues(
    tmp_path: Path,
) -> None:
    runtime = make_runtime(tmp_path)

    class GhostRefPlanner:
        def __init__(self) -> None:
            self._stage = 0

        def plan(self, **kwargs: object):
            self._stage += 1
            if self._stage == 1:
                plan = AnalysisPlan(
                    question_summary_tr="Hayalet ref testi",
                    deliverables=(
                        DeliverableSpec(id="ham_tablo", description_tr="Ham tablo", kind="table"),
                        DeliverableSpec(id="d1", description_tr="d1", kind="summary"),
                    ),
                    steps=(
                        PlannedStep(id="s0", tool="lakehouse", purpose_tr="Getir", outputs_for=("ham_tablo",)),
                        PlannedStep(id="s1", tool="sql", purpose_tr="Sorgu", outputs_for=("d1",)),
                    ),
                )
                return PlanAgentAction(thought_tr="Plan", goal_tr="Plan", plan=plan)
            if self._stage == 2:
                return ToolAgentAction(
                    action="lakehouse",
                    thought_tr="Tabloyu getiriyorum",
                    goal_tr="Ham tablo",
                    planned_step_id="s0",
                    outputs_for=("ham_tablo",),
                    arguments={"series_ids": [NPL], "start_month": "2021-01", "end_month": "2021-06"},
                )
            if self._stage == 3:
                # "t99" was never assigned by any earlier step's own observation.
                return ToolAgentAction(
                    action="sql",
                    thought_tr="Var olmayan bir tabloyu okumaya çalışıyorum",
                    goal_tr="Sorgu",
                    planned_step_id="s1",
                    outputs_for=("d1",),
                    arguments={"inputs": ["t99"], "query": "SELECT * FROM t99"},
                )
            return StopAgentAction(
                thought_tr="Devam edemiyorum", goal_tr="Dur", reason_code="no_matching_data"
            )

    result = run_agent(
        "hayalet ref", planner=GhostRefPlanner(), runtime=runtime, budget=AgentBudget()
    )
    refused = next(o for o in result.transcript if o.action == "sql")
    assert refused.status is ExecutionStatus.INVALID
    assert refused.error_code == "unknown_table_ref"
    assert result.answer.status is ExecutionStatus.INCONCLUSIVE


def _document_table(runtime, cells: list[tuple[str, str]]) -> ActiveArtifactRef:
    """Publish a two-column document table the way the document tool does."""

    url = "https://fixture.test/doc"
    rows = "".join(f"<tr><td>{period}</td><td>{value}</td></tr>" for period, value in cells)
    body = f"<html><body><table><tr><th>period</th><th>value</th></tr>{rows}</table></body></html>"

    class _Transport:
        def get(self, url: str, **kwargs: object) -> TransportResponse:
            return TransportResponse(status=200, headers={"content-type": "text/html"}, body=body.encode())

    fetched = run_web_url(
        WebUrlArgs(url=url),
        fetcher=SafeFetcher(transport=_Transport(), test_allowed_urls=frozenset({url})),
        store=runtime.artifact_store,
        run_id="sql-doc-test",
    )
    extracted = run_document(
        DocumentToolRequest(operation="extract", input_ref="doc1", target="değer", table_id="table1"),
        document_ref=fetched.artifact.ref,
        store=runtime.artifact_store,
        run_id="sql-doc-test",
    )
    assert extracted.table is not None
    return ActiveArtifactRef(artifact_id=extracted.table.artifact_id, version=extracted.table.version)


def _sql_action(query: str) -> ToolAgentAction:
    return ToolAgentAction(
        action="sql",
        thought_tr="Belge değerini topluyorum",
        goal_tr="Toplam",
        planned_step_id="s1",
        outputs_for=("toplam",),
        arguments={"inputs": ["t1"], "query": query},
    )


def test_sql_over_ambiguous_document_cells_is_not_a_verified_answer(tmp_path: Path) -> None:
    runtime = make_runtime(tmp_path)
    ref = _document_table(runtime, [("2024-01", "1.234"), ("2024-02", "2.345.678")])

    outcome = execute_action(
        _sql_action("SELECT SUM(value) AS total FROM t1"),
        step_index=1,
        active=None,
        runtime=runtime,
        budget=AgentBudget(),
        run_id="sql-doc-test",
        table_refs={"t1": ref},
    )

    assert outcome.observation.status is ExecutionStatus.INCONCLUSIVE
    assert outcome.observation.error_code == "uncertain_source_cells"
    assert outcome.observation.verified_answer_tr is None


def test_sql_not_reading_the_ambiguous_column_stays_verified(tmp_path: Path) -> None:
    runtime = make_runtime(tmp_path)
    ref = _document_table(runtime, [("2024-01", "1.234"), ("2024-02", "2.345.678")])

    outcome = execute_action(
        _sql_action("SELECT COUNT(period) AS months FROM t1"),
        step_index=1,
        active=None,
        runtime=runtime,
        budget=AgentBudget(),
        run_id="sql-doc-test",
        table_refs={"t1": ref},
    )

    assert outcome.observation.status is ExecutionStatus.OK
    assert outcome.observation.verified_answer_tr is not None


def test_single_row_answer_null_from_a_blank_document_cell_is_not_verified(tmp_path: Path) -> None:
    runtime = make_runtime(tmp_path)
    ref = _document_table(runtime, [("2024-01", "100"), ("2024-02", "")])

    outcome = execute_action(
        _sql_action(
            "SELECT MAX(CASE WHEN period = '2024-02' THEN value END) - "
            "MAX(CASE WHEN period = '2024-01' THEN value END) AS change FROM t1"
        ),
        step_index=1,
        active=None,
        runtime=runtime,
        budget=AgentBudget(),
        run_id="sql-doc-test",
        table_refs={"t1": ref},
    )

    assert outcome.observation.status is ExecutionStatus.INCONCLUSIVE
    assert outcome.observation.verified_answer_tr is None


def test_join_that_matches_no_rows_is_not_a_verified_answer(tmp_path: Path) -> None:
    runtime = make_runtime(tmp_path)
    left = _document_table(runtime, [("2025 Aralık", "100")])
    right = _document_table(runtime, [("2025-12", "100")])

    outcome = execute_action(
        ToolAgentAction(
            action="sql",
            thought_tr="Karşılaştırıyorum",
            goal_tr="Karşılaştırma",
            planned_step_id="s1",
            outputs_for=("toplam",),
            arguments={
                "inputs": ["t1", "t2"],
                "query": "SELECT a.value - b.value AS fark FROM t1 a JOIN t2 b ON a.period = b.period",
            },
        ),
        step_index=1,
        active=None,
        runtime=runtime,
        budget=AgentBudget(),
        run_id="sql-doc-test",
        table_refs={"t1": left, "t2": right},
    )

    assert outcome.observation.status is ExecutionStatus.INCONCLUSIVE
    assert outcome.observation.error_code == "sql_join_no_matches"
    assert outcome.observation.verified_answer_tr is None


def test_single_row_answer_with_a_null_value_is_not_verified(tmp_path: Path) -> None:
    runtime = make_runtime(tmp_path)
    ref = _document_table(runtime, [("2024-01", "100"), ("2024-02", "110")])

    outcome = execute_action(
        _sql_action(
            "SELECT MAX(CASE WHEN period = '2024-13' THEN value END) AS missing_month, "
            "MAX(value) AS top FROM t1"
        ),
        step_index=1,
        active=None,
        runtime=runtime,
        budget=AgentBudget(),
        run_id="sql-doc-test",
        table_refs={"t1": ref},
    )

    assert outcome.observation.status is ExecutionStatus.INCONCLUSIVE
    assert outcome.observation.error_code == "sql_result_null"
    assert outcome.observation.verified_answer_tr is None


def test_multi_row_sql_summary_shows_every_row_in_the_answer(tmp_path: Path) -> None:
    runtime = make_runtime(tmp_path)
    ref = _document_table(runtime, [("2024-01", "100"), ("2024-02", "110"), ("2024-03", "125")])

    outcome = execute_action(
        _sql_action(
            "SELECT period, value - LAG(value) OVER (ORDER BY period) AS artis FROM t1 ORDER BY period"
        ),
        step_index=1,
        active=None,
        runtime=runtime,
        budget=AgentBudget(),
        run_id="sql-doc-test",
        table_refs={"t1": ref},
    )

    answer = outcome.observation.verified_answer_tr
    assert answer is not None
    # Rendered for a reader: the period bare, the alias as a label, Turkish numbers.
    assert "2024-02; artis 10" in answer
    assert "2024-03; artis 15" in answer


def test_lag_ordered_by_a_non_unique_key_is_refused(tmp_path: Path) -> None:
    runtime = make_runtime(tmp_path)
    ref = _document_table(runtime, [("Sektör", "100"), ("Sektör", "110")])

    outcome = execute_action(
        _sql_action("SELECT value - LAG(value) OVER (ORDER BY period) AS artis FROM t1"),
        step_index=1,
        active=None,
        runtime=runtime,
        budget=AgentBudget(),
        run_id="sql-doc-test",
        table_refs={"t1": ref},
    )

    assert outcome.observation.error_code == "sql_offset_window_order_not_unique"


def test_wide_sql_result_keeps_a_summary_with_a_shorter_stated_preview() -> None:
    wide = pa.table({f"very_long_descriptive_column_name_{index:02d}": [1.0, 2.0, 3.0] for index in range(12)})

    call = run_sql(SqlToolRequest(inputs=("t1",), query="SELECT * FROM t1"), tables={"t1": wide})

    assert call.result.status is ExecutionStatus.OK
    assert call.result.summary["row_count"] == 3
    assert call.result.summary["preview_rows_shown"] < 3
    assert len(call.result.summary["preview"]) == call.result.summary["preview_rows_shown"]


# =============================================================================
# subset_current_table: narrowing the working table
# =============================================================================


class _FetchThenSubset:
    """Fetches two series, then narrows the table with one `sql` subset query."""

    def __init__(self, fetch: ToolAgentAction, query: str) -> None:
        self._fetch = fetch
        self._query = query
        self._stage = 0

    def plan(self, **kwargs: object):
        self._stage += 1
        if self._stage == 1:
            plan = AnalysisPlan(
                question_summary_tr="Tabloyu daralt",
                deliverables=(
                    DeliverableSpec(id="ham_tablo", description_tr="Ham tablo", kind="table"),
                    DeliverableSpec(id="dar_tablo", description_tr="Daraltılmış tablo", kind="table"),
                ),
                steps=(
                    PlannedStep(id="s1", tool="lakehouse", purpose_tr="Getir", outputs_for=("ham_tablo",)),
                    PlannedStep(id="s2", tool="sql", purpose_tr="Daralt", outputs_for=("dar_tablo",)),
                ),
            )
            return PlanAgentAction(thought_tr="Plan", goal_tr="Plan", plan=plan)
        if self._stage == 2:
            return self._fetch
        if self._stage == 3:
            observations = kwargs.get("observations", ())
            ref = next(o for o in observations if o.action == "lakehouse").table_ref
            return ToolAgentAction(
                action="sql",
                thought_tr="Tabloyu daraltıyorum",
                goal_tr="Daralt",
                planned_step_id="s2",
                outputs_for=("dar_tablo",),
                arguments={
                    "inputs": [ref],
                    "query": self._query.format(ref=ref),
                    "subset_current_table": True,
                },
            )
        if self._stage == 4:
            return AnswerAgentAction(thought_tr="Bitti", goal_tr="Cevapla")
        return StopAgentAction(thought_tr="Dur", goal_tr="Dur", reason_code="missing_context")


def _two_series_fetch() -> ToolAgentAction:
    return ToolAgentAction(
        action="lakehouse",
        thought_tr="Tabloyu getiriyorum",
        goal_tr="Ham tablo",
        planned_step_id="s1",
        outputs_for=("ham_tablo",),
        arguments={
            "series_ids": [NPL, TOTAL_CREDIT],
            "start_month": "2021-01",
            "end_month": "2021-06",
        },
    )


def test_a_subset_query_drops_a_column_and_filters_rows_into_the_working_table(
    tmp_path: Path,
) -> None:
    # Measured live (demo chain, 2026-09-23): "pay sütununu kaldır" had no
    # way to publish a narrower table -- preserve_current_table refused the
    # dropped column and a plain query publishes no table at all.
    runtime = make_runtime(tmp_path)
    result = run_agent(
        "yalnız npl kalsın, Mart-Haziran",
        planner=_FetchThenSubset(
            _two_series_fetch(),
            f"SELECT period, {NPL_COL} FROM {{ref}} WHERE period >= '2021-03'",
        ),
        runtime=runtime,
        budget=AgentBudget(),
    )

    sql_obs = next(o for o in result.transcript if o.action == "sql")
    assert sql_obs.status is ExecutionStatus.OK
    assert sql_obs.table_ref is not None
    assert result.answer.status is ExecutionStatus.OK
    table = [a for a in result.answer.artifacts if a.kind == "table"][-1]
    latest = runtime.artifact_store.load(
        ActiveArtifactRef(artifact_id=table.artifact_id, version=table.version)
    )
    assert TOTAL_CREDIT_COL not in latest.columns
    assert NPL_COL in latest.columns
    assert [row["period"] for row in latest.rows] == ["2021-03", "2021-04", "2021-05", "2021-06"]


def test_a_subset_query_that_changes_values_is_refused(tmp_path: Path) -> None:
    runtime = make_runtime(tmp_path)
    result = run_agent(
        "npl'yi ikiye katla",
        planner=_FetchThenSubset(
            _two_series_fetch(),
            f"SELECT period, {NPL_COL} * 2 AS {NPL_COL} FROM {{ref}}",
        ),
        runtime=runtime,
        budget=AgentBudget(max_consecutive_unproductive=1),
    )

    sql_obs = next(o for o in result.transcript if o.action == "sql")
    assert sql_obs.status is ExecutionStatus.INVALID
    assert sql_obs.error_code == "table_subset_violated"
    assert sql_obs.table_ref is None


def test_a_subset_query_may_not_add_a_column() -> None:
    from peanottsmor.agent.sql_bridge import TablePreservationError, check_table_subset

    parent = _table()
    result = parent.append_column("double", pa.array([1.0] * parent.num_rows))

    try:
        check_table_subset(parent=parent, result=result)
    except TablePreservationError as exc:
        assert exc.error_code == "table_subset_violated"
        assert "preserve_current_table" in str(exc)
    else:
        raise AssertionError("a new column passed as a subset")


def test_both_table_modes_at_once_are_rejected() -> None:
    import pytest
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        SqlToolRequest(
            inputs=("t1",),
            query="SELECT * FROM t1",
            preserve_current_table=True,
            subset_current_table=True,
        )


class _JoinOntoTheEarlierTable:
    """t1 = NPL, t2 = total credit (now active), then a join that extends t1."""

    def __init__(self) -> None:
        self._stage = 0

    def _fetch(self, step: str, series: str) -> ToolAgentAction:
        return ToolAgentAction(
            action="lakehouse",
            thought_tr="Getiriyorum",
            goal_tr="Tablo",
            planned_step_id=step,
            outputs_for=(f"{step}_tablo",),
            arguments={"series_ids": [series], "start_month": "2021-01", "end_month": "2021-06"},
        )

    def plan(self, **kwargs: object):
        self._stage += 1
        if self._stage == 1:
            plan = AnalysisPlan(
                question_summary_tr="Önceki tabloya dış tabloyu ekle",
                deliverables=(
                    DeliverableSpec(id="s1_tablo", description_tr="Ana tablo", kind="table"),
                    DeliverableSpec(id="s2_tablo", description_tr="Dış tablo", kind="table"),
                    DeliverableSpec(id="s3_tablo", description_tr="Birleşik tablo", kind="table"),
                ),
                steps=(
                    PlannedStep(id="s1", tool="lakehouse", purpose_tr="Ana", outputs_for=("s1_tablo",)),
                    PlannedStep(id="s2", tool="lakehouse", purpose_tr="Dış", outputs_for=("s2_tablo",)),
                    PlannedStep(id="s3", tool="sql", purpose_tr="Birleştir", outputs_for=("s3_tablo",)),
                ),
            )
            return PlanAgentAction(thought_tr="Plan", goal_tr="Plan", plan=plan)
        if self._stage == 2:
            return self._fetch("s1", NPL)
        if self._stage == 3:
            return self._fetch("s2", TOTAL_CREDIT)
        if self._stage == 4:
            refs = [o.table_ref for o in kwargs.get("observations", ()) if o.action == "lakehouse"]
            main, other = refs[0], refs[1]
            return ToolAgentAction(
                action="sql",
                thought_tr="Birleştiriyorum",
                goal_tr="Birleşik",
                planned_step_id="s3",
                outputs_for=("s3_tablo",),
                arguments={
                    "inputs": [main, other],
                    "query": (
                        f"SELECT {main}.*, {other}.{TOTAL_CREDIT_COL} AS dis_deger "
                        f"FROM {main} LEFT JOIN {other} ON {main}.period = {other}.period"
                    ),
                    "preserve_current_table": True,
                },
            )
        return AnswerAgentAction(thought_tr="Bitti", goal_tr="Cevapla")


def test_a_join_that_extends_an_earlier_input_is_kept_though_another_table_is_active(
    tmp_path: Path,
) -> None:
    # Measured live (2026-09-23): extracting a URL's rate table made it the
    # active table, and the join that kept every row and column of the
    # session's loan table was refused for dropping the rate table's columns.
    runtime = make_runtime(tmp_path)
    result = run_agent(
        "dış tabloyu ana tabloya ekle",
        planner=_JoinOntoTheEarlierTable(),
        runtime=runtime,
        budget=AgentBudget(),
    )

    sql_obs = next(o for o in result.transcript if o.action == "sql")
    assert sql_obs.status is ExecutionStatus.OK, sql_obs.warnings_tr
    assert sql_obs.table_ref is not None
    table = next(
        a for a in result.answer.artifacts if a.artifact_id == sql_obs.artifact_ids[0]
    )
    joined = runtime.artifact_store.load(
        ActiveArtifactRef(artifact_id=table.artifact_id, version=table.version)
    )
    assert NPL_COL in joined.columns
    assert "dis_deger" in joined.columns


def test_decision_dated_rates_carry_forward_to_every_month_of_a_monthly_table() -> None:
    # Measured live (2026-09-23): a TCMB policy rate page lists decision
    # dates, not months; aligning it to a monthly loan table needs the month
    # key, the month's last decision, and the rate carried to months with none.
    loans = pa.table(
        {
            "period": ["2025-01", "2025-02", "2025-03", "2025-04", "2025-05", "2025-06"],
            "loans": [1.0, 2.0, 3.0, 4.0, 5.0, 6.0],
        }
    )
    decisions = pa.table(
        {
            "tarih": ["2024-12-12", "2025-02-23", "2025-03-06", "2025-03-20", "2025-04-17"],
            "borc_verme": [47.5, 45.0, 42.5, 41.0, 46.0],
        }
    )
    query = """
    WITH karar AS (
      SELECT STRFTIME(CAST(tarih AS DATE), '%Y-%m') AS period,
             CAST(tarih AS DATE) AS gun, borc_verme FROM t2
    ),
    ay_sonu AS (SELECT period, ARG_MAX(borc_verme, gun) AS faiz FROM karar GROUP BY period),
    dolu AS (
      SELECT t1.period,
             COALESCE(
               LAST_VALUE(ay_sonu.faiz IGNORE NULLS) OVER (
                 ORDER BY t1.period ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
               ),
               (SELECT ARG_MAX(faiz, period) FROM ay_sonu
                WHERE period < (SELECT MIN(period) FROM t1))
             ) AS politika_faizi
      FROM t1 LEFT JOIN ay_sonu ON t1.period = ay_sonu.period
    )
    SELECT t1.*, dolu.politika_faizi FROM t1 LEFT JOIN dolu ON t1.period = dolu.period
    ORDER BY t1.period
    """

    call = run_sql(
        SqlToolRequest(inputs=("t1", "t2"), query=query, preserve_current_table=True),
        tables={"t1": loans, "t2": decisions},
    )

    assert call.result.status is ExecutionStatus.OK, call.result.warnings_tr
    assert [row["politika_faizi"] for row in call.verified.execution.rows] == [
        47.5,  # January: no decision, December's carried in
        45.0,
        41.0,  # March: the later of two decisions
        46.0,
        46.0,
        46.0,
    ]
