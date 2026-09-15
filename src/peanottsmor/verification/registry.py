"""Exact verifier registry and the result-verification entry point."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable

from ..contracts import (
    AssertionStatus, RecipePayload, ScriptRef, VerificationReport, VerifiedValue,
    verification_subject_sha256,
)
from .base import VerificationInput, Verifier
from .common import VERIFIER_ID as EVIDENCE_ID, verify_evidence_binding
from .deflate import (
    BASE_MONTH_IDENTITY_ID,
    COLUMNS_PRESERVED_ID,
    DIRECTION_ID,
    INDEX_BASE_ID,
    REFERENCE_MONTH_ID,
    ROW_KEYS_ID,
    verify_base_month_identity,
    verify_columns_preserved,
    verify_index_base,
    verify_real_vs_nominal_direction,
    verify_reference_month_matches_request,
    verify_row_keys_preserved,
)
from .frequency import (
    VERIFIER_ID as FREQUENCY_RULE_ID,
    verify_frequency_rule_applied,
)
from .operators import (
    DEFLATE_ID as OPERATOR_DEFLATE_ID,
    DELTA_ID,
    FILTER_MONTHS_ID,
    LINEAGE_ID,
    PCT_CHANGE_ID,
    RATIO_ID,
    REBASE_INDEX_ID,
    verify_deflate_recomputed,
    verify_delta_recomputed,
    verify_filter_months_applied,
    verify_lineage_intact,
    verify_pct_change_recomputed,
    verify_ratio_recomputed,
    verify_rebase_index_recomputed,
)
from .series import VERIFIER_ID as SERIES_ID, verify_series_binding
from .housing import (
    MONTH_KEYS_ID,
    NOMINAL_WARNING_ID,
    RATE_COUNTERS_ID,
    ROW_COUNT_ID,
    verify_month_keys,
    verify_nominal_warning,
    verify_rate_counters,
    verify_row_count,
)


class VerifierRegistryError(RuntimeError):
    """A plan named a verifier the runtime cannot execute."""


VERIFIERS: dict[str, Verifier] = {
    EVIDENCE_ID: verify_evidence_binding,
    SERIES_ID: verify_series_binding,
    FREQUENCY_RULE_ID: verify_frequency_rule_applied,
    ROW_COUNT_ID: verify_row_count,
    MONTH_KEYS_ID: verify_month_keys,
    RATE_COUNTERS_ID: verify_rate_counters,
    NOMINAL_WARNING_ID: verify_nominal_warning,
    COLUMNS_PRESERVED_ID: verify_columns_preserved,
    ROW_KEYS_ID: verify_row_keys_preserved,
    BASE_MONTH_IDENTITY_ID: verify_base_month_identity,
    REFERENCE_MONTH_ID: verify_reference_month_matches_request,
    DIRECTION_ID: verify_real_vs_nominal_direction,
    INDEX_BASE_ID: verify_index_base,
    DELTA_ID: verify_delta_recomputed,
    PCT_CHANGE_ID: verify_pct_change_recomputed,
    REBASE_INDEX_ID: verify_rebase_index_recomputed,
    RATIO_ID: verify_ratio_recomputed,
    OPERATOR_DEFLATE_ID: verify_deflate_recomputed,
    FILTER_MONTHS_ID: verify_filter_months_applied,
    LINEAGE_ID: verify_lineage_intact,
}

#: The one sentence the operator verifiers share, spelled once. Each entry below
#: adds what is specific to it.
_OPERATOR_PENDING_REASON = (
    "The operator library landed before any plan template composes a pipeline, "
    "so no template names this yet. It binds in with the first template that "
    "applies an operator, and until then it would report NOT_APPLICABLE on "
    "every run -- a verifier that cannot fail makes a plan look more verified "
    "than it is."
)


#: Registered, executable, and not yet named by any plan template -- with the
#: reason, so "unreachable" stays a stated decision instead of an oversight.
#: `tests/test_verification.py` allows exactly these and no others.
PENDING_VERIFIERS: dict[str, str] = {
    FREQUENCY_RULE_ID: (
        "Q01 now reads through the lakehouse, and it still cannot join that "
        "template: its evidence carries evds.housing_loan_rate, whose `mean` "
        "rule has no packaged weekly source, so the check would report "
        "NOT_TESTABLE -- blocking -- on every run. The read path was never the "
        "obstacle; the missing weekly EVDS source is. Q02 carries only as_is "
        "series, where this could never do more than report NOT_APPLICABLE, and "
        "a verifier that cannot fail makes a plan look more verified than it "
        "is. It binds into a template when a plan leans on a series whose rule "
        "is provable -- either a packaged weekly rate source, or a table built "
        "on the two BDDK series that already have one."
    ),
    DELTA_ID: (
        f"{_OPERATOR_PENDING_REASON} Q01 publishes two delta columns of its "
        "own and this cannot check them: they are recipe output with no "
        "DerivedColumn behind them, so nothing records which rule produced "
        "them. That is the duplication the operator layer exists to end, and "
        "moving Q01 onto it is a migration of its own."
    ),
    PCT_CHANGE_ID: (
        f"{_OPERATOR_PENDING_REASON} The same holds for Q01's "
        "housing_credit_change_percent."
    ),
    REBASE_INDEX_ID: (
        f"{_OPERATOR_PENDING_REASON} No recipe rebases anything today, so "
        "unlike the two above it has no hand-written counterpart waiting."
    ),
    RATIO_ID: (
        f"{_OPERATOR_PENDING_REASON} No recipe computes a share today, so it "
        "has no hand-written counterpart waiting."
    ),
    OPERATOR_DEFLATE_ID: (
        f"{_OPERATOR_PENDING_REASON} Q02 deflates and is verified by its own "
        "four checks, which read the recipe's column names directly; they "
        "cannot be pointed at a DerivedColumn, and this cannot be pointed at "
        "Q02's output. The two meet when Q02 moves onto the operator."
    ),
    FILTER_MONTHS_ID: (
        f"{_OPERATOR_PENDING_REASON} It also wants `parent_rows` to prove "
        "nothing was wrongly dropped, and only a template that runs the filter "
        "as a continuation supplies one; bound without that it would establish "
        "half of its own rule."
    ),
    LINEAGE_ID: (
        f"{_OPERATOR_PENDING_REASON} It is the one that must bind first when "
        "a template does compose operators: the value checks each assume the "
        "table kept its source columns and recorded its steps, and this is "
        "what establishes that."
    ),
}


def require_registered_verifiers(verifier_ids: Iterable[str]) -> None:
    missing = sorted(set(verifier_ids) - VERIFIERS.keys())
    if missing:
        raise VerifierRegistryError(
            "Plan kayıtlı olmayan verifier içeriyor: " + ", ".join(missing)
        )


def verify_recipe_payload(
    *,
    run_id: str,
    script_ref: ScriptRef,
    arguments: dict[str, object],
    payload: RecipePayload,
    verifier_ids: tuple[str, ...],
    requirement_ids: tuple[str, ...],
    parent_rows: tuple[dict[str, object], ...] | None = None,
    requested_reference_month: str | None = None,
) -> VerificationReport:
    """Run only the verifiers bound by the compiled plan.

    Verifiers receive the material result and its parent, never the recipe's
    helper functions or local intermediate values.
    """

    require_registered_verifiers(verifier_ids)
    data = VerificationInput(
        run_id=run_id,
        script_ref=script_ref,
        arguments=arguments,
        table_rows=tuple(dict(row) for row in payload.table_rows),
        summary=dict(payload.result.summary),
        evidence=dict(payload.evidence),
        warnings_tr=tuple(payload.result.warnings_tr),
        sources=tuple(payload.result.sources),
        parent_rows=parent_rows,
        requested_reference_month=requested_reference_month,
    )
    checks = tuple(VERIFIERS[verifier_id](data) for verifier_id in verifier_ids)
    passed_ids = {
        check.verifier_id for check in checks
        if check.status is AssertionStatus.PASSED
    }
    verified: dict[str, int | str] = {}
    if script_ref.script_id == "analyze_housing_credit_rate":
        if ROW_COUNT_ID in passed_ids:
            verified["month_count"] = len(data.table_rows)
        if MONTH_KEYS_ID in passed_ids:
            verified["start_month"] = str(data.table_rows[0]["month_start"])[:7]
            verified["end_month"] = str(data.table_rows[-1]["month_start"])[:7]
        if RATE_COUNTERS_ID in passed_ids:
            for name in (
                "rate_decreased_month_count",
                "rate_down_credit_not_increased_month_count",
            ):
                verified[name] = int(data.summary[name])
    elif script_ref.script_id == "deflate_housing_credit":
        if ROW_KEYS_ID in passed_ids:
            verified["month_count"] = len(data.table_rows)
        if BASE_MONTH_IDENTITY_ID in passed_ids:
            verified["base_month"] = str(data.summary["base_month"])
            verified["real_column"] = str(data.summary["real_column"])
        if INDEX_BASE_ID in passed_ids:
            verified["cpi_index_base"] = str(data.summary["cpi_index_base"])

    evidence_id = str(data.evidence.get("evidence_id", ""))
    values = tuple(
        VerifiedValue(
            value_id=f"{run_id}:{name}", name=name, value=value,
            unit=(
                "month" if isinstance(value, int)
                else "index_base" if name == "cpi_index_base"
                else "column_id" if name == "real_column"
                else "YYYY-MM"
            ),
            artifact_ref=evidence_id,
            computed_by=f"{script_ref.script_id}@{script_ref.version}",
        )
        for name, value in sorted(verified.items())
    )
    subject_sha256 = verification_subject_sha256(payload)
    digest_payload = json.dumps(
        {
            "run_id": run_id,
            "script_ref": script_ref.model_dump(mode="json"),
            "checks": [check.model_dump(mode="json") for check in checks],
            "subject_sha256": subject_sha256,
        },
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    digest = hashlib.sha256(digest_payload.encode("utf-8")).hexdigest()
    report = VerificationReport(
        report_id=f"verify_{digest[:24]}",
        run_id=run_id,
        attempt_id=f"attempt_{digest[24:48]}",
        checks=checks,
        covered_requirement_ids=requirement_ids,
        script_ref=script_ref,
        subject_sha256=subject_sha256,
        verified_values=values,
    )
    if not report.safe_to_synthesize:
        return report.model_copy(
            update={"covered_requirement_ids": (), "verified_values": ()}
        )
    return report
