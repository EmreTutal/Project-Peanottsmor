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
from .change_point import (
    PARENT_COLUMNS_ID as CHANGE_POINT_PARENT_ID,
    RECOMPUTE_ID as CHANGE_POINT_RECOMPUTE_ID,
    REGIME_COLUMN_ID as CHANGE_POINT_REGIME_ID,
    verify_parent_columns_unchanged as verify_change_point_parent_columns,
    verify_recompute as verify_change_point_recompute,
    verify_regime_column_wellformed as verify_change_point_regime_column,
)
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
    CHANGE_POINT_RECOMPUTE_ID: verify_change_point_recompute,
    CHANGE_POINT_PARENT_ID: verify_change_point_parent_columns,
    CHANGE_POINT_REGIME_ID: verify_change_point_regime_column,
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
    verified: dict[str, int | float | str] = {}
    #: Units the name-based fallback below cannot infer; filled per script.
    units: dict[str, str] = {}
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
    elif script_ref.script_id == "change_point" and {
        CHANGE_POINT_RECOMPUTE_ID, CHANGE_POINT_PARENT_ID, CHANGE_POINT_REGIME_ID
    } <= passed_ids:
        summary = data.summary
        column_unit = str(summary.get("unit", ""))
        verified["column"] = str(summary["column"])
        units["column"] = "column_id"
        for name in ("start_month", "end_month"):
            verified[name] = str(summary[name])
        for name in ("n_observations", "n_breakpoints", "n_stable_breakpoints"):
            verified[name] = int(summary[name])
            units[name] = "count"
        for index, breakpoint in enumerate(summary["breakpoints"], start=1):
            verified[f"breakpoint_{index}_month"] = str(breakpoint["month"])
        for index, segment in enumerate(summary["segments"], start=1):
            verified[f"segment_{index}_mean_original"] = float(segment["mean_original"])
            units[f"segment_{index}_mean_original"] = column_unit

    evidence_id = str(data.evidence.get("evidence_id", ""))
    values = tuple(
        VerifiedValue(
            value_id=f"{run_id}:{name}", name=name, value=value,
            unit=units.get(
                name,
                "month" if isinstance(value, int)
                else "index_base" if name == "cpi_index_base"
                else "column_id" if name == "real_column"
                else "YYYY-MM",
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
