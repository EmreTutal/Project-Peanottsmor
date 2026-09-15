"""Q-share: housing credit as a share of total credit, and how that share moved.

The pipeline section 5d wrote down as its example, now registered and runnable:

```text
[ lakehouse(series_ids, period) -> ratio(housing, total) -> delta(share) ]
```

Nothing here computes anything. The recipe names two series, names two
operators, and writes the answer from what came back -- which is the point of
the operator library: the arithmetic is in one versioned place per rule, and
`operator.ratio_recomputed` and `operator.delta_recomputed` redo both from the
columns' own records.

The two series are deliberately from different packages -- `bddk.housing_loans.total`
is day1's weekly-aggregated series and `bddk.total_credit.month_end` is the
monthly bulletin -- so the produced table carries two snapshot ids. A share whose
numerator and denominator came from differently-dated files is a real risk in
this data, and naming both files is how a reader can see it rather than assume
it away.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from ...contracts import ExecutionStatus, RecipePayload, ScriptRef, ScriptResult
from ...lakehouse import column_name
from ...scripts.spec import ExecutionContext
from ..operators import DeltaParams, RatioParams, apply_delta, apply_ratio
from ..operators.delta import SUFFIX as DELTA_SUFFIX
from ..operators.ratio import suffix_for as share_suffix
from .pipeline import lakehouse_table, published_rows, step

SCRIPT_REF = ScriptRef(script_id="housing_credit_share", version="1.0.0")

HOUSING_SERIES = "bddk.housing_loans.total"
TOTAL_SERIES = "bddk.total_credit.month_end"
SERIES_IDS = (HOUSING_SERIES, TOTAL_SERIES)

HOUSING_COLUMN = column_name(HOUSING_SERIES)
TOTAL_COLUMN = column_name(TOTAL_SERIES)
SHARE_COLUMN = f"{HOUSING_COLUMN}_{share_suffix(TOTAL_COLUMN)}"
SHARE_DELTA_COLUMN = f"{SHARE_COLUMN}_{DELTA_SUFFIX}"

MIXED_SOURCE_WARNING_TR = (
    "Pay ve payda farklı BDDK bültenlerinden geliyor: konut kredisi haftalık "
    "bültenin ay sonu gözlemi, toplam kredi aylık bülten. İki dosyanın "
    "snapshot'ı da kayıtlıdır."
)


class HousingCreditShareParams(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    start_month: str = Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")
    end_month: str = Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")


def _answer(rows: list[dict[str, str | float | None]]) -> str:
    """Describe the share and its direction, from the numbers that came back.

    Written after the operators ran rather than before, which is the reason the
    composition sits in a recipe at all.
    """

    first, last = rows[0], rows[-1]
    opening, closing = first[SHARE_COLUMN], last[SHARE_COLUMN]
    if opening is None or closing is None:
        return (
            f"{first['period']}–{last['period']} döneminde {len(rows)} ay için pay "
            "hesaplandı; dönem uçlarından en az birinde değer yok."
        )
    move = float(closing) - float(opening)
    direction = "geriledi" if move < 0 else ("yükseldi" if move > 0 else "değişmedi")
    return (
        f"Konut kredisinin toplam kredi içindeki payı {first['period']} ayında "
        f"%{float(opening):.2f}, {last['period']} ayında %{float(closing):.2f}; "
        f"dönem boyunca {abs(move):.2f} yüzde puan {direction}. "
        f"{len(rows)} ay incelendi."
    )


def analyze_housing_credit_share(
    params: BaseModel, context: ExecutionContext
) -> RecipePayload:
    if not isinstance(params, HousingCreditShareParams):
        raise TypeError("HousingCreditShareParams is required")

    warnings: list[str] = [MIXED_SOURCE_WARNING_TR]
    table = lakehouse_table(context, SERIES_IDS, params.start_month, params.end_month)
    with_share = step(
        lambda: apply_ratio(
            RatioParams(numerator=HOUSING_COLUMN, denominator=TOTAL_COLUMN), table
        ),
        warnings,
    )
    with_delta = step(
        lambda: apply_delta(DeltaParams(column=SHARE_COLUMN), with_share), warnings
    )

    rows = published_rows(with_delta)
    evidence_id = "q-share-housing-credit-share-v1"
    return RecipePayload(
        result=ScriptResult(
            status=ExecutionStatus.OK,
            script_ref=SCRIPT_REF,
            summary={
                "month_count": len(rows),
                "start_month": params.start_month,
                "end_month": params.end_month,
                "share_column": SHARE_COLUMN,
                "operators": ["ratio@1.0.0", "delta@1.0.0"],
            },
            warnings_tr=warnings,
            evidence_ids=[evidence_id],
            sources=[
                "https://www.bddk.gov.tr/BultenHaftalik/tr/Gelismis",
                "https://www.bddk.org.tr/BultenAylik/tr/Home/GelismisRaporGetir",
            ],
        ),
        answer_tr=_answer(rows),
        table_rows=rows,
        derived_table=with_delta,
        evidence={
            "evidence_id": evidence_id,
            "series_ids": list(SERIES_IDS),
            "snapshot_ids": list(with_delta.snapshot_ids),
            "period": {"start": params.start_month, "end": params.end_month},
            "pipeline": [
                {
                    "producer": f"{stage.producer.script_id}@{stage.producer.version}",
                    "arguments": dict(stage.arguments),
                    "produced_column": stage.produced_column,
                }
                for stage in with_delta.lineage
            ],
            "semantics": {
                SHARE_COLUMN: "konut kredisinin toplam kredi içindeki payı, yüzde",
                SHARE_DELTA_COLUMN: "payın bir önceki aya göre farkı, yüzde puan",
            },
        },
    )
