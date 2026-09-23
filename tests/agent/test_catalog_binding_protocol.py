"""T04.0 protocol gate: what the planner sees after a catalog search.

These run the real loop with a `ScriptedPlanner`, so they check the protocol,
not the model: that a search's verdict and candidates reach the next planning
turn intact. They do not count turns -- a scripted planner takes exactly the
turns it was given; turns-to-binding is measured live
(`scripts/evaluate_agent_live.py`, group `catalog_binding`).

Search reads the pinned T04.0 catalog slice instead of the local bundle, so the
results are the same on a fresh clone.

The last two T04.2 tests pin what it closed: rows shown are different items,
and a multi-group search shows each group's plain item. The T04.4 tests after
them pin the planner protocol: synonyms and model alternatives reach the
search, a picked candidate is traced and explained, and candidates that
measure different things lead to asking. Their `lakehouse` step reads no data
(`read_without_data`): what is under test is the trace, not the table.
"""

from __future__ import annotations

from pathlib import Path

import pytest

import peanottsmor.agent.executor as executor_module
import peanottsmor.agent.runtime as runtime_module
import peanottsmor.lakehouse.discovery as discovery_module
from peanottsmor.agent.contracts import (
    AgentBudget,
    AnalysisPlan,
    DeliverableSpec,
    PlanAgentAction,
    PlannedStep,
    StopAgentAction,
    ToolAgentAction,
)
from peanottsmor.agent.loop import run_agent
from peanottsmor.contracts import ExecutionStatus, ToolResult
from peanottsmor.tools.lakehouse import LakehouseCall
from tests.support.agent import ScriptedPlanner, make_runtime
from tests.support.catalog import ROOT, PhraseSlice, load_phrase_slice


@pytest.fixture(scope="module")
def phrase_slice() -> PhraseSlice:
    return load_phrase_slice()


@pytest.fixture
def search_on_slice(monkeypatch: pytest.MonkeyPatch, phrase_slice: PhraseSlice) -> None:
    # The executor hands `catalog search` the runtime's own catalog read, so
    # that read is pinned too; otherwise the search runs on the local bundle.
    monkeypatch.setattr(runtime_module, "load_catalog", lambda _root: phrase_slice.catalog)
    monkeypatch.setattr(discovery_module, "load_catalog", lambda _root: phrase_slice.catalog)
    monkeypatch.setattr(
        discovery_module, "load_bddk_structure", lambda _root: phrase_slice.structure
    )


def _search(query: str) -> ToolAgentAction:
    return ToolAgentAction(
        action="catalog",
        thought_tr="Once hangi seriye bakacagimi bulmaliyim",
        goal_tr="Katalogda seri ara",
        planned_step_id="find_series",
        outputs_for=("series",),
        arguments={"operation": "search", "query": query, "limit": 5},
    )


#: The shape a real run has: find the series, then read it. The scripted
#: planner stops after the search, so the read step never runs.
_PLAN = PlanAgentAction(
    thought_tr="Seriyi bul, sonra oku",
    goal_tr="Plan",
    plan=AnalysisPlan(
        question_summary_tr="Seri baglama protokolu",
        deliverables=(
            DeliverableSpec(id="series", description_tr="Secilen seri", required=True, kind="evidence"),
            DeliverableSpec(id="table", description_tr="Seri degerleri", required=True, kind="table"),
        ),
        steps=(
            PlannedStep(id="find_series", tool="catalog", purpose_tr="Seri ara", outputs_for=("series",)),
            PlannedStep(id="read_series", tool="lakehouse", purpose_tr="Seriyi oku", outputs_for=("table",)),
        ),
    ),
)


def _run(tmp_path: Path, phrase_slice: PhraseSlice, query: str):
    planner = ScriptedPlanner(
        [_PLAN, _search(query)],
        final=StopAgentAction(
            thought_tr="Protokol testi", goal_tr="Dur", reason_code="missing_context"
        ),
    )
    result = run_agent(
        query,
        planner=planner,
        runtime=make_runtime(tmp_path, catalog=phrase_slice.catalog),
        budget=AgentBudget(),
    )
    searches = [obs for obs in result.transcript if obs.action == "catalog"]
    assert len(searches) == 1
    # The turn after the search is the first one that can act on it.
    seen = [
        obs
        for obs in planner.calls[-1]["observations"]  # type: ignore[union-attr]
        if obs.action == "catalog"
    ]
    return searches[0], seen


def _item(name: str) -> str:
    """`Table - Item` of a raw BDDK name, without group and currency."""

    return " - ".join(name.split(" - ")[:-2])


@pytest.mark.usefixtures("search_on_slice")
def test_an_exact_search_hands_the_planner_the_winning_series(
    tmp_path: Path, phrase_slice: PhraseSlice
) -> None:
    search, seen = _run(tmp_path, phrase_slice, "konut kredisi")

    assert search.status is ExecutionStatus.OK
    assert search.summary["verdict"] == "exact"
    assert [row["id"] for row in search.summary["results"]] == ["bddk.housing_loans.total"]
    assert seen == [search]


@pytest.mark.usefixtures("search_on_slice")
def test_an_ambiguous_search_shows_candidates_and_counts_what_it_left_out(
    tmp_path: Path, phrase_slice: PhraseSlice
) -> None:
    search, seen = _run(tmp_path, phrase_slice, "tüketici kredisinin toplamı")

    assert search.status is ExecutionStatus.INCONCLUSIVE
    assert search.summary["verdict"] == "ambiguous"
    shown = search.summary["results"]
    assert len(shown) >= 2, "an ambiguity the model cannot see is not one it can resolve"
    assert search.summary["result_count"] == len(shown) + search.summary.get(
        "omitted_candidate_count", 0
    ), "candidates may be left out of the digest only if they are counted"
    assert search.summary["reason_tr"]
    assert seen == [search]


@pytest.mark.usefixtures("search_on_slice")
def test_a_multi_group_search_shows_every_named_group(
    tmp_path: Path, phrase_slice: PhraseSlice
) -> None:
    search, _ = _run(tmp_path, phrase_slice, "kamu ve özel bankaların konut kredileri")

    assert search.summary["verdict"] == "ambiguous"
    groups = {row["id"].rsplit(".", 2)[-2] for row in search.summary["results"]}
    assert {"kamu", "yerli_ozel"} <= groups


@pytest.mark.parametrize(
    "query", ["tüketici kredisinin toplamı", "takipteki konut kredileri", "konut kredileri tp"]
)
@pytest.mark.usefixtures("search_on_slice")
def test_ambiguous_candidates_shown_to_the_planner_are_different_items(
    tmp_path: Path, phrase_slice: PhraseSlice, query: str
) -> None:
    search, _ = _run(tmp_path, phrase_slice, query)

    assert search.summary["verdict"] == "ambiguous"
    rows = search.summary["results"]
    assert len(rows) >= 2
    # A BDDK id is item.group.column; any other row is its own item.
    items = [
        row["id"].rsplit(".", 2)[0] if row["id"].startswith("bddk.monthly.") else row["id"]
        for row in rows
    ]
    assert len(set(items)) == len(items)
    for row in rows:
        if row["id"].startswith("bddk.monthly."):
            assert row["gruplar"] and row["kolonlar"]


@pytest.mark.usefixtures("search_on_slice")
def test_a_multi_group_search_shows_the_plain_item_for_each_group(
    tmp_path: Path, phrase_slice: PhraseSlice
) -> None:
    search, _ = _run(tmp_path, phrase_slice, "kamu ve özel bankaların konut kredileri")

    assert {row["id"] for row in search.summary["results"]} >= {
        "bddk.monthly.9559309c022483e6.kamu.toplam",
        "bddk.monthly.9559309c022483e6.yerli_ozel.toplam",
    }


# --- T04.4: the planner protocol ----------------------------------------------


@pytest.fixture
def read_without_data(monkeypatch: pytest.MonkeyPatch) -> list[object]:
    """`lakehouse` answers OK without reading a table, and records its requests."""

    requests: list[object] = []

    def run_lakehouse(**kwargs: object) -> LakehouseCall:
        requests.append(kwargs["request"])
        return LakehouseCall(
            result=ToolResult(tool_name="lakehouse", status=ExecutionStatus.OK, summary={})
        )

    monkeypatch.setattr(executor_module, "run_lakehouse", run_lakehouse)
    return requests


def _search_with(query: str, alternatives: list[str]) -> ToolAgentAction:
    action = _search(query)
    return action.model_copy(
        update={"arguments": {**action.arguments, "alternatives": alternatives}}
    )


def _read(series_id: str, reason: str | None = None) -> ToolAgentAction:
    arguments: dict[str, object] = {
        "series_ids": [series_id],
        "start_month": "2024-01",
        "end_month": "2024-12",
    }
    if reason is not None:
        arguments["selection_reason_tr"] = reason
    return ToolAgentAction(
        action="lakehouse",
        thought_tr="Secilen seriyi okuyorum",
        goal_tr="Seriyi oku",
        planned_step_id="read_series",
        outputs_for=("table",),
        arguments=arguments,
    )


def _run_actions(tmp_path: Path, phrase_slice: PhraseSlice, question: str, actions: list):
    planner = ScriptedPlanner(
        [_PLAN, *actions],
        final=StopAgentAction(
            thought_tr="Protokol testi", goal_tr="Dur", reason_code="missing_context"
        ),
    )
    return run_agent(
        question,
        planner=planner,
        runtime=make_runtime(tmp_path, catalog=phrase_slice.catalog),
        budget=AgentBudget(),
    )


def _shown_ids(query: str, phrase_slice: PhraseSlice, **kwargs: object) -> list[str]:
    result = discovery_module.discover_series(
        ROOT, query, top_k=5, catalog=phrase_slice.catalog, **kwargs
    )
    return [candidate.series_id for candidate in result.candidates]


@pytest.mark.usefixtures("search_on_slice")
def test_a_reviewed_synonym_reaches_the_series_and_carries_its_measure_hint(
    tmp_path: Path, phrase_slice: PhraseSlice
) -> None:
    search, _ = _run(tmp_path, phrase_slice, "enflasyon")

    assert search.summary["verdict"] == "exact"
    assert [row["id"] for row in search.summary["results"]] == ["evds.cpi"]
    assert search.summary["sorgular"] == ["enflasyon", "tüfe"]
    assert search.summary["sorgu_kaynaklari"] == ["kullanici", "esanlam"]
    assert search.summary["exact_kaynagi"] == "esanlam"
    assert search.summary["olcu_ipucu"] == ["yillik_degisim"]


@pytest.mark.usefixtures("search_on_slice", "read_without_data")
def test_a_series_found_only_by_a_model_alternative_is_traced_as_such(
    tmp_path: Path, phrase_slice: PhraseSlice
) -> None:
    query, alternative = "tüketim harcaması", "tüketici kredileri toplamı"
    chosen = _shown_ids(query, phrase_slice, alternatives=[alternative])[0]

    result = _run_actions(
        tmp_path,
        phrase_slice,
        query,
        [_search_with(query, [alternative]), _read(chosen, "Alternatif ifade tuketici kredisini buldu")],
    )

    search = next(obs for obs in result.transcript if obs.action == "catalog")
    assert search.summary["sorgu_kaynaklari"] == ["kullanici", "alternatif"]
    assert all(row["bulan"] == [1] for row in search.summary["results"])
    read = next(obs for obs in result.transcript if obs.action == "lakehouse")
    (selection,) = read.series_selections
    assert (selection.series_id, selection.provenance) == (chosen, "alternative")
    assert selection.selection_reason_tr == "Alternatif ifade tuketici kredisini buldu"


@pytest.mark.usefixtures("search_on_slice", "read_without_data")
def test_a_candidate_picked_from_an_ambiguous_search_is_traced_and_explained(
    tmp_path: Path, phrase_slice: PhraseSlice
) -> None:
    query = "tüketici kredisinin toplamı"
    chosen = _shown_ids(query, phrase_slice)[0]

    result = _run_actions(
        tmp_path, phrase_slice, query, [_search(query), _read(chosen, "Sektor toplami soruluyor")]
    )

    read = next(obs for obs in result.transcript if obs.action == "lakehouse")
    (selection,) = read.series_selections
    assert selection.provenance == "candidate"
    assert selection.selection_reason_tr == "Sektor toplami soruluyor"
    assert selection.sentence_tr is not None
    assert selection.sentence_tr.startswith("Soru birden fazla seriye uyuyordu;")
    assert "diğer adaylar:" in selection.sentence_tr


@pytest.mark.usefixtures("search_on_slice")
def test_candidates_that_measure_different_things_lead_to_asking(
    tmp_path: Path, phrase_slice: PhraseSlice
) -> None:
    query = "bankacılık sektörü toplam aktifleri"

    result = _run_actions(tmp_path, phrase_slice, query, [_search(query)])

    search = next(obs for obs in result.transcript if obs.action == "catalog")
    assert search.summary["verdict"] == "ambiguous"
    assert search.summary["tanim_farki"] is True
    assert "farklı şeyleri ölçüyor" in result.answer.answer_tr
    assert "Hangisini kastettiğinizi belirtirseniz" in result.answer.answer_tr


@pytest.mark.usefixtures("search_on_slice")
def test_items_of_one_table_in_different_scales_do_not_count_as_different_definitions(
    tmp_path: Path, phrase_slice: PhraseSlice
) -> None:
    search, _ = _run(tmp_path, phrase_slice, "takipteki konut kredileri")

    assert search.summary["verdict"] == "ambiguous"
    assert "tanim_farki" not in search.summary


@pytest.mark.usefixtures("search_on_slice", "read_without_data")
def test_a_follow_up_correction_is_classified_from_its_own_search(
    tmp_path: Path, phrase_slice: PhraseSlice
) -> None:
    first_query = "tüketici kredisinin toplamı"
    first = _run_actions(
        tmp_path,
        phrase_slice,
        first_query,
        [_search(first_query), _read(_shown_ids(first_query, phrase_slice)[0], "Toplam soruluyor")],
    )
    corrected = _run_actions(
        tmp_path,
        phrase_slice,
        "Konut kredisini kastettim",
        [_search("konut kredisi"), _read("bddk.housing_loans.total")],
    )

    first_read = next(obs for obs in first.transcript if obs.action == "lakehouse")
    assert first_read.series_selections[0].provenance == "candidate"
    read = next(obs for obs in corrected.transcript if obs.action == "lakehouse")
    (selection,) = read.series_selections
    assert (selection.provenance, selection.sentence_tr) == ("exact", None)


# --- T04.4 end to end: a real read, and what the answer says ---------------


def _choice_run(tmp_path: Path, phrase_slice: PhraseSlice, chosen: str):
    planner = ScriptedPlanner(
        [
            _PLAN,
            _search("tüketici kredisinin toplamı"),
            ToolAgentAction(
                action="lakehouse",
                thought_tr="Soru toplam diyor; adaylardan toplam tüketici kredisi kalemini seçiyorum",
                goal_tr="Seçilen seriyi oku",
                planned_step_id="read_series",
                outputs_for=("table",),
                arguments={
                    "series_ids": [chosen],
                    "start_month": "2021-01",
                    "end_month": "2021-06",
                },
            ),
        ],
    )
    return run_agent(
        "tüketici kredisinin toplamı",
        planner=planner,
        runtime=make_runtime(tmp_path, catalog=phrase_slice.catalog),
        budget=AgentBudget(),
    )


@pytest.mark.usefixtures("search_on_slice")
def test_a_reasoned_choice_among_candidates_is_stated_in_the_answer(
    tmp_path: Path, phrase_slice: PhraseSlice
) -> None:
    result = _choice_run(tmp_path, phrase_slice, "bddk.consumer_loans.total")

    read = next(obs for obs in result.transcript if obs.action == "lakehouse")
    assert read.status is ExecutionStatus.OK, read.error_code
    assert read.summary["model_secimi"] == ["bddk.consumer_loans.total"]
    assert result.answer.status is ExecutionStatus.OK, result.answer.answer_tr
    assert "Soru birden fazla seriye uyuyordu" in result.answer.answer_tr
    assert "kastettiyseniz" in result.answer.answer_tr


@pytest.mark.usefixtures("search_on_slice")
def test_an_exact_winner_is_not_reported_as_a_choice(
    tmp_path: Path, phrase_slice: PhraseSlice
) -> None:
    planner = ScriptedPlanner(
        [
            _PLAN,
            _search("konut kredisi"),
            ToolAgentAction(
                action="lakehouse",
                thought_tr="Tam eşleşen seriyi okuyorum",
                goal_tr="Seriyi oku",
                planned_step_id="read_series",
                outputs_for=("table",),
                arguments={
                    "series_ids": ["bddk.housing_loans.total"],
                    "start_month": "2021-01",
                    "end_month": "2021-06",
                },
            ),
        ],
    )
    result = run_agent(
        "konut kredisi",
        planner=planner,
        runtime=make_runtime(tmp_path, catalog=phrase_slice.catalog),
        budget=AgentBudget(),
    )

    read = next(obs for obs in result.transcript if obs.action == "lakehouse")
    assert "model_secimi" not in read.summary
    assert "birden fazla seriye uyuyordu" not in result.answer.answer_tr
