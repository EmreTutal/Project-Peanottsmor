from __future__ import annotations

import importlib.util
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests" / "fixtures" / "mia_selector_variants.json"


def test_probe_uses_50_distinct_language_variants() -> None:
    cases = json.loads(FIXTURE.read_text(encoding="utf-8"))["cases"]
    assert len(cases) == 50
    assert len({case["question_tr"] for case in cases}) == 50
    assert sum(case["family"] == "Q01" for case in cases) == 25
    assert sum(case["family"] == "Q02" for case in cases) == 25
    assert all(case["active"] is (case["family"] == "Q02") for case in cases)


def test_probe_mode_order_prefers_guided_json_before_prompt_only() -> None:
    spec = importlib.util.spec_from_file_location(
        "mia_probe", ROOT / "scripts" / "probe_mia_structured_output.py"
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.MODES == ("json_schema", "tools", "guided_json", "json_prompt")

