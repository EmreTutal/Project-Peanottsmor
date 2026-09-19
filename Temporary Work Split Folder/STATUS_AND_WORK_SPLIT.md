# Status and work split — 16 September 2026 (audited 19 September 2026)

Original snapshot written against `main` at `b3bb922`. Updated 17 Sept against `main@bd42930`. Freeze 19 Sept, submission 20 Sept 20:00, demo needs a live deployed app. Every "works" claim below is backed by a test file or a measured acceptance record; where a document says more than the code shows, the document is called stale.

**Update 2026-09-19 (Can):** hackathon deadline extended to 23 September. The freeze/submission dates above (19/20 Sept) are superseded; a revised calendar has not been written yet. "Demo needs a live deployed app" was already dropped independently on 18 Sept (T13-D005) — local `streamlit run`/CLI rehearsal is the accepted standard, unaffected by the extension.

**Current Kadir audit, 19 Sept:** T05, T01 and T06 are implemented and handed off; T23 C+ is
implemented and UI-proven. Can's review request for the Q09 continuation is closed by the merged
shared derived-column semantics implementation. Kadir's remaining code task is T08; CP11 needs a
routing-descriptor decision and measurement. T23 needs only the mentors' actual source for its
source-specific rehearsal. Full merged suite: **1365 passed, 6 skipped, 362 subtests passed**.
The dated narrative in section 1 is retained as the original planning snapshot; the task rows and
question table below carry the audited state.

## 1. Where we were in the original snapshot

The pipeline from a Turkish question to a verified table exists and is tested end to end: the model only picks a registered script and fills typed arguments, Python builds the table from the catalog, independent verifiers recompute every published number, and the answer sentence is composed from verified values only. Nine of the 21 acceptance questions are supported through the orchestrator today (Q01, Q02, Q05, Q13, Q14, Q15, Q18, Q19, Q21); Q17 and Q20 are verified guardrails (matrix: 9 supported, 2 guardrail, 10 blocked). The six required tools all exist as code, but only Lakehouse and the web URL recipes have questions behind them; the three analytics tools (change detection, anomaly, causality) are registered, verified and reachable under their public names, yet no question uses them because the one step they need, a ratio computed on a previous table (operator continuation: running a second registered computation on the previous table), has no execution path. KADIR's P1 recipes for Q03/Q04/Q09/Q08 have not landed; TICKET-D2-013 is still Blocked. Web URL questions are activated: Q18 is supported (live BIST gold PDF with PDF-reparse verifier), Q17 is a stock/flow guardrail (live BDDK Excel with reviewed GlobalSign CA in `WEB_CA_BUNDLE`; the TLS path works), Q19 is supported (live OCR plus dated public HTTPS PNG). Web search has only a fixture backend (T21 remains cut). Streamlit Community Cloud deployment (T13) is in progress; no public app URL has been sent to the team. Live routing through MIA is measured at 110/110 for the eight older recipes and 0 false accepts on 33 refusal cases, but never for the three analytics tools. T17 mentor answers are still formally open in `docs/YOL_HARITASI.md`.

**If we froze now the demo could show:** Q01 and Q02 as a two-turn continuation, Q05, Q13, Q14, Q15 as single verified tables with sources, Q18 as a verified BIST gold table, Q19 as a public-HTTPS OCR table, Q21 as a third turn on Q02, Q17 as the stock/flow Excel guardrail, Q20 as a clarification then an honest refusal, and any refusal explained in plain Turkish. It could show change detection or anomaly on a column of an existing table through the tool handlers, but not as a question a user types. It could not show causality on a real question or a team-circulated deployed app URL.

## 2. Done

| Component | What it does | Evidence | Known limit |
|---|---|---|---|
| Ingestion | Fetches BDDK and EVDS series into hashed raw folders with manifests. | `tests/test_ingestion.py`, `docs/analysis/D01_*`, `D02_*` acceptance JSON + validators | No retry, backoff or checkpoint; only 3 series gate-verified. |
| Dataset / handoff packages | Three checksummed packages: day-1 66-month table, full 21-question data, locked demo. | `tests/test_agent_question_*.py`, `scripts/validate_day1_handoff.py` run recorded in `DAY2_CURRENT_STATUS.md` | Data readiness is not product support (19 of 21 marked data-ready). |
| Catalog | Resolves a phrase to a series id with verdict exact / ambiguous / blocked / none; 40 ready series; column bindings. | `tests/test_series_resolution.py`, `test_lakehouse_binding.py`, `test_column_semantics.py` | Reviewed CSV, not an EVDS metadata inventory. |
| Contracts | Frozen Pydantic types for every module boundary; six public tool names. | `tests/test_contracts.py`, `test_orchestration_contracts.py`, `test_operator_contracts.py` | CSV shipped instead of Parquet; `preview` never built. |
| Artifact store / evidence | Immutable versions with table, result, evidence and selection files; answers composed from verified values only. | `tests/test_table_artifacts.py`, `test_claims_renderer.py`, `test_artifact_projection.py` | `ArtifactStore.load` refuses a table published by a tool (no `result.json`), so the graph cannot continue from a Lakehouse table. |
| Verification | Independent recompute per recipe; every registered verifier is bound to a plan or listed as pending with a reason. | `tests/test_verification.py` (registry closure), per-recipe verifier suites | Checks arithmetic, not whether the right recipe was chosen. |
| Orchestration / LangGraph | Phase guard, compiled plans, verify-before-publish, clarification interrupt and resume, refusal explanations. | `tests/test_orchestration_*.py`, `test_clarification_resume.py`, `test_w3_pipeline.py` | Runs exactly one step per question (`plan.steps[0]`); plans allow four but nothing uses it. |
| MIA selector | One JSON-prompt call at temperature 0; thinking disabled. | `docs/analysis/MIA_ROUTING_PROBE_V2.md` v6: 110/110 over 330 calls; `MIA_REFUSAL_PROBE.md`: 33/33 refused | Analytics tools never measured live; quota and concurrency limits unknown (D03 waiting). |
| Lakehouse tool | Builds a wide monthly or panel table from series ids and a window; refusals returned as tool results. | `tests/test_lakehouse_tool.py`, `test_lakehouse_binding.py`, `docs/analysis/W3_Q09_ACTIVATION.md` | No DuckDB layer exists despite the roadmap; tables are CSV. |
| Operators | ratio, delta, pct_change, rebase_index, deflate, filter_months, panel_hhi, each with a recompute verifier. | `tests/test_operators.py`, `test_operator_verification.py`, `test_pipeline_recipes.py` | Run only inside fixed pipeline recipes; cannot be applied to a previous table. |
| Web URL | Public HTTPS fetch with pinned IP, size and time caps, sandboxed parsing, OCR through MIA. | `tests/test_safe_fetch.py`, `test_web_tools.py`, `Reports/2026-09-16_safe-web-document-boundary.md`, `docs/analysis/W4_Q17_ACTIVATION.md`, `W4_Q18_ACTIVATION.md`, `W4_Q19_ACTIVATION.md` | Q18/Q19 supported; Q17 live Excel is a stock/flow guardrail with reviewed CA (`WEB_CA_BUNDLE`). |
| Web Search | Typed candidate list for series grounding, no evidence written. | `tests/test_web_*.py` | Fixture backend only; unconfigured search returns `inconclusive`. |
| change_detection | PELT mean shift with a stability band, regime column added. | `tests/test_change_point*.py`, `test_analytics_tools.py`, `Reports/2026-09-16_analytics-tools.md` | Monthly only; no question bound. |
| anomaly | Robust MAD score, seasonal cleaning for flows, regime-aware. | `tests/test_anomaly*.py`, `test_analytics_tools.py` | Level shifts flag many months unless change_detection ran first. |
| causality | Guards, cross-correlation, Granger, robustness reruns, five evidence grades, causal wording blocked. | `tests/test_lagged_association*.py`, `test_analytics_tools.py` | Needs 36 overlapping months; on 66 months the grade is usually capped at weak association. |
| UI | Streamlit page: question, clarification, trace, table, sources, warnings; `inconclusive` shown as information. | Manual check in `MVP_LIVE_SMOKE.md`; `tests/test_ui_state.py` covers helpers only | Charts hardcoded to housing credit and rate columns; nothing else is charted. |
| Deployment | Local `streamlit run` with `.env.example`. | README, `analysis/tickets/TICKET-T13-deployment.md` | Streamlit Community Cloud in progress; public URL not sent to the team. |

## 3. Question by question

| Q | Status | Missing piece (module) |
|---|---|---|
| Q01 | works | — |
| Q02 | works | — |
| Q03 | implementation and demo rehearsal work; recipe-family routing measurement pending | `append_housing_price_index@1.0.0` publishes Q02 as v3 with KFE and preserved parent cells; `lagged_association@1.0.0` accepts v3 under D2-D059. CAN rehearsed the split flow twice. KADIR's handoff is done; EMIR still owns the dedicated KFE recipe-family routing run. |
| Q04 | implementation works; dedicated routing measurement pending | `analyze_credit_deposit_ratio@1.0.0` publishes the verified ratio/change table. KADIR's implementation and handoff are done; EMIR owns the CDR fixture-family live run. |
| Q05 | works | — |
| Q06 | blocked | FX-share ratio pipeline, then causality (`analytics/recipes`). Data present. |
| Q07 | blocked | Deflate-then-causality pipeline for SME credit (`analytics/recipes`). Data present. |
| Q08 | blocked | Deflate-then-anomaly pipeline for card balances (`analytics/recipes`). Data present. |
| Q09 | works and rehearsed; dedicated routing measurement pending | `analyze_nonperforming_loan_ratio@1.0.0` plus derived-column continuation verified and rehearsed. KADIR's implementation/review is done; EMIR owns the NPL fixture-family live run. |
| Q10 | blocked | Securities-share ratio pipeline, then change_detection and causality (`analytics/recipes`). |
| Q11 | out of scope (recommend) | Weekly grain in analytics and a live search backend (`analytics`, `web/search.py`). |
| Q12 | out of scope (recommend) | Weekly grain in analytics (`analytics/recipes`). |
| Q13 | works | — |
| Q14 | works | — |
| Q15 | works | — |
| Q16 | blocked | Panel deflate by gold price, then anomaly; no panel deflate operator (`analytics/operators`). |
| Q17 | guardrail | Live Excel works with reviewed GlobalSign CA (`WEB_CA_BUNDLE`); the product claim is stock vs flow, not a TLS cut. Record: `docs/analysis/W4_Q17_ACTIVATION.md`. |
| Q18 | supported | Registered `analyze_bist_gold_web@1.0.0`; live table + EVDS overlap; PDF reparse verifier. Record: `docs/analysis/W4_Q18_ACTIVATION.md`. |
| Q19 | supported | Recipe `reconcile_ocr_credit_web@1.0.0`; live Unlimited-OCR match; dated public HTTPS PNG. Record: `docs/analysis/W4_Q19_ACTIVATION.md`. |
| Q20 | works (guardrail) | — |
| Q21 | works | — |

## 4. Remaining work

Difficulty: Easy under 2 hours for someone who knows the module, Medium half a day, Hard a day or more or a design decision. Owner profiles: data, lakehouse-operators, orchestration-runtime, analytics, web, UI-deploy, docs-demo.

| ID | Task | Why it matters | Module / files | Diff. | Risk | Depends | Owner |
|---|---|---|---|---|---|---|---|
| T01 | **KADIR scope and handoff done 19 Sept.** Q09 (`NPL / total credit`) and Q04 (`total credit / total deposits`) publish verified ratio/change tables; Q09 reconciles pay/payda contributions. Derived columns now continue through all three analytics tools via shared semantics. | Two honest multi-turn questions without T02/T04; EMIR owns the remaining dedicated recipe-family routing measurement. | `analytics/recipes/`, verification, registry, `engine.py` | Medium | Low | — | lakehouse-operators |
| T02 | **Done 19 Sept (narrow), reopened after the freeze was cancelled; Kadir.** `apply_operator_to_active_table@1.0.0` runs ratio / delta / pct_change / rebase_index / deflate on any monthly active table and publishes parent + one verified column; Faz 2a `append_catalog_series_to_active_table@1.0.0` appends catalog series by month. Q01 → TÜFE → deflate reproduces Q02 in all 60 months. Live: OP 6/6, OPR 4/4, APP 6/6, no regression; open routing items N47, N35, CP11 do not involve these recipes. See `analysis/tickets/TICKET-T02-operator-continuation.md`. | Generic core instead of per-question recipes; the brief's general-purpose criterion. | `analytics/recipes/operator_continuation.py`, `append_catalog_series.py`, `verification/operator_continuation.py`, `append_series.py` | Hard | Med | T03 | lakehouse-operators |
| T03 | **Done 17 Sept.** `ArtifactStore.load` accepts tool-published tables (`metadata.json`) as the active artifact. | Lets the graph continue from a Lakehouse table; needed by T02 and any Lakehouse-first demo. | `evidence/artifacts.py`, `orchestration/execution.py` | Medium | Low | — | orchestration-runtime |
| T04 | Multi-step plans in the adapter: run every compiled step, not only `steps[0]`, passing each published version to the next. | Q03 as one question instead of two turns; every W3 chain. | `orchestration/langgraph_adapter.py`, `engine.py` | Hard | High | T03 | orchestration-runtime |
| T05 | **Done 17 Sept.** D2-D059 locks the demo slice as "add house price index, then lagged association with `claim_level=causal`". Robust evidence maps to `causal_claim_not_identified`; weaker outcomes retain their verified lower grade. | Q03 scope is resolved without claiming a causal effect or the full D2-002 design. | `docs/analysis/DAY2_DESIGN_DECISIONS.md`, `TICKET-D2-013` | Easy | Low | — | analytics |
| T06 | **KADIR scope and CAN demo handoff done 19 Sept.** `append_housing_price_index@1.0.0` preserves Q02 byte-for-byte, adds reviewed KFE, publishes v3, and passes that table to the causal-level lagged-association turn; CAN rehearsed it twice. | Turn 3 works; only EMIR's dedicated KFE recipe-family routing measurement remains. | `analytics/recipes/`, verification, registry, `engine.py` | Medium | Low | T05 | lakehouse-operators |
| T07 | **Analytics-tool probe done:** 30/30 correct tool, 26/30 correct tool + arguments, refusals 7/7. The dedicated KFE/CDR/NPL recipe-family live run and CP11 follow-up remain. | KADIR's script-id handoff is complete; remaining measurement and record update belong to orchestration-runtime. | `scripts/probe_mia_*`, `docs/analysis/MIA_ANALYTICS_ROUTING_PROBE.md` | Medium | Med | MIA key | orchestration-runtime |
| T08 | **Not done; still assigned to KADIR as of 19 Sept.** Deflate-then-anomaly pipeline for credit-card balances. | Unblocks Q08, the one anomaly question on monthly data. | `analytics/recipes/` (model on `real_housing_credit_index.py`) | Medium | Low | T01 | lakehouse-operators |
| T09 | **Declared out 18 Sept** (registry growth measured to hurt Q21 routing; not in the demo script). Q10 pipeline: securities over total assets, then change_detection and causality against the policy rate. | A second multi-step analytics question if time allows. | `analytics/recipes/` | Medium | Med | T01 | lakehouse-operators |
| T10 | Q18 registered PDF table extractor and unit/period verifier. **Done 17 Sept evening (PDF reparse).** | The only web URL question with a working fetch and parse. | `web/parsers`, `analytics/recipes/`, `verification/` | Medium | Med | — | web |
| T11 | Q19 OCR reconciliation flow registered and smoked once against live MIA OCR. **Done 17 Sept evening** (dated public HTTPS PNG). | Shows image input; reconciliation verifier already exists. | `web/ocr.py`, `analytics/recipes/`, `verification/` | Medium | High | MIA key | web |
| T12 | UI: chart any numeric column of the active table by its month key, with regime and anomaly columns as overlays. | Analytics results are currently a table only; the demo needs the picture. | `ui/app.py` | Medium | Low | — | UI-deploy |
| T13 | Deploy on Kloudeks or a VM: Dockerfile, Streamlit config, secrets from environment, public URL, outbound HTTPS check to MIA, BDDK and EVDS. | The demo requirement; nothing exists today. | new `Dockerfile`, `.streamlit/config.toml`, README | Medium | High | — | UI-deploy |
| T14 | Clean-clone install on a fresh machine with `[ui,orchestration,web]`, statsmodels 0.15, full suite green. | Submission is "package opens and runs". | README, `pyproject.toml` | Easy | Low | — | UI-deploy |
| T15 | Demo script: seven turns, expected sentences, what to point at; two rehearsals on the deployed URL. | Live demo without a script is the top failure risk. | `docs/DEMO_SCRIPT.md` | Medium | Low | T13 | docs-demo |
| T16 | Architecture diagram and submission package: README, data definitions (catalog CSVs and schema), evidence walkthrough, capability matrix. | Required deliverables; docs currently drift from code. | `docs/`, README | Medium | Low | — | docs-demo |
| T17 | Mentor answers for the five open questions (EVDS scope, causality expectation, demo internet, `inconclusive` as success, XTUMY). **Still open** in `docs/YOL_HARITASI.md` as of 17 Sept (overdue vs 16 Sept send). Venue-internet working assumption is only in `Reports/2026-09-17_w4-live-activation.md` (outbound HTTPS; recorded W4 runs as fallback), not in the roadmap. | Two of them decide scope for Q03 and the web tools. | `docs/YOL_HARITASI.md` | Easy | Med | — | docs-demo |
| T18 | **Done 17 Sept.** Decide DuckDB: skip for this submission and correct the roadmap, file layout and gate G2 text. | Removes a false claim from the package; no code needs it. | `docs/YOL_HARITASI.md`, `docs/VERI_DOSYA_YAPISI.md` | Easy | Low | — | docs-demo |
| T19 | **Emir, scheduled for the freeze day (deadline moved +3 days on 18 Sept).** Re-align capability matrix, status doc and ticket index to the final commit. **As of 17 Sept** the matrix `as_of` is `2026-09-17T18:00:00+03:00` with Q18 supported; freeze alignment to the tagged commit still belongs on 19 Sept. | Was dated at `af5aa5a` on the 16 Sept sheet. | `docs/analysis/CAPABILITY_MATRIX.json`, `DAY2_CURRENT_STATUS.md` | Easy | Low | all | docs-demo |
| T20 | Weekly support for Q11 and Q12. Recommendation: out. | Would need weekly alignment operators and a weekly mode in all three tools. | `analytics/` | Hard | High | — | analytics |
| T21 | Live web search backend. Recommendation: out. | No backend chosen; network rules at the venue unknown. | `web/search.py` | Hard | High | T17 | web |
| T22 | Live Q17 through the BDDK Excel endpoint. **No longer out as TLS failure:** live fetch works with reviewed GlobalSign CA (`WEB_CA_BUNDLE`). Product claim is the stock/flow guardrail, not a flow number. | Certificate chain is no longer the live story; `docs/analysis/W4_Q17_ACTIVATION.md`. | `web/` | Medium | High | — | web |
| T23 | **Done 2026-09-19 as C+ bounded generic onboarding.** A reviewed catalog series or one explicitly described public HTTPS monthly series can become a verified active table without a question-specific recipe. External semantics execute only after the user's confirmation; existing generic analytics and charting then reuse the table. T02/T04 remain cut. Real UI proof: FRED UNRATE CSV → confirmation → 69-row table → 3/3 verification → generic chart. | Meets the new-source requirement without reopening autonomous planning. | `analytics/recipes/*series*.py`, `orchestration/`, `web/fetch.py`, `ui/app.py`, flexible-series verifiers | Medium | Low | Only the mentors' actual URL/labels for source-specific rehearsal | recipes + orchestration-runtime + UI-deploy |

## 5. Cut list

- T20 weekly support: two tools and an alignment operator for two questions in two days is not affordable.
- T21 live web search: no backend chosen, no venue network answer (T17 still open); the fixture path already refuses honestly. Keep cut.
- T22 Q17 live Excel: no longer out as TLS failure. Live fetch works with reviewed GlobalSign CA (`WEB_CA_BUNDLE`); the demonstration is the stock/flow guardrail.
- T04 generic multi-step plans: high risk on the adapter two days before freeze; the two-turn form covers the demo. Keep as post-submission work.
- T02 generic operator continuation: same reasoning; T01 covers the demo questions.
- Q06, Q07, Q16: each is one more pipeline recipe with little demo value over Q09, Q08 and Q10.
- D2-002 to D2-005 scientific chain: out of reach before the 20th; T05 locks the smaller slice instead.
- Ingestion retry and backoff: not on any demo path.

## 6. Task groups and the four payloads

The seventeen kept tasks fall into five groups by the folders they touch and the knowledge they need. Effort is scored Easy = 1, Medium = 3, so the payloads can be checked to be equal. Total kept effort is 41 points, so each payload is about 10.

### 6a. Groups

| Group | Working logic | Folders and files | Tasks | Points |
|---|---|---|---|---|
| G1 Recipes and registration | Write a pipeline recipe, its verifiers and plan template; register it; export the registry. Same pattern four times. | `analytics/recipes/`, `verification/`, `scripts/registry.py`, `orchestration/engine.py`, `config/scripts/registry.v1.json` | T01, T06, T08, T09 | 12 |
| G2 Runtime and routing | Make the graph continue from tool tables and prove the model routes to the analytics tools; verify the new questions on the running app. | `evidence/artifacts.py`, `orchestration/execution.py`, `llm/`, `scripts/probe_mia_*`, `docs/analysis/MIA_*` | T03, T07 | 6 |
| G3 Web activation | Register the PDF and OCR flows behind the safe fetch, with a verifier each. | `web/parsers`, `web/ocr.py`, `analytics/recipes/`, `verification/` | T10, T11 | 6 |
| G4 UI and deployment | Charts, container, server, public URL, clean install. | `ui/app.py`, new `Dockerfile`, `.streamlit/`, README, `pyproject.toml` | T12, T13, T14 | 7 |
| G5 Decisions, documents, demo | Design decisions, mentor answers, matrix and status alignment, diagram, submission package, demo script. | `docs/`, `docs/analysis/`, `analysis/tickets/`, README | T05, T15, T16, T17, T18, T19 | 10 |

### 6b. Four equal payloads

Groups stay whole where they fit. G1 is too large for one person and G5 is only documents, so one recipe and the two documents that feed the recipes move: the Q03 slice decision (T05) goes with the recipes it unblocks, the optional Q10 recipe (T09) goes to the runtime owner who will be verifying the new questions anyway, and the small alignment documents (T18, T19) go with the runtime work they describe.

| Payload | Owner profile | Tasks | Points | Order |
|---|---|---|---|---|
| P1 Recipes | lakehouse-operators + analytics | T05 Q03 slice decision, T01 ratio pipelines (Q09, Q04), T06 house price index recipe, T08 credit-card anomaly pipeline | 10 | T05 → T01 → T06 → T08 |
| P2 Runtime | orchestration-runtime | T03 tool-table loading, T07 live routing for the three tools, T09 Q10 pipeline (optional), T18 DuckDB decision text, T19 matrix and status alignment | 11 (8 without T09) | T03 → T07 (after P1's T01 and T06 are registered) → T09 → T18 → T19 |
| P3 Web and package | web + docs-demo | T17 mentor answers, T10 Q18 PDF extractor, T11 Q19 OCR smoke, T16 architecture diagram and submission package | 10 | T17 → T10 → T11 → T16 |
| P4 Ship and show | UI-deploy + docs-demo | T13 deployment with public URL, T12 UI charts, T14 clean install, T15 demo script and rehearsals | 10 | T13 → T12 → T14 → T15 |

Hand-offs between payloads: P1 tells P2 as soon as T01 and T06 are on `main`, because T07 measures routing against the registered descriptors; P4 tells everyone when the URL is up, because the 18 Sept rehearsal and P2's verification run there; P3's T16 is last and takes the final states from all four.

**Critical path, in order:** T05 → T01 → T06 → T07 → T13 → T15, spread over P1, P2 and P4. T01 gives one multi-step question (Q09 as ratio table then change_detection) by the 17th; T06 gives Q03 end to end as a third turn on Q02 by the 18th; T07 proves the model routes to them; T13 puts it behind a URL; T15 makes it repeatable on stage.

## 7. Day plan

**16 Sept, end of day (plan).** T05 decision written. T01 branch started with the NPL ratio recipe running in a test. Deployment target chosen and a VM or Kloudeks slot requested. Mentor questions sent (T17). DuckDB skip decided.

**Actual 16 Sept.** T17 was not closed: the five mentor questions remain listed as open in `docs/YOL_HARITASI.md`. Do not treat the W4 venue-internet assumption as a mentor answer.

**17 Sept, end of day (plan).** Q09 and Q04 answer as two turns on a laptop with all verifiers green. Q02 table accepts the house price index column (T06). Tool tables load as active artifacts (T03). App reachable on a public URL with MIA and data sources reachable from it (T13). Charts show any numeric column (T12).

**Actual 17 Sept (evening close).** TICKET-D2-013 is still Blocked; T13 Streamlit Community Cloud is in progress and no public *app* URL has been sent. What did land: T10 Q18 closed with PDF reparse; T11 Q19 closed with dated public HTTPS PNG; Q17 live Excel as a stock/flow guardrail. Matrix: 9 supported, 2 guardrail, 10 blocked.

**18 Sept, end of day (plan).** Q03 runs end to end as Q01 → Q02 → house price index → causality, graded, on the deployed URL. Live routing for the three tools measured and recorded (T07). Q08 answers (T08). Q18 extractor merged (T10) and Q19 smoked once (T11) or both declared partial. Clean install passes (T14). First full rehearsal done. Feature work stops at 18:00. T10/T11's 18:00 criterion already landed early on 17 Sept; do not read the rest of this line as done.

**19 Sept, freeze.** Only fixes from the rehearsal. Capability matrix, status doc, README and diagram match the frozen commit (T16, T19). Second rehearsal on the deployed URL with the demo script (T15). Tag the release candidate.

**20 Sept.** Morning: re-run the full suite and the narrow eval on the tagged commit, re-check the URL and outbound access, secret scan. Submit before 20:00. Do not touch `main` after the tag.
