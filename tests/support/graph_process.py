"""Run one orchestrator question in its own OS process.

A checkpoint that survives only within a single process proves nothing: the
claim W2 has to support is that a run recorded by one process can be read and
continued by another. So the restart tests drive this script twice, exactly as
the Q20 spike does, rather than calling into the graph twice in one interpreter.

The selector is a fixture, not a model: these tests are about the runtime, and a
live call would make them slow, paid and non-deterministic. A selector handed no
outcome raises when it is called, which is how the duplicate-command test proves
that a replay does no work.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path

from peanottsmor.contracts import (
    ActiveArtifactRef,
    ClarificationAnswer,
    ExecuteSelection,
    QuestionRequest,
    ScriptRef,
)
from peanottsmor.evidence import ArtifactStore
from peanottsmor.llm import SelectorOutcome
from peanottsmor.orchestration.langgraph_adapter import (
    answer_clarification,
    answer_question,
)
from peanottsmor.orchestration.state_store import OrchestratorStateStore
from peanottsmor.scripts.registry import build_registry


ROOT = Path(__file__).resolve().parents[2]


@dataclass
class FixtureSelector:
    """Returns a prepared decision, and complains if asked for one it lacks."""

    outcomes: list[SelectorOutcome] = field(default_factory=list)
    calls: int = 0

    def select(self, request, descriptors, active_metadata):
        self.calls += 1
        if not self.outcomes:
            raise AssertionError("selector was called when no work was expected")
        return self.outcomes.pop(0)


def _emit(event: str, **payload: object) -> None:
    print(
        json.dumps({"event": event, "process_id": os.getpid(), **payload}),
        flush=True,
    )


def _active(args: argparse.Namespace) -> ActiveArtifactRef | None:
    if args.artifact_id is None:
        return None
    return ActiveArtifactRef(
        artifact_id=args.artifact_id, version=args.artifact_version
    )


def run(args: argparse.Namespace) -> int:
    outcomes: list[SelectorOutcome] = []
    if args.script is not None:
        outcomes.append(
            SelectorOutcome(
                ExecuteSelection(
                    decision="execute",
                    script_ref=ScriptRef(script_id=args.script, version="1.0.0"),
                    arguments=json.loads(args.arguments),
                )
            )
        )
    selector = FixtureSelector(outcomes)
    store = ArtifactStore(
        ROOT, artifact_root=args.artifacts, temp_root=args.artifacts / "tmp"
    )
    answer = answer_question(
        QuestionRequest(question_tr=args.question, active_artifact=_active(args)),
        selector=selector,
        registry=build_registry(),
        artifact_store=store,
        repo_root=ROOT,
        run_id=args.run_id,
        session_id=args.session_id,
        command_id=args.command_id,
        expected_revision=args.expected_revision,
        database_path=args.database,
    )
    _emit(
        "run_complete",
        selector_calls=selector.calls,
        run_id=answer.run_id,
        status=answer.status.value,
        error_code=answer.error_code,
        session_revision=answer.session_revision,
        clarification=(answer.clarification.model_dump(mode="json") if answer.clarification else None),
        selected_script=(
            answer.selected_script.model_dump(mode="json")
            if answer.selected_script is not None
            else None
        ),
        artifacts=[
            {
                "kind": ref.kind,
                "artifact_id": ref.artifact_id,
                "version": ref.version,
            }
            for ref in answer.artifacts
        ],
    )
    return 0


def resume(args: argparse.Namespace) -> int:
    answer = answer_clarification(
        ClarificationAnswer(
            clarification_id=args.clarification_id,
            resume_token=args.resume_token,
            selected_choice_id=args.choice,
        ),
        run_id=args.run_id, session_id=args.session_id, command_id=args.command_id,
        repo_root=ROOT, database_path=args.database, expected_revision=args.expected_revision,
    )
    _emit("resume_complete", **answer.model_dump(mode="json"))
    return 0


def inspect(args: argparse.Namespace) -> int:
    from langgraph.checkpoint.sqlite import SqliteSaver

    session = OrchestratorStateStore(args.database).read_session(args.session_id)
    with SqliteSaver.from_conn_string(str(args.database)) as saver:
        tuples = list(saver.list({"configurable": {"thread_id": args.run_id}}))
    # `list` returns newest first; a trace reads better oldest first.
    values = [item.checkpoint["channel_values"] for item in reversed(tuples)]
    _emit(
        "inspect_complete",
        session=session.model_dump(mode="json"),
        checkpoint_count=len(values),
        phases=[value.get("phase") for value in values if value],
        final=values[-1] if values else None,
    )
    return 0


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("run", "resume", "inspect"))
    parser.add_argument("--database", type=Path, required=True)
    parser.add_argument("--artifacts", type=Path)
    parser.add_argument("--run-id")
    parser.add_argument("--session-id", required=True)
    parser.add_argument("--command-id")
    parser.add_argument("--question", default="")
    parser.add_argument("--script")
    parser.add_argument("--arguments", default="{}")
    parser.add_argument("--artifact-id")
    parser.add_argument("--artifact-version", type=int)
    parser.add_argument("--expected-revision", type=int)
    parser.add_argument("--clarification-id")
    parser.add_argument("--resume-token")
    parser.add_argument("--choice")
    return parser


def main() -> int:
    args = _parser().parse_args()
    return {"run": run, "resume": resume, "inspect": inspect}[args.mode](args)


if __name__ == "__main__":
    sys.exit(main())
