"""Shared fixtures for the analytics tool tests: the frozen dataset and synthetic series."""

from __future__ import annotations

import csv
import json
import random
from pathlib import Path

from peanottsmor.contracts import ActiveArtifactRef, ScriptRef
from peanottsmor.analytics.runtime import AnalysisContext as ExecutionContext


ROOT = Path(__file__).resolve().parents[2]
#: The two recipes that produce a table for the analytics tools to continue
#: from. `TABLE_REF` reads registered series; `CONTINUATION_REF` derives a
#: column onto an existing table. Both are generic: neither knows what a
#: housing loan is.
TABLE_REF = ScriptRef(script_id="build_registered_series_table", version="1.0.0")
CONTINUATION_REF = ScriptRef(script_id="apply_operator_to_active_table", version="1.0.0")
RATE = "housing_loan_rate_percent"
LOANS = "housing_loans_total_try_million"
SALES = "housing_sales_total_count"
#: A Q01-derived column name: unregistered (so `auto` is refused) but with a
#: lineage, so synthetic series published under it still bind to evidence.
DERIVED = "housing_credit_change_percent"


#: The registered stock/rate pair the tool tests read through the lakehouse.
HOUSING_SERIES = ("bddk.housing_loans.total", "evds.housing_loan_rate")
#: What the lakehouse tool names those two columns on the table it publishes:
#: the series id, not the dataset's own column name.
PUBLISHED_LOANS = "bddk_housing_loans_total"
PUBLISHED_RATE = "evds_housing_loan_rate"


def publish_lakehouse_table(
    store,
    series_ids: tuple[str, ...] = HOUSING_SERIES,
    *,
    start_month: str = "2021-01",
    end_month: str = "2025-12",
    run_id: str = "run_lakehouse",
):
    """Publish a real table through the lakehouse tool and load it back.

    The analytics tools continue from a published table. Building it with the
    tool the agent actually calls keeps these tests on the product's own path:
    the column names, the artifact bytes and the hash are the ones a run would
    produce, not a fixture's idea of them.
    """

    from peanottsmor.catalog import load_catalog
    from peanottsmor.contracts import ActiveArtifactRef
    from peanottsmor.tools import LakehouseToolRequest
    from peanottsmor.tools.lakehouse import run_lakehouse

    call = run_lakehouse(
        LakehouseToolRequest(
            series_ids=series_ids, start_month=start_month, end_month=end_month
        ),
        catalog=load_catalog(ROOT),
        repo_root=ROOT,
        store=store,
        run_id=run_id,
    )
    assert call.artifact is not None, call.result.error_code
    return call, store.load(
        ActiveArtifactRef(artifact_id=call.artifact.artifact_id, version=1)
    )


def dataset_rows() -> tuple[dict[str, str], ...]:
    path = ROOT / "data" / "handoff" / "day1" / "p0_monthly_dataset.csv"
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return tuple(csv.DictReader(handle))


def month_starts(count: int = 66, start_year: int = 2021) -> list[str]:
    result: list[str] = []
    year, month = start_year, 1
    for _ in range(count):
        result.append(f"{year:04d}-{month:02d}-01")
        month += 1
        if month == 13:
            year, month = year + 1, 1
    return result


def synthetic_rows(columns: dict[str, list[object]]) -> tuple[dict[str, str], ...]:
    """Rows with `month_start` plus one string column per entry; `None` is an empty cell."""
    lengths = {len(values) for values in columns.values()}
    assert len(lengths) == 1, "all synthetic columns must have the same length"
    count = lengths.pop()
    return tuple(
        {
            "month_start": month,
            **{
                name: "" if values[index] is None else str(values[index])
                for name, values in columns.items()
            },
        }
        for index, month in enumerate(month_starts(count))
    )


def noise(seed: int = 7, count: int = 66, level: float = 100.0, scale: float = 1.0) -> list[float]:
    generator = random.Random(seed)
    return [round(level + generator.gauss(0.0, scale), 4) for _ in range(count)]


SPIKE_INDEX = 30
SHIFT_INDEX = 40
#: Two Q01-derived names: unregistered, so `auto` is refused, but with a
#: lineage (rate and stock) so synthetic pairs still bind to evidence.
#: Synthetic pairs are labelled as the registered rate and stock columns so the
#: registry's own transforms (diff, pct_change) apply. Until 18 Sept they were
#: labelled as Q01's delta columns, which only worked because a derived column
#: borrowed its first source's semantics; a delta is now a change analysed in level.
CAUSE = "housing_loan_rate_percent"
EFFECT = "housing_loans_total_try_million"
HYPOTHESIS = "Faiz düşüşü kredi stokunu artırır"


def spike_series(seed: int = 7) -> list[float]:
    """Flat noise with one +6 sigma spike at `SPIKE_INDEX`."""
    values = noise(seed)
    values[SPIKE_INDEX] = round(values[SPIKE_INDEX] + 6.0, 4)
    return values


def shifted_series(seed: int = 7) -> list[float]:
    """The spike series with a +10 level shift from `SHIFT_INDEX` on."""
    values = spike_series(seed)
    return values[:SHIFT_INDEX] + [round(value + 10.0, 4) for value in values[SHIFT_INDEX:]]


def lagged_pair(seed: int = 2, beta: float = 0.8, lag: int = 3) -> tuple[list[float], list[float]]:
    """White-noise cause and an effect that follows it `lag` months later."""
    generator = random.Random(seed)
    cause = [generator.gauss(0.0, 1.0) for _ in range(66)]
    effect = [
        (beta * cause[t - lag] if t >= lag else 0.0) + 0.3 * generator.gauss(0.0, 1.0)
        for t in range(66)
    ]
    return [round(v, 4) for v in cause], [round(v, 4) for v in effect]


def noise_pair(seed: int = 12) -> tuple[list[float], list[float]]:
    generator = random.Random(seed)
    return (
        [round(generator.gauss(0.0, 1.0), 4) for _ in range(66)],
        [round(generator.gauss(0.0, 1.0), 4) for _ in range(66)],
    )


def walk_pair(seed: int = 22) -> tuple[list[float], list[float]]:
    """Two independent random walks with drift, in levels."""
    generator = random.Random(seed)
    cause, effect = [100.0], [100.0]
    for _ in range(65):
        cause.append(round(cause[-1] + generator.gauss(0.3, 1.0), 4))
        effect.append(round(effect[-1] + generator.gauss(0.3, 1.0), 4))
    return cause, effect


def pair_rows(cause: list[object], effect: list[object]):
    return synthetic_rows({CAUSE: cause, EFFECT: effect})


def context(
    rows: tuple[dict[str, str], ...],
    producer: ScriptRef = TABLE_REF,
    *,
    artifact_id: str = "artifact_test",
    version: int = 1,
    evidence: dict[str, object] | None = None,
) -> ExecutionContext:
    """`evidence` carries what a continuation inherits, chiefly the runtime
    column semantics a derived column needs to be resolvable at all."""

    return ExecutionContext(
        repo_root=ROOT,
        active_artifact=ActiveArtifactRef(artifact_id=artifact_id, version=version),
        active_rows=rows,
        active_producer=producer,
        active_evidence=evidence,
    )


def stringified(rows) -> tuple[dict[str, str], ...]:
    """Rows as the artifact store would hand them back: every cell a string."""
    return tuple(
        {key: "" if value is None else str(value) for key, value in row.items()}
        for row in rows
    )


def compact_size(summary: dict[str, object]) -> int:
    return len(json.dumps(summary, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
