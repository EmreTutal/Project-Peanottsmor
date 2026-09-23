"""Was the monthly number reached by the rule the registry says it was?

The registry records an `aggregation_rule` for every series -- `last_observation`,
`mean`, `as_is` -- and section 5d of the tool contract is explicit that the model
does not get to choose it. Until now nothing checked that the recorded rule is
the rule that actually ran. The failure this closes is quiet by construction: a
weekly stock averaged instead of taken at month end produces a number of exactly
the right shape, in the right unit, over the right months, and it is wrong in
every one of them.

The check is a recomputation, not an inspection. It reads the weekly rows the
monthly value was aggregated from, applies the rule itself, and compares. That
is the only form that can fail: reading `aggregation_rule` back out of the
catalog and reporting that it says `last_observation` would pass whatever the
numbers are.

Two things it deliberately does not do:

* It cannot *apply* a conversion. Every reviewed file arrives at its target
  grain already, so this proves a past conversion rather than performing one.
* It refuses to guess where the finer-grained rows are. The pair comes from
  `series_bindings.csv`; where the catalog names none -- `evds.housing_loan_rate`
  is a `mean` of weekly rates whose weekly source was never packaged -- the
  verdict is NOT_TESTABLE, which is blocking. Assuming a rule ran is the failure
  mode this file exists to prevent, so it is not available as a pass.
"""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

from ..contracts import SeriesBinding, SeriesMeta
from ..contracts.orchestration import VerificationCheck
from .base import (
    VerificationInput,
    Verifier,
    decimal_of,
    failed,
    month_key,
    not_applicable,
    not_testable,
    passed,
)

VERIFIER_ID = "lakehouse.frequency_rule_applied"
RULE = (
    "Aylik degere donusturulen her seri, kayit defterindeki aggregation_rule "
    "ile yeniden hesaplandiginda ayni sayiyi vermeli"
)
FAILURE_CODE = "frequency_rule_violated"
NOT_TESTABLE_CODE = "frequency_source_unavailable"

#: A rule that moves a series to a coarser grain. `as_is` is not one: the file
#: already arrived monthly and no conversion took place to be checked.
CONVERTING_RULES = frozenset({"last_observation", "first_observation", "mean", "sum"})

#: `.../src/peanottsmor/verification/frequency.py` -> repository root.
_REPO_ROOT = Path(__file__).resolve().parents[3]
#: The loaders below cache per root and per session layer themselves; these
#: stay uncached so an active session's series are seen (`catalog/session.py`).


def _default_catalog() -> tuple[SeriesMeta, ...]:
    from ..catalog import load_catalog

    return load_catalog(_REPO_ROOT)


def _default_bindings() -> dict[str, SeriesBinding]:
    from ..lakehouse import load_bindings

    return load_bindings(_REPO_ROOT)


def _aggregate(rule: str, values: list[Decimal]) -> Decimal | None:
    """Apply one aggregation rule to the observations inside a single month.

    Written out here rather than imported from the lakehouse, for the reason
    every verifier is written out: a check that called the same helper as the
    producer would agree with it even when both are wrong.
    """

    if not values:
        return None
    if rule == "last_observation":
        return values[-1]
    if rule == "first_observation":
        return values[0]
    if rule == "sum":
        return sum(values, Decimal(0))
    if rule == "mean":
        return sum(values, Decimal(0)) / Decimal(len(values))
    return None


def _monthly_from_source(
    repo_root: Path, binding: SeriesBinding, rule: str
) -> dict[str, Decimal]:
    """Recompute the monthly series from the finer-grained rows."""

    from ..lakehouse import load_datasets, read_dataset

    snapshots = load_datasets(repo_root)
    snapshot = snapshots[binding.recompute_dataset_id]
    rows = read_dataset(repo_root, snapshot)

    by_month: dict[str, list[Decimal]] = {}
    for row, period in sorted(
        zip(rows.rows, rows.periods, strict=True), key=lambda pair: pair[1]
    ):
        raw = row.get(binding.recompute_column)
        if raw is None or str(raw).strip() == "":
            continue
        by_month.setdefault(period[:7], []).append(decimal_of(raw))

    recomputed: dict[str, Decimal] = {}
    for month, values in by_month.items():
        result = _aggregate(rule, values)
        if result is not None:
            recomputed[month] = result
    return recomputed


def _table_column(
    data: VerificationInput, series_id: str, binding: SeriesBinding
) -> str | None:
    """Find the published column carrying this series.

    The lakehouse names columns after the series id; day1's tables use the
    source column name. Both spellings are accepted because this has to work
    either side of the recipe migration, but nothing is matched by resemblance:
    the two candidates are derived from the id and from the binding.
    """

    from ..lakehouse import column_name

    for candidate in (column_name(series_id), binding.column):
        if candidate and candidate in data.columns:
            return candidate
    return None


def build_frequency_rule_applied(
    catalog: tuple[SeriesMeta, ...],
    bindings: dict[str, SeriesBinding],
    *,
    repo_root: Path = _REPO_ROOT,
) -> Verifier:
    """Bind the check to one catalog and one binding table. Tests supply theirs."""

    known = {series.series_id: series for series in catalog}

    def verify(data: VerificationInput) -> VerificationCheck:
        raw = data.evidence.get("series_ids")
        if not isinstance(raw, (list, tuple)) or not raw:
            return not_testable(
                VERIFIER_ID,
                RULE,
                failure_code=NOT_TESTABLE_CODE,
                observed="kanitta series_ids yok",
            )

        converted: list[tuple[SeriesMeta, SeriesBinding]] = []
        unprovable: list[str] = []
        for series_id in (str(item) for item in raw):
            series = known.get(series_id)
            if series is None:
                # `common.series_binding` owns the registration question and
                # reports it precisely. Duplicating the verdict here would make
                # one missing series fail two checks under two different codes.
                continue
            if series.aggregation_rule not in CONVERTING_RULES:
                continue
            binding = bindings.get(series_id)
            if binding is None or not binding.recomputable:
                unprovable.append(f"{series_id}: {series.aggregation_rule}")
                continue
            converted.append((series, binding))

        if not converted and not unprovable:
            # Nothing on this table was converted, so there is no rule to check.
            return not_applicable(
                VERIFIER_ID, RULE, observed="donusturulen seri yok (hepsi as_is)"
            )
        if unprovable:
            return not_testable(
                VERIFIER_ID,
                RULE,
                failure_code=NOT_TESTABLE_CODE,
                observed="daha ince frekansli kaynak depoda yok: " + "; ".join(unprovable),
            )

        problems: list[str] = []
        checked_months = 0
        for series, binding in converted:
            column = _table_column(data, series.series_id, binding)
            if column is None:
                problems.append(f"{series.series_id}: tabloda sutunu yok")
                continue
            try:
                recomputed = _monthly_from_source(
                    repo_root, binding, series.aggregation_rule
                )
            except (KeyError, ValueError) as exc:
                return not_testable(
                    VERIFIER_ID,
                    RULE,
                    failure_code=NOT_TESTABLE_CODE,
                    observed=f"{series.series_id}: kaynak okunamadi ({exc})",
                )

            for row in data.table_rows:
                published_raw = row.get(column)
                if published_raw is None or str(published_raw).strip() == "":
                    continue
                month = month_key(row)
                expected = recomputed.get(month)
                if expected is None:
                    problems.append(f"{series.series_id} {month}: kaynakta gozlem yok")
                    continue
                checked_months += 1
                if decimal_of(published_raw) != expected:
                    problems.append(
                        f"{series.series_id} {month}: yayimlanan {published_raw}, "
                        f"{series.aggregation_rule} ile {expected}"
                    )

        if problems:
            # Months are listed but capped: a rule applied wrongly is wrong in
            # every month, and 66 identical lines say nothing the first three do
            # not. The count stays so the scale remains visible.
            head = "; ".join(problems[:3])
            suffix = f" (+{len(problems) - 3} ay daha)" if len(problems) > 3 else ""
            return failed(
                VERIFIER_ID, RULE, failure_code=FAILURE_CODE, observed=head + suffix
            )
        if checked_months == 0:
            return not_testable(
                VERIFIER_ID,
                RULE,
                failure_code=NOT_TESTABLE_CODE,
                observed="karsilastirilacak ay bulunamadi",
            )
        rules = ", ".join(
            sorted({f"{s.series_id}={s.aggregation_rule}" for s, _ in converted})
        )
        return passed(VERIFIER_ID, RULE, observed=f"{checked_months} ay, {rules}")

    return verify


def verify_frequency_rule_applied(data: VerificationInput) -> VerificationCheck:
    """The registered verifier, bound to the repository's own catalog."""

    return build_frequency_rule_applied(_default_catalog(), _default_bindings())(data)
