"""The action registry is only worth having if it cannot drift.

Every test here attacks one way the nine declarations could quietly stop
agreeing with a table the runtime enforces: the phase guard, the script
registry, the tool boundary's failure codes, or the artifact types a chain of
steps has to hand along. A registry that merely existed would be documentation.
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from typing import get_args

from pydantic import ValidationError

from peanottsmor.contracts import Phase
from peanottsmor.contracts.action import (
    ActionInput,
    ActionRecovery,
    ActionSpec,
    ArtifactKind,
    PlanActionName,
    RecipeBackend,
    ToolBackend,
)
from peanottsmor.contracts.plan import BindingSourceKey
from peanottsmor.orchestration.actions import (
    ACTION_SPECS,
    MAX_TABLE_ROWS,
    ActionRegistryError,
    export_payload,
    lookup_action,
    validate_action_registry,
)
from peanottsmor.orchestration.phases import ALLOWED_ACTIONS
from peanottsmor.scripts.spec import canonical_json
from peanottsmor.tools.boundary import status_for_error_code

ROOT = Path(__file__).resolve().parents[1]


def _with(action_name: str, **updates: object) -> tuple[ActionSpec, ...]:
    """The full registry with one spec replaced, bypassing its own validators.

    `model_copy` is deliberate: these cases test the registry-level checks, and
    several of them are shapes `ActionSpec` would refuse on its own.
    """

    return tuple(
        spec.model_copy(update=updates) if spec.action_name == action_name else spec
        for spec in ACTION_SPECS
    )


class RegistryShapeTests(unittest.TestCase):
    def test_every_declared_action_is_registered_exactly_once(self) -> None:
        names = [spec.action_name for spec in ACTION_SPECS]
        self.assertEqual(sorted(names), sorted(get_args(PlanActionName)))
        self.assertEqual(len(names), len(set(names)))

    def test_lookup_names_the_action_it_could_not_find(self) -> None:
        self.assertEqual(lookup_action("build_table").action_name, "build_table")
        with self.assertRaises(ActionRegistryError) as caught:
            lookup_action("summarise_everything")
        self.assertEqual(caught.exception.reason_code, "unregistered_action")

    def test_artifact_kind_is_a_superset_of_the_older_binding_key(self) -> None:
        """The fold into one type has to be a rename, not a remap."""

        self.assertTrue(set(get_args(BindingSourceKey)) <= set(get_args(ArtifactKind)))

    def test_row_ceiling_matches_the_generic_extractor_cap(self) -> None:
        source = (
            ROOT / "src" / "peanottsmor" / "web" / "extractors" / "_generic.py"
        ).read_text(encoding="utf-8")
        self.assertIn(f"max_rows={MAX_TABLE_ROWS:_}", source)


class AgreementWithTheRuntimeTests(unittest.TestCase):
    def test_the_committed_registry_validates(self) -> None:
        validate_action_registry()

    def test_every_backend_is_permitted_in_every_declared_phase(self) -> None:
        """Re-derived here rather than trusting the validator to have run."""

        for spec in ACTION_SPECS:
            for backend in spec.backends:
                if backend.kind == "tool":
                    required = backend.tool_name
                elif backend.kind == "internal":
                    required = backend.action_name
                elif backend.kind == "recipe":
                    required = "run_recipe"
                else:
                    continue
                for phase in spec.allowed_phases:
                    self.assertIn(
                        required,
                        ALLOWED_ACTIONS[phase],
                        f"{spec.action_name} @ {phase.value}",
                    )

    def test_every_recovery_names_a_real_boundary_failure_code(self) -> None:
        for spec in ACTION_SPECS:
            for recovery in spec.recoveries:
                self.assertIsNotNone(
                    status_for_error_code(recovery.failure_code),
                    f"{spec.action_name}: {recovery.failure_code}",
                )

    def test_the_chain_closes_on_the_declared_types(self) -> None:
        """Acquisition reaches the answer without a type nobody consumes."""

        produced = {spec.output for spec in ACTION_SPECS}
        consumed = {item.kind for spec in ACTION_SPECS for item in spec.inputs}
        self.assertEqual(sorted(produced - consumed), ["published_answer"])
        self.assertIn("verified_dataset_ref", consumed)
        self.assertIn("series_ref_list", consumed)


class DriftIsRefusedTests(unittest.TestCase):
    def _assert_refused(self, specs: tuple[ActionSpec, ...], reason: str) -> None:
        with self.assertRaises(ActionRegistryError) as caught:
            validate_action_registry(specs)
        self.assertEqual(caught.exception.reason_code, reason)

    def test_an_action_cannot_grant_itself_a_phase_the_guard_denies(self) -> None:
        self._assert_refused(
            _with("fetch_url", allowed_phases=(Phase.SERIES_GROUNDING,)),
            "phase_not_permitted",
        )

    def test_a_recipe_backend_must_be_in_the_script_registry(self) -> None:
        self._assert_refused(
            _with(
                "extract_dataset",
                backends=(RecipeBackend(script_id="no_such_recipe"),),
            ),
            "unregistered_script",
        )

    def test_a_recovery_cannot_invent_a_failure_code(self) -> None:
        self._assert_refused(
            _with(
                "build_table",
                recoveries=(
                    ActionRecovery(failure_code="grain_went_sideways", strategy="stop"),
                ),
            ),
            "unknown_failure_code",
        )

    def test_a_verifier_must_be_one_the_registry_can_run(self) -> None:
        self._assert_refused(
            _with("verify_result", verifier_ids=("verify.everything",)),
            "unregistered_verifier",
        )

    def test_an_output_nobody_consumes_is_refused(self) -> None:
        self._assert_refused(
            _with(
                "render_answer",
                inputs=(ActionInput(argument="facts", kind="table_artifact_ref"),),
            ),
            "orphan_output",
        )

    def test_a_missing_action_is_a_boot_failure(self) -> None:
        self._assert_refused(
            tuple(spec for spec in ACTION_SPECS if spec.action_name != "render_answer"),
            "incomplete_registry",
        )


class SpecContractTests(unittest.TestCase):
    """`ActionSpec` refuses an incoherent declaration on its own."""

    def _base(self, **overrides: object) -> dict[str, object]:
        payload: dict[str, object] = {
            "action_name": "build_table",
            "description_tr": "Yeterince uzun bir Türkçe açıklama metni.",
            "backends": (ToolBackend(tool_name="lakehouse"),),
            "output": "table_artifact_ref",
            "allowed_phases": (Phase.RECIPE_EXECUTION,),
            "cost_class": "local_compute",
            "postconditions": ("output_pointer_present",),
        }
        payload.update(overrides)
        return payload

    def test_the_base_shape_is_accepted(self) -> None:
        ActionSpec(**self._base())

    def test_leaving_the_machine_requires_an_approval_kind(self) -> None:
        with self.assertRaises(ValidationError):
            ActionSpec(**self._base(cost_class="external_call", max_external_calls=1))

    def test_a_local_action_cannot_budget_for_external_calls(self) -> None:
        with self.assertRaises(ValidationError):
            ActionSpec(**self._base(max_external_calls=1))

    def test_an_external_action_cannot_budget_zero_calls(self) -> None:
        with self.assertRaises(ValidationError):
            ActionSpec(
                **self._base(cost_class="external_heavy", approval="external_fetch")
            )

    def test_duplicate_input_arguments_are_refused(self) -> None:
        with self.assertRaises(ValidationError):
            ActionSpec(
                **self._base(
                    inputs=(
                        ActionInput(argument="series", kind="series_ref_list"),
                        ActionInput(argument="series", kind="table_artifact_ref"),
                    )
                )
            )

    def test_two_recoveries_for_one_failure_code_are_refused(self) -> None:
        with self.assertRaises(ValidationError):
            ActionSpec(
                **self._base(
                    recoveries=(
                        ActionRecovery(failure_code="join_key_missing", strategy="stop"),
                        ActionRecovery(
                            failure_code="join_key_missing", strategy="ask_user"
                        ),
                    )
                )
            )

    def test_an_action_cannot_plan_itself_as_its_own_recovery(self) -> None:
        with self.assertRaises(ValidationError):
            ActionSpec(
                **self._base(
                    recoveries=(
                        ActionRecovery(
                            failure_code="join_key_missing",
                            strategy="insert_action",
                            insert_action="build_table",
                        ),
                    )
                )
            )


class RecoveryContractTests(unittest.TestCase):
    def test_stop_and_ask_user_carry_no_candidate(self) -> None:
        for strategy in ("stop", "ask_user"):
            with self.assertRaises(ValidationError):
                ActionRecovery(
                    failure_code="join_key_missing",
                    strategy=strategy,
                    insert_action="acquire_from_adapter",
                )

    def test_insert_action_requires_an_action_name(self) -> None:
        with self.assertRaises(ValidationError):
            ActionRecovery(
                failure_code="series_not_registered", strategy="insert_action"
            )

    def test_single_remediation_requires_a_script_ref(self) -> None:
        with self.assertRaises(ValidationError):
            ActionRecovery(failure_code="parser_failed", strategy="single_remediation")

    def test_the_catalog_gap_is_recovered_by_acquisition(self) -> None:
        """The policy this whole chain exists for, asserted rather than described."""

        recovery = lookup_action("resolve_catalog").recovery_for("series_not_registered")
        assert recovery is not None
        self.assertEqual(recovery.strategy, "insert_action")
        self.assertEqual(recovery.insert_action, "acquire_from_adapter")

    def test_a_grain_mismatch_stops_rather_than_repairing_itself(self) -> None:
        recovery = lookup_action("build_table").recovery_for("mixed_grain_unsupported")
        assert recovery is not None
        self.assertEqual(recovery.strategy, "stop")

    def test_an_ambiguous_parser_asks_the_user(self) -> None:
        recovery = lookup_action("extract_dataset").recovery_for(
            "extraction_schema_mismatch"
        )
        assert recovery is not None
        self.assertEqual(recovery.strategy, "ask_user")

    def test_an_unregistered_failure_code_has_no_recovery(self) -> None:
        self.assertIsNone(lookup_action("build_table").recovery_for("parser_failed"))


class CommittedFileTests(unittest.TestCase):
    def test_the_committed_record_matches_the_registry(self) -> None:
        committed = (ROOT / "config" / "actions.v1.json").read_text(encoding="utf-8")
        self.assertEqual(committed, canonical_json(export_payload()))

    def test_the_export_is_byte_stable(self) -> None:
        self.assertEqual(
            canonical_json(export_payload()), canonical_json(export_payload())
        )

    def test_the_committed_record_satisfies_its_schema(self) -> None:
        try:
            import jsonschema
        except ImportError:  # pragma: no cover - optional dev dependency
            self.skipTest("jsonschema kurulu değil")
        schema = json.loads(
            (ROOT / "config" / "actions.v1.schema.json").read_text(encoding="utf-8")
        )
        payload = json.loads(
            (ROOT / "config" / "actions.v1.json").read_text(encoding="utf-8")
        )
        jsonschema.validate(payload, schema)


if __name__ == "__main__":
    unittest.main()
