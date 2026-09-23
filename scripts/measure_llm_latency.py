"""Time-to-first-token of the planner prompt against MIA, with prompt order as the variable.

TICKET-PERF-002 item 2. The endpoint reports no `cached_tokens`, so whether it
runs a prefix cache can only be inferred from the prefill time: a prompt whose
first N kilobytes were just seen should start streaming sooner than one whose
constant blocks sit behind a changing head. Every call streams with a tiny
completion budget, so this measures prefill, not decoding, and costs little.

Protocol (`--protocol prefix-check`, the default):
  A. the same first-turn prompt, `--repeat` times in a row -> TTFT trend;
     a cache shows as calls 2..N starting well before call 1.
  B. `--repeat` pairs of [first turn -> second turn] under each prompt order,
     alternating orders; the second turn's TTFT is the number that matters,
     because only then does the order decide whether the shared prefix is
     reused. Same content, only the top-level key sequence differs.

Opt-in: PEANOTTSMOR_LIVE_MODEL=1 and MIA_API_KEY.

    PEANOTTSMOR_LIVE_MODEL=1 python scripts/measure_llm_latency.py --repeat 3
    PEANOTTSMOR_LIVE_MODEL=1 python scripts/measure_llm_latency.py --protocol single --order stable
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import time
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from openai import OpenAI  # noqa: E402

from peanottsmor.agent.contracts import (  # noqa: E402
    AgentObservation,
    AnalysisPlan,
    DeliverableSpec,
    ExecutionStatus,
    PlannedStep,
)
from peanottsmor.agent.planner import MiaAgentPlanner  # noqa: E402
from peanottsmor.config import Settings  # noqa: E402

LIVE_OPT_IN_VAR = "PEANOTTSMOR_LIVE_MODEL"
OUTPUT_DIR = ROOT / "runtime" / "evaluations" / "live" / "llm_latency"
#: Enough to see the first token and let the server report usage; never a
#: whole reply. A planner reply is not what is being measured here.
COMPLETION_BUDGET = 24

QUESTION = (
    "2021 Ocak-2025 Aralık arasındaki 60 ay için Türkiye'deki toplam konut "
    "kredisi bakiyesini ve konut kredisi faiz oranını aylık tek tabloda göster."
)
_ACTIVE_TABLE = {
    "artifact_id": "artifact_0f6a1c2d3e4b5a6978c0d1e2f3a4b5c6",
    "version": 1,
    "producer": {"tool": "lakehouse"},
    "columns": ["period", "bddk_housing_loans_month_end", "evds_housing_loan_rate"],
    "row_count": 60,
    "start_month": "2021-01",
    "end_month": "2025-12",
    "table_ref": "t1",
}
_PLAN = AnalysisPlan(
    question_summary_tr="Konut kredisi bakiyesi ve faiz oranı, 2021-01..2025-12, tek tablo",
    deliverables=(
        DeliverableSpec(id="tablo", description_tr="Aylık birleşik tablo", kind="table"),
        DeliverableSpec(id="ozet", description_tr="Dönem kapsamı özeti", kind="summary"),
    ),
    steps=(
        PlannedStep(id="s1", tool="lakehouse", purpose_tr="İki seriyi tek tabloda getir", outputs_for=("tablo",)),
        PlannedStep(id="s2", tool="describe", purpose_tr="Kapsamı özetle", outputs_for=("ozet",)),
    ),
)
_OBSERVATION = AgentObservation(
    step_index=2,
    action="lakehouse",
    thought_tr="İki seriyi aynı aylara hizalayarak getiriyorum",
    goal_tr="60 satırlık birleşik tablo",
    status=ExecutionStatus.OK,
    summary={"row_count": 60, "columns": _ACTIVE_TABLE["columns"], "series_count": 2},
    artifact_ids=(_ACTIVE_TABLE["artifact_id"],),
    planned_step_id="s1",
    outputs_for=("tablo",),
    table_ref="t1",
    executed_ms=8.0,
    total_ms=8.0,
)


def planner_messages(settings: Settings, *, turn: int, order: str) -> list[dict[str, str]]:
    """The exact messages `MiaAgentPlanner` would send on a first or a later turn."""

    planner = MiaAgentPlanner(replace(settings, agent_planner_prompt_order=order))
    from peanottsmor.agent.contracts import action_output_schema

    if turn == 1:
        return planner._messages(QUESTION, None, (), 1, action_output_schema())
    return planner._messages(
        QUESTION,
        _ACTIVE_TABLE,
        (_OBSERVATION,),
        3,
        action_output_schema(),
        _PLAN,
        ("s1",),
        ("s1",),
        {"tablo": "verified", "ozet": "pending"},
        3,
    )


def timed_stream(client: OpenAI, settings: Settings, messages: list[dict[str, str]]) -> dict[str, Any]:
    """One streaming call: TTFT, total, tokens from the usage chunk when sent."""

    started = time.perf_counter()
    first_token_at: float | None = None
    chunks = 0
    text: list[str] = []
    usage: dict[str, Any] | None = None
    stream = client.chat.completions.create(
        model=settings.mia_model,
        messages=messages,
        temperature=0.0,
        max_tokens=COMPLETION_BUDGET,
        stream=True,
        stream_options={"include_usage": True},
        extra_body={"chat_template_kwargs": {"enable_thinking": False}},
    )
    for chunk in stream:
        if getattr(chunk, "usage", None) is not None:
            usage = chunk.usage.model_dump()
        choices = getattr(chunk, "choices", None) or []
        if choices and choices[0].delta and choices[0].delta.content:
            if first_token_at is None:
                first_token_at = time.perf_counter()
            text.append(choices[0].delta.content)
            chunks += 1
    finished = time.perf_counter()
    details = (usage or {}).get("prompt_tokens_details") or {}
    return {
        "ttft_ms": round((first_token_at - started) * 1000.0, 1) if first_token_at else None,
        "total_ms": round((finished - started) * 1000.0, 1),
        "prompt_tokens": (usage or {}).get("prompt_tokens"),
        "completion_tokens": (usage or {}).get("completion_tokens"),
        "cached_tokens": details.get("cached_tokens") if isinstance(details, dict) else None,
        "content_chunks": chunks,
        "prompt_bytes": sum(len(m["content"].encode("utf-8")) for m in messages),
        "head": "".join(text)[:60],
    }


def _median(values: list[float | None]) -> float | None:
    real = [v for v in values if v is not None]
    return round(statistics.median(real), 1) if real else None


def run_prefix_check(client: OpenAI, settings: Settings, repeat: int) -> dict[str, Any]:
    report: dict[str, Any] = {"protocol": "prefix-check", "repeat": repeat, "A_same_prompt": [], "B_pairs": []}
    # A. identical first-turn prompt, repeated.
    same = planner_messages(settings, turn=1, order="sorted")
    for i in range(repeat):
        row = timed_stream(client, settings, same)
        row["call"] = i + 1
        report["A_same_prompt"].append(row)
        print(f"[A] call {i + 1}: ttft {row['ttft_ms']} ms total {row['total_ms']} ms prompt_tokens {row['prompt_tokens']}", flush=True)
    # B. alternating pairs: first turn then second turn, per order.
    for i in range(repeat):
        for order in ("sorted", "stable"):
            first = timed_stream(client, settings, planner_messages(settings, turn=1, order=order))
            second = timed_stream(client, settings, planner_messages(settings, turn=2, order=order))
            row = {"pair": i + 1, "order": order, "first_turn": first, "second_turn": second}
            report["B_pairs"].append(row)
            print(
                f"[B] pair {i + 1} {order:<6}: turn1 ttft {first['ttft_ms']} ms | turn2 ttft {second['ttft_ms']} ms "
                f"(prompt_tokens {second['prompt_tokens']})",
                flush=True,
            )
    a = report["A_same_prompt"]
    report["summary"] = {
        "A_ttft_first_ms": a[0]["ttft_ms"] if a else None,
        "A_ttft_rest_median_ms": _median([r["ttft_ms"] for r in a[1:]]),
        "B_turn2_ttft_median_ms": {
            order: _median([p["second_turn"]["ttft_ms"] for p in report["B_pairs"] if p["order"] == order])
            for order in ("sorted", "stable")
        },
        "B_turn1_ttft_median_ms": {
            order: _median([p["first_turn"]["ttft_ms"] for p in report["B_pairs"] if p["order"] == order])
            for order in ("sorted", "stable")
        },
        "cached_tokens_reported": any(
            r.get("cached_tokens") is not None for r in a
        ) or any(p["second_turn"].get("cached_tokens") is not None for p in report["B_pairs"]),
    }
    return report


def run_single(client: OpenAI, settings: Settings, repeat: int, order: str, turn: int) -> dict[str, Any]:
    rows = []
    messages = planner_messages(settings, turn=turn, order=order)
    for i in range(repeat):
        row = timed_stream(client, settings, messages)
        row["call"] = i + 1
        rows.append(row)
        print(f"[single {order} turn{turn}] call {i + 1}: ttft {row['ttft_ms']} ms total {row['total_ms']} ms", flush=True)
    return {"protocol": "single", "order": order, "turn": turn, "calls": rows, "ttft_median_ms": _median([r["ttft_ms"] for r in rows])}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--protocol", choices=("prefix-check", "single"), default="prefix-check")
    parser.add_argument("--repeat", type=int, default=3)
    parser.add_argument("--order", choices=("sorted", "stable"), default="sorted")
    parser.add_argument("--turn", type=int, choices=(1, 2), default=1)
    args = parser.parse_args()
    if os.getenv(LIVE_OPT_IN_VAR, "").strip() != "1":
        print(f"{LIVE_OPT_IN_VAR}=1 is required; this script makes live calls.", file=sys.stderr)
        return 2
    settings = Settings.from_env(repo_root=ROOT)
    client = OpenAI(api_key=settings.require_mia_key(), base_url=settings.mia_base_url, timeout=300.0, max_retries=0)
    report = (
        run_prefix_check(client, settings, args.repeat)
        if args.protocol == "prefix-check"
        else run_single(client, settings, args.repeat, args.order, args.turn)
    )
    report["model_id"] = settings.mia_model
    report["measured_at_utc"] = datetime.now(UTC).isoformat(timespec="seconds")
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    out = OUTPUT_DIR / f"{args.protocol}_{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}.json"
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report.get("summary", {k: v for k, v in report.items() if k != 'calls'}), ensure_ascii=False))
    print(f"written: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
