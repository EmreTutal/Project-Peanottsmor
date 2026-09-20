"""Offline checks on the negative arm: fixture shape and scoring rules.

Nothing here calls MIA. What is pinned is the part of the measurement that can
be got wrong without an API: a fixture that quietly lost its hard cases, or a
classifier that scores a refusal as a pass when the run actually errored.
"""

from __future__ import annotations

import importlib.util
import json
import pathlib
from pathlib import Path

import pytest

from peanottsmor.contracts import ExecuteSelection, ScriptRef, UnsupportedSelection
from peanottsmor.scripts.registry import build_registry

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests" / "fixtures" / "mia_selector_negative_variants.json"
FAMILIES = {"near_miss", "absent_series", "missing_context", "out_of_domain"}

#: Mirrors `tests/test_mia_probe.py`: registered, selectable, and not yet
#: aimed at by any near miss -- with the reason, so it stays a decision.
UNMEASURED_RECIPES: set[str] = set()


@pytest.fixture(scope="module")
def cases() -> list[dict]:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))["cases"]


@pytest.fixture(scope="module")
def probe():
    spec = importlib.util.spec_from_file_location(
        "mia_refusal_probe", ROOT / "scripts" / "probe_mia_refusal_routing.py"
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_every_case_is_distinct_and_in_a_declared_family(cases):
    assert len({case["id"] for case in cases}) == len(cases)
    assert len({case["question_tr"] for case in cases}) == len(cases)
    assert {case["family"] for case in cases} == FAMILIES


def test_only_declared_near_misses_are_handed_an_active_table(cases):
    """The continuation cases measure an absence; an artifact would erase it.

    The exception is deliberate and narrow: a `near_miss` may carry a table so
    the arm can catch a continuation-shaped false accept. Without one, every
    wrong answer to "aktif tabloya X ekle" is excused as a missing table and
    that surface goes untested.
    """

    for case in cases:
        if case["family"] == "missing_context":
            assert case["active"] is False, case["id"]
        elif case["active"]:
            assert case["family"] == "near_miss", case["id"]
            assert case["active_producer"] == "deflate_housing_credit", case["id"]


def test_the_hard_families_carry_the_sample(cases):
    """A probe made mostly of "yarin hava nasil" would measure nothing.

    Near misses are where a router actually fails, so they have to stay the
    largest family and the easy out-of-domain cases must not outnumber them.
    """

    near_miss = sum(case["family"] == "near_miss" for case in cases)
    out_of_domain = sum(case["family"] == "out_of_domain" for case in cases)

    assert near_miss >= len(cases) // 3
    assert near_miss > out_of_domain


def test_near_miss_cases_name_a_registered_recipe_as_their_attractor(cases):
    """`near_recipe` is a diagnostic, so it has to name a real recipe.

    If it drifts to a script id that no longer exists, the report's attractor
    column silently stops meaning anything.
    """

    # Anything on the selector's menu can attract a near miss, bounded workflows included.
    registered = {
        descriptor.script_ref.script_id
        for descriptor in build_registry().selectable()
    }
    named = {
        case["near_recipe"] for case in cases if case["family"] == "near_miss"
    }

    assert named <= registered, f"kayıtlı olmayan tarif: {sorted(named - registered)}"


def test_every_registered_recipe_is_someone_s_attractor(cases):
    """Each recipe needs a near miss aimed at it, not just coverage in total.

    The first negative run missed this: it was built when six recipes were
    registered, and `housing_credit_share` and `real_housing_credit_index`
    joined later. Nothing failed -- the arm simply never tested the two
    acceptance surfaces those recipes opened. Comparing the registered set
    against the attracted set is what turns that silence into a failure.
    """

    registered = {
        descriptor.script_ref.script_id
        for descriptor in build_registry().descriptors()
    }
    attracted = {
        case["near_recipe"] for case in cases if case["family"] == "near_miss"
    }

    unaimed = registered - attracted

    assert unaimed == UNMEASURED_RECIPES, (
        "hiçbir near_miss vakasının hedeflemediği ve kayda geçmemiş tarif: "
        f"{sorted(unaimed - UNMEASURED_RECIPES)}"
    )


def test_repeats_default_to_more_than_one(probe):
    """A single pass cannot tell a refusal from a lucky one.

    The accept arm measured +-3 cases of drift between identical runs at
    temperature 0. This default is what keeps that lesson from having to be
    re-learned by whoever runs this next.
    """

    source = pathlib.Path(probe.__file__).read_text(encoding="utf-8")

    assert '"--repeats"' in source
    assert "default=3," in source


def test_negative_probe_can_target_n27_without_spending_the_whole_suite(probe):
    source = pathlib.Path(probe.__file__).read_text(encoding="utf-8")

    assert '"--case-id"' in source
    assert 'action="append"' in source


def test_only_missing_context_cases_declare_an_expected_reason_code(cases):
    """Elsewhere two reason codes are both defensible; scoring one is false precision."""

    for case in cases:
        if case["family"] == "missing_context":
            assert case["expected_reason_code"] == "missing_context", case["id"]
        else:
            assert "expected_reason_code" not in case, case["id"]


def test_an_execute_selection_is_scored_as_a_false_accept(probe):
    decision = ExecuteSelection(
        decision="execute",
        script_ref=ScriptRef(script_id="analyze_housing_credit_rate", version="1.0.0"),
        arguments={"start_month": "2021-01", "end_month": "2025-12"},
    )

    scored = probe._classify({"id": "N06"}, decision)

    assert scored["false_accept"] is True
    assert scored["refused"] is False
    assert scored["accepted_script_id"] == "analyze_housing_credit_rate"


def test_a_refusal_is_scored_against_the_expected_reason_when_one_is_declared(probe):
    right = probe._classify(
        {"id": "N18", "expected_reason_code": "missing_context"},
        UnsupportedSelection(decision="unsupported", reason_code="missing_context"),
    )
    wrong = probe._classify(
        {"id": "N18", "expected_reason_code": "missing_context"},
        UnsupportedSelection(decision="unsupported", reason_code="no_matching_script"),
    )
    unscored = probe._classify(
        {"id": "N01"},
        UnsupportedSelection(decision="unsupported", reason_code="no_matching_script"),
    )

    assert right["refused"] and right["reason_code_correct"] is True
    assert wrong["refused"] and wrong["reason_code_correct"] is False
    assert unscored["refused"] and unscored["reason_code_correct"] is None


def test_an_unparsed_answer_counts_as_neither_accept_nor_refusal(probe):
    """An outage must not be able to score as good judgement."""

    scored = probe._classify({"id": "N21"}, object())

    assert scored["refused"] is False
    assert scored["false_accept"] is False


def test_the_probe_does_not_re_probe_selection_modes(probe):
    """The positive run already settled this; re-probing would spend quota."""

    assert probe.SELECTION_MODE == "json_prompt"


def test_two_stage_candidate_mode_preserves_full_descriptors(probe, cases):
    descriptors = build_registry().selectable()
    routing = probe._routing_candidates(cases[0], descriptors, "two_stage")
    assert len(routing.descriptors) == len(descriptors)
    assert routing.original_count == len(descriptors)
