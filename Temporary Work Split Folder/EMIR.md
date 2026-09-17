# EMIR — Payload P2: Runtime

Before doing anything: read every file in this folder, especially `STATUS_AND_WORK_SPLIT.md`, then compare it with the current state of the repository and with what you have already done. Something listed here may already be solved, partly solved, or solved differently; say which before you start, and update this file as items close.

Owner profile: orchestration-runtime. Effort budget: about 11 points with the optional item, 8 without (Easy 1, Medium 3). Work in the order given. Feature work stops 18 Sept 18:00; freeze 19 Sept; submission 20 Sept 20:00.

## Problems to solve

### 1. The orchestrator cannot continue from a table the Lakehouse tool published (task T03, Medium)
- Problem: a table published by a tool is written with `metadata.json`, while the orchestrator's active-artifact loader expects `result.json` with a selected script. Loading a Lakehouse-published version as the active table fails with `missing_context`, so no follow-up question can run on it. Recorded in `docs/analysis/W3_Q09_ACTIVATION.md`, section 2.
- Solved when: a version published by the Lakehouse tool loads as the active artifact, a recipe or analytics tool can run on it as the next turn, its parent link and hashes are intact, and existing loading tests still pass.
- Where it lives: `src/peanottsmor/evidence/artifacts.py`, `src/peanottsmor/orchestration/execution.py`.

### 2. Nobody knows whether the model routes to the three analytics tools (task T07, Medium)
- Problem: change detection, anomaly and causality are registered scripts, but every test uses the fixture selector. Live MIA routing has been measured for the eight older recipes (110/110) and for refusals (33/33), never for these three. If the model does not pick them, the demo questions built by KADIR never reach them.
- Solved when: a probe run against the live endpoint, with 10 to 15 Turkish phrasings per tool including near misses, is recorded next to the existing probes in `docs/analysis/` with counts, unstable cases and latency, and any descriptor collision found is reported to KADIR with the failing phrasing. Fixture and live results stay separate, as in the existing probe records.
- Where it lives: `scripts/probe_mia_*`, `src/peanottsmor/llm/`, `docs/analysis/MIA_ROUTING_PROBE_V2.md`.
- Depends on: the MIA key and KADIR's new script ids being on `main` (routing must be measured against the real descriptor list).

### 3. Verification of the new questions on the deployed app (part of T07)
- Problem: Q09, Q04 and Q03 will first work on laptops. Nobody has confirmed they work on the deployed URL with the real model, real network and real secrets.
- Solved when: each of the three runs once end to end on the deployed URL with the live selector, the artifact and evidence files are read back and their hashes match, and the outcome is written into `docs/analysis/` in the format of `W3_Q09_ACTIVATION.md`.
- Depends on: CAN's deployment (P4) being reachable; KADIR's recipes.

### 4. Optional: Q10 has no securities-share table (task T09, Medium) — only if items 1 to 3 are done by noon on 18 Sept
- Problem: Q10 needs securities over total assets, then change detection and causality against the policy rate. The series exist; no step builds the ratio. Same gap as Q09.
- Solved when: the Q10 question publishes a verified ratio table and the two follow-up turns run change detection and causality on it with verifiers green.
- Where it lives: `src/peanottsmor/analytics/recipes/` and the registration files, following whatever pattern KADIR used for Q09.

### 5. The roadmap still promises a DuckDB layer that does not exist (task T18, Easy)
- Problem: `pyproject.toml`, `docs/YOL_HARITASI.md` (gate G2, task A03), `docs/VERI_DOSYA_YAPISI.md` and `docs/MIMARI_KARARLAR.md` describe a DuckDB query layer. No Python file imports it; tables are CSV. A judge reading the docs would look for something that is not there.
- Solved when: a written decision states DuckDB is out of scope for this submission and each of those documents is corrected to match the code.

### 6. The capability matrix and status documents are behind `main` (task T19, Easy) — last, on 19 Sept
- Problem: on the 16 Sept sheet, `docs/analysis/CAPABILITY_MATRIX.json` was dated at commit `af5aa5a`, before the analytics tool handlers and everything this week adds. `DAY2_CURRENT_STATUS.md`, the ticket index and the README quote counts from that state.
- **Status vs 16 Sept sheet (2026-09-17, `main@bd42930`):** the matrix `as_of` is now `2026-09-17T18:00:00+03:00` with Q18 supported (summary 8 supported, 2 guardrail, 11 blocked). T19 freeze alignment to the tagged commit still belongs on 19 Sept.
- Solved when: every question's status, the test count and the commit hash in those files match the frozen commit, and `tests/test_capability_matrix.py` passes.
- Depends on: everyone's work being merged; do this after the 19 Sept rehearsal.

## Not yours
- Generic operator continuation and multi-step plans in the LangGraph adapter are cut before the freeze; do not start them.

## Deadlines
- 17 Sept: item 1 merged; item 2 started as soon as KADIR's recipes are registered.
- 18 Sept 18:00: items 2 and 3 recorded; item 4 done or declared out.
- 19 Sept: items 5 and 6.
