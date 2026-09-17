"""W4-0 freeze: planned web error codes map to the product envelope statuses.

The table in ``docs/analysis/WEB_URL_TOOLS_IMPLEMENTATION_PLAN.md`` section 13
is the contract. Production classification lives in
``peanottsmor.tools.boundary._STATUS_BY_ERROR_CODE``; this file does not keep a
second mapping for runtime use.
"""

from __future__ import annotations

import pytest

from peanottsmor.contracts import ExecutionStatus
from peanottsmor.tools.boundary import (
    _SEVERITY,
    _STATUS_BY_ERROR_CODE,
    status_for_error_code,
)

# Spec rows from the W4 plan, plus the two codes the freeze names explicitly.
_PLANNED: tuple[tuple[str, ExecutionStatus], ...] = (
    ("url_policy_denied", ExecutionStatus.INVALID),
    ("unsafe_redirect", ExecutionStatus.INVALID),
    ("fetch_timeout", ExecutionStatus.INCONCLUSIVE),
    ("resource_unavailable", ExecutionStatus.INCONCLUSIVE),
    ("search_no_results", ExecutionStatus.INCONCLUSIVE),
    ("search_backend_unavailable", ExecutionStatus.INCONCLUSIVE),
    ("web_url_disabled", ExecutionStatus.INCONCLUSIVE),
    ("mime_mismatch", ExecutionStatus.INVALID),
    ("unsupported_media_type", ExecutionStatus.INVALID),
    ("malformed_document", ExecutionStatus.INCONCLUSIVE),
    ("parser_timeout", ExecutionStatus.INCONCLUSIVE),
    ("ocr_required", ExecutionStatus.INCONCLUSIVE),
    ("ocr_unavailable", ExecutionStatus.INCONCLUSIVE),
    ("extraction_schema_mismatch", ExecutionStatus.INCONCLUSIVE),
    ("period_unit_mismatch", ExecutionStatus.INCONCLUSIVE),
    ("data_limitation_stock_flow", ExecutionStatus.INCONCLUSIVE),
    ("source_reconciliation_failed", ExecutionStatus.INCONCLUSIVE),
    ("clarification_required", ExecutionStatus.WAITING),
    ("execution_failed", ExecutionStatus.ERROR),
    ("source_policy_unresolved", ExecutionStatus.INCONCLUSIVE),
    ("tls_unverified", ExecutionStatus.INCONCLUSIVE),
)


@pytest.mark.parametrize(("code", "status"), _PLANNED)
def test_planned_error_code_has_the_planned_envelope_status(
    code: str, status: ExecutionStatus
) -> None:
    assert status_for_error_code(code) is status
    assert _STATUS_BY_ERROR_CODE[code] is status


def test_tls_limitation_is_inconclusive_and_not_a_verify_bypass() -> None:
    """Unverified TLS cannot be repaired by turning verification off."""

    assert _STATUS_BY_ERROR_CODE["tls_unverified"] is ExecutionStatus.INCONCLUSIVE
    assert _STATUS_BY_ERROR_CODE["tls_unverified"] is not ExecutionStatus.OK
    assert _STATUS_BY_ERROR_CODE["tls_unverified"] is not ExecutionStatus.INVALID


def test_malformed_document_and_parser_timeout_are_inconclusive() -> None:
    """These two were the known pre-W4 contradictions with the product table."""

    assert _STATUS_BY_ERROR_CODE["malformed_document"] is ExecutionStatus.INCONCLUSIVE
    assert _STATUS_BY_ERROR_CODE["parser_timeout"] is ExecutionStatus.INCONCLUSIVE


def test_every_envelope_status_has_a_combine_rank() -> None:
    assert set(_SEVERITY) == set(ExecutionStatus)
