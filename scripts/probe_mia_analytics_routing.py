"""Live MIA routing for the three analytics tools, one call per fixture case.

A narrower, cheaper sibling of `probe_mia_structured_output.py` and
`probe_mia_refusal_routing.py`: the same selector, the same fixtures, the same
scoring functions imported from those two scripts, but only the `CP`, `ANOM`
and `LAG` accept families and the negative cases aimed at those three recipes,
and a single pass per case rather than three. The full probes cost 450 and
120 calls; this one costs about 40, which is what "use quota sparingly" allows
for a re-measurement after the registry changed.

What is recorded, per case: the question's SHA-256, the recipe reached, whether
it parsed, whether the recipe was right, whether the arguments were right
(column names included), the refusal reason code where one applies, and the
latency. No API key, no raw model text and no question text enter the report.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import statistics
import sys
import time
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

from openai import OpenAI

from peanottsmor.config import Settings
from peanottsmor.config.settings import load_dotenv
from peanottsmor.contracts import ExecuteSelection, UnsupportedSelection
from peanottsmor.llm import MiaSelector
from peanottsmor.scripts.registry import build_registry, canonical_json

ROOT = Path(__file__).resolve().parents[1]
ACCEPT_FIXTURE = ROOT / "tests" / "fixtures" / "mia_selector_variants.json"
REFUSE_FIXTURE = ROOT / "tests" / "fixtures" / "mia_selector_negative_variants.json"
ACCEPT_FAMILIES = ("CP", "ANOM", "LAG")
ANALYTICS_RECIPES = {"change_point", "anomaly", "lagged_association"}
#: The negative cases aimed at the three recipes: near misses that name one as
#: their attractor, and the continuation questions asked with no table.
REFUSE_CASE_IDS = ("N34", "N35", "N36", "N37", "N38", "N39", "N40")
SELECTION_MODE = "json_prompt"


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _percentile(values: list[float], percentile: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, round((len(ordered) - 1) * percentile)))
    return round(ordered[index], 3)


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--delay-seconds", type=float, default=0.75)
    parser.add_argument("--max-429-retries", type=int, default=4)
    parser.add_argument("--backoff-base-seconds", type=float, default=1.0)
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT / "runtime" / "logs" / "mia_analytics_routing_probe.json",
    )
    args = parser.parse_args(argv)

    load_dotenv(ROOT)
    key = os.getenv("MIA_API_KEY")
    if not key:
        print("MIA_API_KEY is missing; no API request was sent.", file=sys.stderr)
        return 2

    accept = _load("probe_mia_structured_output")
    refuse = _load("probe_mia_refusal_routing")

    settings = Settings.from_env(repo_root=ROOT)
    client = OpenAI(api_key=key, base_url=settings.mia_base_url, timeout=30.0, max_retries=0)
    selector = MiaSelector(
        replace(settings, selection_mode=SELECTION_MODE, enable_format_repair=False),
        client=client,
    )
    descriptors = build_registry().descriptors()

    accept_cases = [
        case
        for case in json.loads(ACCEPT_FIXTURE.read_text(encoding="utf-8"))["cases"]
        if case["family"] in ACCEPT_FAMILIES
    ]
    refuse_cases = [
        case
        for case in json.loads(REFUSE_FIXTURE.read_text(encoding="utf-8"))["cases"]
        if case["id"] in REFUSE_CASE_IDS
    ]

    rows: list[dict[str, object]] = []
    latencies: list[float] = []

    def ask(case: dict[str, object], describe):
        started = time.perf_counter()
        try:
            outcome = accept.call_with_probe_backoff(
                lambda: selector.select(accept._request(case), descriptors, describe(case)),
                max_429_retries=args.max_429_retries,
                base_delay=args.backoff_base_seconds,
            )
            decision = outcome.decision
            error_type = None
        except Exception as exc:  # recorded, never re-raised: one bad call is a data point
            decision = None
            error_type = exc.__class__.__name__
        elapsed = round(time.perf_counter() - started, 3)
        latencies.append(elapsed)
        time.sleep(args.delay_seconds)
        return decision, error_type, elapsed

    for case in accept_cases:
        decision, error_type, elapsed = ask(case, accept._active_metadata)
        reached = (
            decision.script_ref.script_id
            if isinstance(decision, ExecuteSelection)
            else ("unsupported" if isinstance(decision, UnsupportedSelection) else None)
        )
        right_recipe = reached == case["expected_script_id"]
        right_arguments = bool(
            isinstance(decision, ExecuteSelection)
            and right_recipe
            and accept._arguments_match(case["expected_script_id"], case, dict(decision.arguments))
        )
        # Which argument names disagree, when the recipe was right: the
        # column names are what a wrong routing would silently get wrong.
        wrong_argument_names: list[str] = []
        if isinstance(decision, ExecuteSelection) and right_recipe and not right_arguments:
            sent = dict(decision.arguments)
            for name, value in case["expected_arguments"].items():
                if sent.get(name) != value:
                    wrong_argument_names.append(name)
            for name in sent:
                if name not in case["expected_arguments"] and name not in case.get(
                    "free_arguments", ()
                ) and name not in case.get("optional_arguments", {}):
                    wrong_argument_names.append(name)
        rows.append(
            {
                "arm": "accept",
                "case_id": case["id"],
                "family": case["family"],
                "question_sha256": _digest(str(case["question_tr"])),
                "parsed": decision is not None,
                "reached": reached,
                "expected": case["expected_script_id"],
                "correct_recipe": right_recipe,
                "correct_arguments": right_arguments,
                "wrong_argument_names": sorted(set(wrong_argument_names)),
                "reason_code": (
                    decision.reason_code if isinstance(decision, UnsupportedSelection) else None
                ),
                "error_type": error_type,
                "elapsed_seconds": elapsed,
            }
        )

    for case in refuse_cases:
        decision, error_type, elapsed = ask(case, refuse._active_metadata)
        scored = refuse._classify(case, decision) if decision is not None else {
            "refused": False, "false_accept": False, "reached": None,
            "reason_code": None, "reason_code_correct": None,
        }
        rows.append(
            {
                "arm": "refuse",
                "case_id": case["id"],
                "family": case["family"],
                "near_recipe": case.get("near_recipe"),
                "question_sha256": _digest(str(case["question_tr"])),
                "parsed": decision is not None,
                "refused": bool(scored.get("refused")),
                "false_accept": isinstance(decision, ExecuteSelection),
                "reached": scored.get("reached"),
                "reason_code": scored.get("reason_code"),
                "reason_code_correct": scored.get("reason_code_correct"),
                "error_type": error_type,
                "elapsed_seconds": elapsed,
            }
        )

    accept_rows = [row for row in rows if row["arm"] == "accept"]
    refuse_rows = [row for row in rows if row["arm"] == "refuse"]
    by_family: dict[str, dict[str, int]] = {}
    for row in accept_rows:
        family = by_family.setdefault(
            str(row["family"]), {"count": 0, "correct_recipe": 0, "correct_arguments": 0}
        )
        family["count"] += 1
        family["correct_recipe"] += bool(row["correct_recipe"])
        family["correct_arguments"] += bool(row["correct_arguments"])

    report = {
        "schema_version": "1.0",
        "created_at_utc": datetime.now(UTC).isoformat(),
        "model": settings.mia_model,
        "selection_mode": SELECTION_MODE,
        "registry_descriptor_count": len(descriptors),
        "registry_script_ids": sorted(item.script_ref.script_id for item in descriptors),
        "repeats": 1,
        "accept": {
            "case_count": len(accept_rows),
            "parse_success_count": sum(bool(row["parsed"]) for row in accept_rows),
            "correct_recipe_count": sum(bool(row["correct_recipe"]) for row in accept_rows),
            "correct_recipe_and_arguments_count": sum(
                bool(row["correct_arguments"]) for row in accept_rows
            ),
            "by_family": by_family,
        },
        "refuse": {
            "case_count": len(refuse_rows),
            "parse_success_count": sum(bool(row["parsed"]) for row in refuse_rows),
            "refused_count": sum(bool(row["refused"]) for row in refuse_rows),
            "false_accept_count": sum(bool(row["false_accept"]) for row in refuse_rows),
            "reason_code_correct_count": sum(
                bool(row["reason_code_correct"]) for row in refuse_rows
            ),
        },
        "latency_seconds": {
            "mean": round(statistics.fmean(latencies), 3) if latencies else None,
            "p50": _percentile(latencies, 0.50),
            "p95": _percentile(latencies, 0.95),
        },
        "cases": rows,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(canonical_json(report), encoding="utf-8", newline="\n")
    print(
        f"accept parsed={report['accept']['parse_success_count']}/{len(accept_rows)} "
        f"recipe={report['accept']['correct_recipe_count']}/{len(accept_rows)} "
        f"recipe+args={report['accept']['correct_recipe_and_arguments_count']}/{len(accept_rows)} | "
        f"refuse refused={report['refuse']['refused_count']}/{len(refuse_rows)} "
        f"false_accept={report['refuse']['false_accept_count']} | "
        f"p50={report['latency_seconds']['p50']}s p95={report['latency_seconds']['p95']}s"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
