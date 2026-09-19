"""Finance column semantics owned by the finance domain.

The core discovers the JSON record generically from ``config/domains/*``.  This
module exposes the same record to finance code and tests without making the
core import the finance package.
"""

from __future__ import annotations

import json
import re
from pathlib import Path


CONFIG_PATH = (
    Path(__file__).resolve().parents[4]
    / "config"
    / "domains"
    / "finance"
    / "column_semantics.json"
)


def _load() -> dict[str, object]:
    return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))


_CONFIG = _load()
DATASET_COLUMN_SERIES: dict[str, str] = dict(_CONFIG["dataset_columns"])
DERIVED_COLUMN_LINEAGE = tuple(
    (re.compile(item["pattern"]), tuple(item["source_columns"]))
    for item in _CONFIG["derived_lineage"]
)
DERIVED_COLUMN_MEASURE = tuple(
    (re.compile(item["pattern"]), item["measure"])
    for item in _CONFIG["derived_measure"]
)
DERIVED_UNITS = tuple(
    (re.compile(item["pattern"]), item["unit"])
    for item in _CONFIG["derived_units"]
)

