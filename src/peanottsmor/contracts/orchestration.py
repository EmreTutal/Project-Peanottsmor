"""Independent verification report contracts used by analytics tools."""

from __future__ import annotations

import hashlib
import json
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .common import AssertionStatus
from .evidence import VerifiedValue
from .mvp import AnalysisPayload
from .script import ScriptRef


JsonScalar = str | int | float | bool | None
_DERIVED_VERDICT_FIELDS = (
    "blocking_failure_codes",
    "safe_to_continue",
    "safe_to_synthesize",
    "verified_limitation_code",
)
VERIFIED_LIMITATION_CODES = frozenset(
    {"data_limitation_stock_flow", "source_reconciliation_failed"}
)


def verification_subject_sha256(payload: AnalysisPayload) -> str:
    """Bind verification to material output, excluding renderer-owned prose."""

    renderer_fields = {
        "verification", "claims", "verified_values", "renderer_version", "grade",
    }
    material = {
        "script_ref": payload.result.script_ref.model_dump(mode="json"),
        "status": payload.result.status.value,
        "summary": payload.result.summary,
        "table_rows": payload.table_rows,
        "evidence": {
            key: value
            for key, value in payload.evidence.items()
            if key not in renderer_fields
        },
        "evidence_ids": payload.result.evidence_ids,
        "sources": payload.result.sources,
    }
    encoded = json.dumps(
        material,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


class VerificationCheck(BaseModel):
    """One independently recomputed property of an analytics result."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    check_id: str = Field(min_length=1)
    verifier_id: str = Field(min_length=1)
    requirement_id: str | None = None
    status: AssertionStatus
    severity: Literal["blocking", "warning"]
    failure_code: str | None = None
    observed: JsonScalar = None
    expected_rule: str = Field(min_length=1)
    evidence_refs: tuple[str, ...] = ()

    @model_validator(mode="after")
    def _failure_code_accompanies_a_failure(self) -> "VerificationCheck":
        unmet = self.status in (AssertionStatus.FAILED, AssertionStatus.NOT_TESTABLE)
        if unmet and self.severity == "blocking" and not self.failure_code:
            raise ValueError(
                f"{self.check_id!r} bloke ediyor ama failure_code taşımıyor"
            )
        if self.status is AssertionStatus.PASSED and self.failure_code:
            raise ValueError(f"{self.check_id!r} geçti ama failure_code taşıyor")
        return self


class VerificationReport(BaseModel):
    """A verdict derived from checks; callers cannot supply the verdict fields."""

    model_config = ConfigDict(extra="forbid")

    report_id: str = Field(min_length=1)
    run_id: str = Field(min_length=1)
    attempt_id: str = Field(min_length=1)
    checks: tuple[VerificationCheck, ...] = Field(min_length=1)
    covered_requirement_ids: tuple[str, ...] = ()
    eligible_remediations: tuple[ScriptRef, ...] = ()
    script_ref: ScriptRef | None = None
    subject_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    verified_values: tuple[VerifiedValue, ...] = ()
    blocking_failure_codes: tuple[str, ...] = ()
    safe_to_continue: bool = False
    safe_to_synthesize: bool = False
    verified_limitation_code: str | None = None

    @model_validator(mode="before")
    @classmethod
    def _derive_verdict(cls, data: object) -> object:
        if not isinstance(data, dict):
            return data
        supplied = sorted(name for name in _DERIVED_VERDICT_FIELDS if name in data)
        if supplied:
            raise ValueError(
                "Doğrulama hükmü hesaplanır, verilmez: " + ", ".join(supplied)
            )
        parsed = [
            item if isinstance(item, VerificationCheck) else VerificationCheck(**item)
            for item in data.get("checks") or ()
        ]
        blocking = tuple(
            check.failure_code
            for check in parsed
            if check.severity == "blocking"
            and check.status in (AssertionStatus.FAILED, AssertionStatus.NOT_TESTABLE)
            and check.failure_code
        )
        limitation_codes = tuple(
            check.failure_code
            for check in parsed
            if check.severity == "blocking"
            and check.status is AssertionStatus.FAILED
            and check.failure_code in VERIFIED_LIMITATION_CODES
        )
        unverified_blocking = tuple(
            check
            for check in parsed
            if check.severity == "blocking"
            and check.status in (AssertionStatus.FAILED, AssertionStatus.NOT_TESTABLE)
            and (
                check.status is AssertionStatus.NOT_TESTABLE
                or check.failure_code not in VERIFIED_LIMITATION_CODES
            )
        )
        unique_limitation_codes = tuple(dict.fromkeys(limitation_codes))
        verified_limitation_code = (
            unique_limitation_codes[0]
            if len(unique_limitation_codes) == 1 and not unverified_blocking
            else None
        )
        clean = not blocking
        return {
            **data,
            "blocking_failure_codes": blocking,
            "safe_to_continue": clean,
            "safe_to_synthesize": clean,
            "verified_limitation_code": verified_limitation_code,
        }
