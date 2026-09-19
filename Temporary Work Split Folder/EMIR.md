# EMIR — Payload P2: Runtime

Before doing anything: read every file in this folder, especially `STATUS_AND_WORK_SPLIT.md`, then compare it with the current state of the repository and with what you have already done. Something listed here may already be solved, partly solved, or solved differently; say which before you start, and update this file as items close.

Owner profile: orchestration-runtime. Effort budget: about 11 points with the optional item, 8 without (Easy 1, Medium 3). Work in the order given. Feature work stops 18 Sept 18:00; freeze 19 Sept; submission 20 Sept 20:00. **Update 2026-09-19 (Can): hackathon deadline extended to 23 September — see `STATUS_AND_WORK_SPLIT.md`.**

## Problems to solve

### 1. The orchestrator cannot continue from a table the Lakehouse tool published (task T03, Medium)
- **Status: solved on 17 Sept; re-merged on 18 Sept over KADIR's version-branching change (`21e1183`), 10 tests still green.** `ArtifactStore.load` reads `metadata.json` records; the graph continues a Lakehouse v1 with change_point as v2 with parent and hashes intact; the model is told the producer is a tool. Tests: `tests/test_tool_table_continuation.py` (10). Report: `Reports/2026-09-17_tool-table-continuation.md`.
- Problem: a table published by a tool is written with `metadata.json`, while the orchestrator's active-artifact loader expects `result.json` with a selected script. Loading a Lakehouse-published version as the active table fails with `missing_context`, so no follow-up question can run on it. Recorded in `docs/analysis/W3_Q09_ACTIVATION.md`, section 2.
- Solved when: a version published by the Lakehouse tool loads as the active artifact, a recipe or analytics tool can run on it as the next turn, its parent link and hashes are intact, and existing loading tests still pass.
- Where it lives: `src/peanottsmor/evidence/artifacts.py`, `src/peanottsmor/orchestration/execution.py`.
- **Note 2026-09-18 (Can, unrelated to this item but same file):** `orchestration/execution.py`
  got a small, separate change today — `execute_recipe` now calls a new
  `_apply_known_transform_default` right after `params_model.model_validate(...)`, filling in
  `transform="none"` for two known ratio columns on `change_point` when left at the default. Fixed
  a live `arguments_invalid` bug in Q09's continuation; full writeup and Kadir's copy of this note
  in `KADIR.md` item 2. Flagging here since this is your file — please review alongside whatever
  T03 work you do here, commit `0390859`.
- **Update, same day, later (Can, same file again):** while checking T12's anomaly-marker chart
  for a UI bug, found the fix above was scoped too narrowly — `_apply_known_transform_default`
  only activated for `script_ref.script_id == "change_point"`, but `anomaly` resolves its "auto"
  transform through the exact same `analytics/recipes/_common.py::choose_transform` path and hit
  the identical wall on the same two ratio columns (live-reproduced: a natural-language anomaly
  question on the NPL ratio column failed `arguments_invalid` before reaching the recipe at all).
  Generalized the script_id gate to `{"change_point", "anomaly"}` (both share the single-`column`
  params shape this hint applies to); `lagged_association` uses the same resolver but has
  `cause_column`/`effect_column` instead of one `column` field, so it was deliberately left out
  rather than guessed at — noted in the function's own docstring as a follow-up, not fixed here.
  TDD'd (`tests/test_banking_ratio_recipes.py::
  test_execute_recipe_fills_in_none_transform_for_anomaly_on_a_ratio_column_too`), live-verified
  through the Streamlit UI. Full writeup in `docs/deployment_decisions.md` T12-D006.

### 1b. NEW 2026-09-19 (Can) — three security fixes in your files, from the `GUVENLIK_GUARDRAIL_PLANI.md` audit
- Kadir asked Can to look at the (until now untouched, unassigned) security/guardrail plan now
  that the deadline moved to 23 Sept. Audited every section against real code first (most of it
  already exists, just never cross-referenced — see the plan doc's own new status note at the top).
  Three real, narrow gaps were in **your files**, fixed today, TDD'd, full suite green (1327
  passed, 0 failed, same 41 pre-existing environmental `tmp_path` errors as before):
  1. `llm/selector.py::parse_selection` — `json.loads` silently kept the last value for a
     duplicate JSON key (plan §5.3 explicitly requires rejecting this). Now uses an
     `object_pairs_hook` that raises on any repeated key, at any nesting level.
  2. `llm/selector.py::MiaSelector._call` (tools mode) — `calls[0]` silently accepted the first
     tool call when the provider returned more than one, instead of rejecting (plan §5.4). Now
     raises `selection_invalid` for `len(calls) > 1`. Had to also stop `select()`'s outer
     `except Exception` from rewrapping this as `selector_unavailable` — it now lets a
     `SelectorError` raised inside `_call` pass through unchanged.
  3. `orchestration/langgraph_adapter.py` — three failure paths (`verifier_not_registered`,
     `claim_rendering_blocked`, `clarification_invalid`) set `answer_tr=str(exc)` directly,
     bypassing `refusal.py`'s central redaction mapper entirely (which is otherwise solid — used
     correctly two other places in this same file). Routed all three through
     `explain_refusal(error_code, str(exc))`, matching the existing pattern; since none of these
     codes are in `_DETAIL_CODES`, the raw detail is dropped and the curated sentence is used.
  Tests: `tests/test_mia_selector.py` (2 new), `tests/test_w3_pipeline.py` (extended one existing
  test with a redaction assertion). Full trail and the rest of the audit (what's done, what's
  genuinely still missing) in `docs/GUVENLIK_GUARDRAIL_PLANI.md`'s new top-of-file status note.
- **Same day, next item done: circuit breaker (plan §8.7), also touches your file.** New
  `llm/circuit_breaker.py` — single-process, sliding-window breaker (5 failures/60s → open, 30s
  cooldown, one half-open trial), wired into `MiaSelector.select()`. Only genuine provider/network
  failures count; a content rejection (bad JSON, multiple tool calls) resets it instead of opening
  it, since the provider clearly responded. `MiaSelector.__init__` gained an optional
  `circuit_breaker` keyword param, default-constructed if not passed — no change to any existing
  call site. 9 new tests (7 unit, 2 integration through `select()`), full suite 1336 passed/0
  failed, live CLI smoke confirmed the normal path is unaffected.
- **Same day, next item done: rate limiting + global concurrency cap (plan §8.6), touches your
  `langgraph_adapter.py` and `refusal.py`.** New `orchestration/concurrency.py` —
  `IdentityRateLimiter` (10 runs/60s per session) and `GlobalConcurrencyGuard` (4 concurrent,
  process-wide), matching the plan's own numbers. Wired into `answer_question`: checked right
  after the replay/Q20-clarification shortcuts (neither is new work, so neither is charged), the
  concurrency slot released via `finally` around the `graph.invoke(...)` block so it can't leak on
  any exception path. Both params are optional and default to a shared process-wide singleton —
  real usage shares state across calls (the point of a rate limit), tests can inject isolated
  instances. Added `"rate_limited"` to `refusal.py`'s `EXPLANATIONS` (was missing entirely).
  Two real bugs found and fixed while testing, both worth knowing about: (1) the shared default
  singletons leaked `_in_flight`/history state across the ~1400-test suite when run together —
  fixed with an autouse fixture in new `tests/conftest.py` that resets both before every test;
  (2) `scripts/run_narrow_eval.py` deliberately runs ~11 real questions through one shared
  `"eval_session"` identity per pass (so `produced` can chain continuations) — legitimate batch
  tooling, not abuse, but it tripped the new limiter every time. It now injects its own generous
  `IdentityRateLimiter(max_per_window=1000)` rather than loosening the interactive default for
  everyone. 13 new tests (`tests/test_orchestration_concurrency.py`, 9 unit + 4 integration
  through `answer_question`), live-verified via CLI and a real 2-turn Q01→Q02 browser session
  (no false positives). Full suite: 1426 passed, 0 failed.

### 2. Live MIA routing for the analytics tools and the new recipes (task T07, Medium)
- **Current status audit, 19 Sept:** the focused 37-call analytics-tool run is complete
  (`docs/analysis/MIA_ANALYTICS_ROUTING_PROBE.md`: 30/30 correct tool, 26/30 correct tool plus
  arguments, refusal 7/7). KADIR's dependency is also complete: the three T01/T06 script ids are
  on `main`, and Emir added 30 positive phrasings (`KFE01–10`, `CDR01–10`, `NPL01–10`) plus the
  negative cases. The broad v9/v5 artifacts currently in `runtime/logs` predate those fixture ids,
  so the dedicated live run of the three recipe families and its written V4 result still belongs
  to Emir. It is not a remaining Kadir handoff. The older status note below is retained as history.
- **Status, 18 Sept evening: a 37-call single-pass re-measurement of the three analytics tools is prepared (`scripts/probe_mia_analytics_routing.py`, record skeleton `docs/analysis/MIA_ANALYTICS_ROUTING_PROBE.md`); still no key in Emir's environment.** Earlier note: the three analytics tools are measured; the three T01/T06 recipes are prepared and wait for the key.** KADIR measured the tools on 17 Sept (`e5e9a3a`, record `docs/analysis/MIA_ROUTING_PROBE_V3.md`: ANOM 10/10, CP 8/10, LAG 9/10, no change_point/anomaly confusion, refusals 40/40) and left `append_housing_price_index`, `analyze_credit_deposit_ratio` and `analyze_nonperforming_loan_ratio` to EMIR. Emir's 17 Sept fixture draft was dropped in favour of KADIR's committed one. Added on 18 Sept: 30 positive phrasings (`KFE01–10` on the Q02 table, `CDR01–10`, `NPL01–10` with explicit windows, all argument sets validated against the recipes' parameter models) and 3 negative cases (`N47` province KFE on the active table, `N48` weekly credit/deposit, `N49` KFE without a table (renumbered from N44–N46 on merge; Kadir's C+ commit took those ids)). `N02` and `N04` were reworded: they asked for exactly the two ratios T01 now computes, so as refusal targets they were stale; the V3/V4 refusal counts include them in their old form. `UNMEASURED_RECIPES` is empty in both test files. Still blocked on `MIA_API_KEY` (no `.env` on Emir's machine). Run when the key is in `.env`: `python scripts/probe_mia_structured_output.py --mode guided_json --output runtime/logs/mia_selector_probe_v9.json` and `python scripts/probe_mia_refusal_routing.py --output runtime/logs/mia_refusal_probe_v5.json`, then append a V4 section to the V3 record. Watch Q21 and KFE together: both continue the Q02 table with empty arguments, and V3 showed Q21 already falls as the registry grows.
- Problem: change detection, anomaly and causality are registered scripts, but every test uses the fixture selector. Live MIA routing has been measured for the eight older recipes (110/110) and for refusals (33/33), never for these three. If the model does not pick them, the demo questions built by KADIR never reach them.
- Solved when: a probe run against the live endpoint, with 10 to 15 Turkish phrasings per tool including near misses, is recorded next to the existing probes in `docs/analysis/` with counts, unstable cases and latency, and any descriptor collision found is reported to KADIR with the failing phrasing. Fixture and live results stay separate, as in the existing probe records.
- Where it lives: `scripts/probe_mia_*`, `src/peanottsmor/llm/`, `docs/analysis/MIA_ROUTING_PROBE_V2.md`.
- Depends on: a MIA key for Emir's remaining recipe-family run. **KADIR's script-id dependency is done.**

### 3. Verification of the new questions on the deployed app (part of T07)
- **Current status audit, 19 Sept: KADIR and CAN dependencies done.** What remains for Emir is
  the dedicated live-selector run of the KFE/CDR/NPL recipe families and its recorded counts,
  the same remaining work as item 2.
- **Status, 18 Sept: rescoped.** T13-D005 dropped the public deployment; the target is local `streamlit run`. Can's T15 rehearsals (`docs/DEMO_SCRIPT.md`, commits `d66c54b`..`6546f29`) already ran Q03, Q09, Q21, Q18 and Q19 live on a laptop. What remains for Emir is the live-selector run of the three T01/T06 recipes through the CLI with hashes read back, which is the same key dependency as item 2.
- Problem: Q09, Q04 and Q03 will first work on laptops. Nobody has confirmed they work on the deployed URL with the real model, real network and real secrets.
- Solved when: each of the three runs once end to end on the deployed URL with the live selector, the artifact and evidence files are read back and their hashes match, and the outcome is written into `docs/analysis/` in the format of `W3_Q09_ACTIVATION.md`.
- Former dependencies: **CAN's local rehearsal path and KADIR's recipes are both satisfied.**

### 4. Optional: Q10 has no securities-share table (task T09, Medium) — only if items 1 to 3 are done by noon on 18 Sept
- **Status: declared out on 18 Sept.** Three reasons. Item 3 is not done and cannot be by noon (no deployed URL). The V3 routing record measured that registry growth alone dropped Q21 from 10/10 at 8 recipes to 2/10 at 12, and the registry is now at 18 selectable descriptors, so a nineteenth recipe two days before the freeze risks the demo turns that already exist. Q10 is not in `docs/DEMO_SCRIPT.md`. If it is wanted after the submission, the pattern is `analytics/recipes/banking_ratios.py` with `bddk.securities.month_end` over `bddk.total_assets.month_end` and `tcmb.policy_rate.one_week_repo` as the causality cause column; all three series are in the catalog.
- Problem: Q10 needs securities over total assets, then change detection and causality against the policy rate. The series exist; no step builds the ratio. Same gap as Q09.
- Solved when: the Q10 question publishes a verified ratio table and the two follow-up turns run change detection and causality on it with verifiers green.
- Where it lives: `src/peanottsmor/analytics/recipes/` and the registration files, following whatever pattern KADIR used for Q09.

### 5. The roadmap still promises a DuckDB layer that does not exist (task T18, Easy)
- **Status: solved on 17 Sept.** Decision written in `docs/MIMARI_KARARLAR.md` (dated paragraph under the A02 row); `duckdb` removed from `pyproject.toml`; roadmap A03 and gate G2, file layout, `data/README.md`, `runtime/README.md` and `src/README.md` corrected. Planning-history documents were left as they are and are named as such in the decision. The only remaining mention in code is a docstring in `contracts/run.py`, which is off limits for this work.
- Problem: `pyproject.toml`, `docs/YOL_HARITASI.md` (gate G2, task A03), `docs/VERI_DOSYA_YAPISI.md` and `docs/MIMARI_KARARLAR.md` describe a DuckDB query layer. No Python file imports it; tables are CSV. A judge reading the docs would look for something that is not there.
- Solved when: a written decision states DuckDB is out of scope for this submission and each of those documents is corrected to match the code.

### 6. The capability matrix and status documents are behind `main` (task T19, Easy) — last, on 19 Sept
- Problem: on the 16 Sept sheet, `docs/analysis/CAPABILITY_MATRIX.json` was dated at commit `af5aa5a`, before the analytics tool handlers and everything this week adds. `DAY2_CURRENT_STATUS.md`, the ticket index and the README quote counts from that state.
- **Status vs 16 Sept sheet (2026-09-17, `main@bd42930`):** the matrix `as_of` is now `2026-09-17T18:00:00+03:00` with Q18 supported (summary 8 supported, 2 guardrail, 11 blocked). T19 freeze alignment to the tagged commit still belongs on 19 Sept.
- Solved when: every question's status, the test count and the commit hash in those files match the frozen commit, and `tests/test_capability_matrix.py` passes.
- Depends on: everyone's work being merged; do this after the 19 Sept rehearsal.

### 7. NEW 2026-09-18 ~16:50, task T23 — a mentor wants a new, not-yet-named data source usable "the same way" (C+ done)
- **Decision history:** Emir's 18 Sept position was option (b): register the series, write one
  recipe per mentor question and reuse the generic tools/chart. After the demo date moved and
  correctness gained priority, Kadir selected C+: two bounded single-step recipes without an
  autonomous planner. Emir's derived-column semantics work remains the generic continuation layer
  used after onboarding.
- Status: **decision recorded and C+ implemented/verified on 2026-09-19.** Full contract and proof
  are in `analysis/tickets/TICKET-T23-new-source-flexibility.md`.
- Problem: live mentor feedback (relayed by Can) says the Lakehouse must be flexible enough to
  process a source other than BDDK/EVDS "the same way" as today; source not named yet. A full
  generic-capability reading still equals the T02/T04 work cut this week. C+ instead adds one
  bounded public-HTTPS onboarding boundary and reuses your generic analytics tools plus Can's
  chart; general ingestion and autonomous planning remain out.
- Implemented boundary: two single-step recipes; no autonomous planner. For the external recipe,
  the model may only propose semantics. `confirmed` is hidden from its schema and discarded if it
  sends it; Emir's orchestration sets it only from the user's confirmation answer. Continuation
  analytics keep source lineage and the UI uses the generic chart.
- Depends on: only the mentors naming the actual source for a source-specific rehearsal; this is
  no longer a code or design blocker.

### 8. NEW 18 Sept evening — derived ratio columns refused by the analytics tools' `auto` transform (done, Emir)
- **Status: merged, reviewed and closed on 19 Sept.** Report
  `Reports/2026-09-18_derived-column-semantics.md`; tests
  `tests/test_derived_column_semantics.py`; all four continuations on the Q09 table verified
  through the real graph. Kadir reviewed the replacement of Can's narrow override: the shared
  semantics implementation is accepted, the orchestrator special case is removed, and no Kadir
  action remains on this fix.
- Plan: `analytics/column_semantics.resolve` answers for a derived column whose lineage it knows, with a measure type derived from the operator that made it (ratio → analysed in level, delta → in level), so `_common.choose_transform` picks the transform for all three tools and the verifier sees the same decision. Then remove `_apply_known_transform_default` and the recipe import from `orchestration/execution.py`; keep Can's two lineage entries and his tests (they must still pass unchanged).
- Solved when: anomaly, change_point and lagged_association each accept both ratio columns and the delta column with `transform` left at `auto`, through the real graph, verifiers green; `execution.py` imports no recipe module; full suite green.
- Separate open item: fixture case `CP11` exists, but the proposed `change_point` descriptor
  wording and its live measurement still wait for KADIR. This is routing hardening and does not
  reopen the completed derived-column item.

## Handoff from Kadir, 19 Sept — independent verification line
Plan: `docs/GENEL_CEKIRDEK_FINANS_FAZ_PLANI.md` §2.2 (the builder passes the cheap, deterministic gates; this line produces the expensive, repeated, network-dependent release evidence). Work under review: commit `a1182eb` (T02 operator continuation, Faz 2a catalog append, Faz 0 descriptor fixes) and the medallion commit after it (EVDS TP.KTF12 Bronze → Silver → Gold, catalog binding, trace card). Record: `analysis/tickets/TICKET-T02-operator-continuation.md`.

1. **Combined live MIA probe on the current 22-recipe menu** (the last attempt was killed by the
   OS for low memory; close other apps first):
   `python scripts/probe_mia_structured_output.py --mode json_prompt --family OP --family OPR --family APP --family NPL --family CDR --family KFE --family Q21 --family Q02 --family Q01 --family INDEX --family SHARE --family CP --family ANOM --family LAG --family WF --family EXT --output runtime/logs/mia_selector_probe_faz0_v3.json`
   then `python scripts/probe_mia_refusal_routing.py --output runtime/logs/mia_refusal_probe_faz0_v3.json`.
   - Accept when: N47 and N35 refused 3/3; CP11 reaches `change_point`; OP, OPR, APP all correct;
     no family below run 2 in the ticket (selector 125/132, negative arm 49/52).
   - Faz 2 (bounded workflow, added after this handoff): the probes now build the menu with
     `registry.selectable()`, so `workflow_ratio_change_anomaly` is on it. Accept when WF01–WF08
     reach the workflow, N54/N55 are refused, and the NPL/CDR families do not lose cases to it.
   - Faz 3 (external series append, added after this handoff): EXT01–EXT04 must reach
     `append_external_series_to_active_table` with `alignment_policy=intersection` only when the
     question explicitly asks for a comparison; N56 (zero-fill) must be refused.
   - Write the counts into the ticket's "Live routing" section as run 3. A regression goes back to
     Kadir with the failing case ids; do not change descriptors on this line.

## Not yours
- Generic operator continuation and multi-step plans in the LangGraph adapter are cut before the freeze; do not start them. (Task T23 above sits right on top of this — read its ticket before assuming it reopens this line.)

## Deadlines
- 17 Sept: item 1 merged; item 2 started as soon as KADIR's recipes are registered.
- 18 Sept 18:00: items 2 and 3 recorded; item 4 done or declared out.
- 19 Sept: items 5 and 6.
