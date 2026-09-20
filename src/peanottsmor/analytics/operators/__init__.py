"""Named, versioned operators: what section 5d bought instead of a query language.

Each one takes a `DerivedTable`, adds exactly one column, and records enough in
`DerivedColumn` for `verification/operators.py` to restate the formula without
importing any of this. That is the whole trade: the model composes steps it did
not invent, and every step is recomputable.

`analytics/primitives/` names an older plan for this layer (`filter_period`,
`resample`, `align`, `deflate`, `growth`) and stays empty; the vocabulary the
contract settled on is this one.
"""

from .base import (
    BASE_PERIOD_OUT_OF_RANGE,
    COLUMN_ALREADY_EXISTS,
    COLUMN_NOT_FOUND,
    FILTER_MATCHED_NO_PERIOD,
    MEASURE_TYPE_UNSUPPORTED,
    PREDICATE_UNKNOWN,
    UNIT_MISMATCH,
    OperatorError,
    OperatorOutcome,
    derived_name,
)
from .conditional_flag import (
    BooleanPredicate,
    ColumnOperand,
    ComparisonPredicate,
    ConditionalFlagParams,
    LiteralOperand,
    NotPredicate,
    Predicate,
    SCRIPT_REF as CONDITIONAL_FLAG_REF,
    apply_conditional_flag,
    describe_predicate_tr,
    extract_predicate_columns,
    iter_comparisons,
)
from .deflate import DeflateParams, SCRIPT_REF as DEFLATE_REF, apply_deflate
from .delta import DeltaParams, SCRIPT_REF as DELTA_REF, apply_delta
from .measures import PERCENT, PERCENTAGE_POINT
from .pct_change import (
    PctChangeParams,
    SCRIPT_REF as PCT_CHANGE_REF,
    apply_pct_change,
)
from .ratio import RatioParams, SCRIPT_REF as RATIO_REF, apply_ratio
from .rebase_index import (
    RebaseIndexParams,
    SCRIPT_REF as REBASE_INDEX_REF,
    apply_rebase_index,
)

__all__ = [
    "BASE_PERIOD_OUT_OF_RANGE",
    "BooleanPredicate",
    "COLUMN_ALREADY_EXISTS",
    "COLUMN_NOT_FOUND",
    "CONDITIONAL_FLAG_REF",
    "ColumnOperand",
    "ComparisonPredicate",
    "ConditionalFlagParams",
    "DEFLATE_REF",
    "DELTA_REF",
    "DeflateParams",
    "DeltaParams",
    "FILTER_MATCHED_NO_PERIOD",
    "LiteralOperand",
    "MEASURE_TYPE_UNSUPPORTED",
    "NotPredicate",
    "OperatorError",
    "OperatorOutcome",
    "PCT_CHANGE_REF",
    "PERCENT",
    "PERCENTAGE_POINT",
    "PREDICATE_UNKNOWN",
    "PctChangeParams",
    "Predicate",
    "RATIO_REF",
    "REBASE_INDEX_REF",
    "RatioParams",
    "RebaseIndexParams",
    "UNIT_MISMATCH",
    "apply_conditional_flag",
    "apply_deflate",
    "apply_delta",
    "apply_pct_change",
    "apply_ratio",
    "apply_rebase_index",
    "derived_name",
    "describe_predicate_tr",
    "extract_predicate_columns",
    "iter_comparisons",
]
