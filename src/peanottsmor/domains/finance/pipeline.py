"""What a recipe needs to be an operator pipeline rather than a calculation.

Section 5d describes a plan step as a composition of named, versioned operators.
Two things in the current design decide where that composition can live, and
both are worth stating because neither is obvious:

* **A pipeline's answer depends on its last step.** `answer_tr` is produced by
  the recipe, before anything downstream runs. A base recipe that only
  materialised a table and left the operators to `PLAN_TEMPLATES` would have to
  write its answer before computing the numbers the answer is about. Moving
  answer synthesis after verification would fix that and is a change of its own.
* **`operator.lineage_intact` compares the published rows to the derived
  table's.** That holds only when the rows a recipe publishes *are* its derived
  rows. Q02 is a continuation -- it maps one column onto Q01's rows -- so it can
  use an operator but cannot be extended by operator steps.

So a pipeline is one registered recipe whose body is a fixed composition, and
whose `table_rows` are the composed table's own rows. What the contract protects
-- the model never invents the composition -- holds either way; only where the
list is written differs.

This module is what those recipes share: the read, the error translation, and
the publication shape.
"""

from __future__ import annotations

from collections.abc import Callable

from ...catalog import load_catalog
from ...contracts import DerivedTable, lift_series_table
from ...lakehouse import LakehouseError, build_series_table
from ...scripts.spec import ExecutionContext, ScriptExecutionError
from ...analytics.operators.base import OperatorError, OperatorOutcome


def lakehouse_table(
    context: ExecutionContext,
    series_ids: tuple[str, ...],
    start_month: str,
    end_month: str,
) -> DerivedTable:
    """Read the window through the catalog and lift it into operator territory.

    Refusals keep the code the lakehouse chose -- `series_not_ready`,
    `data_out_of_range` -- so a run reports the reviewed reason rather than a
    generic recipe failure.
    """

    try:
        return lift_series_table(
            build_series_table(
                series_ids,
                catalog=load_catalog(context.repo_root),
                repo_root=context.repo_root,
                start_period=start_month,
                end_period=end_month,
            )
        )
    except LakehouseError as exc:
        raise ScriptExecutionError(exc.error_code, str(exc)) from exc


def step(
    outcome_factory: Callable[[], OperatorOutcome], warnings: list[str]
) -> DerivedTable:
    """Run one operator, collecting its warnings and translating its refusals.

    Warnings are accumulated rather than returned per step because they belong
    to the run, not to the table: a zero denominator in the third step is
    something the reader of the whole answer needs told once.
    """

    try:
        outcome = outcome_factory()
    except OperatorError as exc:
        raise ScriptExecutionError(exc.error_code, str(exc)) from exc
    warnings.extend(outcome.warnings_tr)
    return outcome.table


def published_rows(table: DerivedTable) -> list[dict[str, str | float | None]]:
    """The rows a pipeline publishes: the composed table's own, in column order.

    Written out rather than handing `table.rows` straight through, because
    `lineage_intact` compares the two and a shared object would make that
    comparison pass by identity instead of by content.
    """

    return [{name: row.get(name) for name in table.column_names} for row in table.rows]

