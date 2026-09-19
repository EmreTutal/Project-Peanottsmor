# Open work

State: 19 September 2026, `main@71a3bcd`. Only items that are still open. Finished and dropped work
is in [HISTORY.md](HISTORY.md); what was cut on purpose is in
[ARCHITECTURE.md](ARCHITECTURE.md#10-deliberately-not-built). This file replaces the five
work-split files and the ticket folder. Old task ids (T01-T24, D2-0xx) are kept so commits and
reports stay resolvable.

Calendar: the deadline moved to **23 September 2026** (`464ddae`). No new freeze or submission
hour has been written down, and no release tag exists. Decide and record them first.

## 1. Release evidence on the final commit

| Item | Owner | Blocker | Done when |
|---|---|---|---|
| Combined live MIA probe on the current menu ("run 3", old T07) | Emir | `MIA_API_KEY` and enough free memory on the probe machine (the last attempt was killed by the OS) | Families OP, OPR, APP, NPL, CDR, KFE, Q21, Q02, Q01, INDEX, SHARE, CP, ANOM, LAG, WF, EXT plus the refusal arm measured with 3 repeats. N47 and N35 refused 3/3; CP11 reaches `change_point`; WF01-08 reach the workflow and N54/N55 are refused; EXT01-04 reach `append_external_series_to_active_table` with `alignment_policy=intersection` and N56 is refused; no family below run 2 (selector 125/132, refusal 49/52, see `docs/analysis/MIA_ROUTING_PROBE_T02.md`). Record as a new `docs/analysis/MIA_*` file and commit the raw logs under `runtime/logs/`. Regressions go to Kadir with case ids; the probe owner does not edit descriptors |
| Clean-clone install and full suite (old T14, repeat) | Can | final commit | Fresh venv, both install paths (`pip install -e ".[dev,web,orchestration,ui]"` and `requirements.txt`), plain `pytest`; passed/skipped/subtests recorded. `python scripts/build_medallion_evds_rate.py` prints Gold sha `05e4832c8032...`, 66 months, and rewrites nothing. UI smoke of the "Veri katmanları" card showing the excluded `2026-07-03` |
| Capability matrix and pinned baseline (old T19) | contested: Emir per the work split, Emre per Kadir's 19 Sept handoff | everyone merged; full-suite count on the final commit | `docs/analysis/CAPABILITY_MATRIX.json` still says 17 Sept 18:00, baseline `8082a7d`, Q03/Q04/Q09 `blocked`. Updating it means changing, in the same commit, `tests/test_capability_matrix.py` (pins the supported list, the baseline, "1.048/1.048" in `README.md`, "1,048/1,048" in `docs/analysis/DAY2_CURRENT_STATUS.md` and `DAY2_SCOPE_EXPANSION_WORKPLAN.md`, "1,269/1,269" in `analysis/tickets/README.md`) |
| Demo script for the new content (old T15) | shared; anyone may rehearse | none | `docs/DEMO_SCRIPT.md` has no turn for the medallion card or the one-prompt workflow. A rehearsal must show the green "İş akışı tamamlandı 4/4" badge and the neutral "Bulgu: ..." badge separately, and record who ran it, the commit and deviations. Tur 4 "Ekranda işaret edilecek" still describes the `inconclusive` badge although the expected result is now `weak_association` |
| Submission package (old T16) | Emre | final commit; submission format unknown | A top-level deliverable index (one document listing every required deliverable with a link to the file that satisfies it) and an architecture diagram showing the question-to-verified-answer path with the six tools: neither exists (`docs/ARCHITECTURE.md` §4 has the layer diagram to start from). README rewrite (it still describes the 17 Sept state and omits Q03/Q04/Q09, the generic recipes, the workflow and the medallion slice); one evidence walkthrough from an answer sentence back to the source URL; secret scan and narrow eval on the tagged commit |
| Rehearsal with the mentors' real external source (old T23) | Kadir, Can | mentors have not named the URL or labels | Confirmation card -> verified table -> analytics -> chart on the real document. Refusal is the correct outcome if structure or semantics are not explicit. A spoken fallback line for a source named mid-demo with no notice was proposed and deliberately skipped by Can on 18 Sept; revisit before the presentation. Also: `lagged_association` on an external series combined with a catalog series |

## 2. External answers still missing

| Item | Owner | Waiting on |
|---|---|---|
| D03: exact MIA quota, concurrency and context limits | Emre (liaison) | organizer / Kloudeks. Two parallel calls succeeded; that is a lower bound only. Do not load-test. `docs/analysis/D_GATE_STATUS.json` stays `waiting_external` |
| D04: written definition of "EVDS all series" (metadata inventory or downloaded observations?) | Emre | mentors. `docs/analysis/D04_SCOPE_ACCEPTANCE.md`. Until then nothing may claim "EVDS all series complete" |
| Four more mentor questions (old T17, overdue since 16 Sept) | Emre | mentors. What the Causality tool is expected to deliver (association scan, Granger, causal effect); whether internet/URL fetching is allowed at the demo venue; whether a calibrated `inconclusive` counts as success; XTUMY vs "BIST 100" in the organizer's own example. Record a written answer or a dated "we assume X" for each. Working assumption for the venue today: local run plus hotspot |
| Official score weights, demo length, submission format, rules for post-deadline changes | - | never published |

## 3. Code

| Item | Owner | Notes |
|---|---|---|
| Q08: deflated credit-card balance, then anomaly (old T08) | Kadir | The only `blocked` question that is planned and unbuilt. `bddk.individual_credit_cards.month_end` is `ready`. Untested alternative with no new recipe: `build_registered_series_table` -> `append_catalog_series_to_active_table` (CPI) -> `apply_operator_to_active_table` (deflate) -> `anomaly` |
| Claim renderers for `housing_credit_share` and `real_housing_credit_index` | Kadir (handed over by Can, 19 Sept, `d41bb02`) | Both recipes route correctly and now pass their own verification, but a live question still ends `verifier_not_registered` / `UnsafeSynthesis`: `evidence/claims.py` has a hand-written renderer for 16 scripts and none for these two. Needs a `requirement_id`, a `required_verifiers` set, and probably dedicated verifiers, because the generic `operator.*_recomputed` verifiers emit no named `VerifiedValue` records. Sized Medium, 2-3 h. Do not redo what Can already fixed: `dataset_sha256` added to both evidence dicts, and the share's numerator switched to `bddk.housing_loans.month_end`. Becomes moot for these two if Faz 4.2 lands first |
| Q20 guardrail is a literal-string regex for BIST100/XTUMY | unassigned, deliberately not changed | A differently phrased equivalent mismatch would not be caught. Left alone because Q20 is asked verbatim in the demo script and the fix touches orchestration. Recorded so it is not rediscovered as a surprise |
| Decide the `change_point` descriptor wording for "seviyesi ne zaman değişti" | Kadir decides, Emir measures | The phrase routed to Q01 twice on 18 Sept and rebuilt the table instead of continuing it (`docs/analysis/ANALYTICS_LIVE_SMOKE.md` 1a). Fixture case `CP11` exists; the proposed wording is in `docs/analysis/MIA_ANALYTICS_ROUTING_PROBE.md` and is not applied. Kadir's plan: one hardening round for N47, N35 and CP11 together, then one probe |
| Owner review of changes made in Emir's modules by others | Emir | Not yet reviewed by the module owner: Can's three security fixes (duplicate JSON keys and multiple tool calls rejected in `llm/selector.py`; three refusal paths in `orchestration/langgraph_adapter.py` routed through `explain_refusal`), his circuit breaker (`llm/circuit_breaker.py`) and admission control (`orchestration/concurrency.py`); Kadir's confirmation gate, resume path and `build_orchestrator_graph` entry point in the adapter (`61ca32a`). All are tested and merged; the review is for design, not for a known defect |
| Refusal bypass in the operator path | Emir | `orchestration/operators.py:116` sets `answer_tr=str(exc)` and `execution.py:56` passes it through, bypassing `explain_refusal`. Missed by the 19 Sept audit |
| Ingestion HTTP hardening (security plan S09) | unassigned | `ingestion/http.py` uses bare `urlopen`, unbounded `response.read()`, automatic redirects; the EVDS key header has no cross-origin guard. `web/fetch.py` already has the right pattern |
| `duckdb>=1.0` in `requirements.txt` line 9 | Can or Emir | Contradicts the 17 Sept decision; `pyproject.toml` is clean. `contracts/run.py:77` mentions DuckDB in a docstring |
| `lagged_association` descriptor says "ratio: difference" but a ratio is analysed as percent growth | Emir | Known leftover of `f8159f1` (`Reports/2026-09-18_derived-column-semantics.md`) |
| `filter_months` as a continuation | Kadir | Drops rows, so it needs its own preservation rule; `operator.filter_months_applied` stays in `PENDING_VERIFIERS` until a parent table reaches the verifier |
| Known argument-level routing misses | Kadir (descriptors), Emir (measurement) | CP05, CP06, CP10, AN06, LG04, LG05: right tool, one wrong argument. Descriptor proposals in `docs/analysis/MIA_ANALYTICS_ROUTING_PROBE.md` were not applied |
| Q19 fixture host | Emre | The golden PNG is served from a personal GitHub raw URL (`EmreTutal/peanottsmor-q19-fixture`) |
| `docs/TOOL_CONTRACT.md` near line 628 | Kadir | Still says Q17-Q19 need their recipe and live smoke before W4 can close; they closed on 17 Sept |
| BDDK column id `1534` contract test | unassigned | The BDDK report endpoint is not a versioned public API; a source-change alarm was proposed and its existence is unverified |

## 4. Planned, not started

Plan text: [GENEL_CEKIRDEK_FINANS_FAZ_PLANI.md](GENEL_CEKIRDEK_FINANS_FAZ_PLANI.md) §7-§8. Owner: Kadir.

- **Faz 4, core/finance split.** The answer to the organizer's "must work for another domain"
  criterion. **4.1 is done** (`ee505f8`, full suite 1485 passed, 6 skipped): data-defined catalog,
  `SourceId`, verifiers bound to the run's root, energy canary (ARCHITECTURE §7). Remaining, in
  Kadir's order (handoff `88eed00`):
  1. **4.2 `RecipeDefinition`**: each recipe module declares spec, params, handler, plan template,
     verifier ids, verified-value extractor and claim renderer in one record; a loader rejects
     duplicates and missing parts at startup. Removes the per-script `if/elif` in
     `evidence/claims.py` (`render_verified_payload`, `add_required_caveats`),
     `verification/registry.py` (`verify_recipe_payload`) and `PLAN_TEMPLATES` in
     `orchestration/engine.py`. Behaviour-preserving, the full suite is the guard; largest item,
     do it in slices, generic recipes first.
  2. **4.3 finance pack**: move `DATASET_COLUMN_SERIES`, `DERIVED_COLUMN_LINEAGE`,
     `DERIVED_COLUMN_MEASURE`, `_DERIVED_UNITS` out of `analytics/column_semantics.py`, and the
     finance recipes and verifiers under `domains/finance/`; add an import-graph canary (core must
     not import finance). `_common.handoff_sha256` still falls back to the day-1 package when an
     active table has no `dataset_sha256`; make that fallback generic.
  3. **4.4** refusal text from registry categories (`orchestration/refusal.py:53` hard-codes a
     finance topic list).
  4. **4.5** KFE (`housing_price_index.py`) and Q21 (`mortgaged_sales_share.py`) reuse the generic
     append primitive; outputs byte-identical (equivalence tests exist).

  What a new session must know (Kadir): `publish(..., answer_status=)` exists only for the
  workflow finalizer, because workflow completion and the finding's evidence grade are separate
  axes; a ratio's `pct_change` is refused by design, its monthly change is `delta` in percentage
  points; every selectable change needs fixtures in `tests/fixtures/mia_selector_*` and a live
  probe (Emir); the selector menu is `registry.selectable()` (recipes plus workflows); medallion
  and catalog data files are byte-hashed and kept LF by `.gitattributes`; commits carry no
  co-author line.
- **Faz 5, routing scale.** Routing metadata, deterministic candidate narrowing, a two-stage
  selector only if measured better.
- **Lakehouse closure (removed plan of 19 Sept, `9c0c6b8`), unbuilt parts:** a `SourceAdapter`
  protocol with a second adapter (BDDK) and a schema-snapshot token; a public `discover_series`
  capability returning candidates with match basis; join candidates with a deterministic validator
  (keys exist in both schemas, observed cardinality equals expected, duplicate keys and
  many-to-many refused by default, explicit coverage policy, dropped periods computed in advance
  and written to evidence); a generic typed approval policy (`approve / edit / reject`); unified
  per-step states in the trace. Silver and Gold cover one series; every other series is read from
  handoff.
- **The security plan itself has no formal owner or reviewer** (its own header asks for one); Can
  audited and implemented against it on 19 Sept, but the assignment is a team decision nobody made.
- **Security items with no owner:** session/principal authorization on artifact reads and a
  feature-flag kill switch (both **P0** in the plan's own table, earlier mislabelled P2; corrected
  by Can on 19 Sept), token/cost budget, resume-token TTL and single use, Windows parser resource
  limits (POSIX-only today, timeout still applies), audit log. Accepted for a single local user;
  revisit if the app is ever exposed. Rate limit and concurrency cap are **built** (`fcbe73f`).
  Only S14 is genuinely post-hackathon. Seven of the ten test files
  proposed in `GUVENLIK_GUARDRAIL_PLANI.md` §12 do not exist.

## 5. Where the capability matrix lags the code

`CAPABILITY_MATRIX.json` (test-pinned, 17 Sept 18:00) says 9 supported, 2 guardrail, 10 blocked.
Later records show:

| Question | Matrix | Later record |
|---|---|---|
| Q03 | blocked | Works as two turns (`append_housing_price_index`, then `lagged_association`); rehearsed three times; 19 Sept result `weak_association` (`docs/DEMO_SCRIPT.md` Tur 4) |
| Q04 | blocked | `analyze_credit_deposit_ratio` implemented and verified offline (`2fd6456`); no live end-to-end record |
| Q09 | blocked | Ratio table 7/7 verifiers live, `change_point` continuation works, honest result `inconclusive` (`docs/DEMO_SCRIPT.md` Tur 5) |
| Q08 | blocked | Really open (section 3) |
| Q06, Q07, Q10, Q11, Q12, Q16 | blocked | Cut (ARCHITECTURE §10) |

The scope labels in `tests/fixtures/agent_questions_v1.json` (`out_of_scope_v1` for Q09, Q18, Q19)
are the 14 Sept lock, not a statement about current support.
