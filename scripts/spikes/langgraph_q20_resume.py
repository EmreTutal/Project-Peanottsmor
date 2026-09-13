"""Two-process LangGraph checkpoint/resume spike for the Q20 clarification path.

Run ``start`` and ``resume`` as separate OS processes against the same SQLite
file. The script deliberately keeps only identifiers and small typed metadata
in graph state. It performs no model call and writes no analysis artifact.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import Literal, TypedDict

from pydantic import BaseModel, ConfigDict, Field
from peanottsmor.orchestration.langgraph_adapter import configure_langgraph_runtime

# Checkpoint state contains only primitive JSON-compatible values. Strict mode
# prevents permissive module deserialization if the local database is replaced.
# The product bootstrap owns this invariant; the spike deliberately reuses it.
configure_langgraph_runtime()

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt


class ArtifactPointer(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    artifact_id: str
    version: int = Field(ge=1)


class PendingClarification(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    clarification_id: str
    reason_code: Literal["conflicting_entity"]
    question_tr: str
    choices: tuple[Literal["bist100", "xtumy"], ...]


class ClarificationAnswer(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    clarification_id: str
    selected_choice_id: Literal["bist100", "xtumy"]


class Q20StateModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    run_id: str
    session_id: str
    revision: int = Field(ge=0)
    phase: Literal["waiting_for_user", "completed"]
    active_artifact: ArtifactPointer | None = None
    pending_clarification: PendingClarification | None = None
    confirmed_entity: Literal["bist100", "xtumy"] | None = None


class Q20GraphState(TypedDict, total=False):
    run_id: str
    session_id: str
    revision: int
    phase: str
    active_artifact: dict[str, object] | None
    pending_clarification: dict[str, object] | None
    confirmed_entity: str | None


def _canonical(value: object) -> str:
    # Subprocess stdout is a machine protocol. ASCII escapes keep it stable on
    # Windows hosts whose console code page is not UTF-8.
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"))


def _emit(event: str, **payload: object) -> None:
    print(_canonical({"event": event, **payload}), flush=True)


def _await_clarification(state: Q20GraphState) -> Q20GraphState:
    parsed = Q20StateModel.model_validate(state)
    if parsed.pending_clarification is None:
        raise ValueError("pending clarification is required")

    # This event appears in both OS processes. It proves that the interrupting
    # node restarts from its beginning on resume. No side effect occurs here.
    _emit("clarification_node_entered", process_id=os.getpid(), revision=parsed.revision)
    raw_answer = interrupt(parsed.pending_clarification.model_dump(mode="json"))
    answer = ClarificationAnswer.model_validate(raw_answer)
    if answer.clarification_id != parsed.pending_clarification.clarification_id:
        raise ValueError("clarification id does not match the pending request")

    updated = parsed.model_copy(
        update={
            "revision": parsed.revision + 1,
            "phase": "completed",
            "pending_clarification": None,
            "confirmed_entity": answer.selected_choice_id,
        }
    )
    # Validate the node output ourselves; StateGraph's Pydantic validation is
    # not relied upon for every internal node update.
    return Q20StateModel.model_validate(updated).model_dump(mode="json")


def _build_graph(checkpointer: SqliteSaver):
    builder = StateGraph(Q20GraphState)
    builder.add_node("await_clarification", _await_clarification)
    builder.add_edge(START, "await_clarification")
    builder.add_edge("await_clarification", END)
    return builder.compile(checkpointer=checkpointer)


def _config(run_id: str) -> dict[str, dict[str, str]]:
    # A session may contain several independent runs. The checkpoint cursor is
    # therefore the run id; session_id stays inside the typed graph state.
    return {"configurable": {"thread_id": run_id}}


def _snapshot_payload(graph, config: dict[str, object]) -> dict[str, object]:
    snapshot = graph.get_state(config)
    state = Q20StateModel.model_validate(snapshot.values)
    return {
        "state": state.model_dump(mode="json"),
        "next": list(snapshot.next),
        "checkpoint_id": snapshot.config["configurable"].get("checkpoint_id"),
    }


def start(args: argparse.Namespace) -> int:
    args.database.parent.mkdir(parents=True, exist_ok=True)
    initial = Q20StateModel(
        run_id=args.run_id,
        session_id=args.session_id,
        revision=0,
        phase="waiting_for_user",
        active_artifact=ArtifactPointer(artifact_id="artifact_q01", version=2),
        pending_clarification=PendingClarification(
            clarification_id="clarify_q20_entity",
            reason_code="conflicting_entity",
            question_tr="BIST 100'ü mü, URL'deki XTUMY endeksini mi kullanalım?",
            choices=("bist100", "xtumy"),
        ),
    )
    with SqliteSaver.from_conn_string(str(args.database)) as saver:
        graph = _build_graph(saver)
        graph.invoke(initial.model_dump(mode="json"), config=_config(args.run_id))
        payload = _snapshot_payload(graph, _config(args.run_id))
    _emit("start_complete", process_id=os.getpid(), **payload)
    return 0 if payload["state"]["phase"] == "waiting_for_user" else 1


def resume(args: argparse.Namespace) -> int:
    if not args.database.is_file():
        raise FileNotFoundError(args.database)
    answer = ClarificationAnswer(
        clarification_id="clarify_q20_entity",
        selected_choice_id=args.choice,
    )
    with SqliteSaver.from_conn_string(str(args.database)) as saver:
        graph = _build_graph(saver)
        before = _snapshot_payload(graph, _config(args.run_id))
        graph.invoke(Command(resume=answer.model_dump(mode="json")), config=_config(args.run_id))
        payload = _snapshot_payload(graph, _config(args.run_id))
    terminal_noop = (
        before["state"]["phase"] == "completed"
        and before["checkpoint_id"] == payload["checkpoint_id"]
        and before["state"] == payload["state"]
    )
    event = "resume_noop_terminal" if terminal_noop else "resume_complete"
    _emit(event, process_id=os.getpid(), **payload)
    if terminal_noop:
        return 0
    state = payload["state"]
    return 0 if state["phase"] == "completed" and state["confirmed_entity"] == args.choice else 1


def inspect_state(args: argparse.Namespace) -> int:
    if not args.database.is_file():
        raise FileNotFoundError(args.database)
    with SqliteSaver.from_conn_string(str(args.database)) as saver:
        graph = _build_graph(saver)
        payload = _snapshot_payload(graph, _config(args.run_id))
    _emit("inspect_complete", process_id=os.getpid(), **payload)
    return 0


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("start", "resume", "inspect"))
    parser.add_argument("--database", type=Path, required=True)
    parser.add_argument("--run-id", default="run_q20_spike")
    parser.add_argument("--session-id", default="session_q20_spike")
    parser.add_argument("--choice", choices=("bist100", "xtumy"), default="bist100")
    return parser


def main() -> int:
    args = _parser().parse_args()
    if args.command == "start":
        return start(args)
    if args.command == "resume":
        return resume(args)
    return inspect_state(args)


if __name__ == "__main__":
    raise SystemExit(main())
