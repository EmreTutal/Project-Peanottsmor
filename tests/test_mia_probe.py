from __future__ import annotations

import importlib.util
import json
import pathlib
from collections import Counter
from pathlib import Path

import pytest

from peanottsmor.contracts import ExecuteSelection, ScriptRef, UnsupportedSelection
from peanottsmor.scripts.registry import build_registry


ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests" / "fixtures" / "mia_selector_variants.json"

#: The two families measured in M00, before the registry grew to six recipes.
#: Their counts are pinned so a re-run stays comparable to the recorded numbers.
M00_FAMILIES = {"Q01": 25, "Q02": 25}

#: Recipes that are registered and selectable but have no variants here yet,
#: each with the reason. The list exists so the gap is a recorded decision
#: rather than a silent hole -- the same shape `verification.registry` uses for
#: `PENDING_VERIFIERS`. A recipe added without either variants or an entry here
#: still fails the coverage test, which is the point.
UNMEASURED_RECIPES: dict[str, str] = {}


@pytest.fixture(scope="module")
def cases() -> list[dict]:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))["cases"]


@pytest.fixture(scope="module")
def probe():
    spec = importlib.util.spec_from_file_location(
        "mia_probe", ROOT / "scripts" / "probe_mia_structured_output.py"
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_every_variant_is_a_distinct_phrasing(cases):
    assert len({case["id"] for case in cases}) == len(cases)
    assert len({case["question_tr"] for case in cases}) == len(cases)


def test_the_m00_families_keep_their_recorded_size(cases):
    """Everything else may grow; these two are a published measurement."""

    counts = Counter(case["family"] for case in cases)

    for family, size in M00_FAMILIES.items():
        assert counts[family] == size


def test_every_registered_recipe_has_variants(cases):
    """The point of the re-run: a recipe nobody asks for is never measured.

    Written as a set comparison rather than a count so adding a recipe fails
    here -- which is the reminder to add its variants -- instead of silently
    leaving it unmeasured.
    """

    registered = {
        descriptor.script_ref.script_id
        for descriptor in build_registry().descriptors()
    }
    covered = {
        case["expected_script_id"] for case in cases if "expected_script_id" in case
    } | {"analyze_housing_credit_rate", "deflate_housing_credit"}

    uncovered = registered - covered

    assert uncovered == set(UNMEASURED_RECIPES), (
        f"varyantı da kaydı da olmayan tarif: {sorted(uncovered - set(UNMEASURED_RECIPES))}"
    )
    assert all(UNMEASURED_RECIPES.values()), "her bekleyen tarif bir gerekçe taşımalı"


#: Families whose questions continue a published table, and which table.
#: `None` means Q01's output, the shape `_active_metadata` builds when a case
#: names no producer. The three detection recipes continue it too: they read one
#: numeric column, and Q01's table carries both the credit and the rate series.
CONTINUATION_FAMILIES: dict[str, str | None] = {
    "Q02": None,
    "Q21": "deflate_housing_credit",
    "CP": None,
    "ANOM": None,
    "LAG": None,
    # T06 extends the Q02 table only; the recipe refuses any other producer.
    "KFE": "deflate_housing_credit",
    # T02 generic operator continuation: once on Q01's table, once on Q02's,
    # whose real column is the one level a second operator is most asked for.
    "OP": None,
    "OPR": "deflate_housing_credit",
    # Faz 2a: catalog series appended to Q01's table.
    "APP": None,
    # Faz 3: a confirmed external series appended to Q01's table.
    "EXT": None,
}


def test_continuation_variants_declare_the_table_they_continue(cases):
    """Q21 continues Q02's output, not Q01's, and the shapes differ."""

    for case in cases:
        family = case["family"]
        if family not in CONTINUATION_FAMILIES:
            assert case["active"] is False, case["id"]
            continue
        assert case["active"] is True, case["id"]
        producer = CONTINUATION_FAMILIES[family]
        if producer is None:
            assert "active_producer" not in case, case["id"]
        else:
            assert case["active_producer"] == producer, case["id"]


def test_new_families_state_their_expected_answer(cases):
    """A fixture that states the answer beats a scoring rule that infers it."""

    for case in cases:
        if case["family"] in M00_FAMILIES:
            continue
        assert isinstance(case["expected_script_id"], str), case["id"]
        assert isinstance(case["expected_arguments"], dict), case["id"]


def test_declared_expectations_are_scored_by_direct_comparison(probe):
    case = {
        "family": "Q13",
        "expected_script_id": "analyze_province_credit_deposit",
        "expected_arguments": {"year": 2025, "quarter": 3},
    }
    right = ExecuteSelection(
        decision="execute",
        script_ref=ScriptRef(script_id="analyze_province_credit_deposit", version="1.0.0"),
        arguments={"year": 2025, "quarter": 3},
    )
    wrong_quarter = right.model_copy(update={"arguments": {"year": 2025, "quarter": 2}})
    wrong_recipe = ExecuteSelection(
        decision="execute",
        script_ref=ScriptRef(
            script_id="analyze_province_real_per_capita_growth", version="1.0.0"
        ),
        arguments={"year": 2025, "quarter": 3},
    )

    assert probe._correct(case, right) is True
    assert probe._correct(case, wrong_quarter) is False
    assert probe._correct(case, wrong_recipe) is False


def test_a_refusal_is_never_scored_as_a_correct_answer(probe):
    """The positive arm's mirror of the negative arm's outage rule."""

    case = {
        "family": "Q05",
        "expected_script_id": "analyze_consumer_loan_composition",
        "expected_arguments": {"start_year": 2021, "end_year": 2025},
    }
    refusal = UnsupportedSelection(decision="unsupported", reason_code="no_matching_script")

    assert probe._correct(case, refusal) is False


def test_q21_is_handed_the_deflated_table_and_q02_the_nominal_one(probe):
    q21 = probe._active_metadata(
        {"active": True, "active_producer": "deflate_housing_credit"}
    )
    q02 = probe._active_metadata({"active": True})

    assert q21["producer"]["script_id"] == "deflate_housing_credit"
    assert any("real" in column for column in q21["columns"])
    assert q02["producer"]["script_id"] == "analyze_housing_credit_rate"
    assert not any("real" in column for column in q02["columns"])
    assert probe._active_metadata({"active": False}) is None


def test_repeats_default_to_more_than_one(probe):
    """Four full runs of this fixture gave 109, 108, 106 and 110 at temperature 0.

    That spread is why a case counts as correct only when it was correct every
    time. The default is what stops the next person from publishing a number
    off one pass, which is exactly what the first version of this report did.
    """

    source = pathlib.Path(probe.__file__).read_text(encoding="utf-8")

    assert '"--repeats"' in source
    assert "default=3," in source


def test_positive_probe_can_target_one_family(probe):
    source = pathlib.Path(probe.__file__).read_text(encoding="utf-8")

    assert '"--family"' in source
    assert 'action="append"' in source


def test_q05_descriptor_locks_the_denominator() -> None:
    descriptor = next(
        item
        for item in build_registry().descriptors()
        if item.script_ref.script_id == "analyze_consumer_loan_composition"
    )

    assert "Payda toplam tüketici kredileridir" in descriptor.description_tr
    assert "toplam kredi stoku içindeki pay" in descriptor.description_tr


@pytest.mark.parametrize(
    ("script_id", "phrases"),
    [
        # CP11: "seviyesi ne zaman değişti" rebuilt Q01 instead of continuing the table.
        ("change_point", ("seviyesi ne zaman değişti", "tabloyu yeniden üretmez")),
        # N35: "aykırı ayları temizle" was taken by anomaly 3/3 on 19 Sept.
        ("anomaly", ("düzeltmez veya temizlemez",)),
        # N47: "İstanbul KFE" was taken by the national-only KFE recipe 3/3 on 19 Sept.
        ("append_housing_price_index", ("Istanbul", "bu tarif secilmez")),
        # N50 and N28, measured and fixed on 19 Sept.
        ("apply_operator_to_active_table", ("yıllık (12 aylık) değişim",)),
        ("analyze_nonperforming_loan_ratio", ("Payda yalnız toplam kredilerdir",)),
        # N53.
        ("append_catalog_series_to_active_table", ("günlük veya haftalık seriyi",)),
    ],
)
def test_descriptors_keep_the_exclusions_the_live_probes_needed(script_id, phrases) -> None:
    """Each sentence here closed a measured false accept; losing one reopens it silently."""

    descriptor = next(
        item
        for item in build_registry().descriptors()
        if item.script_ref.script_id == script_id
    )
    for phrase in phrases:
        assert phrase in descriptor.description_tr, (script_id, phrase)


def test_probe_mode_order_prefers_guided_json_before_prompt_only(probe):
    assert probe.MODES == ("json_schema", "tools", "guided_json", "json_prompt")


def _execute(script_id: str, arguments: dict) -> ExecuteSelection:
    return ExecuteSelection(
        decision="execute",
        script_ref=ScriptRef(script_id=script_id, version="1.0.0"),
        arguments=arguments,
    )


#: What a change-point case looks like once the question fixes only the column.
CHANGE_POINT_CASE = {
    "family": "CP",
    "expected_script_id": "change_point",
    "expected_arguments": {"column": "housing_loans_total_try_million"},
    "optional_arguments": {"start_month": ["2021-01"], "end_month": ["2025-12"]},
}


def test_an_unasked_period_may_be_left_off_or_filled_with_the_table_span(probe):
    """Measured on 16 Eylül: the same recipe answered both ways, both right.

    Asked for change points with no period, MIA sent `{column}`. Asked with the
    months named, it sent the column and the table's full span. Exact equality
    cannot pass both, which is what `optional_arguments` exists for.
    """

    bare = _execute("change_point", {"column": "housing_loans_total_try_million"})
    spanned = _execute(
        "change_point",
        {
            "column": "housing_loans_total_try_million",
            "start_month": "2021-01",
            "end_month": "2025-12",
        },
    )
    narrowed = spanned.model_copy(
        update={
            "arguments": {
                "column": "housing_loans_total_try_million",
                "start_month": "2023-01",
            }
        }
    )

    assert probe._correct(CHANGE_POINT_CASE, bare) is True
    assert probe._correct(CHANGE_POINT_CASE, spanned) is True
    # A window the question never mentioned is still an invented constraint.
    assert probe._correct(CHANGE_POINT_CASE, narrowed) is False


def test_a_spelled_out_default_passes_but_an_invented_value_does_not(probe):
    written_out = _execute(
        "change_point",
        {
            "column": "housing_loans_total_try_million",
            "penalty": 5.0,
            "transform": "auto",
        },
    )
    invented = _execute(
        "change_point",
        {"column": "housing_loans_total_try_million", "penalty": 20.0},
    )

    assert probe._correct(CHANGE_POINT_CASE, written_out) is True
    assert probe._correct(CHANGE_POINT_CASE, invented) is False


def test_the_declared_defaults_come_from_the_schema_the_selector_was_shown(probe):
    assert probe._declared_defaults("change_point")["penalty"] == 5.0
    assert probe._declared_defaults("anomaly")["threshold"] == 3.5
    assert probe._declared_defaults("lagged_association")["max_lag"] == 6
    assert probe._declared_defaults("analyze_province_credit_deposit") == {}


def test_a_free_argument_must_arrive_carrying_something(probe):
    """`hypothesis_tr` is the user's sentence; it can be checked, not matched."""

    case = {
        "family": "LAG",
        "expected_script_id": "lagged_association",
        "free_arguments": ["hypothesis_tr"],
        "expected_arguments": {
            "cause_column": "housing_loan_rate_percent",
            "effect_column": "housing_loans_total_try_million",
            "claim_level": "association",
        },
    }
    arguments = {
        "cause_column": "housing_loan_rate_percent",
        "effect_column": "housing_loans_total_try_million",
        "claim_level": "association",
    }

    carried = _execute("lagged_association", {**arguments, "hypothesis_tr": "Faiz ve kredi"})
    blank = _execute("lagged_association", {**arguments, "hypothesis_tr": "   "})
    reversed_direction = _execute(
        "lagged_association",
        {
            **arguments,
            "hypothesis_tr": "Faiz ve kredi",
            "cause_column": "housing_loans_total_try_million",
            "effect_column": "housing_loan_rate_percent",
        },
    )

    assert probe._correct(case, carried) is True
    assert probe._correct(case, blank) is False
    assert probe._correct(case, reversed_direction) is False


def test_two_stage_candidate_mode_preserves_full_descriptors(probe, cases):
    descriptors = build_registry().selectable()
    routing = probe._routing_candidates(cases[0], descriptors, "two_stage")
    assert len(routing.descriptors) == len(descriptors)
    assert routing.original_count == len(descriptors)
