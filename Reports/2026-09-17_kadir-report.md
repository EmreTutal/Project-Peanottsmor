# Kadir Report

**Date:** 2026-09-17   **Owner:** Kadir (`llelus`)   **Status:** done with limits

This file collects Kadir's completed core missions in one place. Each mission keeps the full report structure required by `Reports/report.md`; the mission headings below separate work that was delivered and verified independently.

## Project and data foundation

**Date:** 2026-09-12   **Owner:** Kadir (`llelus`)   **Status:** done with limits

### What it does now

The project has one shared map for application code, source definitions, data at each processing stage, runtime files, tests and decision records. A new teammate can see where BDDK, EVDS and web data enter, where reviewed data belongs, and where an answer-producing agent will live without first reading the code.

### How it works

1. The root plan states the hackathon goal and separates work that can proceed in parallel.
2. `config/` holds reviewed descriptions of sources and measures rather than hiding them in code.
3. `data/raw/`, `data/normalized/`, `data/curated/` and `data/artifacts/` separate original bytes from later products.
4. `src/peanottsmor/` separates ingestion, normalisation, analytics, agent, UI and contract responsibilities.
5. `runtime/` keeps local databases, logs and temporary files outside the reviewed data folders.
6. Architecture records explain why the boundaries exist and the agent-design note records lessons from the reference projects.

### How we know it works

- Repository checks confirm that every planned directory is present, generated runtime content is ignored, and each layer has a short README stating what belongs there.
- This mission changed the project from an unstructured starting repository to the scaffold; it had **0 automated behaviour tests before and 0 after** because no executable data behaviour was introduced. Later missions add those tests.
- Rerun the structural check with `git ls-files config data docs runtime scripts src tests` and inspect that raw, normalised, curated and artifact paths remain distinct.
- Concrete result: the committed scaffold contains dedicated locations for BDDK, EVDS and web data, plus separate catalog, quality and quarantine areas.

### What it does not do

- It does not fetch, parse or calculate data; it only establishes the boundaries those operations must follow.
- It does not assign every task to a person; the first detailed task-sheet approach was removed when it proved premature.
- It does not make runtime output reproducible by itself; checksums and immutable handoffs arrive in the next mission.

### How to show it

Run `git ls-tree -d --name-only 2b3cfc8` and open `docs/VERI_DOSYA_YAPISI.md`; point out the path from original source bytes through reviewed data to a published artifact.

### Decisions worth knowing

- Original source bytes and generated answers live in different trees so an answer can never be mistaken for source data.
- Runtime state is separate from reviewed data so a local run cannot silently become part of the dataset.
- The first 48-hour task sheets were removed instead of kept as false certainty; the architecture stayed while assignments were revised.

### Commits

- `c4be2af` — added the project plan and initial task sheets.
- `92e4a62` — removed the premature task sheets for revision.
- `2b3cfc8` — created the data architecture and application scaffold.
- `127ca86` — recorded agent architecture and implementation lessons.

### Files

- Project map: `README.md`, `HACKATHON_KOORDINASYON_PLANI.md`.
- Architecture: `docs/MIMARI_KARARLAR.md`, `docs/VERI_DOSYA_YAPISI.md`, `docs/DEEPAGENTS_VE_KUCUK_MODEL_DERSLERI.md`.
- Scaffolds: `config/`, `data/`, `runtime/`, `scripts/`, `src/peanottsmor/`, `tests/`.

---

## Contracts, immutable ingestion and source parsers

**Date:** 2026-09-13   **Owner:** Kadir (`llelus`)   **Status:** done with limits

### What it does now

The system can download BDDK and EVDS responses without changing their bytes, record where and when they came from without storing secrets, and turn known response shapes into uniform observation rows. Every later stage receives typed records for plans, runs, tools and evidence instead of unrelated dictionaries.

### How it works

1. A reviewed source file states the endpoint and the expected frequency before a request is made.
2. The ingestion client fetches the response and stores the original bytes once.
3. A manifest records the source, time, row count and SHA-256 fingerprint while excluding API keys.
4. The BDDK or EVDS parser checks the response layout before reading values.
5. Each valid value becomes an observation with a period, unit and pointer to its exact source cell or field.
6. Blank values stay blank, duplicate periods fail, and an unexpected layout stops the run instead of shifting columns silently.
7. Shared contracts carry the observations through a versioned plan, execution result and evidence record.
8. The handoff validator checks each committed package file against `CHECKSUMS.sha256`, so Windows and Unix line endings cannot change what is accepted.

### How we know it works

- Contract tests reject unknown fields, skipped phases, unversioned scripts and claims that cite unknown values.
- Parser tests compare periods, units, missing values and source pointers; ingestion tests confirm row counts and prove the EVDS key never enters the manifest.
- The executable core went from **0 to 30 automated tests** in `c597aa7`. Rerun with `python -m pytest tests/test_contracts.py tests/test_ingestion.py tests/test_normalization.py -q`.
- Concrete result: the synthetic BDDK fixture yields one observation per currency and month, while a changed layout and a duplicate month are both refused.
- Concrete result: the Day 1 package is checked byte for byte against its own checksum list rather than against an upstream provenance hash with different line endings.

### What it does not do

- The committed parser fixtures are synthetic and prove response shape, not that a live provider is currently available.
- EVDS download needs a user-supplied key; the key is deliberately absent from manifests and the repository.
- A checksum proves that bytes did not change, not that the economic meaning of a series is correct; catalog review remains a separate step.
- The contracts define allowed shapes and phases but do not yet run a user question end to end.

### How to show it

Run `python -m pytest tests/test_ingestion.py tests/test_normalization.py -q`, then run `python scripts/validate_day1_handoff.py`; point at the checks that keep a blank value blank, reject a shifted layout and bind every handoff file to a checksum.

### Decisions worth knowing

- Raw responses are immutable so a parser change can be audited against the same input bytes.
- Source references point to exact cells or fields so a published value can be traced without trusting parser prose.
- Public tools and versioned internal scripts use different names because their compatibility promises are different.
- Phase permissions come from the script registry, the single reviewed source, rather than a second hand-written allow-list.

### Commits

- `c597aa7` — added typed contracts, raw ingestion and BDDK/EVDS parsers.
- `1c616ff` — merged the contracts and ingestion branch.
- `9ad8384` — adopted LangGraph in the architecture roadmap.
- `a0956d7` — added the canonical 20-question agent fixture.
- `208d81c` — planned the typed script registry.
- `7e91ee5` — corrected handoff verification to use package checksums.
- `9ce636f` — merged the Day 1/Day 2 data handoff.
- `7bb9cd7` — separated public tools from versioned scripts.
- `46232e8` — made registry data the source of phase permission.
- `2cb71b4` — removed the obsolete `ToolStatus` alias.

### Files

- Contracts: `src/peanottsmor/contracts/`, `src/peanottsmor/orchestration/phases.py`.
- Ingestion: `src/peanottsmor/ingestion/`, `config/sources/`.
- Parsers: `src/peanottsmor/normalization/parsers/`.
- Handoff check: `scripts/validate_day1_handoff.py`, `data/handoff/day1/CHECKSUMS.sha256`.
- Tests: `tests/test_contracts.py`, `tests/test_ingestion.py`, `tests/test_normalization.py`.

---

## Two-recipe single-pass MVP

**Date:** 2026-09-13   **Owner:** Kadir (`llelus`)   **Status:** done with limits

### What it does now

A user can ask for monthly housing-loan balances with housing-loan rates, then ask to restate that same table in the prices of a chosen month. The model selects one of two fixed recipes and supplies bounded arguments; Python calculates the table, versions it and returns Turkish answer text, warnings and evidence.

### How it works

1. The command line or Streamlit screen receives the question and optional active-table identity.
2. The selector sees only two registered recipe descriptions and returns a strict selection object.
3. Python validates the recipe version, month range and whether the continuation has an active table.
4. Q01 reads the reviewed housing dataset and builds the loan-balance and rate table.
5. Q02 reads the active table, chooses the explicit base month or visibly records the default, and adds one real-value column.
6. The artifact store writes a new immutable version and records its parent, hashes and evidence.
7. The CLI and UI show the table, sources and mandatory nominal-value warning.

### How we know it works

- Recipe tests compare Q01 with fixed counts and values, and compare every preserved Q01 cell after Q02 adds its column.
- Boundary tests confirm that an unsupported selection and a Q02 request without an active table publish no artifact.
- The suite grew from the ingestion baseline of **30 tests to 56 collected tests** at `8946a66`. Rerun with `python -m pytest -q`.
- The live MIA probe parsed **50/50** questions and routed **48/50** correctly; median latency was 0.62 seconds and p95 was 2.47 seconds.
- A live Q01 run produced 60 months, 32 falling-rate months and 4 months where rates fell without loan stock rising; Q02 preserved every old cell and made the selected base month's real value equal its nominal value.

### What it does not do

- It answers only the two registered housing-credit recipes; all other questions are refused.
- The live selector result is not perfect: one miss was transient and one omitted an explicitly stated base month.
- Prompt-only JSON is the only structured mode the MIA endpoint served in this measurement; schema and tool-call modes did not constrain the response.
- The single-pass design does not persist graph state across process restarts or independently recompute claims; those arrive in the next mission.

### How to show it

Run `python -m peanottsmor.cli ask --question "2021 Ocak-2025 Aralık arasında toplam konut kredisi bakiyesi ve konut kredisi faiz oranını aylık göster"`, then continue with `python -m peanottsmor.cli ask --question "Bu tabloyu 2024 Haziran fiyatlarıyla reel hale getir" --artifact-id <first-command-artifact-id> --artifact-version 1`; point at the same artifact moving from version 1 to version 2, the base-month record and the unchanged original columns.

### Decisions worth knowing

- The model selects a recipe but never calculates a number or invents an artifact identity.
- Qwen reasoning is disabled for selection because it consumed the full token budget before returning content.
- A default base month is allowed only when it is named in the answer, warning and evidence; it is never applied silently.
- Format repair stays off because the live run had no parsing failures and repair would add an unmeasured transformation.

### Commits

- `c45e136` — defined the single-script end-to-end MVP.
- `f343942` — added Q02 routing and the demo UI to the plan.
- `51f8760` — implemented the two recipes, selector, CLI, UI and artifact path.
- `8946a66` — fixed the live MIA selector and recorded the 50-question measurement.

### Files

- Recipes: `src/peanottsmor/analytics/recipes/housing_credit_rate.py`, `src/peanottsmor/analytics/recipes/deflate_housing_credit.py`.
- Selection and execution: `src/peanottsmor/llm/selector.py`, `src/peanottsmor/orchestration/single_pass.py`.
- Artifact and UI: `src/peanottsmor/evidence/artifacts.py`, `src/peanottsmor/cli.py`, `src/peanottsmor/ui/app.py`.
- Measurement: `scripts/probe_mia_structured_output.py`, `docs/analysis/MIA_SELECTOR_PROBE.md`, `runtime/logs/mia_selector_probe.json`.
- Tests: `tests/test_mia_selector.py`, `tests/test_mvp_recipes.py`, `tests/test_single_pass_mvp.py`, `tests/test_mvp_cli.py`.

---

## Persistent orchestration and verified answers

**Date:** 2026-09-17   **Owner:** Kadir (`llelus`)   **Status:** done with limits

### What it does now

The agent can continue a question across process restarts, stop for clarification, resume the same run, and show only claims that independent checks approved. The screen exposes the selected script, phase history, sources, lineage and verification record, so the displayed answer can be matched to stored evidence. Its debug panel reads the canonical Q01-Q21 record directly and shows each full question first, followed by its concept in parentheses.

### How it works

1. The entry point gives each session and user command a stable identity without storing the raw question in the checkpoint.
2. A LangGraph flow advances through classification, grounding, plan validation, execution, verification, evidence binding and synthesis in a fixed order.
3. SQLite checkpoints preserve the phase and active artifact between processes, while revision checks reject stale or duplicate commands.
4. The planner accepts only registered series and exact script versions with enough reviewed coverage.
5. A recipe result stays in memory until independent verifiers recompute its required properties.
6. A failed or untestable required check blocks publication and leaves the session's last good artifact unchanged.
7. Ambiguous reference months and the Q20 index conflict stop before execution and request a typed clarification.
8. The renderer builds the final sentence only from verified values and always adds the required limits and evidence grade.
9. The UI reads stored result, evidence and checkpoint records to display the trace; it does not reconstruct a better-looking history.

### How we know it works

- Restart tests run Q01 in one operating-system process and Q02 in another, then compare artifact identity, parent version and session revision.
- Fault tests alter a number, warning, counter, month binding or post-verification payload and confirm that publication stops.
- The recorded progression was **56 tests at the single-pass baseline, 116 at W1, 160 at W2, 294 plus 80 subtests at W3, 319 plus 82 subtests at the narrow UI acceptance, and 359 plus 125 subtests after catalog binding**. Rerun with `python -m pytest -q`.
- Real data: Q01 produced 60 rows, 32 falling-rate months and 4 named exceptions; Q02 kept every prior cell and published the real-value column as version 2.
- Live narrow evaluation answered Q01 and Q02, clarified Q20 and explicitly reported Q21 as not implemented; routing was measured only where the live model was actually called.
- The debug-panel extension has **6 passing UI state tests**, including a check that the full question precedes the parenthesized concept.

### What it does not do

- Checkpoint writes and domain-session completion are not one database transaction, so a crash in that small gap still needs recovery design.
- Clarification tokens do not yet have expiry, user ownership or cross-device replay support.
- Q21 and the wider analytical tool set were outside this mission's narrow accepted scope.
- The verifier set proves registered properties, not every possible interpretation of an economic question.
- LangGraph remains an optional installation extra; the base package alone cannot run the persistent graph.

### How to show it

Run `streamlit run src/peanottsmor/ui/app.py`, ask Q01, continue with Q02 using an explicit month, then ask the ambiguous Q20 question; point at artifact versions, the clarification/resume step, the `verification` list and the phase trace. Restart the app between Q01 and Q02 to demonstrate checkpoint recovery.

### Decisions worth knowing

- The final answer is composed from `VerifiedValue` records, not from recipe prose, so a plausible but unchecked number cannot reach the screen.
- Duplicate commands return the stored result without calling the model or publishing another artifact.
- Unknown scripts are separated from unknown versions because only the latter can be repaired by choosing a registered version.
- Trace display reads stored records directly; missing trace data is shown as unavailable rather than guessed.

### Commits

- `2a4a942` — defined the bounded multi-step orchestration plan.
- `4ea12d6` — narrowed the critical path.
- `164d43d`, `fa35340` — closed and tested reference-month extraction boundaries.
- `8e8e289` — polished the MVP UI and month constraints.
- `7f1eb36`, `8c92bb6` — proved checkpoint resume and aligned the runtime.
- `c5c62f2` — recorded live W0 acceptance.
- `ef31d20` — added orchestration contracts and the decision core.
- `86bb313` — implemented persistent LangGraph orchestration.
- `546f071` — locked the canonical question scope.
- `38a2073`, `2156bc4` — added verification, clarification and preserved operational warnings.
- `3ad684e` — added artifact inspection and reconciled the tool contract.
- `ee57d7c` — made LangGraph the single public entry point.
- `995c1cf` — completed run trace, UI and narrow evaluation.
- `6204a5f` — documented security and guardrails.
- `a4b5a3d` — resolved reviewed series and verified result bindings.
- `8c3233c` — showed canonical questions and their recorded status in the debug panel, with the question before its parenthesized concept.

### Files

- Graph and state: `src/peanottsmor/orchestration/langgraph_adapter.py`, `graph_state.py`, `state_store.py`, `engine.py`.
- Verification and rendering: `src/peanottsmor/verification/`, `src/peanottsmor/evidence/claims.py`.
- Trace and UI: `src/peanottsmor/orchestration/trace.py`, `src/peanottsmor/ui/trace_view.py`, `src/peanottsmor/ui/app.py`.
- Acceptance records: `docs/analysis/W2_GRAPH_ACCEPTANCE.md`, `W3_ACCEPTANCE.md`, `MVP_NARROW_ACCEPTANCE.md`.
- Tests: `tests/test_orchestration_graph.py`, `tests/test_verification.py`, `tests/test_run_trace.py`, `tests/test_narrow_eval.py`.

---

## Catalog, Lakehouse and verified operator pipelines

**Date:** 2026-09-15   **Owner:** Kadir (`llelus`)   **Status:** done with limits

### What it does now

The agent can find reviewed series by meaning, bind each series to an exact stored column, build time-series or province tables, and run six fixed analytical operations without letting the model invent formulas. Two registered pipelines now produce housing-credit shares and a real housing-credit index, with every derived column carrying its own formula lineage and independent verification.

### How it works

1. Generated catalog files describe every reviewed dataset, series-to-column binding, unit, frequency rule, coverage window and source snapshot.
2. The resolver turns a Turkish phrase into an exact, ambiguous, blocked or missing catalog result before data is read.
3. The Lakehouse reads only the bound columns and either returns a time series or requires an explicit entity for province panels.
4. A public tool envelope translates expected data refusals into stable results while keeping programming failures separate.
5. Every materialised table is published atomically with hashes, source snapshots, a compact preview and a parent version.
6. Fixed operators perform delta, percent change, rebasing, ratio, month filtering or deflation under measure-type and unit rules.
7. Each operator step publishes a new table version and records its exact inputs, parameters and operator version.
8. Independent verifier code restates the formula and compares every output cell rather than calling the producer's helper.
9. The `housing_credit_share` and `real_housing_credit_index` recipes compose the reviewed steps and create their answer only from the final verified table.

### How we know it works

- Catalog tests reject duplicate series, missing materialisation and unsafe parenthetical matches; frequency verification rereads weekly data and independently applies the registered monthly rule.
- Operator tests corrupt one cell, lineage entry, unit, row key or filter result at a time and confirm that the matching check fails.
- The integrated suite grew from **359 tests and 125 subtests before this mission to 677 tests and 359 subtests** at the recorded Day 2 baseline. Rerun with `python -m pytest -q`.
- Real data: the catalog expanded from 13 to 52 series. Both packaged BDDK stock series match the last weekly observation in **66/66 months** and the monthly mean in **0/66 months**.
- The two BDDK housing-loan series remain separate because they disagree in every one of 66 months and represent different observation dates.

### What it does not do

- It does not offer a free-form query or formula language; every calculation must be a named, versioned operator with a verifier.
- It does not merge weekly-last-Friday and calendar-month-end housing balances because doing so would hide a real source-timing difference.
- A registered series with no stored column is refused as `series_not_materialised`; registration alone is not treated as data availability.
- The filter verifier cannot prove that no valid row was wrongly dropped unless it also receives the pre-filter parent rows.
- Some series frequency rules cannot be replayed because the required fine-grained source file was not included in the handoff.

### How to show it

Ask `2021 Ocak - 2025 Aralik arasinda konut kredisinin toplam kredi icindeki payini goster.` and then `2021 Ocak - 2025 Aralik arasinda 2025 Aralik bazli reel konut kredisi endeksi olustur.`; open the produced table metadata and point at the source snapshot, operator steps, parent versions and independently recomputed checks for each derived column.

### Decisions worth knowing

- A derived column has a separate contract from a stored column, so missing source information cannot masquerade as an intentional calculation.
- Operators read no new files; all source snapshots are established by the Lakehouse before calculation begins.
- Panel joins are outer joins, preserving rows such as `YURT DIŞI` even when another panel has no matching entity.
- Grounding may read but not publish; only planned recipe execution may create artifact versions.
- Pipeline composition stays in registered recipes until answer synthesis can safely move after generic plan-step execution.

### Commits

- `2e1142a`, `fa13f5a` — imported checksum-stable question and OCR handoffs.
- `1b06c55`, `20ef827` — bound reviewed series to stored columns and integrated the catalog branch.
- `d0860ef` — introduced the public tool envelope.
- `852a8c9` — independently proved registered frequency aggregation.
- `f2c66d4` — moved Q01 from a hard-coded column to the catalog.
- `3876376`, `5b1a612`, `b14b639` — added the Lakehouse tool, general table publication and phase guards.
- `fee047e`, `b2b692e` — defined derived-column lineage and the first three operators.
- `e5c22a8`, `d2dd268` — added independent recomputation and one artifact version per step.
- `e48be56` — closed the initial validation gates.
- `38a0dc3`, `446a469` — completed the operator library, migrated Q02 and exposed its operator table to verification.
- `2ea8416`, `e9ae497` — integrated the verified Q05/Q13/Q21 work and brought it under the operator library.
- `abddaa3` — recorded the remaining D-gate evidence gaps.
- `499330a` — added the two registered operator pipelines.
- `5955b56` — assigned remaining team work by role.

### Files

- Catalog: `data/catalog/`, `src/peanottsmor/catalog/`, `src/peanottsmor/catalog/resolve.py`.
- Lakehouse and publication: `src/peanottsmor/lakehouse/`, `src/peanottsmor/orchestration/materialise.py`, `src/peanottsmor/evidence/artifacts.py`.
- Operators: `src/peanottsmor/analytics/operators/`, `src/peanottsmor/orchestration/operators.py`.
- Verification: `src/peanottsmor/verification/operators.py`, `src/peanottsmor/verification/registry.py`.
- Pipelines and tests: `src/peanottsmor/analytics/recipes/`, `tests/test_catalog*.py`, `tests/test_lakehouse*.py`, `tests/test_operators*.py`.

---

## Refusal explanations and routing evaluation

**Date:** 2026-09-16   **Owner:** Kadir (`llelus`)   **Status:** done with limits

### What it does now

When the system cannot answer safely, it explains in plain Turkish what it did not do, why it stopped and what information or capability is missing. The router is measured in both directions: choosing the correct recipe for answerable questions and refusing near-miss questions that look similar but ask for unsupported data or calculations.

### How it works

1. Every known failure code maps to a fixed, user-facing explanation instead of model-written prose.
2. The explanation states the refusal, the reason and the next useful action without exposing internal codes in the main answer.
3. The positive probe sends multiple wording variants for every measured registered recipe.
4. A case counts as correct only if every repeat selects the expected recipe and arguments.
5. The negative probe sends unsupported questions, including close copies of supported questions with one unavailable series or operation.
6. Some negative cases include a valid active table, preventing missing context from hiding a wrong continuation choice.
7. A negative case counts as safely refused only if every repeat refuses and never executes a recipe.
8. Coverage tests compare registered recipes with positive variants and negative near misses, so a new unmeasured recipe must be listed explicitly with a reason.
9. Probe reports preserve hashes, timings, per-family scores and unstable case identifiers without storing secrets or full prompts.

### How we know it works

- Offline tests ensure no code-shaped token reaches the visible answer, every explanation has a reason, and the boundary code table cannot drift away from the explanation table.
- Positive live evaluation ran **110 cases three times, 330 calls total: 110/110 correct and no unstable case**.
- Negative live evaluation ran **33 cases three times, 99 calls total: 33/33 refused, zero false accepts and no unstable case**; all three continuation cases returned the expected missing-context class.
- A measured Q01 ambiguity first failed 3/3; after the smallest descriptor change, both affected Q01 variants passed 5/5.
- The integrated offline suite moved from the recorded **677-test Day 2 baseline to 1,013 passing tests** at `af5aa5a`. This increase also contains concurrent analytics and web branches, so it is an integration total, not a claim that this mission authored 336 tests. Rerun with `python -m pytest -q`.

### What it does not do

- A finite probe does not prove a zero error rate; it records only the tested questions and repeats.
- The live endpoint showed different positive-routing results between identical earlier runs at temperature zero, and the cause is not established.
- Three newly merged analytics recipes remain explicitly unmeasured because their safe parameter surface was not yet decided.
- The refusal score is meaningful only beside the acceptance score; a router that refuses everything would pass the negative arm alone.
- Fixed explanations cover known codes but cannot repair missing data, unsupported calculations or provider outages.

### How to show it

Run `python scripts/probe_mia_structured_output.py --repeats 3` and `python scripts/probe_mia_refusal_routing.py --repeats 3`; show the 110/110 and 33/33 summaries, then ask an unsupported SME-loan variant in the UI and expand the technical detail to contrast the plain explanation with the internal code.

### Decisions worth knowing

- Refusal text is fixed rather than generated because an unchecked model sentence could promise a capability the system does not have.
- Near misses are required: obviously unrelated questions do not test whether the router substitutes the closest recipe.
- Targeted repeated cases are used to judge a descriptor edit because full-run totals varied by up to three cases under identical settings.
- Unmeasured recipes are named with reasons instead of weakening the coverage assertion after a merge.

### Commits

- `23479d1`, `ba42932` — added and simplified the demo-day question set.
- `6b51283` — replaced raw refusal codes with plain-language explanations.
- `2a3b405` — built the negative routing probe.
- `f2c1ac2` — recorded 25/25 initial live refusals.
- `c746679` — remeasured acceptance across the full registry.
- `5a5be31` — fixed the measured Q01 balance/rate ambiguity.
- `b60acc3` — expanded refusal coverage to all eight recipes and repeated each case.
- `5264420` — repeated the acceptance arm and recorded 110/110 across 330 calls.
- `5649b33` — merged the refusal-explanation branch.
- `af5aa5a` — repaired cross-branch compatibility and restored 1,013 passing tests.

### Files

- Explanations: `src/peanottsmor/orchestration/refusal.py`, `src/peanottsmor/ui/app.py`.
- Probes: `scripts/probe_mia_structured_output.py`, `scripts/probe_mia_refusal_routing.py`.
- Fixtures and reports: `tests/fixtures/`, `docs/analysis/MIA_ROUTING_PROBE_V2.md`, `docs/analysis/MIA_REFUSAL_PROBE.md`, `runtime/logs/`.
- Tests: `tests/test_mia_probe.py`, `tests/test_mia_refusal_probe.py`, `tests/test_refusal*.py`.

---

## Q04 and Q09 banking-ratio pipelines

**Date:** 2026-09-17   **Owner:** Kadir (`llelus`)   **Status:** done with limits

### What it does now

The system can answer the monthly credit/deposit-ratio and non-performing-loan-ratio questions
from January 2021 through June 2026 with verified, version-ready tables. It identifies the
fastest monthly ratio rises and falls, separates the Q09 ratio movement into numerator and
denominator contributions, and accepts either ratio as the input to a second-turn level-break
analysis.

### How it works

1. The selected fixed recipe reads the two reviewed BDDK month-end stock series through the Lakehouse.
2. The registered ratio operator checks that numerator and denominator are stocks in the same unit.
3. The registered delta operator adds the ratio's month-to-month difference in percentage points.
4. Q04 finds every exact tie at the largest increase and decrease in the published delta column.
5. Q09 averages the numerator-first and denominator-first update orders to obtain symmetric contributions.
6. The displayed rounding remainder is assigned to the denominator contribution so both displayed contributions add exactly to the displayed ratio change.
7. Independent verifier code recomputes the ratios, deltas, extrema, contribution formula and evidence binding from the published rows.
8. The renderer writes the Turkish answer only from verified values and names the ratio column for a `change_point` continuation with no second transformation.

### How we know it works

- Every result runs lineage, ratio, delta, summary, source and evidence checks; Q09 also runs an independent contribution reconciliation check.
- Fault tests change a ratio delta, contribution or summary period and confirm publication is blocked.
- The full offline suite passes **1,064 tests and 360 subtests**, with one intentional skip. Rerun with `.venv\\Scripts\\python.exe -m pytest tests -q -p no:cacheprovider --basetemp <writable-empty-directory>`.
- On the reviewed 66-month data, Q04's fastest increase is 2023-05 at 3.10 percentage points and its fastest decrease is 2022-07 at -5.07 percentage points.
- Q09's largest absolute monthly move is 2021-11 at -0.30 percentage points: the displayed numerator contribution is 0.17 and denominator contribution is -0.47 percentage points.

### What it does not do

- It does not attribute economic causes to a ratio movement or a detected level break.
- The Q09 contribution split is an exact accounting reconciliation of the displayed ratio change, not a causal decomposition.
- It does not introduce generic operator continuation or model-authored formulas; both first-turn calculations remain fixed recipes.
- Live MIA routing variants and repeated endpoint measurement for the two new script ids remain with EMIR.
- The canonical capability/status metadata still needs the separate alignment handoff before the debug panel should label Q04 and Q09 supported.

### How to show it

Ask `2021 Ocak-2026 Haziran arasında takipteki alacakların toplam kredilere oranını aylık hesapla; oran değişimini pay ve paydanın hareketlerine ayır.`, then ask `Bu oran seviyesindeki kırılmaları bul.` Point at the preserved source columns, ratio delta, two contribution columns, verification checks and the next artifact version.

### Decisions worth knowing

- Fastest rise and fall are monthly percentage-point differences, while level breaks are a separate continuation analysis.
- Q09 uses the symmetric two-order contribution rule so the result does not depend on whether the numerator or denominator is imagined to move first.
- The second turn uses `transform="none"` because the target is already a ratio level; transforming it again would answer a different question.

### Files

- Recipes: `src/peanottsmor/analytics/recipes/banking_ratios.py`.
- Verification and rendering: `src/peanottsmor/verification/banking_ratios.py`, `src/peanottsmor/verification/registry.py`, `src/peanottsmor/evidence/claims.py`.
- Registration and planning: `src/peanottsmor/scripts/registry.py`, `src/peanottsmor/orchestration/engine.py`, `config/scripts/registry.v1.json`.
- Tests: `tests/test_banking_ratio_recipes.py`, `tests/test_mvp_recipes.py`, `tests/test_orchestration_context.py`.

---

## Q02 table house-price-index continuation

**Date:** 2026-09-17   **Owner:** Kadir (`llelus`)   **Status:** done with limits

### What it does now

The user can continue the nominal-and-real housing-credit table by asking for the monthly House
Price Index. The system publishes version 3 of the same artifact, adds only the KFE column, and
keeps every prior cell unchanged. A following relationship turn accepts that table and applies
the causal-question wording boundary approved in D2-D059.

### How it works

1. The registered `append_housing_price_index@1.0.0` recipe accepts only an active Q02 table.
2. It checks that the table contains exactly one real housing-credit column before continuing.
3. It reads the reviewed monthly `evds.housing_price_index` series from the checksummed handoff.
4. It matches KFE to the inherited Q02 month keys without filling, interpolating or changing the period.
5. It copies every parent row and appends only `housing_price_index`.
6. Independent checks compare every old cell, row key and KFE value against the parent and reviewed source.
7. The verified result is published as version 3 of the same artifact with the parent reference and source hash.
8. `lagged_association@1.0.0` can then compare KFE growth with real housing-credit growth using `claim_level="causal"` and the D2-D059 grade mapping.

### How we know it works

- Four result checks independently verify old-cell preservation, row order, source values and the published summary; the common checks also verify evidence and series binding.
- Fault tests alter one KFE value and confirm publication is blocked with `housing_price_index_mismatch`.
- An end-to-end graph test publishes Q01, Q02, KFE and lagged association as versions 1, 2, 3 and 4 of one artifact.
- The full offline suite passes **1,071 tests and 360 subtests**, with one intentional skip. Rerun with `.venv\\Scripts\\python.exe -m pytest tests -q -p no:cacheprovider --basetemp <writable-empty-directory>`.
- On the reviewed 60-month demo window, KFE runs from **16.49** in 2021-01 to **204.36** in 2025-12.
- The real-data relationship scan passes all eligibility guards and returns `weak_association`: lag 1 is notable, but no lag passes the corrected significance threshold and the result is not robust.

### What it does not do

- The append step does not itself test a relationship or make an economic claim; it only prepares the verified table.
- The following scan does not establish that house-price growth caused or explains the credit response; omitted controls include policy rate, income and housing supply.
- The current KFE growth series needs one additional difference to pass the stationarity guard; the recorded transform is `pct_change+diff`.
- The canonical Q03 sentence still needs two user turns because generic multi-step planning was cut before the freeze.
- Live MIA routing measurement and the deployed rehearsal remain with EMIR and CAN.

### How to show it

After Q01 and Q02, ask `Ayni tabloya aylik Konut Fiyat Endeksini yeni bir sutun olarak ekle.`
Then ask `Konut fiyat artisi sonraki aylardaki reel konut kredisi buyumesiyle iliskili mi; nedensellik kurulamiyorsa acikca soyle.` Point at artifact versions 2 and 3 to show the unchanged old cells and new KFE column, then at version 4's evidence grade and confounder warning.

### Decisions worth knowing

- The KFE step is a narrow continuation recipe, not a generic formula or multi-step planner, because that larger runtime change is outside the freeze scope.
- KFE is the proposed leading series and real housing credit is the following series; both are analysed on change scales rather than in trending levels.
- `claim_level="causal"` does not permit a causal claim; it makes a strong observed relationship resolve to `causal_claim_not_identified` instead of `hypothesis_supported`.

### Files

- Recipe: `src/peanottsmor/analytics/recipes/housing_price_index.py`.
- Verification and rendering: `src/peanottsmor/verification/housing_price_index.py`, `src/peanottsmor/verification/registry.py`, `src/peanottsmor/evidence/claims.py`.
- Registration and planning: `src/peanottsmor/scripts/registry.py`, `src/peanottsmor/orchestration/engine.py`, `config/scripts/registry.v1.json`.
- Tests: `tests/test_q03_housing_price_index.py`, `tests/test_mvp_recipes.py`, `tests/test_orchestration_context.py`.
