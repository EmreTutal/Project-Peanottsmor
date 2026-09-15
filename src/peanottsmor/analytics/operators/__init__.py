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
    MEASURE_TYPE_UNSUPPORTED,
    OperatorError,
    OperatorOutcome,
    derived_name,
)
from .delta import DeltaParams, SCRIPT_REF as DELTA_REF, apply_delta
from .measures import PERCENT, PERCENTAGE_POINT
from .pct_change import (
    PctChangeParams,
    SCRIPT_REF as PCT_CHANGE_REF,
    apply_pct_change,
)
from .rebase_index import (
    RebaseIndexParams,
    SCRIPT_REF as REBASE_INDEX_REF,
    apply_rebase_index,
)

__all__ = [
    "BASE_PERIOD_OUT_OF_RANGE",
    "COLUMN_ALREADY_EXISTS",
    "COLUMN_NOT_FOUND",
    "DELTA_REF",
    "DeltaParams",
    "MEASURE_TYPE_UNSUPPORTED",
    "OperatorError",
    "OperatorOutcome",
    "PCT_CHANGE_REF",
    "PERCENT",
    "PERCENTAGE_POINT",
    "PctChangeParams",
    "REBASE_INDEX_REF",
    "RebaseIndexParams",
    "apply_delta",
    "apply_pct_change",
    "apply_rebase_index",
    "derived_name",
]
