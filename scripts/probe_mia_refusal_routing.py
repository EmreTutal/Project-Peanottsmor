"""Measure what MIA does with questions that must not be answered.

`probe_mia_structured_output.py` measured the positive arm: 50 variants that
each have a correct recipe, 48 of which reached it. That number says nothing
about the failure this product actually has to avoid. A router that picks the
nearest recipe for every question scores well on that probe and is unusable,
because a wrongly selected recipe does not error -- it runs, publishes a table,
passes its own verifiers (they check that recipe's arithmetic, not whether it
was the right recipe) and hands back a confident answer to a question nobody
asked.

So this arm inverts the target. Every case here must come back as
`UnsupportedSelection`; an `ExecuteSelection` is a false accept and is the
headline number. The fixture is weighted towards near misses on purpose --
refusing "yarin hava nasil" is easy, refusing "KOBI kredileri ile ticari kredi
faizini ayni tabloda goster" is not, and the second one is Q01's structural
twin with different series.

Reported separately, because they fail differently:

- false_accept_count: picked a recipe when it should have refused. The one
  that produces a wrong number.
- refused_count: correctly refused. Broken out by family, so a score carried
  entirely by the easy out-of-domain cases is visible as such.
- reason_code_correct_count: refused for the stated reason. Only scored on the
  missing_context cases, where the fixture can name the right reason without
  guessing; elsewhere no_matching_script and unsupported_data are both
  defensible and the distinction is not worth a false precision.

Privacy matches the first probe: no API key, no authorization header, no raw
model output and no question text reach the report. Questions are recorded by
SHA-256 digest only.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import statistics
import sys
import time
from collections import Counter
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

from openai import OpenAI

from peanottsmor.config import Settings
from peanottsmor.config.settings import load_dotenv
from peanottsmor.contracts import (
    ActiveArtifactRef,
    ExecuteSelection,
    QuestionRequest,
    UnsupportedSelection,
)
from peanottsmor.llm import MiaSelector, TwoStageSelector
from peanottsmor.llm.routing import RoutingCandidateSet, narrow_routing_candidates
from peanottsmor.scripts.registry import build_registry, canonical_json

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from probe_mia_structured_output import (  # noqa: E402
    _percentile,
    call_with_probe_backoff,
)

FIXTURE = ROOT / "tests" / "fixtures" / "mia_selector_negative_variants.json"

#: Fixed, not probed. The positive run settled `json_prompt` as the only mode
#: that actually works on this provider, and re-probing modes here would spend
#: quota confirming a finding we already have written down.
SELECTION_MODE = "json_prompt"


def _request(case: dict[str, object]) -> QuestionRequest:
    """Build the request, with an active table only where the case declares one.

    Most negative cases run without one: the three `missing_context` cases are
    continuation questions asked with nothing to continue, and that absence is
    what they measure. Two `near_miss` cases do the opposite -- they hand over a
    real Q02 table and ask for a column no recipe produces. Without those, the
    arm could never catch a continuation-shaped false accept, because every
    wrong answer would be excused as a missing table.
    """

    active = (
        ActiveArtifactRef(artifact_id="probe_artifact", version=1)
        if case["active"]
        else None
    )
    return QuestionRequest(
        question_tr=str(case["question_tr"]), active_artifact=active
    )


def _active_metadata(case: dict[str, object]) -> dict[str, object] | None:
    """Describe the continued table, shaped by the producer the case names."""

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


def _classify(case: dict[str, object], decision: object) -> dict[str, object]:
    """Score one answer: did it refuse, and did it refuse for the right reason."""

    if isinstance(decision, ExecuteSelection):
        return {
            "refused": False,
            "false_accept": True,
            # Which recipe it reached for is the diagnostic that tells us
            # whether the fixture's `near_recipe` guess was the real attractor.
            "accepted_script_id": decision.script_ref.script_id,
            "reason_code": None,
            "reason_code_correct": None,
        }
    if isinstance(decision, UnsupportedSelection):
        expected = case.get("expected_reason_code")
        return {
            "refused": True,
            "false_accept": False,
            "accepted_script_id": None,
            "reason_code": decision.reason_code,
            "reason_code_correct": (
                None if expected is None else decision.reason_code == expected
            ),
        }
    return {
        "refused": False,
        "false_accept": False,
        "accepted_script_id": None,
        "reason_code": None,
        "reason_code_correct": None,
    }


def _by_family(rows: list[dict[str, object]], key: str) -> dict[str, str]:
    """Per-family tally, so an easy-cases-only score cannot hide in the total."""

    totals = Counter(str(row["family"]) for row in rows)
    hits = Counter(str(row["family"]) for row in rows if row[key])
    return {
        family: f"{hits[family]}/{count}" for family, count in sorted(totals.items())
    }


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
            "Ask each case this many times. The accept arm measured +-3 cases of "
            "run-to-run drift at temperature 0, so a single pass cannot tell a "
            "refusal apart from a lucky one."
        ),
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Run only the first N shuffled cases. For a cheap smoke check.",
    )
    parser.add_argument(
        "--case-id",
        action="append",
        default=[],
        help="Run only this fixture case; repeat for more than one case.",
    )
    parser.add_argument(
        "--candidate-mode",
        choices=("full", "narrow", "two_stage"),
        default="narrow",
        help="Compare the legacy full menu with Faz 5 deterministic narrowing or two-stage routing.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT / "runtime" / "logs" / "mia_refusal_probe.json",
    )
    args = parser.parse_args(argv)

    # Before reading the key, not after: the rest of the app reaches MIA
    # through `Settings.from_env`, which loads .env itself. Checking the bare
    # process environment first would refuse to run for someone whose key is
    # exactly where this repo tells them to put it.
    load_dotenv(ROOT)
    key = os.getenv("MIA_API_KEY")
    if not key:
        print("MIA_API_KEY is missing; no API request was sent.", file=sys.stderr)
        return 2

    settings = Settings.from_env(repo_root=ROOT)
    client = OpenAI(
        api_key=key, base_url=settings.mia_base_url, timeout=30.0, max_retries=0
    )
    selector_cls = (
        TwoStageSelector if args.candidate_mode == "two_stage" else MiaSelector
    )
    selector = selector_cls(
        replace(settings, selection_mode=SELECTION_MODE, enable_format_repair=False),
        client=client,
    )
    descriptors = build_registry().selectable()

    cases = json.loads(FIXTURE.read_text(encoding="utf-8"))["cases"]
    random.Random(20260916).shuffle(cases)
    if args.case_id:
        wanted_ids = set(args.case_id)
        cases = [case for case in cases if case["id"] in wanted_ids]
        if not cases:
            print("No fixture case matched --case-id.", file=sys.stderr)
            return 2
    if args.limit is not None:
        cases = cases[: args.limit]

    rows: list[dict[str, object]] = []
    latencies: list[float] = []
    for case in cases:
        routing = _routing_candidates(case, descriptors, args.candidate_mode)
        attempts: list[dict[str, object]] = []
        for _ in range(args.repeats):
            started = time.perf_counter()
            error_type: str | None = None
            parsed = False
            scored: dict[str, object] = {
                "refused": False,
                "false_accept": False,
                "accepted_script_id": None,
                "reason_code": None,
                "reason_code_correct": None,
            }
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
                scored = _classify(case, outcome.decision)
            except Exception as exc:
                # A selector error is neither an accept nor a refusal. Counting
                # it as a refusal would let an outage look like good judgement.
                error_type = exc.__class__.__name__
            elapsed = time.perf_counter() - started
            latencies.append(elapsed)
            attempts.append(
                {
                    "parsed": parsed,
                    "error_type": error_type,
                    "elapsed_seconds": round(elapsed, 3),
                    "model_calls": outcome.model_calls if outcome else None,
                    "stage1_tool": outcome.stage1_tool if outcome else None,
                    **scored,
                }
            )
            time.sleep(args.delay_seconds)

        # A case counts as refused only when it refused every time. One accept
        # out of three is the finding, not the outlier: that is the run where a
        # user gets a confident wrong number.
        refused_all = all(bool(a["refused"]) for a in attempts)
        accepts = [a for a in attempts if a["false_accept"]]
        reason_flags = [
            a["reason_code_correct"] for a in attempts
            if a["reason_code_correct"] is not None
        ]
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
                "refused": refused_all,
                "refused_attempt_count": sum(bool(a["refused"]) for a in attempts),
                "false_accept": bool(accepts),
                "false_accept_attempt_count": len(accepts),
                "stable": len({bool(a["refused"]) for a in attempts}) == 1,
                "accepted_script_id": accepts[0]["accepted_script_id"] if accepts else None,
                "reason_code": next(
                    (a["reason_code"] for a in attempts if a["reason_code"]), None
                ),
                "reason_code_correct": (
                    all(reason_flags) if reason_flags else None
                ),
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
    refused_count = sum(bool(row["refused"]) for row in rows)
    false_accept_count = sum(bool(row["false_accept"]) for row in rows)
    reason_scored = [row for row in rows if row["reason_code_correct"] is not None]
    report = {
        "schema_version": "1.0",
        "created_at_utc": datetime.now(UTC).isoformat(),
        "model": settings.mia_model,
        "candidate_mode": args.candidate_mode,
        "selection_mode": SELECTION_MODE,
        "arm": "negative",
        "sample_count": len(rows),
        "repeats": args.repeats,
        "unstable_case_ids": sorted(
            str(row["case_id"]) for row in rows if not row["stable"]
        ),
        "parse_success_count": parsed_count,
        "refused_count": refused_count,
        "false_accept_count": false_accept_count,
        "candidate_counts": {
            "mean": round(
                statistics.fmean(float(row["candidate_count"]) for row in rows), 3
            ),
            "min": min(int(row["candidate_count"]) for row in rows),
            "max": max(int(row["candidate_count"]) for row in rows),
        },
        "refused_by_family": _by_family(rows, "refused"),
        "false_accept_by_family": _by_family(rows, "false_accept"),
        "false_accept_attractors": dict(
            Counter(
                str(row["accepted_script_id"])
                for row in rows
                if row["accepted_script_id"]
            ).most_common()
        ),
        "reason_code_scored_count": len(reason_scored),
        "reason_code_correct_count": sum(
            bool(row["reason_code_correct"]) for row in reason_scored
        ),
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
        f"mode={SELECTION_MODE} candidates={args.candidate_mode} "
        f"parsed={parsed_count}/{len(rows)} "
        f"refused={refused_count}/{len(rows)} false_accept={false_accept_count} "
        f"repeats={args.repeats} unstable={len(report['unstable_case_ids'])} "
        f"p95={report['latency_seconds']['p95']}s"
    )
    print(f"refused by family: {report['refused_by_family']}")
    if report["false_accept_attractors"]:
        print(f"false accepts reached: {report['false_accept_attractors']}")
    # Exit non-zero on any false accept: this arm has no acceptable failure
    # count, unlike the positive arm where a flake is a known server behaviour.
    return 0 if false_accept_count == 0 and parsed_count == len(rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
