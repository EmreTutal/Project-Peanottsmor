"""The eval must measure the product, not itself.

Two ways a small eval goes wrong, and one test for each. It can drift from the
scope decision — running a list of its own rather than the questions the fixture
marks as locked. And it can flatter itself: a fixture run hands the runtime a
decision we wrote, so reporting that as routing success would be scoring our own
test data.

The final check keeps all four locked capabilities explicit: Q21 must continue
Q02 rather than being flattened into an unrelated one-shot table.
"""

from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "run_narrow_eval.py"
FIXTURE = ROOT / "tests" / "fixtures" / "agent_questions_v1.json"
CAPABILITY_MATRIX = ROOT / "docs" / "analysis" / "CAPABILITY_MATRIX.json"

pytest.importorskip("langgraph")
pytest.importorskip("langgraph.checkpoint.sqlite")


def _module():
    spec = importlib.util.spec_from_file_location("narrow_eval", SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    # Registered before execution: `@dataclass` resolves string annotations
    # through `sys.modules`, and a module missing from it fails to build one.
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


class NarrowEvalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.module = _module()
        temp_root = ROOT / "runtime" / "tmp"
        temp_root.mkdir(parents=True, exist_ok=True)
        cls._directory = tempfile.TemporaryDirectory(
            prefix="narrow_eval_test_", dir=temp_root
        )
        cls.report = cls.module.run_eval(live=False, workspace=Path(cls._directory.name))

    @classmethod
    def tearDownClass(cls) -> None:
        cls._directory.cleanup()

    def _case(self, case_id: str) -> dict:
        return next(case for case in self.report["cases"] if case["case_id"] == case_id)


class ScopeComesFromCapabilityMatrixTests(NarrowEvalTests):
    def test_the_eval_runs_the_locked_baseline_and_verified_activations(self) -> None:
        fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
        matrix = json.loads(CAPABILITY_MATRIX.read_text(encoding="utf-8"))
        active = {
            question["id"]
            for question in matrix["questions"]
            if question["status"] in {"supported", "guardrail"}
        }
        self.assertEqual(
            [case["case_id"] for case in self.report["cases"]],
            [case["id"] for case in fixture["cases"] if case["id"] in active],
        )

    def test_a_gated_or_excluded_question_is_never_run(self) -> None:
        suite = json.loads(FIXTURE.read_text(encoding="utf-8"))
        matrix = json.loads(CAPABILITY_MATRIX.read_text(encoding="utf-8"))
        active = {
            question["id"]
            for question in matrix["questions"]
            if question["status"] in {"supported", "guardrail"}
        }
        excluded = {
            case["id"]
            for case in suite["cases"]
            if case["id"] not in active
        }
        ran = {case["case_id"] for case in self.report["cases"]}
        self.assertFalse(ran & excluded)


class MeasuresTheProductTests(NarrowEvalTests):
    def test_the_answering_questions_reach_their_answer(self) -> None:
        for case_id in (
            "Q01",
            "Q02",
            "Q05",
            "Q13",
            "Q14",
            "Q15",
            "Q18",
            "Q19",
            "Q21",
        ):
            with self.subTest(case=case_id):
                case = self._case(case_id)
                self.assertTrue(case["semantic_ok"], case)
                self.assertEqual(case["observed"], "answer")

    def test_the_q17_guardrail_keeps_the_stock_flow_limitation(self) -> None:
        case = self._case("Q17")
        self.assertTrue(case["semantic_ok"], case)
        self.assertEqual(case["observed"], "data_limitation")
        self.assertEqual(case["error_code"], "data_limitation_stock_flow")

    def test_the_clarification_question_asks_and_then_stops(self) -> None:
        case = self._case("Q20")
        self.assertTrue(case["semantic_ok"], case)
        self.assertEqual(case["observed"], "clarify_then_data_limitation")
        # Asking alone is not success; the run must also refuse to compute.
        self.assertEqual(case["error_code"], "data_limitation")

    def test_the_continuation_builds_on_the_first_table(self) -> None:
        # Q02 is only meaningful if it ran against what Q01 produced.
        self.assertEqual(self.module.CONTINUES["Q02"], "Q01")
        self.assertEqual(self.module.CONTINUES["Q21"], "Q02")
        self.assertTrue(self._case("Q02")["semantic_ok"])
        self.assertTrue(self._case("Q21")["semantic_ok"])


class DoesNotFlatterItselfTests(NarrowEvalTests):
    def test_a_fixture_run_does_not_claim_to_have_measured_routing(self) -> None:
        self.assertFalse(self.report["routing_measured"])
        for case in self.report["cases"]:
            self.assertEqual(case["routing"], "not_measured", case["case_id"])

    def test_no_locked_work_is_reported_missing(self) -> None:
        self.assertEqual(self.report["not_implemented"], [])

    def test_no_score_is_averaged_over_the_small_active_set(self) -> None:
        # A rate over this few cases would invite reading noise as signal, so
        # the report counts and names instead.
        self.assertNotIn("pass_rate", self.report)
        self.assertEqual(self.report["semantic_passed"], 11)
        self.assertEqual(self.report["locked_case_count"], 4)
        self.assertEqual(self.report["active_case_count"], 11)


def test_q15_explicit_fixture_eval_stays_separate_from_routing_measurement(tmp_path) -> None:
    module = _module()
    report = module.run_eval(
        live=False,
        workspace=tmp_path,
        case_ids=("Q15",),
    )

    assert report["selection_scope"] == "explicit_case"
    assert report["requested_case_ids"] == ["Q15"]
    assert report["active_case_count"] == 1
    assert report["semantic_passed"] == 1
    assert report["routing_measured"] is False
    assert report["cases"][0]["case_id"] == "Q15"
    assert report["cases"][0]["observed"] == "answer"
    assert report["cases"][0]["routing"] == "not_measured"


class ReportKeepsNoQuestionTextTests(NarrowEvalTests):
    def test_each_case_is_identified_by_hash(self) -> None:
        for case in self.report["cases"]:
            self.assertRegex(case["question_sha256"], r"^[0-9a-f]{64}$")

    def test_the_report_carries_no_prompt_or_model_output(self) -> None:
        serialized = json.dumps(self.report, ensure_ascii=False)
        suite = json.loads(FIXTURE.read_text(encoding="utf-8"))
        for case in suite["cases"]:
            if case["id"] in {item["case_id"] for item in self.report["cases"]}:
                self.assertNotIn(case["question_tr"], serialized)
