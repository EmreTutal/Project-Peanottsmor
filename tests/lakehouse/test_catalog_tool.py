from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from peanottsmor.agent.contracts import AgentBudget, ToolAgentAction
from peanottsmor.agent.executor import execute_action
from peanottsmor.catalog import load_catalog
from peanottsmor.contracts import ExecutionStatus, SeriesMeta
from peanottsmor.tools import CatalogToolRequest, run_catalog
from peanottsmor.tools.boundary import SUMMARY_BYTE_LIMIT

ROOT = Path(__file__).resolve().parents[2]


def _search(**fields: object):
    return run_catalog(
        CatalogToolRequest(operation="search", **fields),
        catalog=load_catalog(ROOT),
        repo_root=ROOT,
    )


def test_catalog_search_returns_one_governed_exact_candidate() -> None:
    call = _search(
        query="takipteki alacaklar",
        start_month="2021-01",
        end_month="2026-06",
        source="bddk",
    )

    assert call.result.status is ExecutionStatus.OK
    assert call.result.summary["verdict"] == "exact"
    results = call.result.summary["results"]
    assert isinstance(results, list) and len(results) == 1
    assert results[0]["id"] == "bddk.nonperforming_loans.month_end"
    assert "dataset_id" not in results[0]


def test_catalog_search_none_is_inconclusive_not_a_tool_error() -> None:
    call = _search(query="mars kolonisi tarım rekoltesi")

    assert call.result.status is ExecutionStatus.INCONCLUSIVE
    assert call.result.error_code is None
    assert call.result.summary["verdict"] == "none"
    assert call.result.summary["results"] == []


def test_catalog_search_summary_stays_inside_model_boundary() -> None:
    call = _search(query="toplam kredi", limit=10)

    assert "dropped_keys" not in call.result.summary
    # The boundary measures the summary alone; the whole envelope may be larger.
    summary = json.dumps(
        call.result.summary,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    assert len(summary) <= SUMMARY_BYTE_LIMIT


def test_executor_can_search_then_load_the_selected_series(tmp_path: Path) -> None:
    from tests.support.agent import make_runtime

    runtime = make_runtime(tmp_path)
    budget = AgentBudget()
    search = execute_action(
        ToolAgentAction(
            action="catalog",
            thought_tr="Doğru seriyi katalogda arıyorum",
            goal_tr="Tekil seri adayı",
            planned_step_id="search",
            arguments={
                "operation": "search",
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
    candidate = search.observation.summary["results"][0]

    loaded = execute_action(
        ToolAgentAction(
            action="lakehouse",
            thought_tr="Bulunan seriyi lakehouse tablosuna yüklüyorum",
            goal_tr="Aylık veri tablosu",
            planned_step_id="load",
            outputs_for=("table",),
            arguments={
                "series_ids": [candidate["id"]],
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


def _long_candidate(index: int):
    from peanottsmor.contracts import CatalogStatus, Frequency, MeasureType
    from peanottsmor.lakehouse.discovery import DiscoveryCandidate

    return DiscoveryCandidate(
        series_id=f"bddk.monthly.8268472ff4563b44.kalkinma_ve_yatirim.vade_{index}",
        name_tr=f"Likidite Durumu - Likidite Yeterlilik Oranı - Kalkınma ve Yatırım - Vade {index}",
        source="bddk",
        frequency=Frequency.MONTHLY,
        grain=Frequency.MONTHLY,
        unit="percent",
        measure_type=MeasureType.RATIO,
        coverage_start="2021-01",
        coverage_end="2026-06",
        status=CatalogStatus.READY,
        catalog_revision="test",
        match_basis="name",
        score=1.5,
    )


def _digest(discovery):
    from peanottsmor.tools.catalog import _candidate_row, _search_summary

    rows = tuple(_candidate_row(item) for item in discovery.candidates)
    return _search_summary(discovery, rows)


def test_an_ambiguous_search_fits_the_summary_and_counts_what_it_left_out() -> None:
    """Measured live: five long tied BDDK names plus a reason listing every
    tied series came to 2.5 KB, the boundary dropped the digest whole, and the
    agent saw no candidate at all."""

    from peanottsmor.lakehouse.discovery import DiscoveryResult
    from peanottsmor.tools.boundary import summary_bytes

    candidates = tuple(_long_candidate(i) for i in range(5))
    summary = _digest(
        DiscoveryResult(
            query_sha256="0" * 64,
            verdict="ambiguous",
            candidates=candidates,
            reason_tr="Birden fazla kayitli seri esit derecede uyuyor: "
            + ", ".join(item.name_tr for item in candidates),
        )
    )

    assert summary_bytes(summary) <= SUMMARY_BYTE_LIMIT
    shown = summary["results"]
    assert 1 <= len(shown) < 5
    # Best-first order is kept and every candidate is either shown or counted.
    assert [item["id"] for item in shown] == [c.series_id for c in candidates[: len(shown)]]
    assert summary["result_count"] == 5
    assert summary["omitted_candidate_count"] == 5 - len(shown)
    assert len(str(summary["reason_tr"])) <= 200


def test_a_search_that_fits_reports_no_omission() -> None:
    from peanottsmor.lakehouse.discovery import DiscoveryResult

    summary = _digest(
        DiscoveryResult(query_sha256="0" * 64, verdict="exact", candidates=(_long_candidate(1),))
    )

    assert len(summary["results"]) == 1
    assert "omitted_candidate_count" not in summary


def test_a_one_phrase_digest_carries_none_of_the_query_form_keys() -> None:
    from peanottsmor.lakehouse.discovery import DiscoveryResult

    summary = _digest(
        DiscoveryResult(query_sha256="0" * 64, verdict="exact", candidates=(_long_candidate(1),))
    )

    assert not {"sorgular", "sorgu_kaynaklari", "exact_kaynagi", "olcu_ipucu", "tanim_farki"} & set(
        summary
    )
    assert "bulan" not in summary["results"][0]


@pytest.mark.parametrize(
    "fields",
    [
        {"operation": "search", "query": "konut kredisi", "alternatives": ["a1", "a2", "a3"]},
        {"operation": "search", "query": "konut kredisi", "alternatives": ["x"]},
        {"operation": "describe", "series_ids": ["evds.cpi"], "alternatives": ["tufe"]},
    ],
)
def test_alternatives_are_at_most_two_real_phrases_and_only_for_search(
    fields: dict[str, object],
) -> None:
    with pytest.raises(ValidationError):
        CatalogToolRequest.model_validate(fields)


def _rate_series(code: str, name: str, description: str, datagroup: str) -> SeriesMeta:
    return SeriesMeta(
        series_id=f"evds.{code}",
        source="evds",
        source_series_code=code,
        datagroup_code=datagroup,
        name_tr=name,
        description_tr=description,
        aliases=["tasit kredisi tl stok"],
        frequency="monthly",
        measure_type="rate",
        unit="Ağırlıklı ortalama",
        coverage_start="2021-01",
        coverage_end="2026-06",
        catalog_revision="test",
    )


def test_same_named_candidates_carry_the_description_that_tells_them_apart() -> None:
    # EVDS publishes the vehicle loan stock rate twice under one name: once as
    # a bank interest rate, once as a participation-bank profit rate. The data
    # group code alone left the model unable to pick the "faiz" one.
    catalog = (
        _rate_series("TP.BKR.TRY.17", "Taşıt Kredisi (TL, Stok, %)", "Kredi Faiz Oranları (Stok)", "bie_kt210a"),
        _rate_series("TP.KKP.TRY.17", "Taşıt Kredisi (TL,Stok,%)", "Kredi Kâr Oranları (Stok)", "bie_kt210aks"),
    )

    call = run_catalog(
        CatalogToolRequest(operation="search", query="Taşıt Kredisi (TL,Stok,%)"),
        catalog=catalog,
        repo_root=ROOT,
    )

    tanim = {row["id"]: row.get("tanim") for row in call.result.summary["results"]}
    assert tanim == {
        "evds.TP.BKR.TRY.17": "Kredi Faiz Oranları (Stok)",
        "evds.TP.KKP.TRY.17": "Kredi Kâr Oranları (Stok)",
    }


def test_a_candidate_with_a_unique_name_carries_no_description() -> None:
    call = _search(
        query="takipteki alacaklar",
        start_month="2021-01",
        end_month="2026-06",
        source="bddk",
    )

    assert all("tanim" not in row for row in call.result.summary["results"])


class _NeighbourFirstSemantic:
    """Ranks a stock series nearest in meaning, ahead of the word matches."""

    settings = SimpleNamespace(rrf_k=60)

    def rank(self, query, *, allowed=None, family=None):
        return [("bddk.vehicle_loans.month_end", 0.9), ("evds.TP.BKR.TRY.17", 0.8)]


def test_semantic_neighbours_do_not_push_out_the_series_the_words_matched() -> None:
    # Measured live: the fusion let a nearer-in-meaning stock series take a
    # slot from one of two word-matched rates, and its different measure type
    # set `tanim_farki`, which tells the model to stop and ask.
    stock = SeriesMeta(
        series_id="bddk.vehicle_loans.month_end",
        source="bddk",
        source_series_code="vehicle_loans",
        name_tr="Tasit kredileri (ay sonu)",
        frequency="monthly",
        measure_type="stock",
        unit="TRY_million",
        catalog_revision="test",
    )
    catalog = (
        _rate_series("TP.BKR.TRY.17", "Taşıt Kredisi (TL, Stok, %)", "Kredi Faiz Oranları (Stok)", "bie_kt210a"),
        _rate_series("TP.KKP.TRY.17", "Taşıt Kredisi (TL,Stok,%)", "Kredi Kâr Oranları (Stok)", "bie_kt210aks"),
        stock,
    )

    call = run_catalog(
        CatalogToolRequest(operation="search", query="Taşıt Kredisi (TL,Stok,%)", limit=2),
        catalog=catalog,
        repo_root=ROOT,
        semantic=_NeighbourFirstSemantic(),
    )

    summary = call.result.summary
    assert summary["verdict"] == "ambiguous"
    assert {row["id"] for row in summary["results"]} == {
        "evds.TP.BKR.TRY.17",
        "evds.TP.KKP.TRY.17",
    }
    assert "tanim_farki" not in summary
