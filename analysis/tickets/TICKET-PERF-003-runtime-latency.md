# TICKET-PERF-003: Cut tool-side response time further without changing any output

## Status
Review (the full offline suite was still running at push time; see Results)

## Context
Follows TICKET-PERF-001. An offline, LLM-free benchmark (`tests/perf/bench_runtime.py`)
replays four scripted runs through the real `run_agent`. Baseline on `can-perf-runtime@ce9c89c`
(PERF-001 plus `main@205e27f`), without the app-start warm-up:

| Scenario | Cold | Warm (median) | Where the time goes |
|---|---|---|---|
| fetch (catalog search + lakehouse) | 9.45 s | 0.57 s | first catalog search 8.9 s (the warm-up covers this in the UI) |
| compute_sql | 14.1 s | 1.3 s or 11.9 s | compute 1.0 s when the standby was ready, 11.6 s when it was not |
| batch_anomaly (compute batch, anomaly, change_detection) | 30.7 s | 31.7 s | 8-12 s per analytics step: each step takes a standby that is still starting |
| visualize | 1.3 s | 0.3 s | nothing worth fixing |

Two findings drive this ticket:
- **The single-use standby never becomes ready between back-to-back analytics steps.** A worker
  takes about 10 s to start (imports plus the verifiers' catalog). Each step consumes the standby
  and starts the next one, which is still starting when the following step arrives. In a real
  run a 4-8 s planner turn sits between steps, which still leaves the worker half-cold. One
  standby worker holds about 620 MB of memory.
- The first analytics step also pays 4.4-6.6 s of cold verification in the parent process. The
  PERF-001 warm-up does not cover it.

## Objective
Every analytics step after the first one runs on an already-warm worker. The first analytics step
does not pay the parent's cold verification cost. UI reruns stop redoing expensive work whose
inputs have not changed. Planner inputs, tool outputs, verification decisions and answer text stay
identical.

## Non-goals
- The session-layer incremental index, a persistent catalog parse cache, and web/document tool
  profiling (PR-D002: not in this round).
- Anything on the model side (planner, narration, action schemas): that is TICKET-PERF-002's area.

## Approved decisions
- PR-D001: use a reusable analytics worker, on condition that it causes no workflow problem. If
  any check below fails, revert to the PERF-001 behaviour and report.
- PR-D002: in scope this round are (a) warming the parent's verification path and (b) UI rerun
  costs, each measured before it is fixed.

## Implementation contract
1. **Reusable worker (`agent/executor.py`).**
   - One idle warm worker runs jobs one after another over its pipe, using the same
     `(ok, call)` result protocol. After a successful result it goes back to the idle slot.
   - The worker is never reused after a timeout, a crash, a broken pipe or a missing result. It
     is terminated exactly as today and a fresh one is started.
   - A worker that is busy (for example a second Streamlit session) is never waited for. The
     second job gets its own worker, exactly as a cold spawn would give it.
   - Before every job the worker re-checks the catalog fingerprint. If the files changed, it
     clears the catalog cache first. Each job re-enters its own session scope and leaves it.
   - The worker is recycled after `_MAX_JOBS_PER_WORKER` jobs.
   - Kill switches: `PEANOTTSMOR_ANALYTICS_REUSE=0` restores PERF-001's single-use standby, and
     `PEANOTTSMOR_ANALYTICS_STANDBY=0` restores the original cold spawn.
2. **Parent verification warm-up (`agent/runtime.py`).** `warm_up_tool_caches` also loads what
   the parent's first analytics verification loads, but only once that cost is profiled and
   known.
3. **UI reruns (`ui/app.py`).** Profile a rerun with history first, then cache only the measured
   hot spots. Cache keys must include every input: the file hash or path plus mtime, and the
   catalog revision.

## "No workflow problem" checklist (PR-D001 acceptance)
- [ ] The outputs of a sequence of analytics steps are identical with reuse on and with a cold
      spawn per step: status, error code, summary, warnings, verified sentence and rows.
- [x] A timeout terminates the reused worker, and the next step still succeeds on a new worker.
- [x] A tool that raises gives the same error outcome as before, and the worker stays usable.
- [x] A busy worker is not waited for: a concurrent job gets its own worker.
- [x] When the catalog files change between two jobs, the second job reads them again.
- [x] The worker is recycled after `_MAX_JOBS_PER_WORKER` jobs.
- [x] Both kill switches work.
- [ ] The full offline suite passes, and the benchmark scenarios' answers are unchanged.

## Deliverables
- `agent/executor.py`, `agent/runtime.py`, `ui/app.py` and their tests.
- `tests/perf/bench_runtime.py`: the opt-in benchmark, not collected by pytest.

## Results (offline, `tests/perf/bench_runtime.py`, 2026-09-23)
| Scenario | Before (cold / warm) | After, reusable worker (cold / warm) | After + app-start warm-up (first question) | Same answer |
|---|---|---|---|---|
| fetch | 9.45 / 0.57 s | 9.85 / 0.60 s | 1.07 s | yes |
| compute_sql | 14.07 / 6.59 s | 11.41 / 0.46 s | 0.76 s | yes |
| batch_anomaly | 30.66 / 31.71 s | 12.31 / 1.05 s | 2.09 s | yes |
| visualize | 1.32 / 0.29 s | 1.13 / 0.27 s | 0.60 s | yes |

- **Reusable worker (PR-D001):** every item in the checklist has a test in
  `tests/agent/test_analytics_standby.py` (16/16 passing with the timeout and warm-up tests). This
  includes equality of a four-step analytics sequence (ratio, delta, anomaly, change_detection)
  against a cold spawn per step.
- **Parent verification (PR-D002a):** there was no parent-side cost. The 4.4-6.6 s reported as
  `verified_ms` was verification inside a worker that had not read the catalog yet. The worker
  now reads it before its first job, and `verified_ms` is 0.02-0.09 s. No code change was needed.
- **UI reruns (PR-D002b):** our code's share of a rerun with a 4-turn history was 0.16-0.26 s, of
  which 0.22 s was the 63k-series label index. The index was rebuilt on every rerun because the
  script's `lru_cache` resets. `catalog.labels.catalog_label_index` now caches it per catalog
  revision, and a rerun costs 0.03-0.04 s. The dashboard HTML (0.012 s) was not worth caching.
  Streamlit's own serialisation to the browser was not measured.
- Checklist status: all items are covered by passing tests. The full offline suite had not
  finished at push time, so merging into `can`/`main` waits for its result.

## Risks and edge cases
- Module-level state inside the worker persists across jobs. The analytics tools are
  deterministic functions of their arguments, and lakehouse and sql already run this way in the
  parent process. The equality test over a mixed sequence is the guard.
- Memory stays at about 620 MB for one idle worker. Growth over time is bounded by the recycle
  limit.

## Review instructions
```bash
python -m pytest tests/agent/test_analytics_standby.py tests/agent/test_tool_warm_up.py -q -p no:cacheprovider
python tests/perf/bench_runtime.py --out after.json --compare before.json
python -m pytest -q -p no:cacheprovider
```

## Blockers / open questions
None.
