"""Run one reproducible offline agent acceptance slice and write its JSON record.

This is an evaluation harness, not a runtime route from a question to an
answer.  Its fixed planner is explicitly labelled ``offline_scripted``; it
exists to exercise the real plan -> tool -> observation -> answer loop when a
live MIA credential is unavailable.  A live model evaluation must be recorded
separately and must not overwrite ``live_status=not_run`` here.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any

from peanottsmor.agent.contracts import (
    AgentAction,
    AgentBudget,
    AnalysisPlan,
    AnswerAgentAction,
    DeliverableSpec,
    PlanAgentAction,
    PlannedStep,
    TOOL_ACTION_NAMES,
    ToolAgentAction,
)
from peanottsmor.agent.deliverables import compute_deliverable_statuses
from peanottsmor.agent.loop import AgentRunResult, run_agent
from peanottsmor.agent.runtime import ToolRuntime
from peanottsmor.catalog import load_catalog
from peanottsmor.evidence import ArtifactStore
from peanottsmor.web.fetch import SafeFetcher
from peanottsmor.web.search import UnavailableSearchBackend

ROOT = Path(__file__).resolve().parents[1]
SCENARIO_ID = "G01"
_NPL = "bddk.nonperforming_loans.month_end"
_TOTAL_CREDIT = "bddk.total_credit.month_end"


class OfflineSequencePlanner:
    """Return a fixed, auditable sequence for one offline acceptance run."""

    def __init__(self, actions: tuple[AgentAction, ...]) -> None:
        self._actions = list(actions)

    def plan(self, **_: object) -> AgentAction:
        if self._actions:
            return self._actions.pop(0)
        return AnswerAgentAction(thought_tr="Teslimler tamamlandı", goal_tr="Cevapla")


def _g01_plan() -> AnalysisPlan:
    return AnalysisPlan(
        question_summary_tr="Kredi ve tahsili gecikmiş alacak tablosunu getir",
        deliverables=(
            DeliverableSpec(id="ham_tablo", description_tr="Kredi tablosu", kind="table"),
        ),
        steps=(
            PlannedStep(
                id="s1",
                tool="lakehouse",
                purpose_tr="Kayıtlı iki seriyi getir",
                outputs_for=("ham_tablo",),
            ),
        ),
    )


def run_offline_g01(repo_root: Path) -> tuple[AgentRunResult, AnalysisPlan]:
    """Run G01 through the production lakehouse, artifact, and completion paths."""

    plan = _g01_plan()
    actions: tuple[AgentAction, ...] = (
        PlanAgentAction(thought_tr="Tablo teslimi için plan kuruyorum", goal_tr="Plan", plan=plan),
        ToolAgentAction(
            action="lakehouse",
            thought_tr="Kayıtlı iki seriyi getiriyorum",
            goal_tr="Ham tablo",
            planned_step_id="s1",
            outputs_for=("ham_tablo",),
            arguments={
                "series_ids": [_NPL, _TOTAL_CREDIT],
                "start_month": "2021-01",
                "end_month": "2021-06",
            },
        ),
        AnswerAgentAction(thought_tr="Tablo teslimi doğrulandı", goal_tr="Cevapla"),
    )
    with tempfile.TemporaryDirectory(prefix="peanottsmor-evaluate-") as directory:
        workspace = Path(directory)
        runtime = ToolRuntime(
            repo_root=repo_root,
            artifact_store=ArtifactStore(
                repo_root,
                artifact_root=workspace / "artifacts",
                temp_root=workspace / "tmp",
            ),
            catalog=load_catalog(repo_root),
            fetcher=SafeFetcher(enabled=False),
            search_backend=UnavailableSearchBackend(),
            ocr_engine=None,
            candidate_store=None,
        )
        result = run_agent(
            "kredi ve tahsili gecikmiş alacak tablosunu getir",
            planner=OfflineSequencePlanner(actions),
            runtime=runtime,
            budget=AgentBudget(),
        )
    return result, plan


def _git_commit(repo_root: Path) -> str | None:
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=repo_root, text=True, stderr=subprocess.DEVNULL
        ).strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def evaluation_record(
    result: AgentRunResult,
    *,
    plan: AnalysisPlan,
    duration_ms: float,
    repo_root: Path,
    model_id: str | None = None,
) -> dict[str, Any]:
    """Serialize the P05 fields from actual loop observations, not expectations."""

    deliverable_statuses = compute_deliverable_statuses(plan, list(result.transcript))
    tool_calls = [
        {
            "step_index": observation.step_index,
            "planned_step_id": observation.planned_step_id,
            "action": observation.action,
            "status": observation.status.value,
            "error_code": observation.error_code,
            "table_ref": observation.table_ref,
            "document_ref": observation.document_ref,
        }
        for observation in result.transcript
        if observation.action in TOOL_ACTION_NAMES
    ]
    revisions = [
        {
            "step_index": observation.step_index,
            "status": observation.status.value,
            "error_code": observation.error_code,
        }
        for observation in result.transcript
        if observation.action == "revise_plan"
    ]
    json_errors = [
        observation.error_code
        for observation in result.transcript
        if observation.error_code
        and (observation.error_code == "action_invalid" or observation.error_code.startswith("json_"))
    ]
    return {
        "format_version": 1,
        "scenario_id": SCENARIO_ID,
        "commit": _git_commit(repo_root),
        "test_mode": "offline_scripted",
        "live_status": "not_run",
        "model_id": model_id,
        "status": result.answer.status.value,
        "error_code": result.answer.error_code,
        "missing_deliverables": [
            deliverable_id
            for deliverable_id, status in deliverable_statuses.items()
            if status != "verified"
        ],
        "deliverable_statuses": deliverable_statuses,
        "actual_tool_calls": tool_calls,
        "plan_revisions": revisions,
        "json_errors": json_errors,
        "duration_ms": round(duration_ms, 3),
    }


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT / "runtime" / "evaluations" / "offline_g01.json",
        help="Evaluation JSON path (default: runtime/evaluations/offline_g01.json)",
    )
    parser.add_argument(
        "--model-id",
        default=None,
        help="Optional identifier to preserve when an external harness supplied it.",
    )
    return parser.parse_args()


def main() -> None:
    args = _parse_args()
    started = time.perf_counter()
    result, plan = run_offline_g01(ROOT)
    record = evaluation_record(
        result,
        plan=plan,
        duration_ms=(time.perf_counter() - started) * 1000.0,
        repo_root=ROOT,
        model_id=args.model_id,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(record, ensure_ascii=False))
    if result.answer.status.value != "ok":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
