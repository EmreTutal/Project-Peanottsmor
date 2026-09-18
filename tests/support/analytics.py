"""Shared fixtures for the analytics tool tests: the frozen dataset and synthetic series."""

from __future__ import annotations

import csv
import json
import random
from pathlib import Path

from peanottsmor.contracts import ActiveArtifactRef, ScriptRef
from peanottsmor.scripts.spec import ExecutionContext


ROOT = Path(__file__).resolve().parents[2]
Q01_REF = ScriptRef(script_id="analyze_housing_credit_rate", version="1.0.0")
Q02_REF = ScriptRef(script_id="deflate_housing_credit", version="1.0.0")
RATE = "housing_loan_rate_percent"
LOANS = "housing_loans_total_try_million"
SALES = "housing_sales_total_count"
#: A Q01-derived column name: unregistered (so `auto` is refused) but with a
#: lineage, so synthetic series published under it still bind to evidence.
DERIVED = "housing_credit_change_percent"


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
    producer: ScriptRef = Q01_REF,
    *,
    artifact_id: str = "artifact_test",
    version: int = 1,
) -> ExecutionContext:
    return ExecutionContext(
        repo_root=ROOT,
        active_artifact=ActiveArtifactRef(artifact_id=artifact_id, version=version),
        active_rows=rows,
        active_producer=producer,
    )


def stringified(rows) -> tuple[dict[str, str], ...]:
    """Rows as the artifact store would hand them back: every cell a string."""
    return tuple(
        {key: "" if value is None else str(value) for key, value in row.items()}
        for row in rows
    )


def compact_size(summary: dict[str, object]) -> int:
    return len(json.dumps(summary, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
