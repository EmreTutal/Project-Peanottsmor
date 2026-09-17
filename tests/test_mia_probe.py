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
UNMEASURED_RECIPES: dict[str, str] = {
        "anomaly": (
            "16 Eylül'de merge ile geldi. Üçü de aktif tablo üzerine çalışıyor ve "
            "varyantları, hangi seri üzerinde hangi parametrelerle çağrıldığının "
            "kararlaştırılmasını gerektiriyor; ölçüm o karardan sonra anlamlı."
        ),
        "change_point": (
            "Aynı merge. Aynı gerekçe: aktif tablo bağımlı ve parametre yüzeyi "
            "henüz varyant yazacak kadar oturmadı."
        ),
        "lagged_association": (
            "Aynı merge. Ek olarak dereceli bir hüküm döndürüyor; doğru yönlendirme "
            "ölçütünün yalnız tarif seçimi mi yoksa derece de mi olduğu kararlaşmadı."
        ),
        "extract_bddk_monthly_web": (
            "W4 Q17 web Excel tarifidir. URL ve belge argümanı ister; M00 "
            "varyant seti lakehouse sorularına göre yazıldı, bu tarif henüz "
            "oraya eklenmedi."
        ),
        "analyze_bist_gold_web": (
            "W4 Q18 PDF+EVDS karşılaştırmasıdır. Açılış demosuna bağlıdır; "
            "selector varyantları URL/landing yüzeyi kararlaşınca yazılır."
        ),
        "reconcile_ocr_credit_web": (
            "W4 Q19 OCR uzlaştırmasıdır. Görsel URL'si ve OCR motoru ister; "
            "M00 phrasing setinde henüz ölçülmedi."
        ),
}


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


def test_continuation_variants_declare_the_table_they_continue(cases):
    """Q21 continues Q02's output, not Q01's, and the shapes differ."""

    for case in cases:
        if case["family"] == "Q21":
            assert case["active"] is True
            assert case["active_producer"] == "deflate_housing_credit"
        elif case["family"] == "Q02":
            assert case["active"] is True
            assert "active_producer" not in case
        else:
            assert case["active"] is False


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


def test_probe_mode_order_prefers_guided_json_before_prompt_only(probe):
    assert probe.MODES == ("json_schema", "tools", "guided_json", "json_prompt")
