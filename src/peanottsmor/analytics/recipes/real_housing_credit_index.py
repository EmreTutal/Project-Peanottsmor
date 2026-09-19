"""Q-real-index: housing credit in one month's prices, indexed, and its monthly pace.

A three-operator pipeline, and the one that shows why composition was worth
having instead of a fourth hand-written recipe:

```text
[ lakehouse(housing, cpi) -> deflate -> rebase_index -> pct_change ]
```

Q02 answers "what is this in real terms". This answers the two questions that
follow and that Q02 cannot: how far the real stock has moved since a base month
(an index anyone can compare against another index), and how fast it moved in
each month (a relative change, not a TRY difference whose size depends on how
large the stock happens to be).

Every column here is produced by an operator that already existed. The recipe
contributes the choice of series, the order, and the sentence at the end.

Note which column `pct_change` reads: the **real** column, not the index. Both
give the same percentage -- rebasing multiplies every month by one constant, and
a relative change is blind to it -- and the real column is the one whose unit
says what the number is about. An index rebased to a month and then percentaged
invites reading the result as "percent of the base", which it is not.
"""

from __future__ import annotations

import hashlib

from pydantic import BaseModel, ConfigDict, Field

from ...contracts import ExecutionStatus, RecipePayload, ScriptRef, ScriptResult
from ...lakehouse import column_name
from ...scripts.spec import ExecutionContext, ScriptExecutionError
from ..operators import (
    DeflateParams,
    PctChangeParams,
    RebaseIndexParams,
    apply_deflate,
    apply_pct_change,
    apply_rebase_index,
)
from ..operators.deflate import suffix_for as real_suffix
from ..operators.pct_change import SUFFIX as PCT_SUFFIX
from ..operators.rebase_index import suffix_for as index_suffix
from .pipeline import lakehouse_table, published_rows, step

SCRIPT_REF = ScriptRef(script_id="real_housing_credit_index", version="1.0.0")


def _dataset_sha256(snapshot_ids: tuple[str, ...]) -> str:
    """`common.evidence_binding`'s required dataset identity, from the exact
    snapshots the table was built from -- same pattern as
    `consumer_loan_composition.py`/`province_credit_deposit.py`. Found
    missing here 2026-09-19: `common.evidence_binding` failed on every real
    run (`evidence_binding_incomplete`, "eksik: dataset_sha256"), which is
    also why this recipe -- otherwise sound and tested -- was unreachable
    through the live product path (T08 wiring investigation).
    """

    return hashlib.sha256("|".join(sorted(snapshot_ids)).encode("utf-8")).hexdigest()

HOUSING_SERIES = "bddk.housing_loans.total"
CPI_SERIES = "evds.cpi"
SERIES_IDS = (HOUSING_SERIES, CPI_SERIES)

HOUSING_COLUMN = column_name(HOUSING_SERIES)
CPI_COLUMN = column_name(CPI_SERIES)


class RealHousingCreditIndexParams(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    start_month: str = Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")
    end_month: str = Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")

    #: Required, unlike Q02's. Q02 may default because the user asked a question
    #: in which no month appeared; a base month is the whole subject here, and
    #: an index whose base was guessed says nothing anyone can act on.
    base_month: str = Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")


def _answer(
    rows: list[dict[str, str | float | None]],
    base_month: str,
    index_column: str,
    pct_column: str,
) -> str:
    closing = rows[-1][index_column]
    falls = [row for row in rows if (row[pct_column] or 0) < 0]
    if closing is None:
        return (
            f"{base_month} fiyatlarıyla endeks {len(rows)} ay için üretildi; "
            "dönem sonunda değer yok."
        )
    level = float(closing)
    move = "üzerinde" if level > 100 else ("altında" if level < 100 else "aynı düzeyde")
    return (
        f"{base_month} = 100 alındığında reel konut kredisi stoku "
        f"{rows[-1]['period']} ayında {level:.1f}; baz ayın {move}. "
        f"İncelenen {len(rows)} ayın {len(falls)} tanesinde reel stok bir önceki "
        "aya göre azaldı."
    )


def analyze_real_housing_credit_index(
    params: BaseModel, context: ExecutionContext
) -> RecipePayload:
    if not isinstance(params, RealHousingCreditIndexParams):
        raise TypeError("RealHousingCreditIndexParams is required")
    if not params.start_month <= params.base_month <= params.end_month:
        # Caught here rather than by the operator, so the message names the
        # request the planner made instead of the table it produced.
        raise ScriptExecutionError(
            "base_period_out_of_range",
            f"{params.base_month} baz ayı {params.start_month}–{params.end_month} "
            "aralığının dışında",
        )

    real_column = f"{HOUSING_COLUMN}_{real_suffix(params.base_month)}"
    index_column = f"{real_column}_{index_suffix(params.base_month)}"
    pct_column = f"{real_column}_{PCT_SUFFIX}"

    warnings: list[str] = []
    table = lakehouse_table(context, SERIES_IDS, params.start_month, params.end_month)
    deflated = step(
        lambda: apply_deflate(
            DeflateParams(
                column=HOUSING_COLUMN,
                price_column=CPI_COLUMN,
                base_period=params.base_month,
            ),
            table,
        ),
        warnings,
    )
    indexed = step(
        lambda: apply_rebase_index(
            RebaseIndexParams(column=real_column, base_period=params.base_month),
            deflated,
        ),
        warnings,
    )
    final = step(
        lambda: apply_pct_change(PctChangeParams(column=real_column), indexed), warnings
    )

    rows = published_rows(final)
    evidence_id = "q-real-index-housing-credit-v1"
    return RecipePayload(
        result=ScriptResult(
            status=ExecutionStatus.OK,
            script_ref=SCRIPT_REF,
            summary={
                "month_count": len(rows),
                "start_month": params.start_month,
                "end_month": params.end_month,
                "base_month": params.base_month,
                "index_column": index_column,
                "operators": [
                    "deflate@1.0.0",
                    "rebase_index@1.0.0",
                    "pct_change@1.0.0",
                ],
            },
            warnings_tr=warnings,
            evidence_ids=[evidence_id],
            sources=[
                "https://www.bddk.gov.tr/BultenHaftalik/tr/Gelismis",
                "https://evds3.tcmb.gov.tr/tumSeriler/2005/bie_tukfiy2025",
            ],
        ),
        answer_tr=_answer(rows, params.base_month, index_column, pct_column),
        table_rows=rows,
        derived_table=final,
        evidence={
            "evidence_id": evidence_id,
            "dataset_sha256": _dataset_sha256(final.snapshot_ids),
            "series_ids": list(SERIES_IDS),
            "snapshot_ids": list(final.snapshot_ids),
            "period": {"start": params.start_month, "end": params.end_month},
            "deflation_reference_month": params.base_month,
            "index_base": f"{params.base_month}=100",
            "formula": "nominal_t * CPI_base / CPI_t, sonra baz aya endeksleme",
            "pipeline": [
                {
                    "producer": f"{stage.producer.script_id}@{stage.producer.version}",
                    "arguments": dict(stage.arguments),
                    "produced_column": stage.produced_column,
                }
                for stage in final.lineage
            ],
            "semantics": {
                real_column: f"{params.base_month} fiyatlarıyla reel stok",
                index_column: f"{params.base_month} = 100 endeksi",
                pct_column: "reel stokun bir önceki aya göre yüzde değişimi",
            },
        },
    )
