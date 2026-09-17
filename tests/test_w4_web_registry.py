"""Q17–Q19 recipes, extractors, plans and verifiers are wired together."""

from __future__ import annotations

from peanottsmor.analytics.recipes.analyze_bist_gold_web import (
    PLAN_VERIFIER_IDS as Q18_VERIFIERS,
    REQUIREMENT_ID as Q18_REQUIREMENT,
    SCRIPT_REF as Q18_REF,
)
from peanottsmor.analytics.recipes.extract_bddk_monthly_web import (
    PLAN_VERIFIER_IDS as Q17_VERIFIERS,
    REQUIREMENT_ID as Q17_REQUIREMENT,
    SCRIPT_REF as Q17_REF,
)
from peanottsmor.analytics.recipes.reconcile_ocr_credit_web import (
    PLAN_VERIFIER_IDS as Q19_VERIFIERS,
    REQUIREMENT_ID as Q19_REQUIREMENT,
    SCRIPT_REF as Q19_REF,
)
from peanottsmor.orchestration.engine import PLAN_TEMPLATES, compile_plan
from peanottsmor.scripts.registry import build_registry
from peanottsmor.verification import VERIFIERS
from peanottsmor.web.extractors import default_extractor_registry
from peanottsmor.web.extractors.bddk_monthly import SCRIPT_REF as BDDK_EXTRACTOR_REF
from peanottsmor.web.extractors.bist_gold import SCRIPT_REF as BIST_EXTRACTOR_REF
from peanottsmor.web.extractors.ocr_credit import SCRIPT_REF as OCR_EXTRACTOR_REF


def test_web_recipes_are_registered_with_matching_plan_templates() -> None:
    registry = build_registry()
    for ref, requirement, verifiers in (
        (Q17_REF, Q17_REQUIREMENT, Q17_VERIFIERS),
        (Q18_REF, Q18_REQUIREMENT, Q18_VERIFIERS),
        (Q19_REF, Q19_REQUIREMENT, Q19_VERIFIERS),
    ):
        assert registry.lookup(ref).spec.script_ref == ref
        template = PLAN_TEMPLATES[ref.script_id]
        assert template.script_ref == ref
        assert template.satisfies_requirement_ids == (requirement,)
        assert template.verifier_ids == verifiers
        assert set(verifiers) <= set(VERIFIERS)
        plan = compile_plan(
            run_id="run_web",
            script_ref=ref,
            arguments={},
            has_active_artifact=False,
        )
        assert plan.steps[0].script_ref == ref
        assert plan.steps[0].verifier_ids == verifiers


def test_domain_extractors_are_in_the_default_registry() -> None:
    extractors = default_extractor_registry()
    assert extractors.get(BDDK_EXTRACTOR_REF).spec.script_ref == BDDK_EXTRACTOR_REF
    assert extractors.get(BIST_EXTRACTOR_REF).spec.script_ref == BIST_EXTRACTOR_REF
    assert extractors.get(OCR_EXTRACTOR_REF).spec.script_ref == OCR_EXTRACTOR_REF
