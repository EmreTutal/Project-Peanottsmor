"""When the Lakehouse tool may run, and the narrower question of when it may write.

`ALLOWED_ACTIONS` has permitted `lakehouse` in two phases since W1, and nothing
called it. Wiring it raised a question the action table cannot express: both
phases may *run* it, but only one may *publish*.

Grounding is exploration, and many of its honest answers are refusals -- this
series is not registered, that one a reviewer rejected, those months are outside
coverage. Publishing there would leave a version directory behind for every
rejected idea, and leave an artifact id a later step could cite as though it had
been planned. The run would look entirely normal until someone asked which step
produced `v0001`.

A phase violation raises rather than returning a refusal in the envelope. A
catalog refusal is something the planner can repair by asking differently; a
write attempted in the wrong phase is our own protocol error, and the envelope
is not the place to make it look routine.
"""

from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path

from peanottsmor.catalog import load_catalog
from peanottsmor.contracts import ExecutionStatus, Phase
from peanottsmor.evidence import ArtifactStore
from peanottsmor.orchestration.materialise import PUBLISHING_PHASE, materialise_series
from peanottsmor.orchestration.phases import ALLOWED_ACTIONS, PhaseViolation
from peanottsmor.tools import LakehouseToolRequest

ROOT = Path(__file__).resolve().parents[1]
CREDIT = "bddk.housing_loans.total"
REJECTED = "evds.consumer_loans_and_cards.total"


def a_request(series_ids=(CREDIT,), **kwargs) -> LakehouseToolRequest:
    defaults = {"start_month": "2021-02", "end_month": "2021-06"}
    return LakehouseToolRequest(series_ids=series_ids, **{**defaults, **kwargs})


class TheActionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="artifacts_"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.store = ArtifactStore(
            ROOT, artifact_root=self.tmp / "artifacts", temp_root=self.tmp / "tmp"
        )

    def run_action(self, phase: Phase, *, store=None, request=None):
        return materialise_series(
            request=request or a_request(),
            catalog=load_catalog(ROOT),
            repo_root=ROOT,
            phase=phase,
            run_id="run_1",
            artifact_store=store,
        )

    def test_grounding_may_read_without_writing_anything(self) -> None:
        call = self.run_action(Phase.SERIES_GROUNDING)
        self.assertEqual(call.result.status, ExecutionStatus.OK)
        self.assertEqual(call.result.artifact_ids, [])
        self.assertIsNotNone(call.table)
        self.assertFalse(self.store.root.exists())

    def test_execution_may_publish(self) -> None:
        call = self.run_action(PUBLISHING_PHASE, store=self.store)
        self.assertEqual(call.result.status, ExecutionStatus.OK)
        self.assertEqual(call.result.artifact_ids, [call.artifact.artifact_id])
        self.assertTrue((self.store.root / call.artifact.artifact_id / "v0001").is_dir())

    def test_a_write_during_grounding_is_refused_and_leaves_no_directory(self) -> None:
        with self.assertRaises(PhaseViolation):
            self.run_action(Phase.SERIES_GROUNDING, store=self.store)
        self.assertFalse(self.store.root.exists())

    def test_a_phase_that_never_allowed_the_tool_still_does_not(self) -> None:
        for phase in (Phase.SYNTHESIS, Phase.RESULT_VERIFICATION, Phase.COMPLETED):
            with self.subTest(phase=phase.value):
                self.assertNotIn("lakehouse", ALLOWED_ACTIONS[phase])
                with self.assertRaises(PhaseViolation):
                    self.run_action(phase)

    def test_a_catalog_refusal_still_comes_back_in_the_envelope(self) -> None:
        # The phase guard must not turn a repairable refusal into an exception.
        call = self.run_action(
            Phase.SERIES_GROUNDING, request=a_request(series_ids=(REJECTED,))
        )
        self.assertEqual(call.result.status, ExecutionStatus.INVALID)
        self.assertEqual(call.result.error_code, "series_not_ready")

    def test_a_refused_call_in_the_publishing_phase_writes_nothing(self) -> None:
        call = self.run_action(
            PUBLISHING_PHASE,
            store=self.store,
            request=a_request(series_ids=(REJECTED,)),
        )
        self.assertEqual(call.result.status, ExecutionStatus.INVALID)
        self.assertEqual(call.result.artifact_ids, [])
        self.assertIsNone(call.artifact)
        self.assertFalse(any(self.store.root.glob("*/v0001")))


if __name__ == "__main__":
    unittest.main()
