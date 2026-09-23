# TICKET-PERF-001: Cut agent response time without changing any answer

## Status
Review

## Context
Four live runs (`runtime/evaluations/live/t03_G01..G04_v1.json`, `main@49e6bf8`) took 51 s,
158 s, 94 s and 197 s. The planner LLM calls are 54-91 % of that and are out of scope here
(P-D001). The rest is fixed per-process or per-call overhead that has nothing to do with the
analysis itself. Measured on this machine:

| Cost | Cold | Warm | Where |
|---|---|---|---|
| Spawn + import of an analytics worker (`compute`, `anomaly`, `change_detection`, `causality`, ...) | 8.4-9.7 s per call | n/a (paid on every call) | `agent/executor.py` `_analytics_outcome` |
| Whole catalog read again inside that worker by verification (`verification/series.py` `default_catalog`) | 4.5-15 s per call | 0.02 s | same worker, every call |
| `load_catalog` (63,053 series) | 8.1 s | 0.00 s | `catalog/loader.py` |
| Semantic index load | 1.2-1.8 s | 0.00 s | `agent/runtime.py` `_semantic_index` |
| First `discover_series` (tokenise + stem every series name, lexical postings) | 7-17 s live, 31 s profiled | 0.33 s | `catalog/search_index.py` `lexical_candidates` |

The analytics tool timeout is 30 s (`AgentBudget.max_tool_runtime_seconds`), and the spawn
overhead counts against it: G02's `compute` took 35.8 s.

## Objective
Remove the per-call worker start-up cost and move the one-off cache fills away from the first
question. The planner, the tools and the verification must receive the same inputs and give the
same outputs as before.

## Non-goals
- Changing prompt content or order (method 2, dropped by P-D001).
- Changing `max_tokens`, dropping narration, skipping a planner turn, parallel tool execution,
  or switching models. Each of these can change an answer.
- Making the worker long-lived or shared. Each worker still runs exactly one call.

## Approved decisions
- P-D001: implement method 1 (warm standby analytics worker) and method 3 (startup warm-up) only.
- P-D002: live calls allowed. Not needed, because neither method touches the LLM, so both are
  measured offline.
- P-D003: work lives on the new branch `can-agent-latency`, pushed to origin.
- P-D004: commit on the branch; merging into `can`/`main` needs a separate approval.

## Implementation contract
1. **Warm standby worker (`agent/executor.py`).**
   - Start the spawned worker ahead of time. It imports the tool stack, then blocks on its pipe
     for exactly one job `(runner, arguments, repo_root, active, run_id, session_id)`, runs it
     with the unchanged `_worker_exec`, and exits.
   - `_analytics_outcome` takes the standby if it is alive and the job can be sent to it.
     Otherwise it cold-spawns exactly as today. Either way it then starts the next standby.
   - The standby also reads the verifiers' catalog (`default_catalog`) up front and records a
     fingerprint (mtime and size) of the manifest and registry files. If the fingerprint has
     changed by the time a job arrives, it clears the cache before the job, so the job reads the
     files again exactly as a cold worker would.
   - The timeout clock, result handling, terminate/kill path and error codes stay unchanged.
     The pipe protocol from the worker back to the parent is the same `(ok, call)` tuple.
   - Kill switch: `PEANOTTSMOR_ANALYTICS_STANDBY=0` restores today's cold spawn on every call.
   - The standby is a daemon process, so it cannot outlive the parent. If the parent dies, the
     worker sees `EOFError` on its pipe and exits.
2. **Startup warm-up (`agent/runtime.py` + `ui/app.py`).**
   - `warm_up_tool_caches(settings)` runs `load_catalog`, `_semantic_index` (only when semantic
     search is enabled and a key exists; it reads a local file and makes no API call), one offline
     `discover_series` (`semantic=None`) to build the lexical postings, and starts the analytics
     standby.
   - The UI starts it once per process on a daemon thread. Failures are swallowed, because the
     warm-up is an optimisation and never a precondition.

## Deliverables
- `src/peanottsmor/agent/executor.py`, `src/peanottsmor/agent/runtime.py`,
  `src/peanottsmor/ui/app.py`
- Tests: `tests/agent/test_analytics_standby.py`, `tests/agent/test_tool_warm_up.py`

## Acceptance criteria
- The full offline suite passes (`python -m pytest -q -p no:cacheprovider`), with the same
  pass count as the merge baseline plus the new tests.
- A standby-served analytics call returns the same `ToolCall` payload as a cold-spawned one for
  the same input. The test compares the two.
- With a warm standby, a `compute` ratio call measured end to end through `execute_action` is at
  least 5x faster than a cold spawn in the same benchmark batch. Measured: 17.4-18.1 s → 3.0-3.4 s
  in the first batch, and 9.5 s → 0.98-1.02 s in a second batch with the OS file cache warm. The
  original "below 2 s" target was met only in the second batch.
- After `warm_up_tool_caches`, the first `discover_series` is below 1 s. Cold measured 7-31 s.
- With `PEANOTTSMOR_ANALYTICS_STANDBY=0`, no standby process is ever started.
- The timeout path still terminates the worker and reports `timeout`. The existing tests cover
  this.

## Risks and edge cases
- A standby started before an environment change sees stale env vars. Secrets are bridged into
  the environment at UI start, before the first standby, and jobs carry `repo_root` and
  `session_id` explicitly.
- A batched `compute` (several operations) dispatches back to back, so only its first
  operation gets a fully warm worker. The later ones get a worker that is still starting,
  which is never slower than a cold spawn.
- Two Streamlit sessions could race for the standby. A lock hands it to one of them, and the
  other cold-spawns.
- The warm-up can overlap the first question. `lexical_candidates` builds under its own lock,
  so the question waits for the build instead of repeating it. At worst `load_catalog` runs
  twice concurrently, which is harmless.

## Review instructions
```bash
python -m pytest tests/agent/test_analytics_standby.py tests/agent/test_tool_warm_up.py -q -p no:cacheprovider
python -m pytest -q -p no:cacheprovider
```

## Results (offline, this machine, 2026-09-23)
| Measurement | Before | After | Same output? |
|---|---|---|---|
| One `compute` ratio call, end to end (`execute_action`) | 9.5-18.1 s (5 runs) | 0.98-3.4 s (5 runs) | yes: status, summary, warnings, verified sentence and rows are equal (`test_a_standby_served_call_equals_a_cold_spawned_one`) |
| of which verification inside the worker | 4.4-4.5 s | 0.02 s | yes |
| First question: runtime build + first catalog search | 12.2-12.5 s | 0.19-0.21 s | yes: same verdict (`exact`) and same top candidate (`evds.housing_price_index`) |
| Warm-up cost, paid once at app start on a background thread | n/a | 11.7-12.0 s | n/a |

Commands: `scratchpad/bench.py` (analytics call) and `scratchpad/bench_warm.py` (first search).
These are local benchmark scripts and are not committed.

## Traceability
Baseline: `can@74f05f4`. Evidence: `runtime/evaluations/live/t03_G0*_v1.json` plus the offline
profiles in the Context table.

## Blockers / open questions
None.
