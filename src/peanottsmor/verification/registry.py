"""Exact verifier registry and the result-verification entry point."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Iterable
from pathlib import Path

from ..contracts import (
    AnalysisPayload, AssertionStatus, ScriptRef, VerificationReport, VerifiedValue,
    verification_subject_sha256,
)
from .anomaly import (
    FLAG_COLUMN_ID as ANOMALY_FLAG_ID,
    PARENT_COLUMNS_ID as ANOMALY_PARENT_ID,
    RECOMPUTE_ID as ANOMALY_RECOMPUTE_ID,
    verify_flag_column_wellformed as verify_anomaly_flag_column,
    verify_parent_columns_unchanged as verify_anomaly_parent_columns,
    verify_recompute as verify_anomaly_recompute,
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
from .operators import (
    CONDITIONAL_FLAG_ID,
    DEFLATE_ID as OPERATOR_DEFLATE_ID,
    DELTA_ID,
    PCT_CHANGE_ID,
    RATIO_ID,
    REBASE_INDEX_ID,
    verify_conditional_flag_recomputed,
    verify_deflate_recomputed,
    verify_delta_recomputed,
    verify_pct_change_recomputed,
    verify_ratio_recomputed,
    verify_rebase_index_recomputed,
)
from .operator_continuation import (
    INPUTS_MATCH_PARENT_ID as CONTINUATION_INPUTS_ID,
    MATCHES_OPERATOR_ID as CONTINUATION_MATCHES_ID,
    PARENT_PRESERVED_ID as CONTINUATION_PARENT_ID,
    verify_inputs_match_parent as verify_continuation_inputs,
    verify_matches_operator as verify_continuation_matches_operator,
    verify_parent_preserved as verify_continuation_parent_preserved,
)
from .series import VERIFIER_ID as SERIES_ID, verify_series_binding
from .lagged_association import (
    RECOMPUTE_ID as CAUSALITY_RECOMPUTE_ID,
    TABLE_UNCHANGED_ID as CAUSALITY_TABLE_ID,
    VOCABULARY_ID as CAUSALITY_VOCABULARY_ID,
    verify_recompute as verify_causality_recompute,
    verify_table_unchanged as verify_causality_table_unchanged,
    verify_vocabulary as verify_causality_vocabulary,
)


class VerifierRegistryError(RuntimeError):
    """A plan named a verifier the runtime cannot execute."""


from .append_series import (
    CATALOG_VALUES_ID as APPEND_CATALOG_VALUES_ID,
    EXTERNAL_VALUES_ID as APPEND_EXTERNAL_VALUES_ID,
    PARENT_WINDOW_ID as CONTINUATION_WINDOW_ID,
    verify_catalog_values as verify_append_catalog_values,
    verify_external_values as verify_append_external_values,
    verify_parent_window_preserved as verify_continuation_window,
)
from .flexible_series import (
    EXTERNAL_ID as FLEXIBLE_EXTERNAL_ID,
    REGISTERED_ID as FLEXIBLE_REGISTERED_ID,
    verify_external_table,
    verify_registered_table,
)
from .frequency import (
    VERIFIER_ID as FREQUENCY_RULE_ID,
    verify_frequency_rule_applied,
)

VERIFIERS: dict[str, Verifier] = {
    FREQUENCY_RULE_ID: verify_frequency_rule_applied,
    FLEXIBLE_REGISTERED_ID: verify_registered_table,
    FLEXIBLE_EXTERNAL_ID: verify_external_table,
    APPEND_CATALOG_VALUES_ID: verify_append_catalog_values,
    APPEND_EXTERNAL_VALUES_ID: verify_append_external_values,
    CONTINUATION_WINDOW_ID: verify_continuation_window,
    EVIDENCE_ID: verify_evidence_binding,
    SERIES_ID: verify_series_binding,
    CHANGE_POINT_RECOMPUTE_ID: verify_change_point_recompute,
    CHANGE_POINT_PARENT_ID: verify_change_point_parent_columns,
    CHANGE_POINT_REGIME_ID: verify_change_point_regime_column,
    ANOMALY_RECOMPUTE_ID: verify_anomaly_recompute,
    ANOMALY_PARENT_ID: verify_anomaly_parent_columns,
    ANOMALY_FLAG_ID: verify_anomaly_flag_column,
    CAUSALITY_RECOMPUTE_ID: verify_causality_recompute,
    CAUSALITY_TABLE_ID: verify_causality_table_unchanged,
    CAUSALITY_VOCABULARY_ID: verify_causality_vocabulary,
    DELTA_ID: verify_delta_recomputed,
    PCT_CHANGE_ID: verify_pct_change_recomputed,
    REBASE_INDEX_ID: verify_rebase_index_recomputed,
    RATIO_ID: verify_ratio_recomputed,
    OPERATOR_DEFLATE_ID: verify_deflate_recomputed,
    CONDITIONAL_FLAG_ID: verify_conditional_flag_recomputed,
    CONTINUATION_PARENT_ID: verify_continuation_parent_preserved,
    CONTINUATION_INPUTS_ID: verify_continuation_inputs,
    CONTINUATION_MATCHES_ID: verify_continuation_matches_operator,
}

#: The recomputation that establishes each continuation operation's arithmetic.
OPERATOR_RECOMPUTE_IDS: dict[str, str] = {
    "ratio": RATIO_ID,
    "pct_change": PCT_CHANGE_ID,
    "delta": DELTA_ID,
    "rebase_index": REBASE_INDEX_ID,
    "deflate": OPERATOR_DEFLATE_ID,
    "conditional_flag": CONDITIONAL_FLAG_ID,
}


def require_registered_verifiers(verifier_ids: Iterable[str]) -> None:
    missing = sorted(set(verifier_ids) - VERIFIERS.keys())
    if missing:
        raise VerifierRegistryError(
            "Plan kayıtlı olmayan verifier içeriyor: " + ", ".join(missing)
        )


def verify_tool_payload(
    *,
    run_id: str,
    script_ref: ScriptRef,
    arguments: dict[str, object],
    payload: AnalysisPayload,
    verifier_ids: tuple[str, ...],
    requirement_ids: tuple[str, ...],
    value_extractor: Callable[
        [object, frozenset[str]],
        tuple[dict[str, int | float | str | bool], dict[str, str]],
    ],
    parent_rows: tuple[dict[str, object], ...] | None = None,
    requested_reference_month: str | None = None,
    repo_root: Path | None = None,
) -> VerificationReport:
    """Run only the verifiers bound by the compiled plan.

    Verifiers receive the material result and its parent, never the tool's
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
        derived_table=payload.derived_table,
        repo_root=repo_root,
    )
    checks = tuple(VERIFIERS[verifier_id](data) for verifier_id in verifier_ids)
    passed_ids = {
        check.verifier_id for check in checks
        if check.status is AssertionStatus.PASSED
    }
    verified, units = value_extractor(data, frozenset(passed_ids))
    evidence_id = str(data.evidence.get("evidence_id", ""))
    values = tuple(
        VerifiedValue(
            value_id=f"{run_id}:{name}", name=name, value=value,
            unit=units.get(
                name,
                "year" if name in {"start_year", "end_year"}
                else "TRY_million" if name == "reconciliation_max_abs_diff_try_million"
                else "year" if name == "year"
                else "quarter" if name == "quarter"
                else "coverage_status" if name == "coverage_status"
                else "robustness_status" if name == "population_robustness_status"
                else "status" if name in {"broad_exposure_status", "map_status"}
                else "sector" if name.endswith("_more_concentrated_sector")
                else "HHI_0_10000" if name.endswith("_hhi")
                else "quarter" if name in {"start_period", "end_period"}
                else "quarter_transition" if name.endswith("_max_increase_periods")
                else "HHI_point" if name.endswith("_hhi_change")
                else "count" if name.endswith("_count")
                else "month" if isinstance(value, int)
                else "index_base" if name == "cpi_index_base"
                else "column_id" if name in {"real_column", "share_column"}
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
