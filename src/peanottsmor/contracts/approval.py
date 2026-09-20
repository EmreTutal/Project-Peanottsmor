"""Typed Approval Policy and Decision Contracts (C4).

Risk-bearing decisions (such as external network calls, period truncation under
intersection, low coverage continuation, or inferred identity selection) are
evaluated against explicit approval policies rather than silent execution.
"""

from __future__ import annotations

from enum import StrEnum
from pydantic import BaseModel, ConfigDict, Field

from .mvp import ClarificationOption


class ApprovalPolicy(StrEnum):
    """Policy mode determining when user confirmation is mandated."""

    AUTO_ALLOW = "auto_allow"
    DENY = "deny"
    REQUIRE_CONFIRMATION = "require_confirmation"


class DecisionKind(StrEnum):
    """Types of actions requiring evaluation against approval policy."""

    EXTERNAL_FETCH = "external_fetch"
    INFERRED_SERIES = "inferred_series"
    DROPPED_PERIODS = "dropped_periods"
    LOW_COVERAGE = "low_coverage"
    COSTLY_FETCH = "costly_fetch"
    CATALOG_WRITE = "catalog_write"
    FINAL_PUBLISH = "final_publish"


class UserDecision(StrEnum):
    """User response to an approval request."""

    APPROVE = "approve"
    EDIT = "edit"
    REJECT = "reject"
    RESPOND = "respond"


class ApprovalRequest(BaseModel):
    """An explicit request for user approval before taking a risky action."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    decision_kind: DecisionKind
    policy: ApprovalPolicy
    title_tr: str
    summary_tr: str
    impact_details: dict[str, object] = Field(default_factory=dict)
    options: tuple[ClarificationOption, ...] = ()
