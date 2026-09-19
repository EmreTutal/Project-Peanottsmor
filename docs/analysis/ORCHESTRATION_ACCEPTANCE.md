# Orchestration acceptance — LangGraph adapter (14 September 2026)

Folds the Q20 checkpoint/resume spike (`LANGGRAPH_Q20_SPIKE.md`) and the W2
graph acceptance (`W2_GRAPH_ACCEPTANCE.md`). This is the product evidence that
`answer_question()` runs through the graph, and the design evidence that
LangGraph is the control plane only.

Pins: `langgraph==1.2.11`, `langgraph-checkpoint==4.2.0`,
`langgraph-checkpoint-sqlite==3.1.1`, `LANGGRAPH_STRICT_MSGPACK=true` forced
before import. Optional extra `orchestration`; the adapter imports LangGraph
inside the function, not at module load.

## Why LangGraph (Q20 spike)

Question: can `StateGraph + SqliteSaver` survive a process restart on Q20’s
`conflicting_entity` clarification with a small typed state and an active
artifact pointer?

Spike script: `scripts/spikes/langgraph_q20_resume.py` (start / resume /
inspect in three processes). No MIA call. Regression:
`tests/test_langgraph_q20_spike.py`.

| Check | Result |
|---|---|
| `interrupt()` emitted the clarification payload | pass |
| Checkpoint survived process exit | pass |
| New process resumed the same `thread_id` with `Command(resume=...)` | pass |
| `run_id`, `session_id`, active artifact, pending clarification kept | pass |
| After resume: `confirmed_entity=bist100`, `revision=1`, `next=[]` | pass |
| Third process read the same checkpoint | pass |
| Interrupt node re-ran from the top on resume | pass (no side effects before interrupt) |
| Second resume on a terminal state was a no-op | pass |
| Large table or raw transcript in the checkpoint | no |

`thread_id = run_id`. `session_id` is not the checkpoint cursor; it lives in
graph state. Session → pending run and active artifact stay in the project
domain store.

LangGraph owns: checkpoint at node boundaries, interrupt payload, resume in a
new process, conditional edges, checkpoint history. The project owns:
`command_id` idempotency, expected revision/CAS, exact
script/argument/input fingerprint, requirement/completion policy, domain audit
events and artifact hashes. A no-op second resume is not a domain audit; the
checkpointer does not replace `domain_commands`.

`StateGraph` used a small `TypedDict`. Pydantic is checked at every node
boundary by the adapter; LangGraph’s own validation is first-input only.

Decision: no custom checkpoint/replay store. W2 is the narrow adapter plus
`SqliteSaver` plus `sessions` / `domain_commands`.

## W2 product graph

Base commit `ef31d20` (W1). Result: **PASS — public `answer_question()` runs
Q01/Q02 through the graph.** Tests use a fixture selector; no model call.
This record does not replace the live number proof in `W0_W3_ACCEPTANCE.md`.

```text
START → select_recipe → validate_plan → execute_step → finish → END
                ↓              ↓              ↓
             INCONCLUSIVE (any node may stop the run)
```

`thread_id = run_id`. Each node validates input with `from_graph_state` and
output with `advance()` (`ALLOWED_TRANSITIONS`). Phase skips are refused.

Q01 in one process: 6 checkpoints, phase trace
`classify → method_grounding → plan_validation → recipe_execution → completed`,
artifact v1. `series_grounding`, `result_verification`, `evidence_binding` and
`synthesis` are in-node and do not write their own checkpoints.

Four guarantees, all in `tests/test_orchestration_graph.py` across a real
process boundary:

| Guarantee | Evidence |
|---|---|
| Process restart | Process A: Q01 → v1; process B: same SQLite, Q02 → same artifact v2, parent v1, revision 2 |
| Duplicate command | New process, no selector call, first result replayed, revision stays 1 |
| Revision conflict | `expected_revision=0` while the session is at 1: `revision_conflict`, no artifact, selector not called |
| Node re-entry | Re-`invoke` a completed thread: checkpoint count 6 → 6, no node runs |

Checkpoint holds `question_sha256`, not the question text. An unregistered
script name is `unsupported_question`; a registered name with an unregistered
version is `script_not_registered`. Both `invalid`, no publish. W2 test count
at the time: 160 passed; W1 had been 116.

Install: `pip install .` must import `peanottsmor.orchestration` without
LangGraph; `pip install .[ui,orchestration]` adds langgraph + streamlit.

## What W2 did not close

Interrupt/resume is the spike plus later W3 product code
(`tests/test_clarification_resume.py`). `expected_revision` reached the UI in
W3. `single_pass.py` was a W4 cleanup item.
