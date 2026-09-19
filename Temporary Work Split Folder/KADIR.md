# KADIR — Payload P1: Recipes

Before doing anything: read every file in this folder, especially `STATUS_AND_WORK_SPLIT.md`, then compare it with the current state of the repository and with what you have already done. Something listed here may already be solved, partly solved, or solved differently; say which before you start, and update this file as items close.

Owner profile: lakehouse-operators + analytics. Effort budget: about 10 points (Easy 1, Medium 3). Work in the order given. Feature work stops 18 Sept 18:00; freeze 19 Sept; submission 20 Sept 20:00. **Update 2026-09-19 (Can): hackathon deadline extended to 23 September — see `STATUS_AND_WORK_SPLIT.md`.**

## 🚨 Urgent, found and fixed 2026-09-19 (Can) — your medallion commit broke Q01 on `main` for every Windows checkout
- Your `feat(medallion): EVDS TP.KTF12 Bronze -> Silver -> Gold slice, catalog binding and trace
  card` (`6b95e14`) rebound `evds.housing_loan_rate` in `data/catalog/series_bindings.csv` from
  `day1.p0_monthly` to the new `gold.evds_housing_loan_rate` dataset. That part is fine — the
  problem is the new file it points at,
  `data/curated/evds/housing_loan_rate_monthly/20260915T130224Z_1d809b37/observations.csv`, was
  never added to `.gitattributes`. On a fresh clone/pull with the default
  `core.autocrlf=true` (any Windows machine that hasn't hand-configured git), checkout silently
  converts its LF line endings to CRLF. That changes the file's bytes, which no longer match its
  own `CHECKSUMS.sha256` — the lakehouse loader refuses it with `paket checksum'i tutmuyor`, and
  since `evds.housing_loan_rate` feeds `analyze_housing_credit_rate` (Q01 itself, and everything
  built on it), this broke **222 tests** on a clean pull of `main` right now, not something I
  introduced — confirmed via `git diff` against the exact commit you pushed, before any merge on
  my side touched it.
- **Root cause, not a data or logic bug:** your data and checksums are correct; only the
  git-attributes protection was missing. `data/handoff/**`, `data/catalog/**` and a few others
  already carry `-text` for exactly this reason (see `.gitattributes`'s existing comments) — the
  new medallion directories (`data/raw/evds/`, `data/normalized/evds/`, `data/curated/evds/`,
  `data/manifests/ingestion/`) just weren't added to that list yet.
- **Fixed:** added the same `-text whitespace=-blank-at-eol` rule for those four new paths in
  `.gitattributes`, then restored the actual correct (LF) bytes for the 10 files that had already
  been corrupted in my local checkout (`git cat-file -p <commit>:<path>` from your original
  commit, re-staged). Verified: checksum matches again, `build_series_table` succeeds, full suite
  back to 1391 passed / 0 failed (was 222 failed). This will also protect every other teammate's
  next `git pull` on Windows from hitting the same thing.
- **Nothing about your medallion logic itself was touched or reviewed here** — this is purely a
  git line-ending/attributes gap, not a comment on the Bronze/Silver/Gold pipeline's correctness.

## Problems to solve

### 1. Q03 has no agreed scope (task T05, Easy) — do this first, today
- Status: **done on 17 Sept 2026.** D2-D059 locks `claim_level="causal"` and the verified
  `not_testable` / `inconclusive` / `weak_association` / `causal_claim_not_identified` mapping.
  The user approved it under decision authority delegated by Can. Item 3 is unblocked.
- Problem: Q03 ("add the house price index, test whether price growth explains why credit did not respond to lower rates, say if untestable") is blocked on the full Day 2 scientific plan (D2-002), which nobody has started and which will not exist before the freeze. There is no written decision on what the demo version of Q03 is allowed to claim.
- Solved when: a design decision is written in `docs/analysis/DAY2_DESIGN_DECISIONS.md` and referenced from `analysis/tickets/TICKET-D2-013-analytical-operator-wave.md`, stating what Q03 computes for the demo, what grade ceiling it may report, and what it explicitly does not claim. Can must sign off, since the design lock is theirs.
- Hands off to: item 3 below cannot start until this is written.
- **Status as of 2026-09-17:** T17 mentor questions 2 (causality expectation) and 4 (whether a calibrated `inconclusive` counts as success) are still formally open in `docs/YOL_HARITASI.md`. The product already caps causality at association/Granger and does not claim a causal effect.

### 2. Q09 and Q04 cannot be answered because no step can build their ratio (task T01, Medium)
- **Note from Emir, 18 Sept evening:** review of `0390859` is in `scratchpad/review_0390859.md` on Emir's machine (sent separately). Short form: the change_point turn works; anomaly and the delta column on the same table still refuse. Emir is replacing the post-selection override with a `column_semantics` change (EMIR.md item 8); your two lineage entries and both tests stay. No action needed from you on the ratio recipes.
- Status: **Kadir's scope done; handoff completed on 19 Sept 2026.** Registered
  `analyze_nonperforming_loan_ratio@1.0.0` and `analyze_credit_deposit_ratio@1.0.0` publish
  verified 66-month tables. Q04 includes the ratio change and fastest rise/fall; Q09 includes an
  exact displayed pay/payda contribution reconciliation. Both ratio columns accept a second-turn
  `change_point` call, and the same derived columns now work generically with `change_point`,
  `anomaly` and `lagged_association`. The script ids are on `main`; EMIR consumed them into the
  KFE/CDR/NPL fixture set. The remaining live run of those recipe fixtures belongs to EMIR, not
  to Kadir.
- Problem: Q09 needs non-performing loans divided by total credit, Q04 needs total credit divided by total deposits, both from the catalog series that already exist. The Lakehouse tool builds the two-column table, but nothing in the runtime can compute the ratio column on it: operators only run inside fixed pipeline recipes and no pipeline exists for these series. Change detection then has no column to run on. Details and hashes of the failed attempt are in `docs/analysis/W3_Q09_ACTIVATION.md`.
- Solved when: a user can type the Q09 question and the Q04 question and get a verified ratio table published as a versioned artifact with sources, so that a second turn asking where the level changed runs change detection on the ratio column and returns a verified answer. Both must pass the full test suite and the registry test that pins script ids.
- Where it lives: `src/peanottsmor/analytics/recipes/`, `src/peanottsmor/verification/`, `src/peanottsmor/scripts/registry.py`, `src/peanottsmor/orchestration/engine.py`, `config/scripts/registry.v1.json`.
- Hands off to: EMIR (P2) needs the new script ids registered on `main` before measuring live routing. Tell EMIR the moment they land.
- **Status update 2026-09-18 (Can, live local rehearsal for T15):** the ratio+decomposition half
  works live — asked Q09's exact question text against `main@c9c09ce` with a real `MIA_API_KEY`,
  `analyze_nonperforming_loan_ratio@1.0.0` ran, 7/7 verified (NPL ratio 4.2663%→2.8958% over 66
  months, largest move 2021-11, pay/payda contribution split correct). **But the second-turn
  `change_point` call this item's status line describes (`transform="none"`) could not be
  triggered via a natural-language follow-up question** — tried twice, once vague ("bu oran
  kolonunda en belirgin seviye kırılmalarını bul") and once with the date range repeated
  explicitly, both refused with limitation code `arguments_invalid` ("Sorudan çıkardığım
  parametreler seçilen tarifin kabul ettiği aralığa uymuyor").
- **Root cause found 2026-09-18 (Can, source read, not yet fixed):** confirmed genuine gap, not a
  phrasing problem. `analyze_nonperforming_loan_ratio`/`analyze_credit_deposit_ratio`'s output
  columns (`NPL_RATIO_COLUMN`, `CREDIT_DEPOSIT_RATIO_COLUMN`, `analytics/recipes/banking_ratios.py:
  56,58`) are **not present in the series registry map** (`column_semantics.py:36-66`), so
  `resolve()` returns `None` for them (`column_semantics.py:153-173`). `ChangePointParams.transform`
  defaults to `"auto"` (`analytics/change_point.py:65-71`); with `transform="auto"` and an
  unresolvable column, `detect_change_points` raises `arguments_invalid` and demands the transform
  be stated explicitly as `"none"` (`change_point.py:214-220`). The natural-language continuation
  path builds `selection.arguments` via `MiaSelector` from only the question text plus
  `active_metadata` (`producer`, `version`, `columns`, `start_month`, `end_month` —
  `orchestration/execution.py:62-73`) — **no registry/stock-flow info is ever exposed to MIA**, so
  nothing tells it these two columns are unregistered and need `transform="none"`. Confirmed no
  test covers this: the only passing `change_point`-on-ratio-column test calls the recipe function
  directly with `transform="none"` already fixed (`tests/test_banking_ratio_recipes.py:179-203`),
  bypassing MIA entirely; the MIA-routing probe test only exercises `change_point` on a registered,
  auto-transformable column (`tests/test_mia_probe.py:216-273`), never on these ratio columns.
  **Two plausible fix directions (not attempted, this is recipe/routing territory, not P4's):**
  (a) expose registry/stock-flow status for the active table's columns to `MiaSelector` so it can
  infer `transform="none"` is required, or (b) make the ratio recipes register their output columns
  in the series map so `resolve()` succeeds and the `"auto"` default just works. Either way, add a
  test that drives this exact path through MIA (not the recipe function directly) so it can't
  regress silently again.
  **Recommendation (Can, 2026-09-18): prefer (b).** (a) touches `orchestration/execution.py`'s
  MIA context-building, which every question type depends on — on feature-freeze day, that risks
  regressing the 9 already-supported questions and would need re-probing MIA routing broadly
  (like T07's 10-15-phrasing probes) to trust again. (b) is a 2-entry, localized addition to
  `column_semantics.py` that only Kadir's own ratio recipes touch, deterministic (doesn't depend
  on the LLM inferring anything new), and matches the project's own established late-stage
  principle of preferring narrow fixes over general ones this close to freeze (same reasoning
  `STATUS_AND_WORK_SPLIT.md` §5 used to cut T02/T04). (a) is the architecturally more general fix
  and worth doing, just as post-submission work, not now. One caveat on (b): registering these
  ratio columns needs a real judgment call on their stock/flow semantics so `"auto"` transform
  behaves correctly for a ratio, not just a mechanical registry entry — that part is genuinely
  Kadir's call, not something to rubber-stamp.
  Full narrative in `docs/DEMO_SCRIPT.md` Tur 5.
- **Fixed 2026-09-18 (Can, with no response from Kadir yet and freeze approaching — flagging this
  loudly rather than assuming silent approval):** both root causes above are now fixed in code,
  went with direction (b) from the earlier comparison (not the registry-entry idea from the first
  message to Kadir, which turned out to be wrong on closer reading — see below):
  1. `analytics/recipes/banking_ratios.py`: added `RATIO_COLUMN_TRANSFORM_HINTS` (a plain
     `{column: "none"}` map for these two columns).
  2. `orchestration/execution.py` (**Emir's file, not mine — flagging this explicitly**): added
     `_apply_known_transform_default`, called right after `params_model.model_validate(...)` in
     `execute_recipe`, filling in `transform="none"` only when `script_ref.script_id ==
     "change_point"` and the column is one of the two above and `transform` is still the default
     `"auto"`. Deterministic, no MIA/prompt change, no-op for every other script/column/explicit
     transform — chosen specifically over touching `llm/selector.py`'s shared system prompt, which
     would have needed re-probing MIA routing broadly to trust again this close to freeze.
  3. `analytics/column_semantics.py`: the transform fix alone surfaced a second real gap —
     `DERIVED_COLUMN_LINEAGE` had no entry for either ratio column, so `common.evidence_binding`
     verification refused the continuation (`evidence_binding_incomplete`) even with the transform
     fixed. Added two entries mirroring the existing Q01/Q02 pattern in the same file.
  **Correction to my first message to you:** I originally suggested registering these columns in
  the series registry so `transform="auto"` would "just work" — reading `column_semantics.py`'s
  own docstring more carefully showed that's deliberately wrong (derived/computed columns are
  meant to refuse `auto` so nothing silently guesses their stock/flow transform); the fix above
  respects that and only touches the two specific columns via an explicit override, not the
  registry.
  All three changes are TDD'd (failing test written first, `tests/test_banking_ratio_recipes.py`
  + `tests/test_column_semantics.py`); full suite 1302 passed, same 2 pre-existing failures as
  before my change (confirmed via `git stash`, unrelated — `test_narrow_eval.py`'s Q19 gap).
  Confirmed live end-to-end via `python -m peanottsmor.cli ask` (not the Streamlit UI): the
  break-point continuation now runs and returns an honest `inconclusive` (no breakpoint survived
  the sensitivity check) with real period averages — a legitimate result, not an error.
  **Please review when you're back** — this is your recipe file and Emir's orchestration file,
  changed without your sign-off because of the freeze deadline, not because your review doesn't
  matter.
- **Reviewed and closed by Kadir on 2026-09-19.** Emir's merged implementation supersedes the
  narrow `_apply_known_transform_default` special case: derived-column semantics and lineage are
  now resolved in one shared path for all three analytics tools, while Can's two lineage entries
  and tests remain. The special orchestrator import/override is gone, the real Q09 continuations
  verify, and the merged suite is green (**1365 passed, 6 skipped, 362 subtests passed**). Can's
  review request therefore requires no further Kadir action.

### 3. Q03 cannot be answered because the Q02 table has no house price index column (task T06, Medium)
- Status: **Kadir's scope and CAN demo handoff done on 19 Sept 2026.**
  `append_housing_price_index@1.0.0` extends only an active Q02 table, preserves every
  parent cell, appends the reviewed `evds.housing_price_index` values, and publishes the same
  artifact as version 3. The registered `lagged_association@1.0.0` accepts that version with
  KFE as cause, real housing credit as effect and `claim_level="causal"`; the real-data run is
  graded `weak_association`. The full offline suite passes, CAN rehearsed the split append +
  relationship flow twice, and EMIR added KFE01-KFE10. EMIR still owns the separate live selector
  measurement; there is no remaining implementation or handoff action for Kadir.
- Problem: the Q03 demo turn needs the Q02 table (nominal and real housing credit) extended with the EVDS house price index, preserving every existing cell, so that the causality tool can run on it as the next turn. The series is registered and bound; no continuation recipe adds it.
- Solved when: a third turn after Q01 and Q02 publishes version 3 of the same artifact with the index column appended, every previous column byte-identical, verifiers green, and the causality tool accepts that table as its active input.
- Where it lives: same folders as item 2; the Q21 continuation recipe is the closest existing pattern.
- Depends on: item 1. Hands off to: EMIR (P2) for routing measurement and CAN (P4) for the demo script.

### 4. Q08 cannot be answered because there is no deflated credit-card series to run anomaly on (task T08, Medium)
- Status: **not done; still assigned to Kadir as of 19 Sept 2026.**
- Problem: Q08 asks for real growth of individual credit-card balances with unusual months flagged. The card balance, CPI and policy rate series exist in the catalog; no step produces the deflated growth table the anomaly tool needs.
- Solved when: the Q08 question publishes a verified table with the deflated card balance and its growth, and a second turn flags unusual months through the anomaly tool with verifiers green.
- Where it lives: same folders as item 2; the real housing credit index pipeline is the closest existing pattern.
- Depends on: item 2 done first.

### 5. NEW 2026-09-18 ~16:50, task T23 — a mentor wants a new, not-yet-named data source usable "the same way"
- Status: **C+ implementation, routing safeguards and real UI verification completed on 19 Sept 2026.**
  The recorded decision and contract are in
  `analysis/tickets/TICKET-T23-new-source-flexibility.md`.
- Problem: live mentor feedback (relayed by Can) says the submission must show the Lakehouse can
  process data from a source other than BDDK/EVDS, "the same way" as today. Source unnamed yet.
  This sits exactly on top of the "Not yours" cut line below — reopening it fully (a true generic
  capability, no new recipe needed for a new series) is the same T02/T04 work the team already cut
  this week as too risky this close to freeze; a narrower reading (register the new series, write
  one new recipe once it's named, reuse the already-generic analytics tools + UI chart) does not
  reopen that cut.
- Implemented: a deterministic catalog-table recipe plus an explicit-confirmation external monthly
  series recipe for HTTPS CSV/Excel/HTML/PDF/text/image inputs. External source hash, unit and
  measure semantics are verified and survive later `change_point`, `anomaly` and
  `lagged_association` turns. T02/T04 remain closed; no autonomous multi-step planner was added.
  Confirmation is never trusted from MIA: the field is hidden/discarded and orchestration sets it
  only from the user's button answer. Date parsing now accepts ISO months, Turkish month names and
  explicit `Yıl|Ay` columns. The external-table → `change_point` → `anomaly` continuation is a
  permanent orchestrator regression test. A real Streamlit pass admitted FRED UNRATE as 69 rows,
  passed 3/3 verifiers and drew the generic chart; that pass also found and fixed the
  `application/csv` alias used by real public CSV endpoints.
  Final offline verification on the merged tree: **1365 passed, 6 skipped, 362 subtests passed**.
- Routing safeguard outside T23: N27 could previously send "vehicle loans as a share of total
  credit stock" to Can's Q05 recipe, whose denominator is consumer loans. The Q05 descriptor now
  states that denominator and refuses total-credit/total-loan-stock shares. Live proof: N27 refused
  3/3 with zero false accepts; all ten Q05 variants selected correctly 3/3 each (10/10, stable).
- Where it lives: `analytics/recipes/*series*.py`, `analytics/column_semantics.py`,
  `evidence/artifacts.py`, `verification/flexible_series.py`, `web/fetch.py`, registry and plan templates.
- Depends on: only the source-specific demo fixture (actual URL and labels) once mentors name it.

## Remaining Kadir actions after the 19 Sept audit

1. **T08:** implement and verify the deflated credit-card balance/growth table and its anomaly
   continuation.
2. **CP11 routing decision:** decide whether to add the proposed explicit `change_point`
   descriptor wording for “seviyesi ne zaman değişti”, then measure the already-added CP11
   fixture. The failing phrase previously rebuilt Q01 instead of continuing the active table.
   This is a routing-hardening task, separate from the completed derived-column fix.
3. **T23 source-specific rehearsal:** no work is possible until the mentors provide the actual
   URL and labels. Once supplied, repeat the already-proven confirmation → verified table →
   analytics/chart flow with that source.
4. **NEW — `housing_credit_share` and `real_housing_credit_index` need a claim renderer.** Found
   2026-09-19 (Can) while auditing recipes Can didn't write himself, at the user's request, then
   digging into why `real_housing_credit_index` (built for T08's item 4 as a reference pattern)
   was unreachable live even after a first real bug was fixed.
   - **Already fixed (Can), don't redo:** both recipes' `evidence` dict was missing
     `dataset_sha256` — `common.evidence_binding` failed on every real run
     (`evidence_binding_incomplete`, "eksik: dataset_sha256"), even though every other recipe in
     the codebase sets this field and both recipes' own arithmetic was already correct (confirmed
     sound in the audit). Added a `_dataset_sha256(snapshot_ids)` helper to each file, same pattern
     as `consumer_loan_composition.py`/`province_credit_deposit.py`. `housing_credit_share.py` also
     had its numerator switched from `bddk.housing_loans.total` (mismatched with the denominator in
     all 66 months per the catalog's own note) to `bddk.housing_loans.month_end` (same file as the
     denominator now) — a second, separate fix. TDD'd, full suite green (1439 passed, 0 failed).
   - **Still genuinely missing, not attempted — yours:** `evidence/claims.py::add_required_caveats`
     and `render_verified_payload` hand-write a dedicated answer-sentence renderer per script id (16
     of them today); neither of these two recipes has one, so a live question that reaches either
     one still fails with `UnsafeSynthesis`/`verifier_not_registered`, *after* the dataset_sha256
     fix above, at a completely different step (claim rendering, not verification). Writing these
     needs: a `requirement_id`, a `required_verifiers` set, and — this is the part that isn't
     mechanical — the generic `operator.ratio_recomputed`/`operator.delta_recomputed`/
     `operator.deflate_recomputed`/`operator.rebase_index_recomputed`/`operator.pct_change_recomputed`
     verifiers these two recipes use don't appear to emit named `VerifiedValue` records the way
     recipe-specific verifiers do (e.g. `mortgage_share.arithmetic`), so the sentence's actual
     numbers may need new, dedicated verifiers too, not just a new sentence template. Sized this as
     a real Medium task (~2-3h), not a quick wire-up — deliberately not attempted here at the
     user's call once the scope became clear.
   - Live repro if useful: `python -m peanottsmor.cli ask --question "..."` for either recipe's
     natural question currently ends `error_code: verifier_not_registered` even though the model
     routes correctly and the recipe's own verification now passes in isolation.
5. **`GUVENLIK_GUARDRAIL_PLANI.md`, picked up 2026-09-19 (Can), per your message about it:**
   audited every section against real code rather than starting from scratch. Good news: URL/SSRF
   fetch (§7) and document-parser sandboxing (§7/§11) already substantially exist — `web/fetch.py`
   and `web/isolation.py`/`worker.py` implement almost exactly what the plan asks for, just never
   cross-referenced against its own S-numbers. Fixed three real, narrow gaps found in the audit
   (duplicate-JSON-key rejection and multi-tool-call rejection in `llm/selector.py`, a redaction
   bypass in `langgraph_adapter.py`, an artifact-path containment check in `ui/app.py`) — full
   trail, and what's still genuinely missing (rate limiting, broad session authorization, attack
   fixtures), in the plan doc's own new top-of-file status note and `EMIR.md` item 1b (two of the
   three touched files are his). Still nobody's assigned as the plan's formal owner/reviewer per
   its own header — that's a team decision, not something this note settles.

## Update 19 Sept (later): freeze cancelled, generic core started
- **T02 (narrow) and Faz 2a done** — `apply_operator_to_active_table@1.0.0` and
  `append_catalog_series_to_active_table@1.0.0`, offline suite 1398 passed, live routing measured.
  Details and numbers: `analysis/tickets/TICKET-T02-operator-continuation.md`.
- **Faz 1 (revised plan) medallion slice done:** EVDS TP.KTF12 Bronze → weekly Silver → `calendar_month_mean@1` Gold (66 months, equal to day 1), `evds.housing_loan_rate` bound to Gold, all three layers in the repo, trace card "Veri katmanları" in the UI. Clean clone, full suite and live probe handed to Can/Emir/Emre (their files, 19 Sept handoff).
- **Faz 2 (revised plan) bounded workflow done in code:** `workflow_ratio_change_anomaly@1.0.0`
  runs table → ratio → monthly change (percentage points; a ratio's pct_change is refused by
  `measures.py`) → anomaly from one prompt; each step verified and published as its own
  version before the next reads it; a failing step stops the run. Trace shows the chain.
  Live WF probe handed to Emir.
- **Faz 3 (revised plan) done in code:** `append_external_series_to_active_table@1.0.0` joins a
  confirmed external series to the active table under an explicit `alignment_policy`
  (`require_full_coverage` default, `intersection` only on an explicit comparison request);
  dropped months, both windows and overlap are verified in evidence; zero or gapped overlap is
  refused; the confirmation gate now covers every external-fetching script and shows the
  policy before anything is fetched. Live EXT probe handed to Emir.
- Next, in order: routing hardening round (N47, N35, CP11 together, one probe) → Faz 2b (short
  external series onto a longer active table, overlap trim) → Faz 3 (per-recipe registration
  instead of the `claims.py` / `verification/registry.py` / `engine.py` chains; finance pack out of
  the core; optional two-stage routing).

## Handoff for the next session — Faz 4 (19 Sept, end of day)

Plan: `docs/GENEL_CEKIRDEK_FINANS_FAZ_PLANI.md` §7. Done and pushed: Faz 0–3 and **4.1**
(`099a7c1`): catalog registries from `data/catalog/registries.json`, sources from
`config/catalog/sources.json`, `SourceId` instead of the closed `Source` enum in contracts,
verifiers take `VerificationInput.repo_root`, energy canary `tests/test_domain_canary.py`.
Full suite on 4.1: 1485 passed, 6 skipped.

Remaining, in order:
1. **4.2 RecipeDefinition** — each recipe module declares spec, params, handler, plan
   template, verifier ids, verified-value extractor and claim renderer in one record; a
   loader rejects duplicates/missing parts at startup. Remove the per-script `if/elif` in
   `evidence/claims.py` (`render_verified_payload`, `add_required_caveats` list),
   `verification/registry.py` (`verify_recipe_payload` verified-values branches) and the
   `PLAN_TEMPLATES` dict in `orchestration/engine.py`. Behaviour-preserving: the full suite
   is the guard. Largest item; do it in slices (e.g. generic recipes first).
2. **4.3 finance pack** — move `DATASET_COLUMN_SERIES`, `DERIVED_COLUMN_LINEAGE`,
   `DERIVED_COLUMN_MEASURE`, `_DERIVED_UNITS` out of `analytics/column_semantics.py` and the
   finance recipes/verifiers under `domains/finance/`; add an import-graph canary (core
   modules must not import finance). `_common.handoff_sha256` still falls back to the day-1
   package when an active table has no `dataset_sha256` — make that fallback generic.
3. **4.4** refusal text from registry categories (`orchestration/refusal.py:53` hard-codes a
   finance topic list).
4. **4.5** KFE (`housing_price_index.py`) and Q21 (`mortgaged_sales_share.py`) reuse the
   generic append primitive; outputs byte-identical (equivalence tests exist).

Things a new session needs to know:
- `publish(..., answer_status=)` exists only for the workflow finalizer: workflow completion
  (OK) and finding grade (evidence) are separate axes.
- A ratio's `pct_change` is refused by design; its monthly change is `delta` (percentage points).
- Every selectable change needs fixtures (`tests/fixtures/mia_selector_*`) and a live probe on
  Emir's line; the selector menu is `registry.selectable()` (recipes + workflows).
- Medallion/catalog data files are byte-hashed; `.gitattributes` keeps them LF.
- Commits carry no co-author line.

## Not yours, but you will be asked
- Multi-step plans (T04) remain cut. Generic operator continuation was cut before the freeze and
  reopened on 19 Sept after the freeze was cancelled (T02 row above).
- Q06, Q07, Q16 recipes are cut. Q10 belongs to EMIR only if time allows.

## Deadlines
- 16 Sept: item 1 written and signed off; item 2 started with a failing test in place.
- 17 Sept: items 2 and 3 answering on a laptop with all verifiers green.
- 18 Sept 18:00: item 4 done or declared out.
