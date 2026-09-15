"""The envelope every public tool returns, tested without any tool existing yet.

`docs/TOOL_CONTRACT.md` was written before a tool was, and section 5b records
the one line of it that stayed unimplemented: "`ToolResult` envelope -- not
written -- it lands with the first tool." Landing it *with* the first tool is
exactly what these tests are here to avoid. A defect in the translation from a
raised `LakehouseError` into a returned `invalid` would look, from the outside,
like the lakehouse refusing the wrong thing.

The decisions worth stating outright, because each could reasonably have gone
the other way:

* `data_out_of_range` is `invalid`, not `inconclusive`. The covered window is
  knowable before the call and narrowing it is a repair the planner can make.
* `series_not_materialised` is `error`, not `invalid`. The series is fine and
  the request is fine; our storage is missing a column, and no rephrasing by
  the planner fixes that.
* An oversized `summary` is dropped rather than truncated, and drags the whole
  result to `error`. A truncated digest reads like a complete one.
* A crash contributes its exception class name and nothing else. Messages carry
  absolute paths and sometimes the user's own question, and `summary` is the
  one field that enters model context.
"""

from __future__ import annotations

import ast
import unittest
from pathlib import Path

from peanottsmor.contracts import ExecutionStatus, ScriptRef, ScriptResult
from peanottsmor.tools import (
    CRASH_ERROR_CODE,
    SUMMARY_BYTE_LIMIT,
    SUMMARY_NOT_SERIALISABLE_ERROR_CODE,
    SUMMARY_TOO_LARGE_ERROR_CODE,
    ToolOutcome,
    call_tool,
    combine_script_results,
    declared_error_code,
    refusal_result,
    status_for_error_code,
    tool_result,
)
from peanottsmor.tools.boundary import UNCLASSIFIED_ERROR_CODE_WARNING

ROOT = Path(__file__).resolve().parents[1]

# Modules whose refusals reach the agent through a public tool. Every string
# error code raised here must be classified by the boundary.
RAISING_MODULES = (
    *sorted((ROOT / "src" / "peanottsmor" / "lakehouse").glob("*.py")),
    ROOT / "src" / "peanottsmor" / "evidence" / "artifacts.py",
)
RAISING_CLASSES = frozenset({"LakehouseError", "ArtifactStoreError"})


class DeclaredRefusal(RuntimeError):
    """Stand-in for a library error that declares a code, as the real ones do."""

    def __init__(self, error_code: str, message: str = "") -> None:
        super().__init__(message)
        self.error_code = error_code


def script_result(
    status: ExecutionStatus,
    *,
    script_id: str = "resample",
    artifact_ids: tuple[str, ...] = (),
    evidence_ids: tuple[str, ...] = (),
    sources: tuple[str, ...] = (),
    warnings_tr: tuple[str, ...] = (),
    error_code: str | None = None,
    retryable: bool = False,
) -> ScriptResult:
    return ScriptResult(
        script_ref=ScriptRef(script_id=script_id, version="1.0.0"),
        status=status,
        artifact_ids=list(artifact_ids),
        evidence_ids=list(evidence_ids),
        sources=list(sources),
        warnings_tr=list(warnings_tr),
        error_code=error_code,
        retryable=retryable,
    )


class TheSuccessPathTests(unittest.TestCase):
    def test_an_outcome_becomes_a_tool_result(self) -> None:
        result = call_tool(
            "lakehouse",
            lambda: ToolOutcome(
                summary={"row_count": 66, "period": "2021-01..2026-06"},
                artifact_ids=("artifact_a",),
                evidence_ids=("ev_1",),
                sources=("bddk",),
            ),
        )
        self.assertEqual(result.status, ExecutionStatus.OK)
        self.assertEqual(result.tool_name, "lakehouse")
        self.assertEqual(result.summary["row_count"], 66)
        self.assertEqual(result.artifact_ids, ["artifact_a"])
        self.assertIsNone(result.error_code)
        self.assertFalse(result.retryable)

    def test_inconclusive_is_carried_through_and_is_not_a_failure(self) -> None:
        # Section 2: "Continue; ... Never treated as failure".
        result = call_tool(
            "causality",
            lambda: ToolOutcome(
                status=ExecutionStatus.INCONCLUSIVE,
                summary={"reason": "too_few_points"},
                warnings_tr=["Gozlem sayisi az."],
            ),
        )
        self.assertEqual(result.status, ExecutionStatus.INCONCLUSIVE)
        self.assertIsNone(result.error_code)
        self.assertIn("Gozlem sayisi az.", result.warnings_tr)


class TheRefusalTranslationTests(unittest.TestCase):
    def test_a_declared_refusal_becomes_invalid_and_keeps_its_code(self) -> None:
        def handler() -> ToolOutcome:
            raise DeclaredRefusal("series_not_registered", "x katalogda yok")

        result = call_tool("lakehouse", handler)
        self.assertEqual(result.status, ExecutionStatus.INVALID)
        self.assertEqual(result.error_code, "series_not_registered")
        self.assertIn("x katalogda yok", result.warnings_tr)
        self.assertFalse(result.retryable)

    def test_a_storage_gap_is_an_error_not_a_planner_mistake(self) -> None:
        def handler() -> ToolOutcome:
            raise DeclaredRefusal("series_not_materialised", "sutun yok")

        result = call_tool("lakehouse", handler)
        self.assertEqual(result.status, ExecutionStatus.ERROR)
        self.assertEqual(result.error_code, "series_not_materialised")
        self.assertFalse(result.retryable)

    def test_an_out_of_range_window_stays_repairable(self) -> None:
        self.assertEqual(
            status_for_error_code("data_out_of_range"), ExecutionStatus.INVALID
        )

    def test_a_crash_never_leaks_its_message(self) -> None:
        secret = r"C:\Users\someone\question.txt"

        def handler() -> ToolOutcome:
            raise KeyError(secret)

        result = call_tool("lakehouse", handler)
        self.assertEqual(result.status, ExecutionStatus.ERROR)
        self.assertEqual(result.error_code, CRASH_ERROR_CODE)
        self.assertEqual(result.summary, {"exception": "KeyError"})
        self.assertNotIn(secret, repr(result.model_dump()))

    def test_an_unclassified_code_is_loud_rather_than_assumed_invalid(self) -> None:
        result = refusal_result("lakehouse", DeclaredRefusal("brand_new_refusal"))
        self.assertEqual(result.status, ExecutionStatus.ERROR)
        self.assertEqual(result.error_code, "brand_new_refusal")
        self.assertIn(UNCLASSIFIED_ERROR_CODE_WARNING, result.warnings_tr)

    def test_an_exception_without_a_code_is_not_an_expected_refusal(self) -> None:
        self.assertIsNone(declared_error_code(ValueError("bos")))
        self.assertIsNone(declared_error_code(DeclaredRefusal("")))
        self.assertEqual(
            declared_error_code(DeclaredRefusal("arguments_invalid")),
            "arguments_invalid",
        )

    def test_every_refusal_the_libraries_raise_is_classified(self) -> None:
        """The libraries and the boundary grow on different days.

        `series_not_materialised` was added to the lakehouse yesterday. The day
        someone adds the next refusal, this test names it rather than letting
        it fall through to the unclassified branch in production.
        """

        raised: dict[str, str] = {}
        for module in RAISING_MODULES:
            tree = ast.parse(module.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                func = node.func
                name = func.id if isinstance(func, ast.Name) else None
                if name not in RAISING_CLASSES or not node.args:
                    continue
                first = node.args[0]
                if isinstance(first, ast.Constant) and isinstance(first.value, str):
                    raised[first.value] = module.name

        self.assertTrue(raised, "no refusal codes found; the scan itself is broken")
        unclassified = {
            code: where
            for code, where in sorted(raised.items())
            if status_for_error_code(code) is None
        }
        self.assertEqual(unclassified, {})


class TheSummaryBudgetTests(unittest.TestCase):
    def test_a_summary_at_the_limit_is_published(self) -> None:
        # The serialised form carries the key and the quotes too, so the value
        # is sized against the limit rather than assumed to be the whole cost.
        value = "x" * (SUMMARY_BYTE_LIMIT - len('{"k":""}'))
        result = tool_result(
            "lakehouse", status=ExecutionStatus.OK, summary={"k": value}
        )
        self.assertEqual(result.status, ExecutionStatus.OK)
        self.assertEqual(result.summary["k"], value)

    def test_an_oversized_summary_is_dropped_and_the_result_goes_red(self) -> None:
        rows = {f"m{index:03d}": "9" * 20 for index in range(200)}
        result = tool_result("lakehouse", status=ExecutionStatus.OK, summary=rows)
        self.assertEqual(result.status, ExecutionStatus.ERROR)
        self.assertEqual(result.error_code, SUMMARY_TOO_LARGE_ERROR_CODE)
        self.assertEqual(result.summary["dropped_keys"], sorted(rows))
        self.assertNotIn("9" * 20, repr(result.summary))
        self.assertTrue(
            any(str(SUMMARY_BYTE_LIMIT) in warning for warning in result.warnings_tr)
        )

    def test_a_summary_that_cannot_be_serialised_is_refused_not_raised(self) -> None:
        # A NaN mean is an ordinary outcome here, and the boundary is the layer
        # that promised never to raise. It reports the defect instead.
        result = tool_result(
            "lakehouse",
            status=ExecutionStatus.OK,
            summary={"mean": float("nan"), "row_count": 66},
        )
        self.assertEqual(result.status, ExecutionStatus.ERROR)
        self.assertEqual(result.error_code, SUMMARY_NOT_SERIALISABLE_ERROR_CODE)
        self.assertEqual(result.summary["dropped_keys"], ["mean", "row_count"])

    def test_an_oversized_summary_keeps_an_existing_error_code(self) -> None:
        # A real failure that also over-filled its summary is still reported as
        # the failure it was; the size defect only adds the warning.
        rows = {f"m{index:03d}": "9" * 20 for index in range(200)}
        result = tool_result(
            "lakehouse",
            status=ExecutionStatus.ERROR,
            summary=rows,
            error_code="data_precondition_failed",
        )
        self.assertEqual(result.error_code, "data_precondition_failed")
        self.assertEqual(result.summary["dropped_keys"], sorted(rows))


class TheChildCombinationTests(unittest.TestCase):
    def test_the_worst_child_decides_the_status(self) -> None:
        children = (
            script_result(ExecutionStatus.OK),
            script_result(ExecutionStatus.INCONCLUSIVE, script_id="deflate"),
            script_result(
                ExecutionStatus.INVALID,
                script_id="rebase_index",
                error_code="arguments_invalid",
            ),
        )
        result = combine_script_results("lakehouse", children)
        self.assertEqual(result.status, ExecutionStatus.INVALID)
        self.assertEqual(result.error_code, "arguments_invalid")
        self.assertFalse(result.retryable)

    def test_an_error_child_outranks_an_invalid_one_and_may_be_retryable(self) -> None:
        children = (
            script_result(ExecutionStatus.INVALID, error_code="arguments_invalid"),
            script_result(
                ExecutionStatus.ERROR,
                script_id="deflate",
                error_code="execution_failed",
                retryable=True,
            ),
        )
        result = combine_script_results("lakehouse", children)
        self.assertEqual(result.status, ExecutionStatus.ERROR)
        self.assertEqual(result.error_code, "execution_failed")
        self.assertTrue(result.retryable)

    def test_all_ok_children_produce_no_error_code(self) -> None:
        children = (
            script_result(ExecutionStatus.OK, retryable=True),
            script_result(ExecutionStatus.OK, script_id="deflate"),
        )
        result = combine_script_results("lakehouse", children)
        self.assertEqual(result.status, ExecutionStatus.OK)
        self.assertIsNone(result.error_code)
        self.assertFalse(result.retryable)

    def test_ids_are_merged_in_order_without_duplicates(self) -> None:
        children = (
            script_result(
                ExecutionStatus.OK,
                artifact_ids=("a", "b"),
                evidence_ids=("ev_1",),
                sources=("bddk",),
                warnings_tr=("Ayni uyari",),
            ),
            script_result(
                ExecutionStatus.OK,
                script_id="deflate",
                artifact_ids=("b", "c"),
                evidence_ids=("ev_1", "ev_2"),
                sources=("bddk", "evds"),
                warnings_tr=("Ayni uyari", "Baska uyari"),
            ),
        )
        result = combine_script_results(
            "lakehouse", children, extra_warnings_tr=("Arac uyarisi",)
        )
        self.assertEqual(result.artifact_ids, ["a", "b", "c"])
        self.assertEqual(result.evidence_ids, ["ev_1", "ev_2"])
        self.assertEqual(result.sources, ["bddk", "evds"])
        self.assertEqual(
            result.warnings_tr, ["Ayni uyari", "Baska uyari", "Arac uyarisi"]
        )

    def test_a_child_script_id_never_becomes_the_tool_name(self) -> None:
        # Section 2: "A primitive or recipe never invents a public tool name."
        result = combine_script_results(
            "lakehouse", (script_result(ExecutionStatus.OK, script_id="deflate"),)
        )
        self.assertEqual(result.tool_name, "lakehouse")

    def test_combining_nothing_is_a_programming_error(self) -> None:
        with self.assertRaises(ValueError):
            combine_script_results("lakehouse", ())


if __name__ == "__main__":
    unittest.main()
