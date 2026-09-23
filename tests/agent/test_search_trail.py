"""Bir ret cevabı yalnız gerçekten çalışmış aramaları anlatır."""

from __future__ import annotations

from types import SimpleNamespace

import peanottsmor.agent.loop as loop_module
from peanottsmor.agent.completion import CompletionGate
from peanottsmor.agent.contracts import AgentBudget, AgentObservation, StopAgentAction
from peanottsmor.agent.loop import run_agent
from peanottsmor.agent.refusal import explain_refusal
from peanottsmor.agent.search_trail import search_trail_tr
from peanottsmor.contracts import ExecutionStatus
from tests.support.agent import ScriptedPlanner
from tests.support.agent import make_catalogue_free_runtime as make_runtime


def _obs(
    action: str,
    *,
    status: ExecutionStatus = ExecutionStatus.INCONCLUSIVE,
    summary: dict[str, object] | None = None,
    error_code: str | None = None,
    step_index: int = 1,
) -> AgentObservation:
    return AgentObservation(
        step_index=step_index,
        action=action,
        thought_tr="t",
        goal_tr="g",
        status=status,
        summary=summary or {},
        error_code=error_code,
    )


def _candidate(series_id: str, name: str, source: str = "bddk") -> dict[str, object]:
    return {"id": series_id, "ad": name, "kaynak": source, "frekans": "monthly"}


def test_no_search_means_no_trail() -> None:
    assert search_trail_tr([]) is None
    assert search_trail_tr([_obs("stop", error_code="no_matching_data")]) is None


def test_an_invalid_catalog_call_is_not_a_search() -> None:
    invalid = _obs("catalog", status=ExecutionStatus.INVALID, error_code="arguments_invalid")

    assert search_trail_tr([invalid]) is None


def test_empty_catalog_search_says_it_searched_and_found_nothing() -> None:
    trail = search_trail_tr(
        [_obs("catalog", summary={"operation": "search", "verdict": "none", "results": []})]
    )

    assert trail == "Veri kataloğunda aradım, ancak sorunuzla eşleşen kayıtlı bir seri çıkmadı."


def test_near_candidates_are_named_with_source_and_frequency() -> None:
    trail = search_trail_tr(
        [
            _obs(
                "catalog",
                summary={
                    "operation": "search",
                    "verdict": "blocked",
                    "results": [
                        _candidate("a", "Konut kredileri"),
                        _candidate("b", "Tüketici kredileri", source="evds"),
                    ],
                },
            )
        ]
    )

    assert trail is not None
    assert "Konut kredileri (BDDK, aylık)" in trail
    assert "Tüketici kredileri (TCMB EVDS, aylık)" in trail


def test_candidates_are_deduplicated_and_capped_across_searches() -> None:
    first = _obs(
        "catalog",
        summary={"operation": "search", "verdict": "none", "results": [_candidate("a", "A"), _candidate("b", "B")]},
    )
    second = _obs(
        "catalog",
        step_index=2,
        summary={"operation": "search", "verdict": "none", "results": [_candidate("a", "A"), _candidate("c", "C"), _candidate("d", "D")]},
    )

    trail = search_trail_tr([first, second])

    assert trail is not None
    assert trail.count("A (BDDK, aylık)") == 1
    assert "D (BDDK" not in trail


def test_ambiguous_search_asks_which_one_was_meant() -> None:
    trail = search_trail_tr(
        [
            _obs(
                "catalog",
                summary={"operation": "search", "verdict": "ambiguous", "results": [_candidate("a", "A"), _candidate("b", "B")]},
            )
        ]
    )

    assert trail is not None
    assert "birden fazla aday" in trail


def test_web_search_outcomes_are_told_apart() -> None:
    unavailable = _obs("web_search", status=ExecutionStatus.ERROR, error_code="search_backend_unavailable")
    empty = _obs("web_search", error_code="search_no_results")
    found = _obs("web_search", status=ExecutionStatus.OK, summary={"candidate_count": 2})

    assert "kullanılamadığı" in (search_trail_tr([unavailable]) or "")
    assert "eşleşen bir kaynak çıkmadı" in (search_trail_tr([empty]) or "")
    assert "aday kaynaklar çıktı" in (search_trail_tr([found]) or "")


def test_failed_url_read_is_reported_but_a_successful_one_is_not() -> None:
    failed = _obs("web_url", status=ExecutionStatus.INVALID, error_code="unsupported_media_type")
    ok = _obs("web_url", status=ExecutionStatus.OK, step_index=2)

    assert "bağlantıdaki" in (search_trail_tr([failed]) or "")
    assert search_trail_tr([failed, ok]) is None


def _evaluate_stop(observations: list[AgentObservation]):
    return CompletionGate().evaluate(
        run_id="run_1",
        plan=None,
        action="stop",
        observations=observations,
        claims=[],
        budget=AgentBudget(),
        reason_code="no_matching_data",
    )


def test_stop_after_a_search_appends_the_trail_to_the_refusal() -> None:
    outcome = _evaluate_stop(
        [
            _obs("catalog", summary={"operation": "search", "verdict": "none", "results": []}),
            _obs("stop", step_index=2, error_code="no_matching_data"),
        ]
    )

    assert outcome.answer_tr.startswith(explain_refusal("no_matching_data"))
    assert "Veri kataloğunda aradım" in outcome.answer_tr


def test_stop_without_a_search_keeps_the_plain_refusal() -> None:
    outcome = _evaluate_stop([_obs("stop", error_code="no_matching_data")])

    assert outcome.answer_tr == explain_refusal("no_matching_data")



def test_a_planner_timeout_does_not_blame_the_catalog_search() -> None:
    ambiguous = {
        "operation": "search",
        "verdict": "ambiguous",
        "results": [
            _candidate("bddk.nonperforming_loans.month_end", "Takipteki alacaklar (ay sonu)"),
            _candidate("finturk.credits.npl", "Il bazinda takipteki alacaklar"),
        ],
    }
    outcome = CompletionGate().evaluate(
        run_id="run_1",
        plan=None,
        action="action_invalid",
        observations=[
            _obs("catalog", summary=ambiguous),
            _obs("parse_error", step_index=2, error_code="planner_timeout"),
        ],
        claims=[],
        budget=AgentBudget(),
        fallback_error_code="planner_timeout",
    )

    assert outcome.error_code == "planner_timeout"
    assert outcome.answer_tr == explain_refusal("planner_timeout")


def _ambiguous_npl_search() -> AgentObservation:
    return _obs(
        "catalog",
        summary={
            "operation": "search",
            "verdict": "ambiguous",
            "tanim_farki": True,
            "results": [
                _candidate("finturk.credits.npl", "Il bazinda takipteki alacaklar"),
                _candidate("finturk.branches.population", "Il bazinda subeye dusen nufus"),
            ],
        },
    )


def test_a_refused_read_of_a_candidate_does_not_ask_which_one_was_meant() -> None:
    trail = search_trail_tr(
        [
            _ambiguous_npl_search(),
            _obs(
                "lakehouse",
                step_index=2,
                error_code="panel_requires_entity",
                summary={"istenen_seriler": ["finturk.credits.npl"]},
            ),
        ]
    )

    assert trail is None


def test_a_refused_read_of_something_else_still_offers_the_candidates() -> None:
    trail = search_trail_tr(
        [
            _ambiguous_npl_search(),
            _obs(
                "lakehouse",
                step_index=2,
                error_code="data_out_of_range",
                summary={"istenen_seriler": ["bddk.total_credit.weekly"]},
            ),
        ]
    )

    assert trail is not None and "Hangisini kastettiğinizi" in trail


def test_a_refused_lakehouse_read_records_the_ids_it_asked_for() -> None:
    from peanottsmor.agent.contracts import ToolAgentAction

    action = ToolAgentAction(
        action="lakehouse",
        thought_tr="t",
        goal_tr="g",
        planned_step_id="s2",
        outputs_for=("d1",),
        arguments={"series_ids": ["finturk.credits.npl"], "start_month": "2024-01", "end_month": "2025-12"},
    )
    refused = _obs("lakehouse", error_code="panel_requires_entity")

    tracked = loop_module._track_series_choice(
        action, refused, catalog_exact_ids=set(), catalog_shown={}
    )

    assert tracked.summary["istenen_seriler"] == ["finturk.credits.npl"]

# --- Döngü: aramadan dönen "veri yok" kararı --------------------------------

def _stop(reason: str = "no_matching_data") -> StopAgentAction:
    return StopAgentAction(thought_tr="Katalogda yok", goal_tr="Durmak", reason_code=reason)


def _fake_search(status: ExecutionStatus, summary: dict[str, object], calls: list[str]):
    def fake(request, *, catalog, repo_root, semantic=None):
        calls.append(request.query)
        return SimpleNamespace(
            result=SimpleNamespace(
                status=status,
                summary=summary,
                error_code=None if status is not ExecutionStatus.ERROR else "tool_crashed",
                warnings_tr=[],
            )
        )

    return fake


def test_a_no_data_stop_without_a_search_searches_once_and_names_neighbours(
    tmp_path, monkeypatch
) -> None:
    calls: list[str] = []
    summary = {"operation": "search", "verdict": "none", "results": [_candidate("a", "Konut kredileri")]}
    monkeypatch.setattr(
        loop_module, "run_catalog", _fake_search(ExecutionStatus.INCONCLUSIVE, summary, calls)
    )

    result = run_agent(
        "kripto para işlem hacmi",
        planner=ScriptedPlanner([_stop()]),
        runtime=make_runtime(tmp_path),
        budget=AgentBudget(),
    )

    assert calls == ["kripto para işlem hacmi"]
    assert [obs.action for obs in result.transcript] == ["catalog", "stop"]
    assert "Konut kredileri (BDDK, aylık)" in result.answer.answer_tr


def test_a_crashed_search_adds_no_claim_of_having_looked(tmp_path, monkeypatch) -> None:
    calls: list[str] = []
    monkeypatch.setattr(
        loop_module, "run_catalog", _fake_search(ExecutionStatus.ERROR, {}, calls)
    )

    result = run_agent(
        "kripto para işlem hacmi",
        planner=ScriptedPlanner([_stop()]),
        runtime=make_runtime(tmp_path),
        budget=AgentBudget(),
    )

    assert calls
    assert [obs.action for obs in result.transcript] == ["stop"]
    assert result.answer.answer_tr == explain_refusal("no_matching_data")


def test_other_stop_reasons_do_not_search(tmp_path, monkeypatch) -> None:
    calls: list[str] = []
    monkeypatch.setattr(
        loop_module, "run_catalog", _fake_search(ExecutionStatus.OK, {}, calls)
    )

    run_agent(
        "önceki tabloya sütun ekle",
        planner=ScriptedPlanner([_stop("missing_context")]),
        runtime=make_runtime(tmp_path),
        budget=AgentBudget(),
    )

    assert calls == []


def test_semantic_only_candidates_are_not_offered_as_choices() -> None:
    """Live run (2026-09-23, "benzin fiyatı"): no word matched, the semantic
    index returned two survey series, and the answer asked the person which of
    them they meant -- as if either were a match."""

    trail = search_trail_tr(
        [
            _obs(
                "catalog",
                summary={
                    "operation": "search",
                    "verdict": "ambiguous",
                    "yalniz_anlamsal": True,
                    "results": [
                        _candidate("evds.TP.X", "Ortalama birim maliyet", source="evds"),
                        _candidate("evds.TP.Y", "Ağırlıklı ortalama beklenti", source="evds"),
                    ],
                },
            )
        ]
    )

    assert trail is not None
    assert "Hangisini kastettiğinizi" not in trail
    assert "kelime olarak eşleşen" in trail
    assert "Ortalama birim maliyet (TCMB EVDS, aylık)" in trail


def test_a_series_that_was_found_and_read_is_not_offered_as_a_near_match() -> None:
    """Live run (2026-09-23): the catalog found the weekly credit series, the
    lakehouse read it, a later sql step failed -- and the answer said the
    nearest series were "Toplam krediler (haftalık)", as if nothing matched."""

    trail = search_trail_tr(
        [
            _obs(
                "catalog",
                status=ExecutionStatus.OK,
                summary={
                    "operation": "search",
                    "verdict": "exact",
                    "results": [_candidate("bddk.total_credit.weekly", "Toplam krediler (haftalik)")],
                },
            ),
            _obs("lakehouse", status=ExecutionStatus.OK, step_index=2),
        ]
    )

    assert trail is None or "Toplam krediler" not in trail


def test_a_candidate_choice_stop_asks_only_the_question_not_for_a_table() -> None:
    # Measured live on a follow-up that had an active table: the model stopped
    # with `missing_context` to let the user pick a rate series, and the
    # answer opened -- twice -- with "elimde henüz bir tablo yok".
    ambiguous = {
        "operation": "search",
        "verdict": "ambiguous",
        "results": [
            {**_candidate("evds.TP.BKR.TRY.17", "Taşıt Kredisi (TL, Stok, %)", "evds"),
             "tanim": "Kredi Faiz Oranları (Stok)"},
            {**_candidate("evds.TP.KKP.TRY.17", "Taşıt Kredisi (TL,Stok,%)", "evds"),
             "tanim": "Kredi Kâr Oranları (Stok)"},
        ],
    }
    stop = _obs("stop", step_index=2, error_code="missing_context")
    outcome = CompletionGate().evaluate(
        run_id="run_1",
        plan=None,
        action="stop",
        observations=[_obs("catalog", summary=ambiguous), stop],
        claims=[],
        budget=AgentBudget(),
        reason_code="missing_context",
    )

    assert "tablo yok" not in outcome.answer_tr
    assert all("tablo yok" not in warning for warning in outcome.warnings_tr)
    assert "Hangisini kastettiğinizi" in outcome.answer_tr
    assert "Kredi Faiz Oranları (Stok)" in outcome.answer_tr
    assert "Kredi Kâr Oranları (Stok)" in outcome.answer_tr


def test_a_missing_context_stop_without_a_candidate_choice_keeps_its_refusal() -> None:
    outcome = CompletionGate().evaluate(
        run_id="run_1",
        plan=None,
        action="stop",
        observations=[_obs("stop", error_code="missing_context")],
        claims=[],
        budget=AgentBudget(),
        reason_code="missing_context",
    )

    assert outcome.answer_tr == explain_refusal("missing_context")
