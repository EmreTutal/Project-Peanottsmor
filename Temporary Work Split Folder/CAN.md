# CAN — Payload P4: Ship and show

Before doing anything: read every file in this folder, especially `STATUS_AND_WORK_SPLIT.md`, then compare it with the current state of the repository and with what you have already done. Something listed here may already be solved, partly solved, or solved differently; say which before you start, and update this file as items close.

Owner profile: UI-deploy + docs-demo. Effort budget: about 10 points (Easy 1, Medium 3). Work in the order given. Feature work stops 18 Sept 18:00; freeze 19 Sept; submission 20 Sept 20:00. **Update 2026-09-19: hackathon deadline extended to 23 September — the 18/19/20 Sept dates below are superseded, exact new freeze/submission hours to be confirmed.**

## Problems to solve

### 1. There is no deployment of any kind (task T13, Medium) — start today, it has the longest external wait
- Problem: the app runs only as `streamlit run` on a laptop. The repository has no container definition, no server configuration, no secrets handling beyond `.env.example`, no public URL, and nobody has checked that a server can reach the MIA endpoint, BDDK and EVDS over HTTPS. The slides expect a live deployed solution; the spoken Q&A relaxed it to "KKB can install and run it", which still needs a reproducible way to run it somewhere other than one laptop.
- Solved when: the app is reachable at a public URL, secrets come from the environment and not from the repository, outbound HTTPS to the MIA endpoint and to the two data sources is confirmed from that server, a cold start from the repository to a running page is documented in a few commands, and the URL has been sent to the team.
- Where it lives: new container and server configuration files, `.streamlit/`, README.
- Hands off to: EMIR verifies the new questions on this URL; item 4 rehearses on it.
- **Status as of 2026-09-18 (morning):** Blocked — Streamlit Community Cloud requires GitHub Admin role (not just collaborator) to install its auto-redeploy webhook; Can asked Emre to grant Admin or deploy himself. Full trail in `docs/deployment_decisions.md` (T13-D001-D004) and `analysis/tickets/TICKET-T13-deployment.md`.
- **Superseded 2026-09-18 (afternoon): no longer required.** The team decided a public deployed URL is not needed for the demo — local `streamlit run` (or `peanottsmor.cli ask`) with real `.env` keys now counts as a valid rehearsal, per item 4's update below. This item's own "Solved when" (public URL, sent to the team) does not need to happen; the rest of it (secrets from environment, cold-start docs) already exists and is not being thrown away, just no longer gates anything.

### 2. The UI cannot draw the analytics results (task T12, Medium)
- Problem: the answer page charts only two hardcoded columns, housing credit and the loan rate, keyed by `month_start`. Tables from the Lakehouse tool are keyed by `period` and any other numeric column, including the regime, anomaly flag and anomaly score columns the analytics tools add, appears only inside the data grid. On stage a break or an outlier has to be visible as a picture.
- Solved when: any numeric column of the active table can be charted against its month key whichever name it has, regime changes and flagged months are visible on the chart, the `inconclusive` case keeps showing the table, and the existing Q01 and Q02 screens look the same as before.
- Where it lives: `src/peanottsmor/ui/app.py`.
- **Status as of 2026-09-18: Done, pushed `b1d47b1`.** Generic Altair chart for any numeric column vs. either month key, `regime_*` bands, `anomaly_*` markers; Q01/Q02 look unchanged; locked dark theme applied. Trail in `docs/deployment_decisions.md` (T12-D001-D004).
- **T12-D004 done 2026-09-18** (same day, later): evidence/trace panel redesigned via superpowers:brainstorming's bounded path — `_render_trace_panel`, structured `st.badge`-based renderer replacing two duplicated flat-caption loops in `src/peanottsmor/ui/app.py`; `_render_evidence_card` restyled to match. New test pins it (`test_trace_panel_is_a_single_structured_renderer_used_everywhere`). Verified live locally against Q01. Full decision trail in `docs/deployment_decisions.md` T12-D004.
- **T12-D005: real regime-band bug found and fixed, 2026-09-18** (same day, later still, unprompted independent re-verification of a criterion this ticket had marked Done without a live check). The regime band never actually rendered — four separate, all-silent Vega-Lite/JS issues stacked on top of each other (missing pixel y/y2 on the rect, missing independent y-scale resolution, `.interactive()` double-registering a signal and crashing the whole chart embed, then the hover selection alone still suppressing just the rect). Fixed all four; confirmed live against a real `change_point` run — 66 filled rects across 4 real tableau10 colors, matching the 4 regimes found. New test pins the fix. Full trail in `docs/deployment_decisions.md` T12-D005.
- **T12-D006: anomaly-marker checked for the same bug class, 2026-09-18** (same day, checking the ticket's other untested criterion, user-approved "kontrol et"). It does not share the regime band's Vega-Lite bug class (structurally simpler layer), but two other real bugs blocked it: (1) `anomaly` inherited Q09's `transform="auto"` wall — the earlier fix in `orchestration/execution.py` only covered `change_point`'s script_id, not `anomaly`, even though it resolves "auto" the same way; generalized the gate, `lagged_association` left out on purpose (different params shape, needs separate work). (2) once a real anomaly table could be produced, the triangle marker plotted the wrong months — `flag_col` is `Int64` after the CSV/Polars round-trip, and `chart_frame.loc[chart_frame[flag_col].fillna(False)]` used it unmasked, so pandas did label-based row selection instead of boolean filtering (silently duplicating rows 0/1 instead of the real flagged rows). Both fixed, both TDD'd, both live-verified through the Streamlit UI (7 flagged months in the answer sentence = 7 triangles at 7 distinct x-positions in the DOM). Full trail in `docs/deployment_decisions.md` T12-D006; `orchestration/execution.py` touch disclosed in `EMIR.md` item 1.

### 3. A clean install has not been proven since the dependencies changed (task T14, Easy)
- Problem: `ruptures`, `statsmodels` and `scipy` moved into core dependencies, the `web` extra was added, and statsmodels 0.15 removed an argument that broke 38 tests once already. Nobody has installed from a fresh clone on a fresh environment with `[ui,orchestration,web]` and run the full suite since.
- Solved when: a fresh clone on a machine that has never had the project installs with one command from the README, the full suite passes with the counts written into the status documents, and the narrow evaluation runs.
- Where it lives: README, `pyproject.toml`.
- **Status as of 2026-09-18: Done, no code change needed.** Verified both documented install paths (`pip install -e ".[dev,web,orchestration,ui]"` and `pip install -r requirements.txt`) from a genuine fresh clone in two brand-new venvs. `statsmodels-0.15.0`'s previously-reported regression did not reproduce. Full suite: 1300 passed, 2 known-flagged failures (Q19 narrow-eval fixture-wiring gap, not this ticket's). Report: `Reports/2026-09-18_t14-clean-install-verification.md`. One real finding handed to Emir (T19, not fixed here): `docs/analysis/DAY2_CURRENT_STATUS.md` / `DAY2_SCOPE_EXPANSION_WORKPLAN.md` still show the stale `1,048/1,048` test count.

### 4. There is no demo script and the demo has never been rehearsed (task T15, Medium)
- Problem: the demo is seven turns across four tools with a live model; each turn has an exact expected sentence, a table version and an evidence file to point at, and two of the turns (Q03 and Q09) do not exist yet. Without a written script and two rehearsals on the deployed URL, the live demo is the single largest risk in the plan.
- Solved when: `docs/DEMO_SCRIPT.md` lists every turn with the exact question text, the expected answer sentence, the artifact version and the screen element to point at, plus a fallback for each turn if the model or the network fails; the script has been run twice on the deployed URL, once on 18 Sept and once on 19 Sept, and every deviation found was either fixed or written into the script as the fallback.
- Depends on: item 1; **KADIR's Q03/Q09 recipe dependency is satisfied**; EMRE's answer on venue internet.
- **Status as of 2026-09-18:** T17 is still formally open in `docs/YOL_HARITASI.md`. Working assumption in `Reports/2026-09-17_w4-live-activation.md` is outbound HTTPS at the venue, with recorded `W4_*` runs as fallback. That is not a mentor answer.
- **T15 draft status as of 2026-09-18:** `docs/DEMO_SCRIPT.md` written — the seven-turn/four-tool composition Q01→Q02→Q21, Q03, Q09, Q18, Q19, with Q20 kept as a pre-verified guardrail fallback. Q01/Q02/Q18/Q19/Q20 cite real recorded runs already in the repo (`MVP_LIVE_SMOKE.md`, `W4_Q18_ACTIVATION.md`, `W4_Q19_ACTIVATION.md`, `MVP_NARROW_ACCEPTANCE.md`). Q03, Q09 and Q21's recipes are confirmed live in the registry (checked directly via `build_registry()`, 18 stable descriptors — this contradicts `CAPABILITY_MATRIX.json`'s frozen 17 Sept `blocked` status for Q03/Q09 and the fixture's stale `out_of_scope_v1`, both already known-stale per T19) but have **no recorded live run yet**; explicitly marked "prova ile doğrulanacak" rather than invented. Zero rehearsals done — blocked on item 1's URL. First rehearsal priority: Q03 and Q09 (the two turns with no prior evidence at all).
- **Update 2026-09-18 (later, after the team decided a public deployed URL is no longer required for the demo):** item 1's URL is no longer a rehearsal blocker — local `streamlit run` with real `.env` keys now counts as a valid rehearsal. First live local rehearsal done same day (Can + Claude): Tur 1 (Q01) and Tur 2 (Q02) confirmed exactly as scripted. Tur 4 (Q03) confirmed live but needed splitting into two turns (append column, then a separate "test the relationship" question) — the single combined question as originally scripted only ran the append step; `docs/DEMO_SCRIPT.md` Tur 4 rewritten accordingly, live result is evidence grade `inconclusive` (cross-correlation 0.244 at 2-month lag, Granger p=0.32). Tur 5 (Q09) partially confirmed: the ratio+decomposition half works live (7/7 verified), but the level-break (`change_point`) continuation step fails with `arguments_invalid` on two different phrasings — flagged to Kadir in `KADIR.md` item 2, needs investigation before it can go on stage. Tur 3 (Q21) also confirmed live same session: `append_mortgaged_sales_share@1.0.0`, 6/6 verified, Q02's columns preserved. Every scripted turn is now rehearsed live except Tur 5's broken break-point step.
- **T15 fully done 2026-09-18 (same day, later still):** Tur 5's break-point bug fixed in code
  (see item 5 below and `KADIR.md` item 2). Then ran a genuine **second full pass** of all 7 turns
  via `peanottsmor.cli ask` (a clean chain: Q01→Q02→Q21, Q01→Q02→Q03a→Q03b, Q09 ratio+break-point,
  Q18, Q19) to satisfy T15's "run twice" acceptance criterion without waiting for the calendar's
  19 Sept — every number and sentence matched the first pass exactly, no drift. `docs/DEMO_SCRIPT.md`
  updated accordingly; no "prova ile doğrulanacak" placeholders remain. Only the 19 Sept frozen-commit
  re-check is left, and that's a repeat of this same process, not new work.
- **T15 third rehearsal done 2026-09-19 (today's frozen commit `2ccbbaa`, the calendar's actual
  requirement):** all 7 turns re-run via `peanottsmor.cli ask` as the same clean chain. 6/7 matched
  yesterday's numbers exactly. Tur 4b (Q03's causal test) changed: `transform_origin` for both
  columns flipped from `derived` to `registry` because of Kadir's shared derived-column-semantics
  merge that landed between yesterday and today (`f8159f1`) — the verdict is now `weak_association`
  (was `inconclusive`), still honestly non-causal. Real numbers written into
  `docs/DEMO_SCRIPT.md` Tur 4b. Not a regression from my T12-D006 work (that touches
  `ui/app.py`/`orchestration/execution.py`, not this recipe's transform resolution). T15 is now
  fully closed — nothing left to rehearse.

### 5. NEW 2026-09-18 ~16:50, task T23 — mentor wants a new data source demonstrated live (your P4 slice)
- Context: live mentor feedback says the Lakehouse must be flexible enough to use a new,
  not-yet-named data source "the same way" as BDDK/EVDS. Full investigation, options and a
  recommendation are in `analysis/tickets/TICKET-T23-new-source-flexibility.md` — the actual
  design decision is **KADIR's and EMIR's**, not yours; your slice is the demo/UI side.
- Your tasks:
  1. **Spike-verify the UI is already generic** — **done 2026-09-18, confirmed.** Fed
     `_month_key` a synthetic table with fully unfamiliar column names
     (`xyz_unknown_metric_million`, `regime_xyz_unknown_metric_million`) and a `period` key (the
     Lakehouse shape, not the MVP `month_start` shape); it correctly detected `period` with no
     code change needed. The month-key/base-chart detection in `_render_generic_chart` does not
     depend on recognising any specific column name — confirms the UI half of "the same way"
     already holds for an unnamed future source, independent of whatever KADIR/EMIR decide on T23.
  2. **Skipped 2026-09-18 (Can's call):** a spoken stage-fallback line isn't what Can wants to
     spend time on right now — priority is continuing to develop the demo/app itself, not
     stage-prep. Revisit later if there's time before the actual presentation.
  3. **Done 2026-09-19:** C+ landed and was exercised through the real Streamlit UI. A public
     FRED UNRATE CSV produced the explicit semantics card; clicking "Evet, bu anlamlarla al"
     published a 69-row active table with 3/3 verification and the generic chart. The rehearsal
     also exposed and fixed the common `application/csv` MIME alias. Repeat this pass with the
     mentors' URL and labels when supplied.
- Depends on: only the mentors naming the actual source for the final source-specific rehearsal.

### 6. NEW 2026-09-19 — security/guardrail plan (Kadir's suggestion, picked up since the deadline extended to 23 Sept)
- Context: Kadir wrote `docs/GUVENLIK_GUARDRAIL_PLANI.md` on day 1 (14 Sept) and it was never
  touched again — no S-number ever entered `STATUS_AND_WORK_SPLIT.md`'s task table, no owner
  assigned. With more runway now, Kadir suggested looking at it.
- **Audit done 2026-09-19:** checked every section against real code before writing anything new.
  Two whole sections (URL/SSRF fetch, document-parser sandboxing) turned out to already be
  substantially implemented — nobody had cross-referenced `web/fetch.py`/`web/isolation.py`
  against the plan's own checklist. Found and fixed 3 real, narrow gaps: duplicate-JSON-key and
  multi-tool-call handling in `llm/selector.py`, a redaction bypass in
  `orchestration/langgraph_adapter.py` (3 sites), and an artifact-path containment check in
  `ui/app.py`. All TDD'd, full suite green (1327 passed, 0 failed). `llm/selector.py` and
  `langgraph_adapter.py` are Emir's (P2) files — disclosed in `EMIR.md` item 1b. Full trail in
  `docs/GUVENLIK_GUARDRAIL_PLANI.md`'s own new status note at the top.
- **Circuit breaker added (2026-09-19, same session, next item on the plan's own §8):**
  `llm/circuit_breaker.py`, wired into `MiaSelector.select()` — protects the live demo from a
  flaky/down MIA provider by failing fast (`selector_unavailable`) after 5 failures in 60s instead
  of hanging on repeated timeouts; recovers via a single half-open trial after a 30s cooldown.
  Content rejections (bad JSON, multiple tool calls) don't count as outages. TDD'd (9 new tests),
  full suite green, live CLI-verified. Disclosed in `EMIR.md` (touches his `llm/selector.py`).
- **§5.1 question validation + §12 attack fixtures done (2026-09-19, same session, "finishing the
  security section" as asked):** `contracts/mvp.py::QuestionRequest` now refuses a
  whitespace-only question and any NUL/control character while keeping Turkish text and normal
  whitespace intact (5 new tests). A UTF-8 byte cap was deliberately **not** added — the existing
  4000-character cap already bounds UTF-8 at 16000 bytes, so a separate 16 KiB check the plan
  proposes would be unreachable dead code; noted in both the code and the plan doc rather than
  built anyway. New `tests/test_security_validation.py` (12 tests) pins the registry/parameter
  whitelist against a "successfully injected" model response (unregistered script, smuggled
  arguments, wrong types, closed-enum violations) and confirms 5 different prompt-injection
  phrasings stay plain user-role data that never touches the system instruction — all 12 passed on
  the first run, since the underlying architecture was already safe; these are regression pins,
  not bug fixes. Full suite: 1353 passed, 0 failed.
- **Deliberately not built — global concurrency cap:** Streamlit's `st.form` + synchronous
  `st.spinner` already serialize script execution per session, so the "concurrent double-submit"
  race the plan worries about doesn't actually occur in this single-operator local architecture.
  Revisit only if a multi-tab/multi-user mode is ever added.
- **SSRF + parser attack fixtures and §13 acceptance summary done (2026-09-19, same session,
  closing out the security section as asked):** `tests/test_security_ssrf.py` (15 tests: non-HTTPS
  schemes, URL userinfo, non-standard ports, loopback/private/cloud-metadata addresses in IPv4/
  IPv6/mapped forms, redirect-limit enforcement) and `tests/test_security_parsers.py` (5 tests:
  Excel zip path-traversal refusal, PDF page-ceiling refusal and boundary acceptance). All 20
  passed on the first run — `web/fetch.py` and `web/parsers.py` were already correct; these pin
  that against regression. Added a §13 release-gate summary to the plan doc itself (test evidence,
  every enforced limit's file:line, open risks named not hidden, why a public-deploy runbook is
  moot given T13-D005, rollback = ordinary git revert). Full suite: 1411 passed, 0 failed.
- **Correction, same day:** I'd mislabeled rate limiting, concurrency cap and the kill-switch as
  "P2/post-hackathon" above — checked the plan's own work-package table again and they're actually
  **P0**, just judged low-practical-risk given the local-only deploy. Only S14 (broad fuzz/red-team,
  SBOM/CVE, multi-host) is genuinely P2 in the plan's own tiering.
- **Rate limiting + global concurrency cap built (2026-09-19, same session, at Can's explicit
  request to keep going on the P0 items):** new `orchestration/concurrency.py` —
  `IdentityRateLimiter` (10 runs/60s per session) and `GlobalConcurrencyGuard` (4 concurrent,
  process-wide), matching plan section 8.6's numbers exactly. Wired into `answer_question`
  (`langgraph_adapter.py`, Emir's file): checked before any expensive work, replay/Q20 shortcuts
  exempt since they're not new work, the concurrency slot released via `finally` on every exit
  path. Found and fixed two real collisions while testing: the shared default singletons leaked
  state across the ~1400-test suite (fixed with an autouse reset in new `tests/conftest.py`), and
  `scripts/run_narrow_eval.py` deliberately reuses one `"eval_session"` identity across ~11
  real questions in a single batch run, which is legitimate internal tooling, not abuse — it now
  injects its own generous `IdentityRateLimiter`. 13 new tests
  (`tests/test_orchestration_concurrency.py`), live-verified via CLI and a real 2-turn Q01→Q02
  browser session (no false positives). Full suite: 1426 passed, 0 failed.
- **Still genuinely missing (all named with reasoning in the plan doc, not left ambiguous):**
  broad session/principal artifact-read authorization (P0, low practical risk given local-only
  deploy), a formal feature-flag/kill-switch mechanism (also P0, same reasoning), DuckDB-specific
  attack tests (not applicable — DuckDB isn't used, per T18), Windows parser rlimit (POSIX-only).
  Genuinely P2/post-hackathon: S14 only.

### 7. NEW 2026-09-19 — review of every question-set recipe Can didn't build himself
- Context: Can asked for a methodology-first, then-implementation review of every recipe he didn't
  write (essentially all of `analytics/recipes/` — Kadir's and Emir's domain, not P4's). 6 parallel
  research agents covered every implemented question (Q01-Q05, Q09, Q13-Q15, Q17-Q21) plus the
  newest Faz 2/3 capabilities, methodology first per his own ordering (don't check implementation
  of something whose method would change anyway).
- **Overall finding: much stronger than expected.** Nearly every recipe pairs a sound formula with
  a verifier that independently recomputes from source data rather than re-checking the recipe's
  own arithmetic — genuinely rare discipline for a hackathon build. No real methodology errors
  found across ~20 files.
- **Four real findings taken to a grill-me round; outcomes:**
  1. `housing_credit_share.py` used a numerator series (`bddk.housing_loans.total`, day1's
     weekly-aggregated series) that the catalog's own metadata says disagrees with the correct,
     ready, already-registered `bddk.housing_loans.month_end` in **every one of 66 months** (avg
     315M TRY, max 5,067M TRY) — disclosed as a risk rather than avoided, when the exact-match
     series was sitting right there. **Fixed**: switched series; numerator and denominator are now
     the same file, same snapshot.
  2. `anomaly.py` had no minimum group-size floor when scoring inside a small `change_point`
     regime (can be as small as 3 months); a near-certain zero MAD in a small/flat regime made
     `robust_zscore` map every value to score 0.0 silently — an obvious outlier could go completely
     undetected with no warning. **Fixed**: added `MIN_REGIME_GROUP_SIZE=6` (matches
     `change_point`'s own default `min_segment_months`); a too-small regime is now left unscored
     with an explicit warning instead of silently scored as "normal". Its independent verifier
     (`verification/anomaly.py`) needed the identical guard added, or it would have disagreed with
     every correctly-skipped small regime.
  3. `real_housing_credit_index.py` (T08's reference pattern) looked fully built and tested but
     was never actually reachable live. Investigating why surfaced a **real, separate bug**
     (`dataset_sha256` missing from both this recipe's and `housing_credit_share`'s evidence dict —
     every other recipe in the codebase sets it; `common.evidence_binding` failed on every real
     run, just never caught because the existing tests deliberately skip `common.*` verifiers).
     **Fixed** that. But live end-to-end testing found a second, much bigger gap underneath it:
     neither recipe has an entry in `evidence/claims.py`'s hand-written per-script claim renderer
     (16 scripts have one, these two don't), so a live question still fails after the fix, at a
     different step. That's a real ~2-3h feature addition, not a quick wire-up — **handed to Kadir**
     rather than built here once the scope became clear; full writeup in `KADIR.md` item 4.
  4. Q20's BIST100/XTUMY mismatch guardrail is a hardcoded literal-string regex, not a general
     semantic check — would not catch a differently-phrased equivalent mismatch. **Not changed** —
     Q20 is a guardrail/backup turn asked verbatim in the demo script; the fix would touch
     orchestration this close to submission for a case that doesn't occur in the actual script.
     Noted here so it isn't rediscovered as a surprise.
- Also fixed in passing: `an_input()` in `tests/test_pipeline_recipes.py` wasn't forwarding
  `payload.result.sources` into `VerificationInput`, which is why `common.evidence_binding`'s
  sources check was never exercised by that test file either.
- TDD throughout, full suite: 1439 passed, 0 failed, same pre-existing environmental errors.

## Handoff from Kadir, 19 Sept — independent verification line
Plan: `docs/GENEL_CEKIRDEK_FINANS_FAZ_PLANI.md` §2.2 (the builder passes the cheap, deterministic gates; this line produces the expensive, repeated, network-dependent release evidence). Work under review: commit `a1182eb` (T02 operator continuation, Faz 2a catalog append, Faz 0 descriptor fixes) and the medallion commit after it (EVDS TP.KTF12 Bronze → Silver → Gold, catalog binding, trace card). Record: `analysis/tickets/TICKET-T02-operator-continuation.md`.

1. **Clean clone, fresh venv, cold start** on the pushed commit, both install paths. Then the full
   suite with plain `pytest` (it now collects `tests/` only) and record passed/skipped/subtests.
2. **Medallion slice in the clean clone:** `python scripts/build_medallion_evds_rate.py` must print
   Gold `05e4832c8032…` (66 months) and rewrite nothing; `pytest tests/test_medallion_evds_rate.py`
   must run the Bronze-rebuild test (Bronze and Silver are in the repo now, so it is not skipped).
3. **UI smoke:** ask the Q01 question, open "Bu cevap nasıl üretildi" and check the
   "Veri katmanları: evds.housing_loan_rate" card shows Bronze → Silver → Gold with the excluded
   `2026-07-03`. Keep a screenshot as demo evidence.
4. **Demo rehearsal — shared, not Can-only (decided 19 Sept):** anyone on the team may run a
   rehearsal and record it in `docs/DEMO_SCRIPT.md` (who, commit, deviations). Content to cover:
   the medallion card as the opening beat (plan §12 steps 1–4) and the Faz 2 one-question
   workflow ("…aylık yüzde-puan farkını hesapla ve sıra dışı ay olup olmadığını tara; varsa
   göster."), which must show the green "İş akışı tamamlandı · 4/4" badge and the neutral
   "Bulgu: inconclusive" badge separately.

## Not yours
- Weekly support for Q11 and Q12 is cut.
- General multi-step planning stays cut. One bounded, code-owned workflow exists since 19 Sept
  (`workflow_ratio_change_anomaly`, Faz 2); other demo turns remain two- and three-turn conversations.
- The T23 architecture decision itself (KADIR + EMIR's call, see item 5 above) — your job is the
  demo-facing consequence, not the implementation.

## Deadlines
- 16 Sept: item 1 started, hosting slot requested.
- 17 Sept: item 1 reachable; item 2 merged.
- 18 Sept: item 3 passed; first rehearsal done.
- 19 Sept: second rehearsal on the frozen commit; script final. **Done** — see item 2/4 above.
- 20 Sept morning: URL and outbound access re-checked before submission. **Superseded — deadline
  extended to 23 Sept**, this no longer gates anything on the 20th.
- **New, 2026-09-19: hackathon runs through 23 Sept.** No revised task calendar written yet; items
  above marked Done stay Done (T15's rehearsal doesn't need redoing just because there's more time),
  the extra runway goes to items that were previously out of scope for time reasons, e.g. the
  security/guardrail plan (see `docs/GUVENLIK_GUARDRAIL_PLANI.md`, being picked up now).
