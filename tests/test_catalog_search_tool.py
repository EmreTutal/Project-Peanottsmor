from __future__ import annotations

from pathlib import Path

from peanottsmor.agent.contracts import AgentBudget, ToolAgentAction
from peanottsmor.agent.executor import execute_action
from peanottsmor.contracts import ExecutionStatus
from peanottsmor.tools import CatalogSearchRequest, run_catalog_search
from peanottsmor.tools.boundary import SUMMARY_BYTE_LIMIT

ROOT = Path(__file__).resolve().parents[1]


def test_catalog_search_returns_one_governed_exact_candidate() -> None:
    call = run_catalog_search(
        CatalogSearchRequest(
            query="takipteki alacaklar",
            start_month="2021-01",
            end_month="2026-06",
            source="bddk",
        ),
        repo_root=ROOT,
    )

    assert call.result.status is ExecutionStatus.OK
    assert call.result.summary["verdict"] == "exact"
    candidates = call.result.summary["candidates"]
    assert isinstance(candidates, list) and len(candidates) == 1
    assert candidates[0]["series_id"] == "bddk.nonperforming_loans.month_end"
    assert "dataset_id" not in candidates[0]


def test_catalog_search_none_is_inconclusive_not_a_tool_error() -> None:
    call = run_catalog_search(
        CatalogSearchRequest(query="mars kolonisi tarım rekoltesi"),
        repo_root=ROOT,
    )

    assert call.result.status is ExecutionStatus.INCONCLUSIVE
    assert call.result.error_code is None
    assert call.result.summary["verdict"] == "none"
    assert call.result.summary["candidates"] == []


def test_catalog_search_summary_stays_inside_model_boundary() -> None:
    call = run_catalog_search(
        CatalogSearchRequest(query="toplam kredi", top_k=5),
        repo_root=ROOT,
    )

    encoded = call.result.model_dump_json().encode("utf-8")
    assert "dropped_keys" not in call.result.summary
    # The boundary measures the summary alone; the whole envelope may be larger.
    import json

    summary = json.dumps(
        call.result.summary,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    assert len(summary) <= SUMMARY_BYTE_LIMIT
    assert encoded


def test_executor_can_search_then_load_the_selected_series(tmp_path: Path) -> None:
    from support.agent import make_runtime

    runtime = make_runtime(tmp_path)
    budget = AgentBudget()
    search = execute_action(
        ToolAgentAction(
            action="catalog_search",
            thought_tr="Doğru seriyi katalogda arıyorum",
            goal_tr="Tekil seri adayı",
            planned_step_id="search",
            satisfies=("catalog_evidence",),
            arguments={
                "query": "takipteki alacaklar",
                "start_month": "2021-01",
                "end_month": "2023-12",
                "source": "bddk",
            },
        ),
        step_index=1,
        active=None,
        runtime=runtime,
        budget=budget,
        run_id="catalog_search_chain",
    )
    assert search.observation.status is ExecutionStatus.OK
    candidate = search.observation.summary["candidates"][0]

    loaded = execute_action(
        ToolAgentAction(
            action="lakehouse",
            thought_tr="Bulunan seriyi lakehouse tablosuna yüklüyorum",
            goal_tr="Aylık veri tablosu",
            planned_step_id="load",
            satisfies=("table",),
            arguments={
                "series_ids": [candidate["series_id"]],
                "start_month": "2021-01",
                "end_month": "2023-12",
            },
        ),
        step_index=2,
        active=None,
        runtime=runtime,
        budget=budget,
        run_id="catalog_search_chain",
    )
    assert loaded.observation.status is ExecutionStatus.OK
    assert loaded.active is not None
    assert loaded.observation.summary["series_count"] == 1
