"""Derived columns get an `auto` transform from what they are, not from a hint map.

Measured on 18 Sept (`scratchpad/review_0390859.md`): change_point on a ratio
column ran only through a post-selection override in the orchestrator keyed to
that one script and two column names, while `anomaly` on the same column and
`change_point` on the ratio's delta column were refused as `arguments_invalid`.
These tests pin the replacement: `column_semantics.derived_semantics` says what a
derived column is, every analytics tool reads it through the shared helper, and
the orchestrator no longer imports a recipe module or rewrites validated
arguments. Unknown derived columns are still refused, which is the safety the
old behaviour was protecting.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from peanottsmor.analytics.column_semantics import derived_semantics, lineage, resolve
from peanottsmor.analytics.recipes.banking_ratios import (
    CREDIT_DEPOSIT_RATIO_COLUMN,
    NPL_RATIO_COLUMN,
    NPL_RATIO_DELTA_COLUMN,
    NPL_NUMERATOR_CONTRIBUTION_COLUMN,
)
from peanottsmor.analytics.recipes.mortgaged_sales_share import SHARE_COLUMN
from peanottsmor.contracts import ActiveArtifactRef, ExecuteSelection, ExecutionStatus, QuestionRequest, ScriptRef
from peanottsmor.evidence.artifacts import LoadedArtifact
from peanottsmor.orchestration.execution import execute_recipe
from peanottsmor.scripts.registry import build_registry

from test_banking_ratio_recipes import q09_payload

ROOT = Path(__file__).resolve().parents[1]
REGISTRY = build_registry()


@pytest.mark.parametrize(
    ("column", "kind", "unit", "first_source"),
    [
        (NPL_RATIO_COLUMN, "ratio", "percent", "bddk.nonperforming_loans.month_end"),
        (CREDIT_DEPOSIT_RATIO_COLUMN, "ratio", "percent", "bddk.total_credit.month_end"),
        (NPL_RATIO_DELTA_COLUMN, "change", "percentage_point", "bddk.nonperforming_loans.month_end"),
        (NPL_NUMERATOR_CONTRIBUTION_COLUMN, "change", "percentage_point", "bddk.nonperforming_loans.month_end"),
        (SHARE_COLUMN, "ratio", "percent", "evds.housing_sales.mortgaged"),
        ("housing_credit_change_percent", "change", "percent", "bddk.housing_loans.total"),
        ("housing_rate_delta_percentage_point", "change", "percentage_point", "evds.housing_loan_rate"),
        ("housing_loans_real_2025_12_try_million", "stock", "TRY_million", "bddk.housing_loans.total"),
    ],
)
def test_a_known_derived_column_reports_its_kind_and_anchors_to_its_first_source(
    column, kind, unit, first_source
) -> None:
    semantics = derived_semantics(column, repo_root=ROOT)
    assert semantics is not None, column
    assert semantics.stock_or_flow == kind
    assert semantics.unit == unit
    assert semantics.status == "ready"
    assert semantics.series_id == first_source
    # It is still not a registered column, and evidence still binds through lineage.
    assert resolve(column, repo_root=ROOT) is None
    assert lineage(column, repo_root=ROOT)[0].series_id == first_source


def test_a_registered_column_is_returned_unchanged() -> None:
    assert derived_semantics("housing_loan_rate_percent", repo_root=ROOT) == resolve(
        "housing_loan_rate_percent", repo_root=ROOT
    )


@pytest.mark.parametrize("column", ["no_such_column", "something_share_of_nothing", "regime_", "x_delta"])
def test_an_unknown_derived_column_still_has_no_semantics(column) -> None:
    assert derived_semantics(column, repo_root=ROOT) is None


def _active_from(payload) -> LoadedArtifact:
    rows = tuple(
        {key: "" if value is None else str(value) for key, value in row.items()}
        for row in payload.table_rows
    )
    return LoadedArtifact(
        ref=ActiveArtifactRef(artifact_id="artifact_ratio", version=1),
        producer=payload.result.script_ref,
        columns=tuple(payload.table_rows[0]),
        rows=rows,
    )


def _run(script_id: str, arguments: dict[str, object], active: LoadedArtifact):
    return execute_recipe(
        run_id="run_derived",
        selection=ExecuteSelection(
            decision="execute",
            script_ref=ScriptRef(script_id=script_id, version="1.0.0"),
            arguments=arguments,
        ),
        warnings_tr=(),
        request=QuestionRequest(question_tr="devam sorusu", active_artifact=active.ref),
        active=active,
        registry=REGISTRY,
        repo_root=ROOT,
    )


def test_every_analytics_tool_accepts_the_ratio_and_its_delta_with_transform_left_at_auto() -> None:
    """The three refusals measured on 0390859, now all accepted, with `auto` untouched."""

    active = _active_from(q09_payload())

    ratio = _run("change_point", {"column": NPL_RATIO_COLUMN}, active)
    assert ratio.result.summary["transform"] == "none"
    assert ratio.result.summary["column"] == NPL_RATIO_COLUMN

    # A delta column is empty in the table's first month by construction, and the
    # recipes never fill a gap, so the window has to start one month later.
    delta = _run(
        "change_point", {"column": NPL_RATIO_DELTA_COLUMN, "start_month": "2021-02"}, active
    )
    assert delta.result.summary["transform"] == "none"

    flagged = _run("anomaly", {"column": NPL_RATIO_COLUMN}, active)
    assert flagged.result.status in {ExecutionStatus.OK, ExecutionStatus.INCONCLUSIVE}
    assert flagged.result.summary["transform"] == "none"

    lagged = _run(
        "lagged_association",
        {
            "cause_column": "bddk_total_credit_month_end",
            "effect_column": NPL_RATIO_COLUMN,
            "claim_level": "association",
            "hypothesis_tr": "Kredi büyümesi takipteki alacak oranını değiştirir",
        },
        active,
    )
    assert lagged.result.status in {ExecutionStatus.OK, ExecutionStatus.INCONCLUSIVE}
    assert lagged.evidence["series_ids"][:1] == ["bddk.total_credit.month_end"]
    assert "bddk.nonperforming_loans.month_end" in lagged.evidence["series_ids"]


def test_the_orchestrator_imports_no_recipe_module_and_rewrites_no_argument() -> None:
    """`orchestration/execution.py` reaches recipes only through the registry."""

    source = (ROOT / "src" / "peanottsmor" / "orchestration" / "execution.py").read_text(
        encoding="utf-8"
    )
    tree = ast.parse(source)
    imported = {
        node.module
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.module is not None
    }
    assert not any("analytics.recipes" in module for module in imported), sorted(imported)
    assert "RATIO_COLUMN_TRANSFORM_HINTS" not in source
    assert "_apply_known_transform_default" not in source
