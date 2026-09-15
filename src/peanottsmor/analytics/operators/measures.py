"""What an operator's output means, decided from its input rather than asked.

`contracts/common.py` calls mixing measure types "the project's top failure
mode", and an operator is exactly where they get mixed: subtract two stocks and
the result is not a stock, divide two rates and the result is not a rate. If the
output's `measure_type` and `unit` were parameters, the model would be choosing
them, and a wrong choice would travel into a published table wearing a label
that makes it look checked.

So they are computed here, from the input column, by a table nobody can override.

Two entries in that table are refusals rather than results:

* `pct_change` of a rate or a ratio. Interest went from 2% to 3%: the honest
  statements are "+1 percentage point" and "+50 percent", and readers routinely
  read the second as the first. `delta` gives the first, in a unit that says so.
  There is no operator for the second because there is no unit that makes it
  safe to publish.
* `rebase_index` of a rate or a ratio. Setting a rate to 100 at a base month and
  reporting 150 says the rate rose by half, in a shape that looks like a price
  index. The two are not the same kind of claim.

Refusing is cheap and `unsupported_question` is the designed answer (section
5d). A silently wrong unit is not recoverable once it is in an artifact.
"""

from __future__ import annotations

from ...contracts import DerivedColumn, MeasureType, TableColumn
from .base import MEASURE_TYPE_UNSUPPORTED, UNIT_MISMATCH, OperatorError

#: The unit a difference of two rates is in. Q01 already publishes
#: `housing_rate_delta_percentage_point` under this rule; naming it here is what
#: stops the next operator from calling the same quantity "yüzde".
PERCENTAGE_POINT = "yüzde puan"

#: The unit a relative change is in.
PERCENT = "yüzde"

AnyColumn = TableColumn | DerivedColumn

#: What a difference may be taken of. All five: subtracting two of anything
#: comparable is meaningful, and the result is a change during a period.
_DELTA_ACCEPTS = frozenset(MeasureType)

#: Measures whose values are proportions, so a difference between two of them
#: is in percentage points. `RATIO` belongs here as much as `RATE` does:
#: `pct_change` publishes a RATIO in percent, and `delta` of it is the change
#: between two percentages -- which is the quantity this module exists to keep
#: from being labelled "yüzde".
_PROPORTIONS = frozenset({MeasureType.RATE, MeasureType.RATIO})

#: What a relative change or a rebasing may be taken of. A level may be
#: rebased and compared proportionally; a rate or a ratio may not.
_LEVEL_ONLY = frozenset({MeasureType.STOCK, MeasureType.FLOW, MeasureType.INDEX})

#: What a ratio may be taken of, and only against its own kind. A stock over a
#: flow -- debt to income, credit to GDP -- is a legitimate economic ratio and
#: is refused anyway: it needs an annualisation decision about the flow, and an
#: operator that picked one silently would publish a number whose meaning
#: depends on an assumption nobody recorded.
_RATIO_ACCEPTS = frozenset({MeasureType.STOCK, MeasureType.FLOW})


def _refuse(operator: str, column: AnyColumn, accepted: frozenset[MeasureType]) -> None:
    allowed = ", ".join(sorted(measure.value for measure in accepted))
    raise OperatorError(
        MEASURE_TYPE_UNSUPPORTED,
        f"{operator!r} operatörü {column.measure_type.value!r} ölçü tipindeki "
        f"{column.name!r} kolonuna uygulanamaz; kabul edilen tipler: {allowed}",
    )


def delta_output(column: AnyColumn) -> tuple[str, MeasureType]:
    """Unit and measure for `x_t - x_{t-1}`.

    Always a FLOW: the difference of two end-of-period stocks is an amount that
    happened during the period, not a balance. The unit is the input's, except
    for a rate, where the difference of two percentages is percentage points and
    saying "yüzde" would be the error this whole module exists to prevent.
    """

    if column.measure_type not in _DELTA_ACCEPTS:  # pragma: no cover - all five
        _refuse("delta", column, _DELTA_ACCEPTS)
    if column.measure_type in _PROPORTIONS:
        return PERCENTAGE_POINT, MeasureType.FLOW
    return column.unit, MeasureType.FLOW


def pct_change_output(column: AnyColumn) -> tuple[str, MeasureType]:
    """Unit and measure for `(x_t - x_{t-1}) / x_{t-1} * 100`."""

    if column.measure_type not in _LEVEL_ONLY:
        _refuse("pct_change", column, _LEVEL_ONLY)
    return PERCENT, MeasureType.RATIO


def rebase_index_output(column: AnyColumn, base_period: str) -> tuple[str, MeasureType]:
    """Unit and measure for `x_t / x_base * 100`.

    The base period is in the unit -- `2021-02=100` -- because an index without
    its base is a number nobody can compare to another index.
    """

    if column.measure_type not in _LEVEL_ONLY:
        _refuse("rebase_index", column, _LEVEL_ONLY)
    return f"{base_period}=100", MeasureType.INDEX


def ratio_output(
    numerator: AnyColumn, denominator: AnyColumn
) -> tuple[str, MeasureType]:
    """Unit and measure for `numerator / denominator * 100`.

    Two rules, and the second is the one that earns its place. Both columns must
    be the same kind of measure -- see `_RATIO_ACCEPTS` -- **and the same unit**.
    A share is only a share when the two quantities are commensurable: TRY
    million over TRY million is a percentage of something, TRY million over a
    count of branches is a number with no name that would nevertheless be
    published as "yüzde" and read as a share of a whole.
    """

    for column in (numerator, denominator):
        if column.measure_type not in _RATIO_ACCEPTS:
            _refuse("ratio", column, _RATIO_ACCEPTS)
    if numerator.measure_type is not denominator.measure_type:
        raise OperatorError(
            MEASURE_TYPE_UNSUPPORTED,
            f"{numerator.name!r} ({numerator.measure_type.value}) ile "
            f"{denominator.name!r} ({denominator.measure_type.value}) "
            "oranlanamaz; stok bir akışa bölünürken yıllıklandırma kararı gerekir",
        )
    if numerator.unit != denominator.unit:
        raise OperatorError(
            UNIT_MISMATCH,
            f"{numerator.name!r} birimi {numerator.unit!r}, "
            f"{denominator.name!r} birimi {denominator.unit!r}; "
            "farklı birimlerin oranı bir pay değildir",
        )
    return PERCENT, MeasureType.RATIO


def deflate_output(
    column: AnyColumn, prices: AnyColumn, base_period: str
) -> tuple[str, MeasureType]:
    """Unit and measure for `x_t * P_base / P_t`.

    A deflated stock is still a stock and a deflated flow is still a flow: only
    the prices it is expressed in changed. So the measure is carried through and
    the unit gains the base period, because "TRY_million" alone no longer says
    what the number is once two columns in the same table are in different
    years' money.

    The price column must be an index. A CPI is registered as one, and the
    guard is here because dividing by anything else -- a rate, a level in TRY --
    produces a number that is not a deflation and would be published as one.
    """

    if column.measure_type not in _LEVEL_ONLY - {MeasureType.INDEX}:
        _refuse("deflate", column, _LEVEL_ONLY - {MeasureType.INDEX})
    if prices.measure_type is not MeasureType.INDEX:
        raise OperatorError(
            MEASURE_TYPE_UNSUPPORTED,
            f"{prices.name!r} bir fiyat endeksi değil "
            f"({prices.measure_type.value}); deflatör olarak kullanılamaz",
        )
    return f"{column.unit} ({base_period} fiyatlarıyla)", column.measure_type
