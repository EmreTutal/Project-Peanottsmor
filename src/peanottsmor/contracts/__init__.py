"""Shared schemas. Import contracts from here, not from submodules.

Everything crossing a module boundary is one of these types. If two people need
to agree on a field, it belongs in this package and nowhere else.
"""

from .approval import (
    ApprovalPolicy,
    ApprovalRequest,
    DecisionKind,
    UserDecision,
)
from .plan import (
    AnalysisPlan,
    ExecutionRef,
    InputBinding,
    PlanStep,
    RecipePlanStep,
    SeriesResolutionRef,
    ToolPlanStep,
    ValidatedPlanRef,
)
from .run import (
    AnalysisRunState,
    ExecutionAttempt,
    Phase,
    RunOutcome,
)
from .catalog import CatalogStatus, SeriesCandidate, SeriesMeta, SeriesResolution
from .lakehouse import (
    CatalogResolutionRef,
    DatasetKind,
    DatasetSchemaSnapshotRef,
    DatasetSnapshot,
    PanelTable,
    PeriodEncoding,
    SchemaCapabilityRef,
    SeriesBinding,
    SeriesTable,
    TableColumn,
)
from .common import (
    AssertionStatus,
    CumulationType,
    EvidenceGrade,
    ExecutionStatus,
    Frequency,
    MeasureType,
    PriceBasis,
    QualityStatus,
    Source,
    TrustLevel,
)
from .evidence import (
    AnalysisAssertion,
    AnalysisRequirement,
    EvidenceBinding,
    Finding,
    ReportedClaim,
    VerifiedValue,
)
from .execution import ExecutionResult
from .artifacts import PREVIEW_ROWS, TableArtifactMetadata
from .mvp import (
    ActiveArtifactRef,
    AnswerResponse,
    ArtifactRef,
    ClarificationOption,
    ClarificationView,
    QuestionRequest,
    AnalysisPayload,
)
from .observation import Observation
from .operators import (
    DerivedCell,
    DerivedColumn,
    DerivedTable,
    OperatorStep,
    lift_series_table,
)
from .orchestration import (
    VERIFIED_LIMITATION_CODES,
    VerificationCheck,
    VerificationReport,
    verification_subject_sha256,
)
from .script import ScriptRef, ScriptResult
from .tool import ToolName, ToolRequest, ToolResult
from .web import (
    ExtractedValue,
    FIXTURE_SEARCH_RUN_ID,
    SearchCandidate,
    SearchCandidateRecord,
    SourceClass,
    SourceLocation,
    WebDataset,
    WebSearchArgs,
    WebUrlArgs,
    derive_candidate_id,
)

__all__ = [
    "AnalysisPlan",
    "ExecutionRef",
    "InputBinding",
    "PlanStep",
    "RecipePlanStep",
    "SeriesResolutionRef",
    "ToolPlanStep",
    "ValidatedPlanRef",
    "AnalysisRunState",
    "ExecutionAttempt",
    "Phase",
    "RunOutcome",

    "DatasetKind",
    "DatasetSnapshot",
    "PanelTable",
    "PeriodEncoding",
    "SeriesBinding",
    "SeriesTable",
    "TableArtifactMetadata",
    "TableColumn",
    "AnalysisAssertion",
    "AnalysisRequirement",
    "ApprovalPolicy",
    "ApprovalRequest",
    "DecisionKind",
    "UserDecision",
    "ActiveArtifactRef",
    "AssertionStatus",
    "AnswerResponse",
    "ArtifactRef",
    "ClarificationOption",
    "ClarificationView",
    "CumulationType",
    "DatasetSchemaSnapshotRef",
    "DerivedCell",
    "DerivedColumn",
    "DerivedTable",
    "EvidenceBinding",
    "EvidenceGrade",
    "ExecutionStatus",
    "PREVIEW_ROWS",
    "ExecutionResult",
    "Finding",
    "Frequency",
    "MeasureType",
    "Observation",
    "ExtractedValue",
    "FIXTURE_SEARCH_RUN_ID",
    "OperatorStep",
    "SchemaCapabilityRef",
    "SearchCandidateRecord",
    "SourceClass",
    "VERIFIED_LIMITATION_CODES",
    "VerificationCheck",
    "VerificationReport",
    "WebDataset",
    "derive_candidate_id",
    "lift_series_table",
    "verification_subject_sha256",
    "PriceBasis",
    "QualityStatus",
    "QuestionRequest",
    "ReportedClaim",
    "AnalysisPayload",
    "ScriptRef",
    "ScriptResult",
    "CatalogStatus",
    "SeriesCandidate",
    "SeriesMeta",
    "SeriesResolution",
    "Source",
    "ToolName",
    "ToolRequest",
    "ToolResult",
    "TrustLevel",
    "VerifiedValue",
    "WebSearchArgs",
    "WebUrlArgs",
    "SearchCandidate",
    "SourceLocation",
]
