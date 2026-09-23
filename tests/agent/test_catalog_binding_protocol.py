"""T04.0 protocol gate: what the planner sees after a catalog search.

These run the real loop with a `ScriptedPlanner`, so they check the protocol,
not the model: that a search's verdict and candidates reach the next planning
turn intact. They do not count turns -- a scripted planner takes exactly the
turns it was given; turns-to-binding is measured live
(`scripts/evaluate_agent_live.py`, group `catalog_binding`).

Search reads the pinned T04.0 catalog slice instead of the local bundle, so the
results are the same on a fresh clone.

The last two tests pin what T04.2 closed: rows shown are different items, and
a multi-group search shows each group's plain item.
"""

from __future__ import annotations

from pathlib import Path

import pytest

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
from peanottsmor.contracts import ExecutionStatus
from tests.support.agent import ScriptedPlanner, make_runtime
from tests.support.catalog import PhraseSlice, load_phrase_slice


@pytest.fixture(scope="module")
def phrase_slice() -> PhraseSlice:
    return load_phrase_slice()


@pytest.fixture
def search_on_slice(monkeypatch: pytest.MonkeyPatch, phrase_slice: PhraseSlice) -> None:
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


# --- T04.4: several phrasings, and a reasoned choice among candidates --------


@pytest.mark.usefixtures("search_on_slice")
def test_a_synonym_in_queries_rescues_a_phrase_with_no_match(
    tmp_path: Path, phrase_slice: PhraseSlice
) -> None:
    planner = ScriptedPlanner(
        [
            _PLAN,
            ToolAgentAction(
                action="catalog",
                thought_tr="Enflasyonun katalogdaki adıyla da arıyorum",
                goal_tr="Katalogda seri ara",
                planned_step_id="find_series",
                outputs_for=("series",),
                arguments={
                    "operation": "search",
                    "query": "enflasyon",
                    "queries": ["tüketici fiyat endeksi"],
                },
            ),
        ],
        final=StopAgentAction(thought_tr="Protokol testi", goal_tr="Dur", reason_code="missing_context"),
    )
    result = run_agent(
        "enflasyon",
        planner=planner,
        runtime=make_runtime(tmp_path, catalog=phrase_slice.catalog),
        budget=AgentBudget(),
    )

    search = next(obs for obs in result.transcript if obs.action == "catalog")
    assert search.summary["verdict"] == "exact"
    assert search.summary["results"][0]["id"] == "evds.cpi"
    assert [item["verdict"] for item in search.summary["sorgular"]] == ["none", "exact"]


def test_two_phrasings_exact_on_different_series_are_ambiguous() -> None:
    from peanottsmor.contracts import CatalogStatus, Frequency, MeasureType, TrustLevel
    from peanottsmor.lakehouse.discovery import DiscoveryCandidate, DiscoveryResult
    from peanottsmor.tools.catalog import merge_discoveries

    def exact(series_id: str) -> DiscoveryResult:
        return DiscoveryResult(
            query_sha256="0" * 64,
            verdict="exact",
            candidates=(
                DiscoveryCandidate(
                    series_id=series_id,
                    name_tr=series_id,
                    source="bddk",
                    frequency=Frequency.MONTHLY,
                    grain=Frequency.MONTHLY,
                    unit="TRY",
                    measure_type=MeasureType.STOCK,
                    status=CatalogStatus.READY,
                    trust_level=TrustLevel.VERIFIED,
                    catalog_revision="r",
                    match_basis="esanlamli",
                    score=2.0,
                ),
            ),
        )

    merged = merge_discoveries([("a", exact("s.a")), ("b", exact("s.b"))], limit=5)
    assert merged.verdict == "ambiguous"
    assert {item.series_id for item in merged.candidates} == {"s.a", "s.b"}

    same = merge_discoveries([("a", exact("s.a")), ("a2", exact("s.a"))], limit=5)
    assert same.verdict == "exact"
    assert [item.series_id for item in same.candidates] == ["s.a"]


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
    assert "birden fazla uygun seri" in result.answer.answer_tr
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
    assert "birden fazla uygun seri" not in result.answer.answer_tr
