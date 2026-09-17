"""The checkpointed state must be small, typed and free of user text.

These run without LangGraph installed: the state shape is a contract in its own
right, and it is the one that decides what ends up on disk.
"""

from __future__ import annotations

import hashlib
import json
import unittest

import pydantic

from peanottsmor.contracts import Phase
from peanottsmor.orchestration.graph_state import (
    ArtifactPointer,
    OrchestratorGraphState,
    RunStateModel,
    ScriptPointer,
    advance,
    from_graph_state,
    to_graph_state,
)
from peanottsmor.orchestration.phases import PhaseViolation


QUESTION = "2021-2025 arası konut kredisi bakiyesi ve faizini aylık göster."
QUESTION_HASH = hashlib.sha256(QUESTION.encode("utf-8")).hexdigest()


def _state(**overrides: object) -> RunStateModel:
    payload: dict[str, object] = {
        "run_id": "run_1",
        "session_id": "sess_1",
        "command_id": "cmd_1",
        "domain_revision": 0,
        "phase": Phase.CLASSIFY,
        "question_sha256": QUESTION_HASH,
    }
    payload.update(overrides)
    return RunStateModel(**payload)  # type: ignore[arg-type]


class StateSurvivesCheckpointingTests(unittest.TestCase):
    def test_a_full_state_is_json_serialisable(self) -> None:
        state = _state(
            phase=Phase.SYNTHESIS,
            context_package_id="ctx_42c9848c7443ff7b",
            selection=ScriptPointer(
                script_id="deflate_housing_credit", version="1.0.0"
            ),
            arguments={"base_month": "2024-06"},
            execution_fingerprint="c" * 64,
            plan_version=1,
            step_id="step_1_deflate_housing_credit",
            input_artifact=ArtifactPointer(artifact_id="artifact_a", version=1),
            produced_artifact=ArtifactPointer(artifact_id="artifact_a", version=2),
        )
        encoded = json.dumps(to_graph_state(state))
        self.assertEqual(from_graph_state(json.loads(encoded)), state)

    def test_the_two_representations_declare_the_same_fields(self) -> None:
        # A field added to one and not the other would be silently dropped at
        # the checkpoint boundary.
        self.assertEqual(
            set(OrchestratorGraphState.__annotations__),
            set(RunStateModel.model_fields),
        )

    def test_a_checkpoint_from_another_version_fails_loudly(self) -> None:
        stored = dict(to_graph_state(_state()))
        stored["a_field_we_removed"] = "x"
        with self.assertRaises(pydantic.ValidationError):
            from_graph_state(stored)  # type: ignore[arg-type]


class StateKeepsNoUserTextTests(unittest.TestCase):
    def test_the_question_is_carried_as_a_hash(self) -> None:
        serialized = json.dumps(to_graph_state(_state()))
        self.assertNotIn(QUESTION, serialized)
        self.assertIn(QUESTION_HASH, serialized)

    def test_the_question_itself_cannot_be_added_to_the_state(self) -> None:
        with self.assertRaises(pydantic.ValidationError):
            _state(question_tr=QUESTION)

    def test_a_malformed_hash_is_refused(self) -> None:
        for value in ("", "not-a-hash", QUESTION_HASH[:63], QUESTION_HASH.upper()):
            with self.assertRaises(pydantic.ValidationError, msg=value):
                _state(question_sha256=value)


class PointersAreExactTests(unittest.TestCase):
    def test_new_pointer_fields_are_optional(self) -> None:
        state = _state()
        self.assertIsNone(state.candidate_set_id)
        self.assertIsNone(state.document_artifact)
        self.assertIsNone(state.web_dataset_artifact)
        self.assertIsNone(state.completed_step_ids)
        self.assertIsNone(state.last_tool_name)

    def test_checkpoint_state_holds_only_pointers_not_document_bytes(self) -> None:
        state = _state(
            candidate_set_id="cset_1",
            document_artifact=ArtifactPointer(artifact_id="doc_bddk", version=1),
            web_dataset_artifact=ArtifactPointer(artifact_id="webds_1", version=1),
            completed_step_ids=["s_fetch", "s_recipe"],
        )
        dumped = json.dumps(to_graph_state(state), ensure_ascii=False)
        self.assertNotIn(QUESTION, dumped)
        self.assertNotIn("document.bin", dumped)
        self.assertNotIn("<html", dumped)
        self.assertNotIn("</html>", dumped)
        self.assertNotIn("PK\u0003\u0004", dumped)
        self.assertLess(len(dumped), 4000)
        restored = from_graph_state(json.loads(dumped))
        self.assertEqual(restored.document_artifact.artifact_id, "doc_bddk")
        self.assertEqual(restored.completed_step_ids, ["s_fetch", "s_recipe"])

    def test_an_artifact_version_starts_at_one(self) -> None:
        with self.assertRaises(pydantic.ValidationError):
            ArtifactPointer(artifact_id="artifact_a", version=0)

    def test_a_script_pointer_needs_both_halves(self) -> None:
        with self.assertRaises(pydantic.ValidationError):
            ScriptPointer(script_id="deflate_housing_credit", version="")

    def test_a_plan_version_starts_at_one(self) -> None:
        with self.assertRaises(pydantic.ValidationError):
            _state(plan_version=0)


class AdvanceEnforcesTheGraphTests(unittest.TestCase):
    def test_a_declared_move_is_allowed_and_carries_updates(self) -> None:
        moved = advance(
            _state(phase=Phase.PLAN_VALIDATION),
            Phase.RECIPE_EXECUTION,
            step_id="step_1_analyze_housing_credit_rate",
        )
        self.assertEqual(moved.phase, Phase.RECIPE_EXECUTION)
        self.assertEqual(moved.step_id, "step_1_analyze_housing_credit_rate")

    def test_skipping_the_graph_is_refused(self) -> None:
        with self.assertRaises(PhaseViolation):
            advance(_state(), Phase.COMPLETED)

    def test_a_finished_run_makes_no_further_move(self) -> None:
        with self.assertRaises(PhaseViolation):
            advance(_state(phase=Phase.COMPLETED), Phase.CLASSIFY)

    def test_advancing_leaves_the_previous_state_untouched(self) -> None:
        before = _state()
        advance(before, Phase.SERIES_GROUNDING)
        self.assertEqual(before.phase, Phase.CLASSIFY)

    def test_the_mvp_route_is_walkable_end_to_end(self) -> None:
        # The spine Q01/Q02 follow in W2: one selector call settles classification
        # and grounding, the plan is compiled, one recipe runs, and verification
        # through synthesis is filled in during W3.
        route = (
            Phase.SERIES_GROUNDING,
            Phase.METHOD_GROUNDING,
            Phase.PLAN_VALIDATION,
            Phase.RECIPE_EXECUTION,
            Phase.RESULT_VERIFICATION,
            Phase.EVIDENCE_BINDING,
            Phase.SYNTHESIS,
            Phase.COMPLETED,
        )
        state = _state()
        for target in route:
            state = advance(state, target)
        self.assertEqual(state.phase, Phase.COMPLETED)

    def test_every_phase_can_stop_inconclusively(self) -> None:
        for phase in (
            Phase.CLASSIFY,
            Phase.PLAN_VALIDATION,
            Phase.RECIPE_EXECUTION,
            Phase.SYNTHESIS,
        ):
            stopped = advance(_state(phase=phase), Phase.INCONCLUSIVE)
            self.assertEqual(stopped.phase, Phase.INCONCLUSIVE)
