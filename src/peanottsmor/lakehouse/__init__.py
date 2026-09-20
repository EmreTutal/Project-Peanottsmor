"""Catalog-bound reads of the reviewed data files.

`catalog/` decides whether a series id may be used; this package decides where
its numbers live and hands back a table. Nothing else is allowed to open a
handoff CSV by path -- that is what made `housing_loans_total_try_million`
appear hard-coded in three recipes.
"""

from .adapters import (
    BddkSourceAdapter,
    BronzeRef,
    EvdsSourceAdapter,
    QualityReport,
    SilverRef,
    SourceAdapter,
    SourceAdapterRegistry,
    SourceDescriptor,
    SourceFetchRequest,
    SourcePolicy,
    build_default_adapter_registry,
    get_source_adapter,
)
from .acquisition import (
    AcquisitionResult,
    acquire_series,
)
from .source_config import (
    fetch_date_format,
    format_fetch_window,
    load_source_config,
    policy_overrides,
)
from .approval import (
    ApprovalPolicy,
    ApprovalRequest,
    DecisionKind,
    UserDecision,
    evaluate_approval,
)
from .binding import (
    BoundSeries,
    bind_series,
    column_name,
    load_bindings,
    table_freshness_caveats,
)
from .datasets import LakehouseError, load_datasets, read_dataset
from .discovery import (
    DiscoveryCandidate,
    DiscoveryResult,
    discover_series,
    resolve_catalog_series,
)
from .join import (
    AlignmentPolicy,
    JoinCandidate,
    JoinCapabilityRef,
    JoinValidationResult,
    execute_validated_join,
    series_table_from_validated_join,
    validate_join,
    verify_join_capability,
)
from .schema_snapshot import (
    SCHEMA_MANIFESTS_RELATIVE,
    build_schema_snapshot,
    canonical_schema_hash,
    issue_schema_capability,
    load_baseline_schema_snapshot,
    require_schema_capability,
    save_baseline_schema_snapshot,
    verify_dataset_drift,
    verify_schema_capability,
    verify_schema_snapshot,
)
from .promotion import (
    PromoteExternalSeriesRequest,
    PromotionResult,
    build_web_series_id,
    promote_external_series,
)
from .freshness import (
    REFRESH_POLICY_RELATIVE,
    DatasetRefreshPolicy,
    FreshnessAssessment,
    assess_freshness,
    current_as_of,
    freshness_context,
    observed_stale_caveats,
    record_assessment,
    load_refresh_policies,
    match_refresh_policy,
)
from .tables import (
    PERIOD_COLUMN,
    build_panel_table,
    build_series_table,
    reduce_panel_to_series,
)

__all__ = [
    "AcquisitionResult",
    "AlignmentPolicy",
    "ApprovalPolicy",
    "ApprovalRequest",
    "BddkSourceAdapter",
    "BoundSeries",
    "BronzeRef",
    "DecisionKind",
    "DiscoveryCandidate",
    "DiscoveryResult",
    "EvdsSourceAdapter",
    "JoinCandidate",
    "JoinCapabilityRef",
    "JoinValidationResult",
    "LakehouseError",
    "PERIOD_COLUMN",
    "QualityReport",
    "SilverRef",
    "SourceAdapter",
    "SourceAdapterRegistry",
    "SourceDescriptor",
    "SourceFetchRequest",
    "SourcePolicy",
    "acquire_series",
    "bind_series",
    "build_default_adapter_registry",
    "build_panel_table",
    "build_schema_snapshot",
    "build_series_table",
    "canonical_schema_hash",
    "column_name",
    "discover_series",
    "evaluate_approval",
    "execute_validated_join",
    "get_source_adapter",
    "issue_schema_capability",
    "load_bindings",
    "load_datasets",
    "fetch_date_format",
    "format_fetch_window",
    "load_source_config",
    "policy_overrides",
    "promote_external_series",
    "PromoteExternalSeriesRequest",
    "PromotionResult",
    "build_web_series_id",
    "read_dataset",
    "reduce_panel_to_series",
    "require_schema_capability",
    "resolve_catalog_series",
    "assess_freshness",
    "current_as_of",
    "freshness_context",
    "observed_stale_caveats",
    "record_assessment",
    "DatasetRefreshPolicy",
    "FreshnessAssessment",
    "load_refresh_policies",
    "match_refresh_policy",
    "REFRESH_POLICY_RELATIVE",
    "save_baseline_schema_snapshot",
    "SCHEMA_MANIFESTS_RELATIVE",
    "series_table_from_validated_join",
    "table_freshness_caveats",
    "UserDecision",
    "validate_join",
    "verify_dataset_drift",
    "verify_join_capability",
    "verify_schema_capability",
    "verify_schema_snapshot",
]
