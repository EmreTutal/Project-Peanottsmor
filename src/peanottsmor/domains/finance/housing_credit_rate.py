"""Q01 recipe: monthly housing-credit stock and loan-rate changes.

The numbers come from the lakehouse now. This recipe used to name
`housing_loans_total_try_million` directly, which is how one stored column
ended up written into three recipes: the id a reviewer approves and the column
that holds it were the same string by coincidence, so nothing broke until the
day a second file used that name for something else. It asks for series ids and
the catalog resolves them.

The reviewed gate stays. `load_housing_dataset` is not a reader here any more --
it verifies the package checksums, the quality files and the registry entries,
none of which the lakehouse does -- and its month list defines the window,
because it is the one that refuses a period with a hole in it.

The published column names are unchanged on purpose. Four verifiers, the claims
renderer, the UI and Q02's continuation all read `month_start` and
`housing_loans_total_try_million`; renaming them is a migration of its own and
has nothing to do with where the values were read.
"""

from __future__ import annotations

from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from ...catalog import load_catalog
from ...contracts import ExecutionStatus, RecipePayload, ScriptRef, ScriptResult
from ...lakehouse import LakehouseError, build_series_table, column_name
from ...scripts.spec import ExecutionContext, ScriptExecutionError
from ...validation import load_housing_dataset, select_period


SCRIPT_REF = ScriptRef(script_id="analyze_housing_credit_rate", version="1.0.0")
NOMINAL_WARNING_TR = (
    "Konut kredisi değerleri nominal TL'dir; enflasyondan arındırılmamıştır."
)

CREDIT_SERIES = "bddk.housing_loans.total"
RATE_SERIES = "evds.housing_loan_rate"
SERIES_IDS = (CREDIT_SERIES, RATE_SERIES)


class HousingCreditRateParams(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    start_month: str = Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")
    end_month: str = Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")


def _rounded(value: Decimal, places: str) -> float:
    return float(value.quantize(Decimal(places)))


def _lakehouse_values(
    context: ExecutionContext, start_month: str, end_month: str
) -> tuple[dict[str, dict[str, Decimal]], tuple[str, ...]]:
    """Read the two series by id, keyed by month.

    Lakehouse refusals become `ScriptExecutionError` so the run reports the code
    the catalog gave -- `series_not_ready` for a series a reviewer rejected -- in
    place of an exception nobody up the stack is catching.
    """

    try:
        table = build_series_table(
            SERIES_IDS,
            catalog=load_catalog(context.repo_root),
            repo_root=context.repo_root,
            start_period=start_month,
            end_period=end_month,
        )
    except LakehouseError as exc:
        raise ScriptExecutionError(exc.error_code, str(exc)) from exc

    values: dict[str, dict[str, Decimal]] = {}
    for row in table.rows:
        month = str(row[table.period_column])
        cells: dict[str, Decimal] = {}
        for series_id in SERIES_IDS:
            cell = row[column_name(series_id)]
            if cell is None:
                raise ScriptExecutionError(
                    "data_precondition_failed",
                    f"{series_id}: {month} için değer yok",
                )
            cells[series_id] = Decimal(str(cell))
        values[month] = cells
    return values, table.snapshot_ids


def analyze_housing_credit_rate(
    params: BaseModel, context: ExecutionContext
) -> RecipePayload:
    if not isinstance(params, HousingCreditRateParams):
        raise TypeError("HousingCreditRateParams is required")
    dataset = load_housing_dataset(
        context.repo_root,
        required_series=("bddk.housing_loans.total", "evds.housing_loan_rate"),
    )
    selected = select_period(dataset, params.start_month, params.end_month)
    values, snapshot_ids = _lakehouse_values(
        context, params.start_month, params.end_month
    )

    output: list[dict[str, str | float | bool | None]] = []
    previous_credit: Decimal | None = None
    previous_rate: Decimal | None = None
    rate_down_count = 0
    exceptions: list[str] = []

    for source_row in selected:
        month = source_row["month_start"][:7]
        cells = values.get(month)
        if cells is None:
            # The gate accepted a complete window and the lakehouse is missing a
            # month of it. That is a disagreement between the reviewed package
            # and the catalog's view of it, not a gap in the data.
            raise ScriptExecutionError(
                "data_precondition_failed",
                f"{month} lakehouse tablosunda yok ama incelenmiş pakette var",
            )
        credit = cells[CREDIT_SERIES]
        rate = cells[RATE_SERIES]
        if previous_credit is None or previous_rate is None:
            credit_delta = None
            credit_change = None
            rate_delta = None
            rate_decreased = False
            exception = False
        else:
            raw_credit_delta = credit - previous_credit
            raw_rate_delta = rate - previous_rate
            credit_delta = _rounded(raw_credit_delta, "0.01")
            credit_change = _rounded(raw_credit_delta / previous_credit * 100, "0.0001")
            rate_delta = _rounded(raw_rate_delta, "0.01")
            rate_decreased = raw_rate_delta < 0
            exception = rate_decreased and raw_credit_delta <= 0
            if rate_decreased:
                rate_down_count += 1
            if exception:
                exceptions.append(month)

        output.append(
            {
                "month_start": source_row["month_start"],
                "housing_loans_total_try_million": float(credit),
                "housing_loan_rate_percent": float(rate),
                "housing_credit_delta_try_million": credit_delta,
                "housing_credit_change_percent": credit_change,
                "housing_rate_delta_percentage_point": rate_delta,
                "rate_decreased": rate_decreased,
                "rate_down_credit_not_increased": exception,
            }
        )
        previous_credit, previous_rate = credit, rate

    summary: dict[str, object] = {
        "start_month": params.start_month,
        "end_month": params.end_month,
        "month_count": len(output),
        "rate_decreased_month_count": rate_down_count,
        "rate_down_credit_not_increased_month_count": len(exceptions),
        "rate_down_credit_not_increased_months": exceptions,
    }
    answer = (
        f"{params.start_month}–{params.end_month} döneminde {len(output)} ay incelendi. "
        f"Faiz {rate_down_count} ayda düştü; bu ayların {len(exceptions)} tanesinde "
        "konut kredisi stoku artmadı."
    )
    evidence_id = "q01-housing-credit-rate-v1"
    sources = [
        "https://www.bddk.gov.tr/BultenHaftalik/tr/Gelismis",
        "https://evds3.tcmb.gov.tr/tumSeriler/450501/bie_kt100h",
    ]
    return RecipePayload(
        result=ScriptResult(
            status=ExecutionStatus.OK,
            script_ref=SCRIPT_REF,
            summary=summary,
            evidence_ids=[evidence_id],
            sources=sources,
            warnings_tr=[NOMINAL_WARNING_TR],
        ),
        answer_tr=answer,
        table_rows=output,
        evidence={
            "evidence_id": evidence_id,
            "dataset_sha256": dataset.dataset_sha256,
            # Which stored bytes the numbers came through, now that a catalog
            # chose the file. Identical content to `dataset_sha256` today --
            # both are day1's monthly package -- and they stop being identical
            # the moment a series is rebound, which is when a reader needs both.
            "snapshot_ids": list(snapshot_ids),
            "series_ids": list(SERIES_IDS),
            "period": {"start": params.start_month, "end": params.end_month},
            "semantics": {
                "housing_loans": "monthly end-of-period stock, TRY million, nominal",
                "housing_loan_rate": "monthly mean of weekly flow rates, percent",
            },
            "rules": {
                "rate_decreased": "monthly rate delta < 0",
                "credit_not_increased": "monthly nominal credit-stock delta <= 0",
            },
        },
    )


