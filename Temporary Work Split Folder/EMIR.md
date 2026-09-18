# EMIR — Payload P2: Runtime

Before doing anything: read every file in this folder, especially `STATUS_AND_WORK_SPLIT.md`, then compare it with the current state of the repository and with what you have already done. Something listed here may already be solved, partly solved, or solved differently; say which before you start, and update this file as items close.

Owner profile: orchestration-runtime. Effort budget: about 11 points with the optional item, 8 without (Easy 1, Medium 3). Work in the order given. Feature work stops 18 Sept 18:00; freeze 19 Sept; submission 20 Sept 20:00.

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

### 2. Nobody knows whether the model routes to the three analytics tools (task T07, Medium)
- **Status, 18 Sept evening: a 37-call single-pass re-measurement of the three analytics tools is prepared (`scripts/probe_mia_analytics_routing.py`, record skeleton `docs/analysis/MIA_ANALYTICS_ROUTING_PROBE.md`); still no key in Emir's environment.** Earlier note: the three analytics tools are measured; the three T01/T06 recipes are prepared and wait for the key.** KADIR measured the tools on 17 Sept (`e5e9a3a`, record `docs/analysis/MIA_ROUTING_PROBE_V3.md`: ANOM 10/10, CP 8/10, LAG 9/10, no change_point/anomaly confusion, refusals 40/40) and left `append_housing_price_index`, `analyze_credit_deposit_ratio` and `analyze_nonperforming_loan_ratio` to EMIR. Emir's 17 Sept fixture draft was dropped in favour of KADIR's committed one. Added on 18 Sept: 30 positive phrasings (`KFE01–10` on the Q02 table, `CDR01–10`, `NPL01–10` with explicit windows, all argument sets validated against the recipes' parameter models) and 3 negative cases (`N47` province KFE on the active table, `N48` weekly credit/deposit, `N49` KFE without a table (renumbered from N44–N46 on merge; Kadir's C+ commit took those ids)). `N02` and `N04` were reworded: they asked for exactly the two ratios T01 now computes, so as refusal targets they were stale; the V3/V4 refusal counts include them in their old form. `UNMEASURED_RECIPES` is empty in both test files. Still blocked on `MIA_API_KEY` (no `.env` on Emir's machine). Run when the key is in `.env`: `python scripts/probe_mia_structured_output.py --mode guided_json --output runtime/logs/mia_selector_probe_v9.json` and `python scripts/probe_mia_refusal_routing.py --output runtime/logs/mia_refusal_probe_v5.json`, then append a V4 section to the V3 record. Watch Q21 and KFE together: both continue the Q02 table with empty arguments, and V3 showed Q21 already falls as the registry grows.
- Problem: change detection, anomaly and causality are registered scripts, but every test uses the fixture selector. Live MIA routing has been measured for the eight older recipes (110/110) and for refusals (33/33), never for these three. If the model does not pick them, the demo questions built by KADIR never reach them.
- Solved when: a probe run against the live endpoint, with 10 to 15 Turkish phrasings per tool including near misses, is recorded next to the existing probes in `docs/analysis/` with counts, unstable cases and latency, and any descriptor collision found is reported to KADIR with the failing phrasing. Fixture and live results stay separate, as in the existing probe records.
- Where it lives: `scripts/probe_mia_*`, `src/peanottsmor/llm/`, `docs/analysis/MIA_ROUTING_PROBE_V2.md`.
- Depends on: the MIA key and KADIR's new script ids being on `main` (routing must be measured against the real descriptor list).

### 3. Verification of the new questions on the deployed app (part of T07)
- **Status, 18 Sept: rescoped.** T13-D005 dropped the public deployment; the target is local `streamlit run`. Can's T15 rehearsals (`docs/DEMO_SCRIPT.md`, commits `d66c54b`..`6546f29`) already ran Q03, Q09, Q21, Q18 and Q19 live on a laptop. What remains for Emir is the live-selector run of the three T01/T06 recipes through the CLI with hashes read back, which is the same key dependency as item 2.
- Problem: Q09, Q04 and Q03 will first work on laptops. Nobody has confirmed they work on the deployed URL with the real model, real network and real secrets.
- Solved when: each of the three runs once end to end on the deployed URL with the live selector, the artifact and evidence files are read back and their hashes match, and the outcome is written into `docs/analysis/` in the format of `W3_Q09_ACTIVATION.md`.
- Depends on: CAN's deployment (P4) being reachable; KADIR's recipes.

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

### 7. NEW 2026-09-18 ~16:50, task T23 — a mentor wants a new, not-yet-named data source usable "the same way" (Blocked, needs your decision with KADIR)
- **Emir's position, 18 Sept evening: option (b).** Register the series in the catalog, one recipe per mentor question, generic tools and chart already work on any column. The runtime change that makes (b) cheaper is in my module: let `column_semantics.resolve` answer for known derived columns so `auto` transforms stop refusing them (also the proper fix for the gap `0390859` patched around; see `scratchpad/review_0390859.md`). Waiting for KADIR to record their choice in the ticket.
- Status: **blocked on a decision only you (with KADIR) can make.** Full ticket, investigation and
  a recommendation are in `analysis/tickets/TICKET-T23-new-source-flexibility.md`. Not started.
- Problem: live mentor feedback (relayed by Can) says the Lakehouse must be flexible enough to
  process a source other than BDDK/EVDS "the same way" as today; source not named yet, scope for
  now is processing, not ingestion. This sits directly on top of your own "Not yours" line below —
  a full generic-capability reading of "the same way" IS the T02/T04 work already cut this week as
  too risky this close to freeze. A narrower reading (KADIR registers the new series and writes
  one new recipe once it's named; your generic analytics tools and CAN's generic UI chart already
  work on any column) does not reopen that cut.
- Solved when: you and KADIR record a choice in the ticket's "Blockers" section, and, once the
  source is named, the resulting scoped implementation lands.
- Where it lives: depends on the choice; likely nothing in your `orchestration/` code if (b) is
  chosen, since the generic analytics tools already work on any column today.
- Depends on: mentors naming the source; your + KADIR's decision.

### 8. NEW 18 Sept evening — derived ratio columns refused by the analytics tools' `auto` transform (started 18 Sept, Emir)
- **Status: done 18 Sept night (uncommitted).** Report `Reports/2026-09-18_derived-column-semantics.md`; tests `tests/test_derived_column_semantics.py`; all four continuations on the Q09 table verified through the real graph. Original note: measured on `0390859`: change_point on a ratio column works only through Can's post-selection override; `anomaly` on the same column and `change_point` on the ratio's delta column still return `arguments_invalid` (`scratchpad/review_0390859.md`, sections 2–3).
- Plan: `analytics/column_semantics.resolve` answers for a derived column whose lineage it knows, with a measure type derived from the operator that made it (ratio → analysed in level, delta → in level), so `_common.choose_transform` picks the transform for all three tools and the verifier sees the same decision. Then remove `_apply_known_transform_default` and the recipe import from `orchestration/execution.py`; keep Can's two lineage entries and his tests (they must still pass unchanged).
- Solved when: anomaly, change_point and lagged_association each accept both ratio columns and the delta column with `transform` left at `auto`, through the real graph, verifiers green; `execution.py` imports no recipe module; full suite green.
- Also started: fixture case `CP11` (the phrasing that misrouted in `ANALYTICS_LIVE_SMOKE.md` 1a) so the next probe run measures it. The descriptor change itself waits for KADIR (proposal in `MIA_ANALYTICS_ROUTING_PROBE.md`).

## Not yours
- Generic operator continuation and multi-step plans in the LangGraph adapter are cut before the freeze; do not start them. (Task T23 above sits right on top of this — read its ticket before assuming it reopens this line.)

## Deadlines
- 17 Sept: item 1 merged; item 2 started as soon as KADIR's recipes are registered.
- 18 Sept 18:00: items 2 and 3 recorded; item 4 done or declared out.
- 19 Sept: items 5 and 6.
