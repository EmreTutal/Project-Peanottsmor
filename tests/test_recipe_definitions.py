"""Faz 4.2: recipes own execution, plan, verification and claim metadata."""

from __future__ import annotations

from dataclasses import replace
import inspect

import pytest

from peanottsmor.analytics.recipes.append_catalog_series import (
    DEFINITION as APPEND_CATALOG,
)
from peanottsmor.analytics.recipes.append_external_series import (
    DEFINITION as APPEND_EXTERNAL,
)
from peanottsmor.analytics.recipes.external_monthly_series import (
    DEFINITION as EXTERNAL_MONTHLY,
)
from peanottsmor.analytics.recipes.operator_continuation import (
    DEFINITION as OPERATOR_CONTINUATION,
)
from peanottsmor.analytics.recipes.registered_series_table import (
    DEFINITION as REGISTERED_TABLE,
)
from peanottsmor.orchestration.engine import PLAN_TEMPLATES
from peanottsmor.evidence.claims import render_verified_payload
from peanottsmor.scripts.registry import RegistryError, ScriptRegistry, build_registry
from peanottsmor.scripts.spec import RecipeDefinition
from peanottsmor.verification.registry import verify_recipe_payload


GENERIC_DEFINITIONS = (
    REGISTERED_TABLE,
    EXTERNAL_MONTHLY,
    OPERATOR_CONTINUATION,
    APPEND_CATALOG,
    APPEND_EXTERNAL,
)


def test_generic_recipe_definition_is_the_registry_and_plan_source() -> None:
    registry = build_registry()
    for definition in GENERIC_DEFINITIONS:
        assert isinstance(definition, RecipeDefinition)
        assert registry.lookup(definition.spec.script_ref) is definition
        template = PLAN_TEMPLATES[definition.spec.script_ref.script_id]
        assert template.script_ref == definition.spec.script_ref
        assert template.requires_active_artifact is definition.spec.requires_active_artifact
        assert template.satisfies_requirement_ids == definition.requirement_ids
        assert template.verifier_ids == definition.verifier_ids
        assert callable(definition.verified_value_extractor)
        assert callable(definition.claim_renderer)
        assert callable(definition.caveat_provider)


def test_every_selectable_recipe_is_a_complete_definition() -> None:
    registry = build_registry()
    for spec in registry.descriptors():
        definition = registry.lookup(spec.script_ref)
        assert isinstance(definition, RecipeDefinition), spec.script_ref
        assert definition.requirement_ids
        assert definition.verifier_ids
        assert callable(definition.verified_value_extractor)
        assert callable(definition.claim_renderer)
        assert callable(definition.caveat_provider)
        assert definition.capability_categories
        assert spec.capability_categories == definition.capability_categories
        assert spec.public_tool is not None
        assert spec.domain in {"core", "finance"}
        assert definition.claimable_statuses
        template = PLAN_TEMPLATES[spec.script_ref.script_id]
        assert template.script_ref == definition.spec.script_ref
        assert template.requires_active_artifact is definition.spec.requires_active_artifact
        assert template.satisfies_requirement_ids == definition.requirement_ids
        assert template.verifier_ids == definition.verifier_ids
    assert registry.capability_categories() == tuple(
        sorted(registry.capability_categories(), key=str.casefold)
    )


def test_definition_rejects_missing_or_duplicate_plan_contracts() -> None:
    with pytest.raises(ValueError, match="requirement"):
        replace(REGISTERED_TABLE, requirement_ids=())
    with pytest.raises(ValueError, match="requirement"):
        replace(REGISTERED_TABLE, requirement_ids=("R_same", "R_same"))
    with pytest.raises(ValueError, match="verifier"):
        replace(REGISTERED_TABLE, verifier_ids=())
    with pytest.raises(ValueError, match="verifier"):
        replace(REGISTERED_TABLE, verifier_ids=("same", "same"))
    with pytest.raises(ValueError, match="extractor"):
        replace(REGISTERED_TABLE, verified_value_extractor=None)
    with pytest.raises(ValueError, match="renderer"):
        replace(REGISTERED_TABLE, claim_renderer=None)
    with pytest.raises(ValueError, match="caveat"):
        replace(REGISTERED_TABLE, caveat_provider=None)
    with pytest.raises(ValueError, match="claimable statuses"):
        replace(REGISTERED_TABLE, claimable_statuses=frozenset())
    drifted_spec = REGISTERED_TABLE.spec.model_copy(
        update={"capability_categories": ("different",)}
    )
    with pytest.raises(ValueError, match="selector spec"):
        replace(REGISTERED_TABLE, spec=drifted_spec)


def test_definition_rejects_a_schema_that_drifted_from_its_params_model() -> None:
    bad_spec = REGISTERED_TABLE.spec.model_copy(update={"parameters_schema": {"type": "object"}})
    with pytest.raises(ValueError, match="schema"):
        replace(REGISTERED_TABLE, spec=bad_spec)


def test_registry_still_rejects_duplicate_definitions() -> None:
    with pytest.raises(RegistryError, match="Duplicate"):
        ScriptRegistry((REGISTERED_TABLE, REGISTERED_TABLE))


def test_central_publication_and_verification_have_no_recipe_id_switches() -> None:
    for function in (render_verified_payload, verify_recipe_payload):
        source = inspect.getsource(function)
        assert "script_id ==" not in source
        assert "script_id in {" not in source
