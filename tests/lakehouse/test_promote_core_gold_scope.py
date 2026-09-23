"""`scripts/promote_core_gold.py` only promotes core (BDDK/EVDS) Silver.

`data/normalized/web/` is where externally-ingested session data lands
(`lakehouse/promotion.py`). Goal.md §3 forbids that data from entering the
permanent core store, so a quality-passed Silver snapshot sitting under
`web/` must never be picked up by the bulk Gold promotion script, no matter
how good its quality report looks.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

SCRIPT_PATH = Path(__file__).resolve().parents[2] / "scripts" / "promote_core_gold.py"


def _load_promote_core_gold():
    spec = importlib.util.spec_from_file_location("promote_core_gold", SCRIPT_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _write_silver(root: Path, *, source: str, name: str, status: str = "pass") -> Path:
    directory = root / "data" / "normalized" / source / name
    directory.mkdir(parents=True)
    (directory / "quality.json").write_text(json.dumps({"status": status}), encoding="utf-8")
    (directory / "normalization_manifest.json").write_text("{}", encoding="utf-8")
    return directory


@pytest.fixture(scope="module")
def promote_core_gold():
    return _load_promote_core_gold()


def test_web_source_is_never_eligible(tmp_path: Path, promote_core_gold) -> None:
    web_dir = _write_silver(tmp_path, source="web", name="external_001")
    candidates = promote_core_gold._eligible_silver(tmp_path)
    assert web_dir not in candidates


def test_core_sources_stay_eligible(tmp_path: Path, promote_core_gold) -> None:
    bddk_dir = _write_silver(tmp_path, source="bddk", name="monthly_001")
    evds_dir = _write_silver(tmp_path, source="evds", name="backfill_001")
    _write_silver(tmp_path, source="web", name="external_002")

    candidates = set(promote_core_gold._eligible_silver(tmp_path))

    assert bddk_dir in candidates
    assert evds_dir in candidates
    assert sum(1 for c in candidates if "web" in c.parts) == 0


def test_failed_quality_web_snapshot_still_excluded(tmp_path: Path, promote_core_gold) -> None:
    _write_silver(tmp_path, source="web", name="external_003", status="insufficient_coverage")
    assert promote_core_gold._eligible_silver(tmp_path) == []
