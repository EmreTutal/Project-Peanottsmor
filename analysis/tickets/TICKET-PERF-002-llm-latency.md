# TICKET-PERF-002 — Agent latency on the model-call side

## Context
- Branch: `perf-llm-calls`, cut from `main` (bd10ee0) on 2026-09-23. The brief named
  `origin/can-agent-latency` and TICKET-PERF-001 as the base; neither exists on the remote at
  the time of writing, so this branch starts from main and is to be rebased onto Can's
  branch when it is pushed.
- Live model: MIA `kkbhackathon2026/Qwen3.8-27B`, `json_prompt` mode, `enable_thinking=False`,
  measured decode ~11 tokens/s (`config/settings.py`).
- Planner prompt per call on this branch (measured 2026-09-23): system prompt 14,291 B,
  `ACTIONS_TR` 27,878 B (compute alone 5,456 B), `output_schema` 8,383 B, persona 572 B.
  Under `json.dumps(sort_keys=True)` the top-level order is `actions, active_table, asistan,
  catalogue_policy, ... output_schema, ...`: the 27.9 KB action menu already leads, but the
  persona, catalogue policy and 8.4 KB schema sit behind the turn-specific keys.
- The endpoint returns `usage.prompt_tokens` / `completion_tokens` but
  `prompt_tokens_details` is `None` (2 probe calls, 2026-09-23): cached tokens are not
  reported, so prefix caching can only be inferred from time-to-first-token.
- The eval harness (`scripts/evaluate_agent_live.py`) never passed a narrator to
  `run_agent`, so its records did not contain the narration call the UI makes.

## Objective
Shorten end-to-end answer time on the model-call side without changing answer correctness,
proving each change with the live model on the same scenario set before and after.

## Non-goals
- Skipping the planner turn, running tools in parallel, changing the model, UI streaming.
- Anything under `agent/executor.py`, `agent/runtime.py`, `catalog/`, `lakehouse/`,
  `verification/`, `evidence/`, `tools/`, `web/`, `analytics/`, `ui/`.

## Decisions
- D1 (measurement first): every planner and narrator call records
  `LlmCallStats` (`llm/call_stats.py`); the eval records carry per-call stats, token totals,
  truncated-call counts, narration time and tool time separately.
- D2 (prompt order): `MIA_PLANNER_PROMPT_ORDER=sorted|stable`, default `sorted` until the
  micro A/B shows a gain. Content is parse-equal; only the top-level key sequence differs.
- D3 (per-turn cap): `MIA_AGENT_PLANNER_STEP_MAX_TOKENS` (0 = plan cap). Value to be derived
  from the recorded distribution: at least 2× the longest legitimate non-first-turn reply.
- D4 (truncation guard): a reply with `finish_reason="length"` is refused as
  `action_truncated` and never bracket-balanced into a shorter plan.
  Kill switch `MIA_PLANNER_TRUNCATION_GUARD=0`.
- D5 (narration): measure first; any option that changes answer text needs user approval.
- D6 (context diet): not started without user approval.

## Implementation
- `src/peanottsmor/llm/call_stats.py`: `LlmCallStats`, `stats_from_response`.
- `src/peanottsmor/agent/planner.py`: `last_call`/`call_log`, `_call(max_tokens, kind)`,
  `_max_tokens_for_turn`, `_render_context` (stable order), truncation guard.
- `src/peanottsmor/agent/narration.py`: `last_call` on the narrator.
- `src/peanottsmor/config/settings.py`: `agent_planner_step_max_tokens`,
  `agent_planner_prompt_order`, `agent_planner_truncation_guard` and their env parsing.
- `scripts/evaluate_agent_live.py`: `_MetricsPlanner.call_stats`, `_MetricsNarrator`,
  `--out-subdir`, `--label`, latency medians in the summary.
- `scripts/measure_llm_latency.py`: streaming TTFT benchmark, prefix-check protocol.
- Tests: `tests/agent/test_llm_latency_stats.py`.

## Acceptance
- Offline: full pytest green.
- Live: G01–G04, ≥2 runs each, medians of duration / planner ms / narration ms compared
  before and after every change; `final_status`, `json_valid_rate`, repairs and `answer_tr`
  equal or better.

## Results
### R1. Prefix cache and prompt order (2026-09-23, `scripts/measure_llm_latency.py --repeat 3`)
- Same 14,596-token first-turn prompt three times: TTFT 3,041 ms cold, then 1,249 / 1,218 ms.
  The endpoint reuses a seen prefix (about 2.5x faster prefill), even though it reports no
  `cached_tokens`.
- Second-turn prompt (15,184 tokens) after a first turn, three pairs per order:
  TTFT median sorted 1,623 ms vs stable 1,429 ms; per pair 1,623/1,668, 1,944/1,429,
  1,415/1,399 ms. The difference is inside the run-to-run spread.
- TTFT is 1.2 to 1.9 s of planner calls that take 10 to 40 s: prefill is not where the time
  goes; decoding at ~11 tokens/s is. Decision D2 stands at `sorted` (no change shipped); the
  `stable` order stays available behind `MIA_PLANNER_PROMPT_ORDER` for a larger sample.

### R2. Baseline, old behaviour pinned (2026-09-23 evening, `--out-subdir baseline_r1 --label baseline`,
`MIA_PLANNER_TRUNCATION_GUARD=0 MIA_PLANNER_PROMPT_ORDER=sorted MIA_AGENT_PLANNER_STEP_MAX_TOKENS=0`)

| Scenario | Status | Total | Planner calls | Planner time | Narration | Tools | Longest reply |
|---|---|---|---|---|---|---|---|
| G01 v1 | ok | 441.6 s | 6 | 436.9 s | 4.5 s | 0.1 s | 465 tokens |
| G02 v1 | ok | 237.7 s | 8 | 226.0 s | 5.8 s | 5.9 s | 567 tokens |
| G03 v1 | ok | 483.0 s | 7 | 463.2 s | 16.6 s | 3.2 s | 453 tokens |

- No truncated reply, no JSON error, no repair in 21 planner calls. Planner calls are 95-99 % of
  the total; tools are under 6 s per run. The endpoint averaged over 60 s per call tonight,
  far below the ~11 tokens/s it was sized for on 2026-09-20 (a 200-token reply took 40-70 s).
- Completion tokens by reply kind: answer 84-106, catalog 126-186, compute 156-178,
  lakehouse 175-220, sql 165, plan 453-567. No `revise_plan` occurred in these runs.
- Narration: 4.5 / 5.8 / 16.6 s per answer (one call each, 320-token cap). It is 1-3 % of the
  run today only because the planner is so slow; at the sized decode rate it would be 5-15 %.
- Derived step cap (D3): 2 x 567 = 1,134 -> 1,200 tokens for every turn after the first. Not
  enabled by default: the after-change validation (G01-G04 x2, medians) has not been run.
  Round two and G04 were stopped to finish on time.

### Open
- After-change validation with `MIA_AGENT_PLANNER_STEP_MAX_TOKENS=1200` and the guard on;
  then flip `DEFAULT_AGENT_PLANNER_STEP_MAX_TOKENS` to 1200 if status, json_valid_rate,
  repairs and answers hold.
- Narration options (skip when the verified text is one sentence; shorter timeout) change the
  answer text and need the user's approval; not started.
- Context diet (item 5) not started; needs the user's approval first.
- Rebase onto `can-agent-latency` when it is pushed.

## Risks
- LLM variance between runs; medians over ≥2 runs per scenario.
- A step cap set too low would truncate legitimate `revise_plan` replies; the guard turns
  that into a visible `action_truncated` turn, never a wrong action.
