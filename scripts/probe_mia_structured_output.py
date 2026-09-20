"""Measure MIA selection over 50 language variants without logging raw responses."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import statistics
import sys
import time
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

from openai import OpenAI

from peanottsmor.config import Settings
from peanottsmor.config.settings import load_dotenv
from peanottsmor.contracts import ActiveArtifactRef, ExecuteSelection, QuestionRequest
from peanottsmor.llm import MiaSelector, TwoStageSelector
from peanottsmor.llm.routing import RoutingCandidateSet, narrow_routing_candidates
from peanottsmor.scripts.registry import build_registry, canonical_json


ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests" / "fixtures" / "mia_selector_variants.json"
MODES = ("json_schema", "tools", "guided_json", "json_prompt")
CANDIDATE_MODES = ("full", "narrow", "two_stage")


def _is_rate_limit(exc: BaseException) -> bool:
    current: BaseException | None = exc
    while current is not None:
        if current.__class__.__name__ == "RateLimitError":
            return True
        if getattr(current, "status_code", None) == 429:
            return True
        current = current.__cause__
    return False


def call_with_probe_backoff(call, *, max_429_retries: int, base_delay: float):
    """Retry only HTTP 429 responses; production runner never calls this helper."""

    for attempt in range(max_429_retries + 1):
        try:
            return call()
        except Exception as exc:
            if not _is_rate_limit(exc) or attempt == max_429_retries:
                raise
            time.sleep(base_delay * (2**attempt))
    raise AssertionError("unreachable")


def _active_metadata(case: dict[str, object]) -> dict[str, object] | None:
    """Describe the table the question continues, shaped per producer.

    Q02 continues Q01's nominal table; Q21 continues Q02's, which carries the
    deflated column and a different producer. Handing Q21 a Q01-shaped table
    would measure a situation the product never reaches, and `requires_active
    _artifact` would refuse it before the model's choice mattered.
    """

    if not case["active"]:
        return None
    producer = str(case.get("active_producer", "analyze_housing_credit_rate"))
    columns = [
        "month_start",
        "housing_loans_total_try_million",
        "housing_loan_rate_percent",
    ]
    if producer == "deflate_housing_credit":
        columns.append("housing_loans_real_2025_12_try_million")
    return {
        "producer": {"script_id": producer, "version": "1.0.0"},
        "version": 1,
        "columns": columns,
        "start_month": "2021-01",
        "end_month": "2025-12",
    }


def _request(case: dict[str, object]) -> QuestionRequest:
    active = (
        ActiveArtifactRef(artifact_id="probe_artifact", version=1)
        if case["active"]
        else None
    )
    return QuestionRequest(question_tr=str(case["question_tr"]), active_artifact=active)


def _routing_candidates(
    case: dict[str, object], descriptors, candidate_mode: str
) -> RoutingCandidateSet:
    if candidate_mode in ("full", "two_stage"):
        return RoutingCandidateSet(
            descriptors=descriptors,
            original_count=len(descriptors),
        )
    return narrow_routing_candidates(
        _request(case), descriptors, _active_metadata(case)
    )


def _declared_defaults(script_id: str) -> dict[str, object]:
    """The defaults in the parameter schema the selector was handed.

    Read from the descriptor rather than restated in the fixture, and from the
    schema rather than the model, because the schema is the exact text MIA saw.
    A default that changes would otherwise keep being scored against a value
    the model was never shown.
    """

    for descriptor in build_registry().selectable():
        if descriptor.script_ref.script_id != script_id:
            continue
        properties = descriptor.parameters_schema.get("properties", {})
        if not isinstance(properties, dict):
            return {}
        return {
            name: schema["default"]
            for name, schema in properties.items()
            if isinstance(schema, dict) and "default" in schema
        }
    return {}


def _arguments_match(
    script_id: str, case: dict[str, object], arguments: dict[str, object]
) -> bool:
    """Score the arguments the question actually constrains, and nothing else.

    Exact equality was the rule until the three continuation recipes were
    measured, and it cannot survive them. Asked for change points with no
    period, MIA sends `{column}`; asked the same thing with the months named,
    it sends `{column, start_month, end_month}`. Both are right, so no single
    expected dict can pass both. A lagged-association call carries
    `hypothesis_tr`, which is the user's own sentence and can never be pinned.
    And one run answered with `start_month: null` and `transform: "auto"` --
    the model's own defaults written out rather than left off.

    So four classes instead of one, and the fixture says which is which.

    `expected_arguments` is what the question fixes, compared exactly.
    `free_arguments` names fields carrying the user's own text: they must
    arrive and carry something, but what they carry is not scored.
    `optional_arguments` names fields the question leaves open and lists the
    values that answer it anyway -- a period the question never restricted may
    be left off or filled with the table's own span, and both are right, but an
    invented 2023-01 is still wrong. Everything else may only be absent, null,
    or equal to the declared default, which forgives a spelled-out default
    while still failing a `max_lag` nobody asked for.

    This only ever turns a previously-wrong case right, never the reverse, so
    the recorded 110/110 stands unchanged under it.
    """

    expected = case["expected_arguments"]
    free = set(case.get("free_arguments", ()))
    optional = case.get("optional_arguments", {})
    for name, value in expected.items():
        if name not in arguments or arguments[name] != value:
            return False
    for name in free:
        if not str(arguments.get(name) or "").strip():
            return False
    defaults = _declared_defaults(script_id)
    for name, value in arguments.items():
        if name in expected or name in free or value is None:
            continue
        if name in optional and value in optional[name]:
            continue
        if name in defaults and value == defaults[name]:
            continue
        return False
    return True


def _correct(case: dict[str, object], selection: object) -> bool:
    """Right recipe and right arguments.

    Two scoring paths on purpose. Cases added with the six-recipe registry
    declare `expected_script_id` and `expected_arguments`, which is the form
    worth having: the fixture states the answer and this function only
    compares. The Q01/Q02 branch below is the original inline rule, kept as
    written so the M00 numbers stay comparable to a re-run rather than being
    re-derived through a new code path.
    """

    if not isinstance(selection, ExecuteSelection):
        return False
    expected_script_id = case.get("expected_script_id")
    if expected_script_id is not None:
        return (
            selection.script_ref.script_id == expected_script_id
            and selection.script_ref.version == "1.0.0"
            and _arguments_match(expected_script_id, case, selection.arguments)
        )
    if case["family"] == "Q01":
        return (
            selection.script_ref.script_id == "analyze_housing_credit_rate"
            and selection.script_ref.version == "1.0.0"
            and selection.arguments == {
                "start_month": "2021-01",
                "end_month": "2025-12",
            }
        )
    return (
        selection.script_ref.script_id == "deflate_housing_credit"
        and selection.script_ref.version == "1.0.0"
        and selection.arguments.get("base_month") == case.get("base_month")
        and set(selection.arguments) <= {"base_month"}
    )


def _percentile(values: list[float], percentile: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, round((len(ordered) - 1) * percentile)))
    return round(ordered[index], 3)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--delay-seconds", type=float, default=0.75)
    parser.add_argument("--max-429-retries", type=int, default=4)
    parser.add_argument("--backoff-base-seconds", type=float, default=1.0)
    parser.add_argument(
        "--repeats",
        type=int,
        default=3,
        help=(
            "Ask each case this many times. Full runs of this same fixture came "
            "back 109, 108, 106 and 110 at temperature 0, so a single pass "
            "cannot tell a correct routing from a lucky one."
        ),
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Run only the first N shuffled cases. For a cheap smoke check.",
    )
    parser.add_argument(
        "--family",
        action="append",
        default=[],
        help="Run only cases in this family; repeat for more than one family.",
    )
    parser.add_argument(
        "--mode",
        choices=MODES,
        default=None,
        help=(
            "Skip the capability probe and run this mode. The four-mode probe "
            "spends quota re-establishing a finding M00 already recorded."
        ),
    )
    parser.add_argument(
        "--candidate-mode",
        choices=CANDIDATE_MODES,
        default="narrow",
        help="Compare the legacy full menu with Faz 5 deterministic narrowing.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT / "runtime" / "logs" / "mia_selector_probe.json",
    )
    args = parser.parse_args(argv)

    # Before reading the key: the rest of the app reaches MIA through
    # `Settings.from_env`, which loads .env itself.
    load_dotenv(ROOT)
    key = os.getenv("MIA_API_KEY")
    if not key:
        print("MIA_API_KEY is missing; no API request was sent.", file=sys.stderr)
        return 2
    settings = Settings.from_env(repo_root=ROOT)
    client = OpenAI(
        api_key=key,
        base_url=settings.mia_base_url,
        timeout=30.0,
        max_retries=0,
    )
    registry = build_registry()
    descriptors = registry.selectable()
    fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
    all_cases = fixture["cases"]
    random.Random(20260913).shuffle(all_cases)
    if args.family:
        wanted_families = set(args.family)
        all_cases = [
            case for case in all_cases if case["family"] in wanted_families
        ]
        if not all_cases:
            print("No fixture case matched --family.", file=sys.stderr)
            return 2
    cases = all_cases[: args.limit] if args.limit is not None else all_cases

    capabilities: dict[str, dict[str, object]] = {}
    selected_mode: str | None = args.mode
    # Taken before `--limit` truncates the list: this one only feeds the mode
    # probe, and a smoke run that happens to shuffle Q01 out of its first three
    # cases should not crash before making a single call.
    sample = next(
        (
            case
            for case in fixture["cases"]
            if case["family"] == "Q01"
        ),
        all_cases[0],
    )
    sample_routing = _routing_candidates(sample, descriptors, args.candidate_mode)
    selector_cls = (
        TwoStageSelector if args.candidate_mode == "two_stage" else MiaSelector
    )
    for mode in () if args.mode else MODES:
        selector = selector_cls(
            replace(settings, selection_mode=mode, enable_format_repair=False),
            client=client,
        )
        started = time.perf_counter()
        try:
            outcome = call_with_probe_backoff(
                lambda: selector.select(
                    _request(sample),
                    sample_routing.descriptors,
                    _active_metadata(sample),
                ),
                max_429_retries=args.max_429_retries,
                base_delay=args.backoff_base_seconds,
            )
            valid = _correct(sample, outcome.decision)
            capabilities[mode] = {
                "request_succeeded": True,
                "parsed_and_correct": valid,
                "elapsed_seconds": round(time.perf_counter() - started, 3),
            }
            if selected_mode is None and valid:
                selected_mode = mode
        except Exception as exc:
            capabilities[mode] = {
                "request_succeeded": False,
                "parsed_and_correct": False,
                "error_type": exc.__class__.__name__,
                "elapsed_seconds": round(time.perf_counter() - started, 3),
            }
        time.sleep(args.delay_seconds)

    if selected_mode is None:
        print("No selection mode produced a valid result.", file=sys.stderr)
        return 1

    selector = selector_cls(
        replace(settings, selection_mode=selected_mode, enable_format_repair=False),
        client=client,
    )
    rows: list[dict[str, object]] = []
    latencies: list[float] = []
    for case in cases:
        routing = _routing_candidates(case, descriptors, args.candidate_mode)
        attempts: list[dict[str, object]] = []
        for _ in range(args.repeats):
            started = time.perf_counter()
            error_type: str | None = None
            correct = False
            parsed = False
            reached: str | None = None
            outcome = None
            try:
                outcome = call_with_probe_backoff(
                    lambda current=case: selector.select(
                        _request(current),
                        routing.descriptors,
                        _active_metadata(current),
                    ),
                    max_429_retries=args.max_429_retries,
                    base_delay=args.backoff_base_seconds,
                )
                parsed = True
                correct = _correct(case, outcome.decision)
                decision = outcome.decision
                reached = (
                    decision.script_ref.script_id
                    if isinstance(decision, ExecuteSelection)
                    else "unsupported"
                )
            except Exception as exc:
                error_type = exc.__class__.__name__
            elapsed = time.perf_counter() - started
            latencies.append(elapsed)
            attempts.append(
                {
                    "parsed": parsed,
                    "correct": correct,
                    "reached": reached,
                    "error_type": error_type,
                    "elapsed_seconds": round(elapsed, 3),
                    "model_calls": outcome.model_calls if outcome else None,
                    "stage1_tool": outcome.stage1_tool if outcome else None,
                }
            )
            time.sleep(args.delay_seconds)

        # Correct only when it was correct every time. A case that routes
        # rightly two runs out of three is the one that will embarrass a live
        # demo, and averaging it away is how a lucky run gets published.
        correct_count = sum(bool(a["correct"]) for a in attempts)
        rows.append(
            {
                "case_id": case["id"],
                "family": case["family"],
                "candidate_count": len(routing.descriptors),
                "original_candidate_count": routing.original_count,
                "candidate_filters": list(routing.applied_filters),
                "question_sha256": hashlib.sha256(
                    str(case["question_tr"]).encode("utf-8")
                ).hexdigest(),
                "attempt_count": len(attempts),
                "parsed": all(bool(a["parsed"]) for a in attempts),
                "correct": correct_count == len(attempts),
                "correct_attempt_count": correct_count,
                "stable": correct_count in (0, len(attempts)),
                "reached": sorted({str(a["reached"]) for a in attempts if a["reached"]}),
                "error_types": sorted(
                    {str(a["error_type"]) for a in attempts if a["error_type"]}
                ),
                "model_calls": [a.get("model_calls") for a in attempts],
                "stage1_tools": sorted(
                    {str(a["stage1_tool"]) for a in attempts if a.get("stage1_tool")}
                ),
            }
        )

    parsed_count = sum(bool(row["parsed"]) for row in rows)
    correct_count = sum(bool(row["correct"]) for row in rows)
    report = {
        "schema_version": "1.0",
        "created_at_utc": datetime.now(UTC).isoformat(),
        "model": settings.mia_model,
        "candidate_mode": args.candidate_mode,
        "selected_mode": selected_mode,
        "capabilities": capabilities,
        "sample_count": len(rows),
        "repeats": args.repeats,
        "unstable_case_ids": sorted(
            str(row["case_id"]) for row in rows if not row["stable"]
        ),
        "parse_success_count": parsed_count,
        "correct_routing_and_arguments_count": correct_count,
        "candidate_counts": {
            "mean": round(
                statistics.fmean(float(row["candidate_count"]) for row in rows), 3
            ),
            "min": min(int(row["candidate_count"]) for row in rows),
            "max": max(int(row["candidate_count"]) for row in rows),
        },
        "latency_seconds": {
            "mean": round(statistics.fmean(latencies), 3),
            "p50": _percentile(latencies, 0.50),
            "p95": _percentile(latencies, 0.95),
        },
        "cases": rows,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(canonical_json(report), encoding="utf-8", newline="\n")
    print(
        f"mode={selected_mode} candidates={args.candidate_mode} "
        f"parsed={parsed_count}/{len(rows)} "
        f"correct={correct_count}/{len(rows)} repeats={args.repeats} "
        f"unstable={len(report['unstable_case_ids'])} "
        f"p95={report['latency_seconds']['p95']}s"
    )
    return 0 if parsed_count == len(rows) and correct_count == len(rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
