"""The public tool boundary: where a raising library becomes a returned envelope.

The public boundary returns `invalid` or `error` for expected failures and
raises nothing at the orchestrator. Every library under
`src/peanottsmor/` does the opposite, correctly: `LakehouseError` and
`ArtifactStoreError` raise, because a library that returns a status object for
each refusal makes its own callers write a status check around every line. This
module is the single place the two conventions meet, so no tool adapter invents
its own translation and drifts.

Three rules are enforced here rather than trusted to each adapter:

1. An exception that declares an `error_code` is an expected refusal and is
   classified by the table below. An exception that declares none is a bug, and
   becomes `error`/`tool_crashed` without its message ever reaching the model.
2. `summary` is the only field that enters model context, so its serialised
   size is checked here. An oversized summary is dropped, not truncated.
3. Child `ScriptResult` records combine into one `ToolResult` by a fixed
   severity order, so the same set of children always yields the same status.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field

from pydantic import ValidationError

from ..contracts import ExecutionStatus, ScriptResult, ToolName, ToolResult

# Section 2: "Keep it under roughly 1 KB." Made exact so it can be tested.
SUMMARY_BYTE_LIMIT = 1024
# document.inspect is intentionally the one paged exception: P03 exposes a
# bounded page of source data (not a calculated claim), and 20 short passages
# cannot fit in the regular one-KiB observation digest. The document tool
# still caps itself at 12 KiB before it reaches this boundary.
DOCUMENT_INSPECT_SUMMARY_BYTE_LIMIT = 12 * 1024

#: How many of a `ValidationError`'s own errors `invalid_arguments_summary`
#: keeps. A handful is always enough for a planner to act on the first one,
#: and keeping the list short is what makes the digest safe to hand to
#: `summary` -- a wide-open list could itself trip `SUMMARY_BYTE_LIMIT` and
#: get dropped whole by `_checked_summary`, throwing away the one piece of
#: feedback this function exists to preserve.
_INVALID_FIELDS_LIMIT = 5
#: Characters of the offending value echoed back per invalid field.
_RECEIVED_VALUE_LIMIT = 120


def invalid_arguments_summary(exc: ValidationError) -> dict[str, object]:
    """Turn a params model's `ValidationError` into a planner-actionable digest.

    Before this, every call site collapsed a `ValidationError` into its own
    count (`f"... geçerli değil: {exc.error_count()} hata."`) or, for the
    three envelope-only checks in `agent/executor.py`, nothing at all. Both
    told the planner a call failed without ever naming the field, so a model
    stuck on a missing or malformed argument had no way to repair it -- it
    could only vary something else and try again, blind, which is exactly
    the loop that leaves a run stuck on the same refusal every turn.

    Returned as `summary` (model-facing), never `warnings_tr` (user-facing):
    a field name like `claim_level` is an internal identifier, and
    `agent/refusal.py`'s whole premise is that those never reach the
    person asking.
    """

    fields = []
    for error in exc.errors()[:_INVALID_FIELDS_LIMIT]:
        entry = {
            "field": ".".join(str(part) for part in error["loc"]) or "(kök)",
            "problem": error["msg"],
        }
        # The value the model actually sent, so a repair can change that
        # value instead of guessing which part of a nested argument failed.
        # A missing field has no value of its own (pydantic reports the parent).
        if error["type"] != "missing":
            received = json.dumps(error.get("input"), ensure_ascii=False, default=str)
            if len(received) > _RECEIVED_VALUE_LIMIT:
                received = received[:_RECEIVED_VALUE_LIMIT] + "…"
            entry["received"] = received
        fields.append(entry)
    return {"invalid_fields": fields}

CRASH_ERROR_CODE = "tool_crashed"
SUMMARY_TOO_LARGE_ERROR_CODE = "summary_too_large"
SUMMARY_NOT_SERIALISABLE_ERROR_CODE = "summary_not_serialisable"
UNCLASSIFIED_ERROR_CODE_WARNING = (
    "Araç tanımadığı bir ret kodu bildirdi; hata olarak raporlandı."
)
SUMMARY_NOT_SERIALISABLE_WARNING = (
    "Araç özeti JSON'a çevrilemedi; özet modele verilmedi."
)


# Which declared refusal becomes which envelope status.
#
# `invalid` is the status the orchestrator may answer with one plan repair, so
# a refusal belongs there only when a different, still honest request would
# have worked: drop the unknown id, pick the ready sibling, name the province,
# ask for months the series covers.
#
# `data_out_of_range` sits on that line and is deliberately `invalid`. The
# covered window is knowable from the registry before the call, and narrowing
# it is exactly the repair a planner can make. Calling it `inconclusive` would
# tell the narrator to report that nothing could be established, for a question
# the data still answers over a shorter period.
#
# `series_not_materialised` and `data_precondition_failed` are ours, not the
# planner's: a series a reviewer marked ready with no column behind it, or a
# catalog file that is missing or carries two bindings for one id. No repair a
# planner can make fixes either, and a retry reads the same bytes, so they are
# `error` with `retryable=False`.
_STATUS_BY_ERROR_CODE: dict[str, ExecutionStatus] = {
    # Wrong input, repairable by asking differently.
    "arguments_invalid": ExecutionStatus.INVALID,
    "series_not_registered": ExecutionStatus.INVALID,
    "series_not_ready": ExecutionStatus.INVALID,
    "native_only_transformation_forbidden": ExecutionStatus.INVALID,
    "panel_requires_entity": ExecutionStatus.INVALID,
    "panel_entity_unknown": ExecutionStatus.INVALID,
    "data_out_of_range": ExecutionStatus.INVALID,
    "missing_context": ExecutionStatus.INVALID,
    # Operator refusals. All four name something a planner can state
    # differently: a column that is actually in the table, an output name not
    # already taken, an operator whose measure type accepts this column, a base
    # period inside the window. None of them is a defect in our storage.
    "column_not_found": ExecutionStatus.INVALID,
    "column_already_exists": ExecutionStatus.INVALID,
    "measure_type_unsupported": ExecutionStatus.INVALID,
    "base_period_out_of_range": ExecutionStatus.INVALID,
    "unit_mismatch": ExecutionStatus.INVALID,
    "predicate_unknown": ExecutionStatus.INVALID,
    # A true finding wearing a refusal's clothes, and deliberately `invalid`
    # rather than `inconclusive`: the condition held in no period, which a
    # different threshold or a wider window would change. The message carries
    # how many periods were evaluated, so the narrator can report "nowhere"
    # instead of "the question was wrong".
    "filter_matched_no_period": ExecutionStatus.INVALID,
    # Our storage or our repository, not the caller's request.
    "series_not_materialised": ExecutionStatus.ERROR,
    "data_precondition_failed": ExecutionStatus.ERROR,
    "execution_failed": ExecutionStatus.ERROR,
    "schema_tampered_or_drifted": ExecutionStatus.ERROR,
    "quality_gate_failed": ExecutionStatus.ERROR,
    "bronze_incomplete": ExecutionStatus.ERROR,
    "bronze_hash_mismatch": ExecutionStatus.ERROR,
    "bronze_manifest_missing": ExecutionStatus.ERROR,
    "promotion_quality_failed": ExecutionStatus.INCONCLUSIVE,
    "dataset_not_found": ExecutionStatus.INVALID,
    "policy_denied": ExecutionStatus.INVALID,
    "coverage_incomplete": ExecutionStatus.INVALID,
    "join_key_missing": ExecutionStatus.INVALID,
    "join_cardinality_violation": ExecutionStatus.INVALID,
    "series_binding_mismatch": ExecutionStatus.INVALID,
    "mixed_grain_unsupported": ExecutionStatus.INVALID,
    "join_semantics_incompatible": ExecutionStatus.INVALID,
    # `lakehouse/frequency_rule.py` (T02 stage 3): `target_frequency` opt-in
    # conversion refusals. The unrecognized/conflicting-declaration codes come
    # from `policy/frequency.py::FrequencyPolicy.resolve` and mean the catalog's
    # own `aggregation_rule` disagrees with the reviewed policy -- our
    # registry, not the caller's request -- so they are `error`, not `invalid`.
    "unsupported_target_frequency": ExecutionStatus.INVALID,
    "window_not_period_aligned": ExecutionStatus.INVALID,
    "missing_value_in_period": ExecutionStatus.INVALID,
    "period_without_observation": ExecutionStatus.INVALID,
    # A cumulative series whose flow for a period in the window cannot be
    # known (missing publication, undeclared fall, no baseline): the same
    # "no partial periods" refusal as a missing value, for a narrower window.
    "decumulation_unsafe": ExecutionStatus.INVALID,
    "native_frequency_unknown": ExecutionStatus.INVALID,
    "no_conversion_needed": ExecutionStatus.INVALID,
    "frequency_conversion_refused": ExecutionStatus.INVALID,
    "unsupported_method": ExecutionStatus.INCONCLUSIVE,
    "frequency_policy_declared_rule_unrecognized": ExecutionStatus.ERROR,
    "frequency_policy_conflict": ExecutionStatus.ERROR,
    "multi_dataset_join_unsupported": ExecutionStatus.INVALID,
    "multi_series_cross_dataset_unsupported": ExecutionStatus.INVALID,
    "approval_required": ExecutionStatus.INVALID,
    "source_policy_violation": ExecutionStatus.INVALID,
    "source_rate_limited": ExecutionStatus.INVALID,
    # `tools/sql.py`/`lakehouse/sql.py`/`verification/sql.py`: every one of
    # these names something a planner can state differently -- a different
    # ref, a single statement, a narrower SELECT, an aggregated join key --
    # except a genuine execution crash or a timeout, which are ours to retry
    # or give up on, not the caller's to repair by asking differently.
    "sql_too_many_inputs": ExecutionStatus.INVALID,
    "sql_syntax_invalid": ExecutionStatus.INVALID,
    "sql_multiple_statements": ExecutionStatus.INVALID,
    "sql_statement_not_select": ExecutionStatus.INVALID,
    "sql_recursive_cte_unsupported": ExecutionStatus.INVALID,
    "sql_node_unsupported": ExecutionStatus.INVALID,
    "sql_function_unsupported": ExecutionStatus.INVALID,
    "sql_constant_numeric_output_unsupported": ExecutionStatus.INVALID,
    "sql_input_unused": ExecutionStatus.INVALID,
    "sql_offset_window_order_invalid": ExecutionStatus.INVALID,
    "sql_offset_window_order_not_unique": ExecutionStatus.INVALID,
    "sql_table_function_unsupported": ExecutionStatus.INVALID,
    "sql_table_reference_invalid": ExecutionStatus.INVALID,
   "unknown_table_ref": ExecutionStatus.INVALID,
    "unknown_document_ref": ExecutionStatus.INVALID,
    "document_cursor_invalid": ExecutionStatus.INVALID,
    "document_ref_invalid": ExecutionStatus.INVALID,
    "document_table_not_found": ExecutionStatus.INVALID,
    "sql_join_type_unsupported": ExecutionStatus.INVALID,
    "sql_join_condition_required": ExecutionStatus.INVALID,
    "sql_join_many_to_many_unsupported": ExecutionStatus.INVALID,
    "sql_input_too_large": ExecutionStatus.INVALID,
    "sql_output_too_large": ExecutionStatus.INVALID,
    "sql_execution_failed": ExecutionStatus.ERROR,
    "table_preservation_violated": ExecutionStatus.INVALID,
    "table_subset_violated": ExecutionStatus.INVALID,
    "timeout": ExecutionStatus.ERROR,
    # Web boundary: caller-policy refusals.
    "url_invalid": ExecutionStatus.INVALID,
    "url_policy_denied": ExecutionStatus.INVALID,
    "unsafe_redirect": ExecutionStatus.INVALID,
    "mime_mismatch": ExecutionStatus.INVALID,
    "unsupported_media_type": ExecutionStatus.INVALID,
    "unsupported_content_encoding": ExecutionStatus.INVALID,
    "unsupported_active_content": ExecutionStatus.INVALID,
    "candidate_not_found": ExecutionStatus.INVALID,
    # A valid request for which the external source or extraction path could
    # not establish a claim. These are not planner bugs. W4 product rule: a
    # broken document or a parser time limit is inconclusive — the request was
    # honest; the bytes or the budget did not yield a claim. Mapping either to
    # `invalid` would invite a planner repair; mapping a timeout to `error`
    # would dress a limit as a defect.
    "malformed_document": ExecutionStatus.INCONCLUSIVE,
    "parser_timeout": ExecutionStatus.INCONCLUSIVE,
    "search_backend_unavailable": ExecutionStatus.INCONCLUSIVE,
    "web_url_disabled": ExecutionStatus.INCONCLUSIVE,
    "search_no_results": ExecutionStatus.INCONCLUSIVE,
    "resource_unavailable": ExecutionStatus.INCONCLUSIVE,
    "fetch_timeout": ExecutionStatus.INCONCLUSIVE,
    "content_too_large": ExecutionStatus.INCONCLUSIVE,
    "ocr_unavailable": ExecutionStatus.INCONCLUSIVE,
    "ocr_failed": ExecutionStatus.INCONCLUSIVE,
    "ocr_required": ExecutionStatus.INCONCLUSIVE,
    "data_limitation_stock_flow": ExecutionStatus.INCONCLUSIVE,
    "measure_type_mismatch": ExecutionStatus.INCONCLUSIVE,
    "period_unit_mismatch": ExecutionStatus.INCONCLUSIVE,
    "missing_observation": ExecutionStatus.INCONCLUSIVE,
    "uncertain_source_cells": ExecutionStatus.INCONCLUSIVE,
    "sql_join_no_matches": ExecutionStatus.INCONCLUSIVE,
    "sql_result_null": ExecutionStatus.INCONCLUSIVE,
    "extraction_schema_mismatch": ExecutionStatus.INCONCLUSIVE,
    "ambiguous_series_table": ExecutionStatus.INCONCLUSIVE,
    "insufficient_observations": ExecutionStatus.INCONCLUSIVE,
    "duplicate_period": ExecutionStatus.INCONCLUSIVE,
    "source_reconciliation_failed": ExecutionStatus.INCONCLUSIVE,
    "source_policy_unresolved": ExecutionStatus.INCONCLUSIVE,
    "structured_table_missing": ExecutionStatus.INCONCLUSIVE,
    "extraction_empty": ExecutionStatus.INCONCLUSIVE,
    "extraction_unavailable": ExecutionStatus.INCONCLUSIVE,
    "correlation_insufficient_data": ExecutionStatus.INCONCLUSIVE,
    "correlation_constant_series": ExecutionStatus.INCONCLUSIVE,
    "chart_too_many_points": ExecutionStatus.INCONCLUSIVE,
    "chart_no_numeric_data": ExecutionStatus.INCONCLUSIVE,
    # TLS that cannot be verified is a limitation, never a path that turns
    # verification off. The only honest envelope is inconclusive.
    "tls_unverified": ExecutionStatus.INCONCLUSIVE,
    "value_invalid": ExecutionStatus.INVALID,
    "division_by_zero": ExecutionStatus.INCONCLUSIVE,
    # Question–URL entity conflict: pause for the user before any fetch.
    "clarification_required": ExecutionStatus.WAITING,
    # Deployment/parser defects are product errors, not facts about the data.
    "parser_unavailable": ExecutionStatus.ERROR,
    "parser_failed": ExecutionStatus.ERROR,
}

# Worst status wins when child results combine. `invalid` outranks
# `inconclusive`: a call that was asked for something it could not accept did
# not merely fail to establish a claim, it never ran the asked-for work.
# `waiting` outranks `inconclusive` so a user pause is not folded into "no
# claim"; it still loses to `invalid` and `error`.
_SEVERITY: dict[ExecutionStatus, int] = {
    ExecutionStatus.OK: 0,
    ExecutionStatus.INCONCLUSIVE: 1,
    ExecutionStatus.WAITING: 2,
    ExecutionStatus.INVALID: 3,
    ExecutionStatus.ERROR: 4,
}


@dataclass(frozen=True)
class ToolOutcome:
    """What a tool adapter hands the boundary when it did not raise.

    `status` defaults to `ok` but stays settable: a tool that ran correctly and
    still cannot support a claim reports `inconclusive` itself, and the
    contract is explicit that this is not a failure.
    """

    summary: dict[str, object] = field(default_factory=dict)
    artifact_ids: Sequence[str] = ()
    evidence_ids: Sequence[str] = ()
    sources: Sequence[str] = ()
    warnings_tr: Sequence[str] = ()
    status: ExecutionStatus = ExecutionStatus.OK
    error_code: str | None = None
    retryable: bool = False


def declared_error_code(exc: BaseException) -> str | None:
    """The refusal code an exception declares, or None if it declares none.

    Deliberately structural rather than a list of exception classes: a library
    opts into the expected-failure path by carrying a non-empty string
    `error_code`, and this module does not have to import every library that
    has one.
    """

    code = getattr(exc, "error_code", None)
    return code if isinstance(code, str) and code else None


def status_for_error_code(code: str) -> ExecutionStatus | None:
    """Classify a declared refusal, or None when the code is unknown here."""

    return _STATUS_BY_ERROR_CODE.get(code)


def summary_bytes(summary: dict[str, object]) -> int:
    """Size the summary as the model will receive it.

    Deliberately not the artifact writer's indented JSON: charging the budget
    for indentation would refuse a
    digest the model could hold. Compact, key-sorted, and counted in UTF-8
    bytes, so a Turkish warning costs what it actually costs.
    """

    compact = json.dumps(
        summary,
        ensure_ascii=False,
        sort_keys=True,
        allow_nan=False,
        separators=(",", ":"),
    )
    return len(compact.encode("utf-8"))


def _summary_keys(summary: dict[str, object]) -> list[str]:
    return sorted(str(key) for key in summary)


def _checked_summary(
    summary: dict[str, object],
    *,
    byte_limit: int = SUMMARY_BYTE_LIMIT,
) -> tuple[dict[str, object], str | None, str | None]:
    """Return the summary to publish, plus an error code and warning if refused.

    An oversized summary is replaced by its own shape, never truncated. A
    truncated summary reads like a complete one: the model would see three of
    six months with no sign that the rest existed. Dropping it loses the digest
    and says so, which is recoverable; trimming it publishes a smaller claim
    than the tool actually computed.
    """

    try:
        size = summary_bytes(summary)
    except (ValueError, TypeError):
        # A NaN mean or a stray date object. Common enough in this domain that
        # letting it raise would make the one layer promising never to raise
        # the place the run dies.
        return (
            {"dropped_keys": _summary_keys(summary)},
            SUMMARY_NOT_SERIALISABLE_ERROR_CODE,
            SUMMARY_NOT_SERIALISABLE_WARNING,
        )
    if size <= byte_limit:
        return dict(summary), None, None
    shape = {"dropped_keys": _summary_keys(summary), "bytes": size}
    warning = (
        f"Araç özeti {size} bayt ile {byte_limit} bayt sınırını aştı; "
        "özet modele verilmedi."
    )
    return shape, SUMMARY_TOO_LARGE_ERROR_CODE, warning


def _unique(values: Iterable[str]) -> list[str]:
    """Order-preserving dedupe, so a combined result replays identically."""

    seen: dict[str, None] = {}
    for value in values:
        seen.setdefault(value, None)
    return list(seen)


def tool_result(
    tool_name: ToolName,
    *,
    status: ExecutionStatus,
    summary: dict[str, object] | None = None,
    artifact_ids: Sequence[str] = (),
    evidence_ids: Sequence[str] = (),
    sources: Sequence[str] = (),
    warnings_tr: Sequence[str] = (),
    error_code: str | None = None,
    retryable: bool = False,
) -> ToolResult:
    """Build a `ToolResult` with the summary rule applied.

    Every path in this module goes through here, so the size check cannot be
    skipped by an adapter that assembles the envelope itself.
    """

    limit = (
        DOCUMENT_INSPECT_SUMMARY_BYTE_LIMIT
        if tool_name == "document"
        else SUMMARY_BYTE_LIMIT
    )
    published, summary_error, summary_warning = _checked_summary(
        summary or {}, byte_limit=limit
    )
    warnings = list(warnings_tr)
    if summary_warning is not None:
        warnings.append(summary_warning)
    if summary_error is not None and status is not ExecutionStatus.ERROR:
        # The numbers may well be right, but the envelope broke its own
        # contract. Reporting `ok` here would publish a result whose digest
        # silently went missing; `error` puts the defect where someone looks.
        status = ExecutionStatus.ERROR
        error_code = summary_error
    return ToolResult(
        tool_name=tool_name,
        status=status,
        summary=published,
        artifact_ids=list(artifact_ids),
        evidence_ids=list(evidence_ids),
        sources=list(sources),
        warnings_tr=_unique(warnings),
        error_code=error_code,
        retryable=retryable,
    )


def refusal_result(tool_name: ToolName, exc: BaseException) -> ToolResult:
    """Translate one raised exception into the envelope the contract requires."""

    code = declared_error_code(exc)
    if code is None:
        # A bug. The message can carry absolute paths or the user's own text,
        # and `summary` is model-facing, so only the class name crosses.
        return tool_result(
            tool_name,
            status=ExecutionStatus.ERROR,
            summary={"exception": type(exc).__name__},
            warnings_tr=["Araç beklenmeyen bir hatayla durdu."],
            error_code=CRASH_ERROR_CODE,
        )
    status = status_for_error_code(code)
    if status is None:
        # A refusal this table has never seen. Defaulting it to `invalid` would
        # hand the planner a repair attempt for a condition nobody classified;
        # the test in tests/core/test_tool_boundary.py keeps this branch unreachable
        # for the codes the libraries actually raise.
        return tool_result(
            tool_name,
            status=ExecutionStatus.ERROR,
            summary={"error_code": code},
            warnings_tr=[UNCLASSIFIED_ERROR_CODE_WARNING],
            error_code=code,
        )
    return tool_result(
        tool_name,
        status=status,
        summary={"error_code": code},
        warnings_tr=[str(exc)] if str(exc) else [],
        error_code=code,
    )


def call_tool(tool_name: ToolName, handler: Callable[[], ToolOutcome]) -> ToolResult:
    """Run one tool adapter and return an envelope, whatever happens inside."""

    try:
        outcome = handler()
    except Exception as exc:  # noqa: BLE001 - the boundary absorbs by design
        return refusal_result(tool_name, exc)
    return tool_result(
        tool_name,
        status=outcome.status,
        summary=outcome.summary,
        artifact_ids=outcome.artifact_ids,
        evidence_ids=outcome.evidence_ids,
        sources=outcome.sources,
        warnings_tr=outcome.warnings_tr,
        error_code=outcome.error_code,
        retryable=outcome.retryable,
    )


def combine_script_results(
    tool_name: ToolName,
    children: Sequence[ScriptResult],
    *,
    summary: dict[str, object] | None = None,
    extra_warnings_tr: Sequence[str] = (),
) -> ToolResult:
    """Fold child script results into the one envelope the agent sees.

    The children keep their own `script_ref` and stay in the run trace for
    replay; what crosses into the tool result is their status, their artifacts
    and their warnings. A child summary is never merged in: each was written to
    a script's own size budget, and concatenating three of them is the fastest
    way to break the 1 KB rule this boundary exists to hold.
    """

    if not children:
        raise ValueError("combine_script_results needs at least one child result")
    deciding = max(children, key=lambda child: _SEVERITY[ExecutionStatus(child.status)])
    status = ExecutionStatus(deciding.status)
    return tool_result(
        tool_name,
        status=status,
        summary=summary or {},
        artifact_ids=_unique(
            artifact_id for child in children for artifact_id in child.artifact_ids
        ),
        evidence_ids=_unique(
            evidence_id for child in children for evidence_id in child.evidence_ids
        ),
        sources=_unique(source for child in children for source in child.sources),
        warnings_tr=[
            *(warning for child in children for warning in child.warnings_tr),
            *extra_warnings_tr,
        ],
        error_code=deciding.error_code if status is not ExecutionStatus.OK else None,
        retryable=deciding.retryable if status is ExecutionStatus.ERROR else False,
    )
