"""Shared enums and value types used across every contract.

These names are the team's vocabulary. If a concept needs a new value, add it
here and tell the team; never invent a local spelling in a single module.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated

from pydantic import StringConstraints


#: The id of a data source, as the source registry (`config/catalog/sources.json`)
#: declares it. Deliberately not a closed enum -- a new domain adds a source by
#: configuration -- and deliberately not a free string: the shape is fixed here and
#: the catalog loader refuses any id the registry does not declare. `Source` below
#: keeps the ids the finance pack's parsers name in code.
SourceId = Annotated[
    str, StringConstraints(pattern=r"^[a-z][a-z0-9_]*$", min_length=2, max_length=48)
]


class Source(StrEnum):
    """Institution a series originates from.

    `TCMB` is not a synonym for `EVDS`. EVDS is the statistical database; the
    1-week repo decision table is published separately, and the policy rate read
    from it is a different artefact from anything EVDS serves.
    """

    BDDK = "bddk"
    EVDS = "evds"
    TCMB = "tcmb"
    WEB = "web"


class Frequency(StrEnum):
    """Native publication frequency of an observation."""

    DAILY = "daily"
    WEEKLY = "weekly"
    MONTHLY = "monthly"
    QUARTERLY = "quarterly"
    YEARLY = "yearly"


class MeasureType(StrEnum):
    """What a number means. Mixing these up is the project's top failure mode.

    STOCK is an end-of-period balance; summing stocks is always wrong.
    FLOW is an amount realised during a period; only non-overlapping periods add.
    FLAG is a boolean predicate result; it is not a proportion, so it must not
    be silently accepted wherever RATIO is (a delta of two booleans is not a
    quantity in percentage points).
    """

    STOCK = "stock"
    FLOW = "flow"
    RATE = "rate"
    PRICE = "price"
    INDEX = "index"
    RATIO = "ratio"
    FLAG = "flag"
    UNKNOWN = "unknown"


class CumulationType(StrEnum):
    """Whether a published value already accumulates earlier periods."""

    NONE = "none"
    YEAR_TO_DATE = "year_to_date"
    SINCE_INCEPTION = "since_inception"


class ResetFrequency(StrEnum):
    """When a cumulative source series restarts its running total."""

    NONE = "none"
    YEARLY = "yearly"
    NEVER = "never"
    SOURCE_SPECIFIC = "source_specific"


class PriceBasis(StrEnum):
    """Nominal vs inflation-adjusted. Never inferred, always carried."""

    NOMINAL = "nominal"
    REAL = "real"
    NOT_APPLICABLE = "not_applicable"


class TrustLevel(StrEnum):
    """How a series identity was established (DataFoundry semantic-trust lesson).

    Only AUTHORITATIVE and VERIFIED may execute without user confirmation.
    INFERRED is an embedding/LLM guess and requires approval; UNKNOWN never runs.
    """

    AUTHORITATIVE = "authoritative"
    VERIFIED = "verified"
    INFERRED = "inferred"
    UNKNOWN = "unknown"


class QualityStatus(StrEnum):
    """Per-observation quality verdict assigned during normalization."""

    OK = "ok"
    MISSING = "missing"
    SUSPECT = "suspect"
    QUARANTINED = "quarantined"


class AssertionStatus(StrEnum):
    """Outcome of a single check.

    NOT_TESTABLE exists so the system never fabricates PASSED when it could not
    run the test at all.
    """

    PASSED = "passed"
    FAILED = "failed"
    WARNING = "warning"
    NOT_APPLICABLE = "not_applicable"
    NOT_TESTABLE = "not_testable"


class ExecutionStatus(StrEnum):
    """Envelope status shared by public tool and internal script results.

    `waiting` is the pause for a user choice that would change the result
    (question–URL entity conflict). It is not a claim, a planner repair, or a
    product defect. Existing Q20 product responses still surface as
    `inconclusive` plus `clarification_required`; this value is the frozen
    envelope contract later web packages must not invent around.
    """

    OK = "ok"
    INVALID = "invalid"
    INCONCLUSIVE = "inconclusive"
    WAITING = "waiting"
    ERROR = "error"



class EvidenceGrade(StrEnum):
    """Terminal verdict classes for a controlled L3 recipe.

    There is deliberately no `causal_claim_proven`.
    """

    DESCRIPTIVE = "descriptive"
    NOT_TESTABLE = "not_testable"
    INCONCLUSIVE = "inconclusive"
    WEAK_ASSOCIATION = "weak_association"
    HYPOTHESIS_SUPPORTED = "hypothesis_supported"
    CAUSAL_CLAIM_NOT_IDENTIFIED = "causal_claim_not_identified"
