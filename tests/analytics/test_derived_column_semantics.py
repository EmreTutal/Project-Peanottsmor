"""Derived columns get an `auto` transform from what they are, not from a hint map.

The former behavior made change_point on a ratio column run only through a
post-selection override in the orchestrator keyed to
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

ROOT = Path(__file__).resolve().parents[2]

#: Names `config/domains/finance/column_semantics.json` gives a lineage but no
#: registration. Written out rather than imported from the code that produces
#: them: a derived column's semantics must come from the reviewed record, and a
#: test that took the producer's word for the name would agree by construction.
CREDIT_DEPOSIT_RATIO_COLUMN = (
    "bddk_total_credit_month_end_share_of_bddk_total_deposits_month_end"
)
NPL_RATIO_COLUMN = (
    "bddk_nonperforming_loans_month_end_share_of_bddk_total_credit_month_end"
)
NPL_RATIO_DELTA_COLUMN = f"{NPL_RATIO_COLUMN}_delta"
NPL_NUMERATOR_CONTRIBUTION_COLUMN = (
    "npl_ratio_numerator_contribution_percentage_point"
)
SHARE_COLUMN = "mortgaged_housing_sales_share_percent"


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


def test_the_agent_executor_imports_no_recipe_module_and_rewrites_no_argument() -> None:
    """The agent dispatches public tools without a recipe selector."""

    source = (ROOT / "src" / "peanottsmor" / "agent" / "executor.py").read_text(
        encoding="utf-8"
    )
    tree = ast.parse(source)
    imported = {
        node.module
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.module is not None
    }
    assert not any("analytics.recipes" in module for module in imported), sorted(imported)
    assert "scripts.registry" not in source
    assert "RATIO_COLUMN_TRANSFORM_HINTS" not in source
    assert "_apply_known_transform_default" not in source
