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
from .approval import (
    ApprovalPolicy,
    ApprovalRequest,
    DecisionKind,
    UserDecision,
    evaluate_approval,
)
from .binding import BoundSeries, bind_series, column_name, load_bindings
from .datasets import LakehouseError, dataset_coverage, filter_rows, load_datasets, read_dataset
from .discovery import (
    DiscoveryCandidate,
    DiscoveryResult,
    discover_series,
    resolve_catalog_series,
)
from .frequency_rule import frequency_rule_applied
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
from .promotion import (
    ExternalSeriesPromotion,
    build_web_series_id,
    promote_external_monthly_series,
)
from .schema_snapshot import (
    build_schema_snapshot,
    canonical_schema_hash,
    issue_schema_capability,
    require_schema_capability,
    verify_schema_capability,
    verify_schema_snapshot,
)
from .tables import (
    IS_AGGREGATE_ENTITY_COLUMN,
    PERIOD_COLUMN,
    build_panel_table,
    build_series_table,
    panel_to_arrow_table,
    reduce_panel_to_series,
)

__all__ = [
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
    "IS_AGGREGATE_ENTITY_COLUMN",
    "ExternalSeriesPromotion",
    "JoinCandidate",
    "JoinCapabilityRef",
    "JoinValidationResult",
    "LakehouseError",
    "PERIOD_COLUMN",
    "panel_to_arrow_table",
    "QualityReport",
    "SilverRef",
    "SourceAdapter",
    "SourceAdapterRegistry",
    "SourceDescriptor",
    "SourceFetchRequest",
    "SourcePolicy",
    "bind_series",
    "build_default_adapter_registry",
    "build_panel_table",
    "build_web_series_id",
    "build_schema_snapshot",
    "build_series_table",
    "canonical_schema_hash",
    "column_name",
    "dataset_coverage",
    "discover_series",
    "evaluate_approval",
    "execute_validated_join",
    "filter_rows",
    "frequency_rule_applied",
    "get_source_adapter",
    "issue_schema_capability",
    "load_bindings",
    "load_datasets",
    "read_dataset",
    "reduce_panel_to_series",
    "require_schema_capability",
    "resolve_catalog_series",
    "promote_external_monthly_series",
    "series_table_from_validated_join",
    "UserDecision",
    "validate_join",
    "verify_join_capability",
    "verify_schema_capability",
    "verify_schema_snapshot",
]
