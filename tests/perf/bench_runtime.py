"""Offline, LLM-free timing of the tool side of a run (TICKET-PERF-003).

Not collected by pytest (no `test_` prefix); run it by hand:

    python tests/perf/bench_runtime.py --out before.json
    python tests/perf/bench_runtime.py --out after.json --compare before.json

Each scenario replays a fixed action list through the real `run_agent` with a
`ScriptedPlanner`, so the planner costs nothing and every millisecond left is
tool, verification, publication or loop overhead. Each scenario runs once in a
fresh process (cold: empty caches, like the first question after a restart)
and twice more in that same process (warm). `--warm-up` runs the app-start
warm-up first, as the UI does.
"""

from __future__ import annotations

import argparse
import json
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _scenarios():
    from peanottsmor.agent.contracts import ToolAgentAction
    from tests.support.agent import NPL, NPL_COL, RATIO_COL, TOTAL_CREDIT, TOTAL_CREDIT_COL

    def act(action: str, step: str, outputs: tuple[str, ...], **arguments) -> ToolAgentAction:
        return ToolAgentAction(
            action=action, thought_tr="bench", goal_tr="bench",
            planned_step_id=step, outputs_for=outputs, arguments=arguments,
        )

    fetch = act(
        "lakehouse", "s_fetch", ("tablo",),
        series_ids=[NPL, TOTAL_CREDIT], start_month="2021-01", end_month="2025-12",
    )
    return {
        "fetch": [
            act("catalog", "s_search", (), operation="search", query="takipteki krediler", limit=5),
            fetch,
        ],
        "compute_sql": [
            fetch,
            act("compute", "s_ratio", ("oran",), operation="ratio",
                column=NPL_COL, other_column=TOTAL_CREDIT_COL),
            act("sql", "s_sql", ("sayim",), inputs=["t2"],
                query=f"SELECT MAX({RATIO_COL}) AS top FROM t2"),
        ],
        "batch_anomaly": [
            fetch,
            act("compute", "s_batch", ("oran", "fark"), operations=[
                {"operation": "ratio", "column": NPL_COL, "other_column": TOTAL_CREDIT_COL},
                {"operation": "delta", "column": RATIO_COL},
            ]),
            act("anomaly", "s_anomaly", ("anomali",), column=RATIO_COL),
            act("change_detection", "s_break", ("kirilma",), column=RATIO_COL),
        ],
        "visualize": [
            fetch,
            act("visualize", "s_chart", ("grafik",), input_ref="t1", kind="line",
                x="period", y=TOTAL_CREDIT_COL),
        ],
    }


def run_scenario(name: str) -> dict[str, object]:
    from peanottsmor.agent.contracts import AgentBudget
    from peanottsmor.agent.loop import run_agent
    from tests.support.agent import ScriptedPlanner, make_runtime

    actions = _scenarios()[name]
    with tempfile.TemporaryDirectory(prefix="bench_") as tmp:
        runtime = make_runtime(Path(tmp))
        started = time.perf_counter()
        result = run_agent(
            f"bench {name}", planner=ScriptedPlanner(list(actions)),
            runtime=runtime, budget=AgentBudget(),
        )
        wall = time.perf_counter() - started
    steps = [
        {
            "action": item.action,
            "status": item.status.value,
            "error_code": item.error_code,
            "executed_ms": round(item.executed_ms, 1),
            "verified_ms": round(item.verified_ms, 1),
            "published_ms": round(item.published_ms, 1),
        }
        for item in result.transcript
        if item.action not in ("plan", "answer")
    ]
    return {
        "status": result.answer.status.value,
        "answer_tr": result.answer.answer_tr,
        "wall_s": round(wall, 3),
        "steps": steps,
    }


def _child(name: str, warm_up: bool, repeats: int) -> None:
    """One fresh process: optional warm-up, then one cold and `repeats` warm runs."""

    if warm_up:
        from peanottsmor.agent.runtime import warm_up_tool_caches
        from peanottsmor.config import Settings

        warm_up_tool_caches(Settings(repo_root=ROOT, mia_api_key=None))
        time.sleep(15)  # let the analytics standby finish its imports, as between turns
    runs = [run_scenario(name) for _ in range(1 + repeats)]
    print(json.dumps({"cold": runs[0], "warm": runs[1:]}, ensure_ascii=False))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--compare", type=Path)
    parser.add_argument("--warm-up", action="store_true")
    parser.add_argument("--repeats", type=int, default=2)
    parser.add_argument("--only", nargs="*")
    parser.add_argument("--child", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.child:
        _child(args.child, args.warm_up, args.repeats)
        return

    report: dict[str, object] = {}
    for name in args.only or list(_scenarios()):
        command = [sys.executable, __file__, "--out", "-", "--child", name,
                   "--repeats", str(args.repeats)]
        if args.warm_up:
            command.append("--warm-up")
        done = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", cwd=ROOT)
        lines = [line for line in done.stdout.splitlines() if line.startswith("{")]
        if done.returncode != 0 or not lines:
            report[name] = {"error": done.stderr[-2000:]}
            print(f"{name}: FAILED\n{done.stderr[-2000:]}")
            continue
        data = json.loads(lines[-1])
        data["warm_median_s"] = statistics.median(run["wall_s"] for run in data["warm"])
        report[name] = data
        print(f"{name:14} cold {data['cold']['wall_s']:7.2f}s  warm {data['warm_median_s']:6.2f}s  "
              f"status {data['cold']['status']}")
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    if args.compare:
        before = json.loads(args.compare.read_text(encoding="utf-8"))
        print("\nscenario       cold before->after    warm before->after    same answer")
        for name, data in report.items():
            old = before.get(name)
            if not old or "error" in old or "error" in data:
                continue
            same = (old["cold"]["answer_tr"] == data["cold"]["answer_tr"]
                    and old["cold"]["status"] == data["cold"]["status"])
            print(f"{name:14} {old['cold']['wall_s']:7.2f} -> {data['cold']['wall_s']:7.2f}   "
                  f"{old['warm_median_s']:7.2f} -> {data['warm_median_s']:7.2f}   {same}")


if __name__ == "__main__":
    main()
