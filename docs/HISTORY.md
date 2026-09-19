# History, 7-19 September 2026

## How to read this

This is the chronology of the project from the first commit to `main@4f8ed95` (19 Sept 2026,
13:26 +03). It replaces the planning documents, work-split files and closed tickets that were
removed in the documentation cleanup of 19 September. Every entry cites a commit hash, a record in
`docs/analysis/`, or a report in `Reports/`. A path marked *(removed)* no longer exists in the
tree; read it with `git show 4f8ed95:"<path>"`. People are named by first name: **Kadir** (git
`llelus`: recipes, catalog, registry, orchestration), **Emir** (git `Riwex` / `Emir Ceylan`:
analytics tools, orchestration runtime, live probes), **Can** (git `CanYuzbey`: data lead, UI,
demo script, security audit), **Emre** (git `EmreTutal`: web/URL/OCR tools, repository
maintenance). Attribution follows git authorship; where a record names a different owner, both
are given. Times are local (+03). Test counts are quoted exactly as each source gives them; they
were measured on different machines and branches and do not form one series (see "Where the
records disagree"). Question ids Q01-Q21 refer to `tests/fixtures/agent_questions_v1.json`.
Current architecture: [ARCHITECTURE.md](ARCHITECTURE.md). Open items: [OPEN_WORK.md](OPEN_WORK.md).

## Before the first code: 7-12 September

- **7 Sept. Kickoff.** Theme "Agentic Data Analytics / Lakehouse Agent Builder". Requirements as
  summarized in ARCHITECTURE §2: mandatory lakehouse with bronze/silver/gold-style layers; six
  tools; BDDK + EVDS data for 2021-01..2026-06; live demo with inputs given on the day; only
  Kloudeks-hosted open models through the MIA API; no fine-tuning; local installation acceptable;
  code is read and scored, including for security. Calendar announced: online work 7-20 Sept,
  top ten on 5 Oct, final on 17 Oct; 60 teams. Source: [`Acilis_Konusmasi.md`](../Acilis_Konusmasi.md)
  (transcript committed by Emre on 16 Sept; the primary source for the jury requirements).
- **8 Sept.** Emre creates the repository (`3645ee1`).
- **11 Sept, Kadir.** Coordination plan and architecture decisions A01-A10 written as proposals
  for "four average CS students, capacity unknown": Parquet + DuckDB + Python, SQLite for
  sessions, LanceDB only if measured, work packages WP0-WP7, internal target 20 Sept 20:00 against
  a deadline of 21 Sept 00:00 (`c4be2af`; `HACKATHON_KOORDINASYON_PLANI.md`,
  `docs/MIMARI_KARARLAR.md` *(both removed)*). Eight unassigned 48-hour task sheets were added and
  removed eight minutes later for revision (`c4be2af`, `92e4a62`). Directory scaffold with
  `raw / normalized / curated` data layers (`2b3cfc8`). EVDS codes `TP.KTF12`, `TP.KFE.TR`,
  `TP.FE25.OKTG01` checked against the EVDS3 catalog (`docs/ILK_VERI_CEKIMI.md` *(removed)*).
- **11-12 Sept, Can.** Day 2 design register opened 11 Sept 22:40; D2-D001..D004 approved 12 Sept
  03:33-04:43: goal is verified task success across datasets; typed plan plus controlled state
  graph, not free ReAct (`docs/analysis/DAY2_DESIGN_DECISIONS.md`). Benchmark proposal D2-D005-H1:
  3 domains, 6 datasets, 15 cases, sealed Track A of 11
  (`docs/analysis/DAY2_HYBRID_BENCHMARK.md` *(removed)*). It was never built.
- **12 Sept, Kadir.** `docs/DEEPAGENTS_VE_KUCUK_MODEL_DERSLERI.md` *(retained as a research record, 76 KB)*: a study of
  DeepAgents, DB-GPT and DataFoundry. What survived into the code: narrow the model's decision
  space to one selection; a prompt is not a security boundary (a local `deepagents==0.6.12` test
  ran `CREATE TABLE` through a "SELECT only" tool); no open-ended tool loop; phase-level action
  guards and a runtime completion policy (pattern taken from DataFoundry); validation and evidence
  binding as automatic post-steps (`127ca86`). The document assumed a "Qwen 8B class" model; the
  model actually served is `Qwen3.8-27B`.

## 13 September

- **Kadir, 15:38.** Typed contracts, immutable raw ingestion with secret-free SHA-256 manifests,
  phase guard and completion policy, BDDK monthly and EVDS parsers. 30 tests (`c597aa7`).
- **Emir, 15:39.** First version of the tool result envelope contract, `docs/TOOL_CONTRACT.md`
  (`58198a1`).
- **Kadir, 16:26. Decision: LangGraph adopted** as the orchestration runtime; `phases.py` stays as
  domain policy, not as an engine (`9ad8384`; `docs/YOL_HARITASI.md` *(removed)*).
- **Can, 18:56.** Day 1 handoff package: 66 complete months 2021-01..2026-06, BDDK weekly reduced
  to monthly by the last available week, `data/handoff/day1/p0_monthly_dataset.csv`; the
  housing-causal-analysis skill under `.agents/` (`21098a4`).
- **Kadir, 19:10-19:28.** Canonical 20-question suite (`a0956d7`); script registry plan
  (`208d81c`). **First CRLF incident:** the handoff files were written CRLF locally but committed
  LF, so a clean checkout reported "dataset hash mismatch". Fix: the validator checks every package
  file against the package's own `CHECKSUMS.sha256`; `input_manifest.json` keeps the upstream hash
  as provenance and must not be "fixed" (`7e91ee5`).
- **Kadir, 20:20-21:04.** Public tool names separated from versioned script ids (`7bb9cd7`). Plan
  section deriving phase permissions from the registry (`46232e8`); this was never built, the
  table in `orchestration/phases.py` is still hand-written. `ToolStatus` alias dropped
  (`2cb71b4`). Single-script MVP plan M00-M12 (`c45e136`; `docs/TEK_SCRIPT_MVP_PLANI.md`
  *(removed)*).
- **Can, 21:07-21:38.** Day 2 housing analysis design v1.0 locked (`7ede0b0`). **Reversal
  before lock:** D2-D020 (sum of three local-projection log coefficients, approved 20:40) was
  superseded by D2-D026 (approved 21:07) because a result-blind audit found that the sum is not a
  percentage change of arithmetic three-month sales; the primary endpoint became
  `log(sales[t+1]+sales[t+2]+sales[t+3])`, maximum common sample 61 rows
  (`docs/analysis/DAY2_PRELOCK_COMBINATION_REVIEW.md`). Tickets D2-001..D2-009 and the first status
  document (`d8874da`, `a6b892c`).
- **Kadir, 23:07.** Two-recipe single-pass MVP: Q01 (housing credit and rate) and Q02 (deflate the
  active table) (`51f8760`).
- **Kadir, 23:48. M00 live selector probe and two decisions** (`8946a66`,
  `docs/analysis/MIA_SELECTOR_PROBE.md`):
  - **Thinking disabled.** MIA serves Qwen3 with reasoning on and bills thinking tokens against
    `max_tokens`. With a 512-token budget the response was `finish_reason=length`,
    `reasoning_tokens=512`, empty content; at 4096 the same. The selector now sends
    `enable_thinking=False`.
  - **`json_prompt` chosen.** `response_format=json_schema` returns HTTP 200 with an empty
    `choices` list; tool calling returns no tool call; vLLM `guided_json` is accepted but does not
    constrain the output. Prompt-only JSON is the only mode the endpoint serves.
  - Result over 50 phrasings: parse 50/50, correct recipe and arguments 48/50, p50 0.62 s, p95
    2.47 s. One miss dropped an explicitly stated reference month (`base_month=null`) and would
    have deflated silently against the last month; the fallback is now reported in summary,
    warnings, answer and evidence. Format repair stays off because parsing never failed.
    `.env` at the repo root is loaded by `Settings`.

## 14 September

- **Kadir, 00:23-01:29.** Bounded L3 orchestration plan with waves W-1..W5
  (`docs/L3_COK_ADIMLI_ORKESTRASYON_PLANI.md` *(removed)*; `2a4a942`, `4ea12d6`). Its argument for
  few model decisions: three decisions at 96 % each give about 88.5 %. Reference-month extraction
  gap closed with a fixture of month expressions (`164d43d`, `fa35340`, `8e8e289`).
- **Can, 01:48.** Day 2 Gate 0 verified: 66 rows, dataset sha `27af3b28...` (`f0d2871`).
- **Kadir, 02:05. LangGraph Q20 spike: PASS.** Interrupt, process restart and resume across two
  PIDs; pins `langgraph==1.2.11`, `langgraph-checkpoint==4.2.0`,
  `langgraph-checkpoint-sqlite==3.1.1`; `thread_id = run_id`. **Reversal:** checkpoint/resume moved
  from "later" to mandatory in the MVP; no custom state machine
  (`7f1eb36`, `8c92bb6`, `docs/analysis/LANGGRAPH_Q20_SPIKE.md`).
- **Kadir, 02:42. W0 live smoke: PASS** on `8c92bb6`. Q01 golden: 60 rows, 32 months with a
  falling rate, 4 of them without rising credit (2021-02, 2021-05, 2023-12, 2024-01), stock
  276870.67 -> 673903.45 million TL. Q02: base 2024-06, artifact v2 with parent v1
  (`c5c62f2`, `docs/analysis/MVP_LIVE_SMOKE.md`).
- **Kadir, 03:05-04:11. W1 and W2.** Orchestration contracts and decision core (`ef31d20`);
  persistent LangGraph orchestration with four guarantees: process restart, duplicate command
  replays with zero selector calls, revision conflict, node re-entry. "160 passed in 83.41s" (W1
  had 116) (`86bb313`, `docs/analysis/W2_GRAPH_ACCEPTANCE.md`).
- **Kadir, 04:30.** Suite scoped to 21 questions with a `scope_lock`: Q01, Q02, Q20, Q21 locked,
  Q03 gated to 18 Sept 18:00; scope locked "by verifiable capability, not data volume"
  (`546f071`, fixture `scope_lock`).
- **Kadir, 15:34-15:56. W3: verification and clarification layer accepted.** Answers rendered
  from bound `VerifiedValue` records; reference-month constraint gates; Q20 (BIST100 vs XTUMY)
  clarified without a download or a selector call. "294 passed, 80 subtests"
  (`38a2073`, `2156bc4`, `docs/analysis/W3_ACCEPTANCE.md`).
- **Can, 20:38-23:03.** Locked agent-question handoff, then data for all 21 questions
  (`771b882`, `3160dc7`).
- **Kadir, 20:49-21:17.** Artifact inspection; `single_pass.py` removed and `answer_question`
  exposed from the LangGraph adapter (historical "W4"); run trace, debug panel and narrow
  evaluation (historical "W5"): live Q01 ok 2510 ms, Q02 ok 964 ms, Q20 clarify 74 ms, Q21
  `not_implemented`. "333 tests and 86 subtests" (`3ad684e`, `ee57d7c`, `995c1cf`,
  `docs/analysis/MVP_NARROW_ACCEPTANCE.md`). Deterministic series resolver with verdicts
  exact/ambiguous/blocked/none: "359 tests and 125 subtests" (`a4b5a3d`).
- **Kadir, 20:54.** Security and guardrail plan written
  (`docs/GUVENLIK_GUARDRAIL_PLANI.md`, `6204a5f`). No item of it entered the task table until the
  audit of 19 Sept.

## 15 September

- **Kadir, 02:10-02:44. Catalog bindings.** Can's packages imported with CRLF bytes pinned by
  checksum (`2e1142a`). `series_bindings.csv`, `datasets.csv`, `series_registry_full_v1.csv`
  generated; the catalog grows from 13 to 52 series with two trust levels. **Finding:** the two
  BDDK housing-loan series (monthly bulletin month-end vs weekly bulletin last Friday) disagree in
  all 66 months (mean 315 m TRY, max 5,067 m; correlation of predicted to actual alignment bias
  +0.771) and are registered separately rather than reconciled. New refusal
  `series_not_materialised`. FinTürk read as an entity-keyed panel with outer joins. A
  parenthetical in a series name no longer creates a match (`1b06c55`).
- **Can, 03:17-04:02.** OCR fixture served from a local HTTP server instead of a private GitHub
  raw URL (`5891e48`); 21-question rollout locked (design v1.1, D2-D028: all 21 questions are the
  acceptance target, activated in verified waves; tickets D2-010..D2-015) (`ea492f1`);
  **Q21 activated** (`37b6a82`).
- **Kadir, 11:31-12:28. Tool envelope, then the Lakehouse tool.** The boundary landed with no
  tool behind it on purpose (`d0860ef`). Verifier `lakehouse.frequency_rule_applied` recomputes the
  aggregation rule: the published monthly value equals the month's last weekly observation in 66
  of 66 months and the month's mean in 0 of 66 (`852a8c9`). Q01 reads through the catalog; all 65
  rows and the dataset sha unchanged (`f2c66d4`). Lakehouse tool: series ids plus a month window,
  no query language (`3876376`). `publish_table` for non-recipe producers with `metadata.json`
  (`5b1a612`). Phase guard: the tool may run in grounding but publish only in execution
  (`b14b639`).
- **Kadir, 15:47-17:49. Operator library.** `DerivedColumn` contract (`fee047e`); delta,
  pct_change, rebase_index with measure-type rules: pct_change of a rate or ratio is refused
  (`b2b692e`); independent recomputation that imports nothing from the producer (`e5c22a8`); one
  artifact version per operator step (`d2dd268`); ratio, filter_months, deflate, and Q02 moved onto
  `deflate@1.0.0` with CPI now read through the lakehouse (`38a0dc3`, `446a469`); two registered
  pipelines `housing_credit_share` and `real_housing_credit_index` (`499330a`). Merge of Can's
  activations: "644 passed" (`e9ae497`). Kadir's report gives 677 tests + 359 subtests for the day
  (`Reports/2026-09-17_kadir-report.md`).
- **Kadir, 16:39. D-gates closed** as far as they can be: D01 (BDDK, 66 rows, TP+YP-Toplam deltas
  -1:4, 0:52, +1:10), D02 (EVDS `TP.KTF12`, 288 observations, one out-of-window observation
  2026-07-03), D03 measured (embedding dimension 4096, vision and OCR work, 2/2 concurrent calls)
  but provider limits unknown, D04 window fixed at 66 months and the old 2021-08..2026-07 default
  retired, D05 contract index and review policy. D03 and D04 remain `waiting_external`
  (`e48be56`, `docs/analysis/D0*_*.json`, `D_GATE_STATUS.json`).
- **Can, 15:09-16:46. Q05 and Q13 activated** (design v1.2-v1.3; `4d3674a`, `3768e5b`). Roles
  assigned (`5955b56`); operator integration locked as v1.4, D2-D038 (`aaccf4c`).
- **Kadir, 17:04.** Five gaps in the D-gate evidence assigned to Can; chiefly that D01 proved the
  month-end series while Q01 publishes the weekly one (`abddaa3`).

## 16 September

- **Can, 00:29-01:40.** Q01's weekly BDDK source accepted separately: 286/286 weeks, 66/66 months
  (v1.5, D2-D039; `ac2298e`, `D01_Q01_BDDK_WEEKLY_ACCEPTANCE.json`). **Q14 activated** (v1.6);
  TÜİK population is annual, so the 2026-Q2 robustness branch is `not_testable`, with no
  interpolation (`4e7782d`, `docs/analysis/Q14_TUIK_POPULATION_ASSESSMENT.md`).
- **Kadir, 14:24.** Demo-day test questions, `docs/TEST_SORULARI.md` (`23479d1`, `ba42932`).
- **Emre, 14:41-14:42.** Reproducible question handoff restored; clarification tokens made
  CLI-safe; **safe web document boundary**: 2 redirects, 15 s, 10 MiB / 25 MiB, web tests 0 -> 22.
  Diagnostic run: the BDDK Excel host failed certificate-chain validation; TLS was left on and the
  endpoint blocked (`19ee382`, `872df07`, `098fbea`,
  `Reports/2026-09-16_safe-web-document-boundary.md`).
- **Kadir, 14:43.** Refusals explained instead of printing error codes: fixed wording table in
  `orchestration/refusal.py`, not generated prose (`6b51283`).
- **Kadir, 15:02-16:54. Routing measured in both directions.**
  - Refusal arm, 6 recipes: 25/25 refused, zero false accepts, near-miss 12/12, p95 0.57 s
    (`2a3b405`, `f2c1ac2`, `docs/analysis/MIA_REFUSAL_PROBE.md`).
  - Accept arm, 8 recipes: 109/110 on the first pass; Q05, Q13, Q14, Q21 and both pipelines 10/10
    each (`c746679`, `docs/analysis/MIA_ROUTING_PROBE_V2.md`). The one miss, Q01V21, was not a
    flake: "oranı" collided with `housing_credit_share`, registered after M00.
  - Descriptor fix (`5a5be31`): an exclusion sentence turned the wrong accept into a wrong refusal
    3/3 (reverted); rewording for fluency broke Q01V22 5/5 (reverted); a two-word unit edit fixed
    both 5/5. Four full runs at temperature 0 gave 109, 108, 106, 110, so single-pass totals are
    not compared; a change is judged by repeating the affected case.
  - With three repeats: refusal arm 33/33 over 99 calls, nothing unstable (`b60acc3`); accept arm
    110/110 over 330 calls (`5264420`). Correction recorded: "untouched is not unaffected", a
    descriptor set is one object.
- **Emre, 15:36.** Phase 0 source of truth: `docs/analysis/CAPABILITY_MATRIX.json` created as the
  single per-question status record (`15ca711`).
- **Emir, 16:02-16:33. Analytics tools** `change_point`, `anomaly`, `lagged_association`
  (`a4a93d4`, merged as PR #3 `d7563ee`; `Reports/2026-09-16_analytics-tools.md`). change_point is
  PELT on the standardized series, **rerun at 0.5x and 1.5x the penalty**; a break is reported
  only if it survives all three. Reason for the band: "Doubling dropped breaks that PELT keeps at
  every penalty up to 1.6 times." On real data: the loan rate has one stable break at 2023-07;
  rate vs stock is a weak association. Tests 333 -> 527 on the branch.
- **Kadir, 17:19.** Main green after that merge: `verbose` argument dropped for statsmodels 0.15
  (38 tests), manifest writer made LF on Windows, 25 new refusal sentences, and an
  `UNMEASURED_RECIPES` list so an unmeasured recipe fails a test. "1013 tests pass" (`af5aa5a`).
- **Emir.** First Lakehouse-to-change_detection run at `d7563ee`: BLOCKED. `ratio@1.0.0` is an
  operator and cannot be selected as a recipe; `ArtifactStore.load` cannot load tool tables
  (`docs/analysis/W3_Q09_ACTIVATION.md`, `026a054`).
- **Q15 implemented twice.** Can's version (`e400d0b`, 17:07, decisions D2-D050..D063 approved one
  by one, v1.7 locked 16:35) and Emre's (`9d97b31`, 20:51;
  `Reports/2026-09-16_q15-sector-concentration.md`; 1,025 tests + 360 subtests on `af5aa5a`).
  Reconciled on 17 Sept.
- **Can, 17:32-17:35.** Day 2 feature mart materialized: 66 x 42, 61-row primary sample, run
  `20260916T173242` (`fbbe11b`, `d09f9e9`).
- **Emre.** Status note of the day (`PROJE_DURUMU_..._2026-09-16.md` *(removed)*): 8 of 21
  behaviours active (Q01, Q02, Q05, Q13, Q14, Q15, Q21 computed, Q20 guardrail).

## 17 September

- **Emir, 00:34.** Analytics column semantics resolved from the catalog; public `anomaly`,
  `change_detection`, `causality` tool handlers; inconclusive results shown as information, not as
  an error (`e04374a`, `10ae05a`, `a5e1a80`, `b3bb922`). Tool-published tables become loadable as
  the active artifact, closing the second Q09 blocker; suite 1042 -> 1052
  (`Reports/2026-09-17_tool-table-continuation.md`; the commit `99cd2e6` reached main on 18 Sept).
- **Can, 01:01.** Day 2 descriptive diagnostics, run `20260916T180000`: 234 statistic rows, 28
  correlations, ADF/KPSS, four figures; raw correlation -0.448, descriptive only (`6fb74b0`,
  `Reports/2026-09-17_day2-scientific-pipeline.md`). **This is where the housing scientific track
  stopped:** D2-004 (primary model) and D2-005 (robustness) were never started.
- **Emir, 01:20-01:50. Work split written** (`010deb3`, `f6f39d3`, `9657665`; `Temporary Work
  Split Folder/` *(removed)*): tasks T01-T22 in four payloads (P1 Kadir, P2 Emir, P3 Emre, P4
  Can), 41 effort points kept, feature stop 18 Sept 18:00, freeze 19 Sept, submission 20 Sept
  20:00. Cut at that point: generic operator continuation (T02), generic multi-step plans (T04),
  weekly questions (T20), live search (T21). **Decision T18: DuckDB out of scope** (text committed
  18 Sept).
- **Can, 02:23. Baseline merge `8082a7d`:** the Day 2 scientific branch and main joined.
  **Q15 resolution:** Can's implementation kept because its decisions were locked one by one and
  the other diverged from two of them (no percentage-point primary metric; trajectory not over all
  81 provinces); duplicate registration removed; Windows subprocess environment variables restored
  in `web/isolation.py`. "1,048/1,048 passed, 360 subtests". Baseline pinned in the matrix and
  status documents (`343ef02`); this is the string `tests/test_capability_matrix.py` still pins.
  Reports consolidated (`dccc412`, `612fa07`).
- **Emre, 14:36.** URL workflows implemented and hardened; the web plan
  (`docs/analysis/WEB_URL_TOOLS_IMPLEMENTATION_PLAN.md`), SearXNG compose file and source policy
  (`b9a388d`). Morning seal: "1257 passed, 5 skipped"; live smokes "skipped on 2026-09-17, not
  passed" (`Reports/2026-09-17_web-url-tools.md`).
- **Can, 14:51-14:59. Deployment attempt (T13).** T13-D001/D002: host independently on a managed
  PaaS. T13-D003 Hugging Face Spaces superseded because free Docker Spaces were gone (found live
  during account creation). T13-D004: Streamlit Community Cloud, Render Starter as fallback;
  `requirements.txt` and an `st.secrets` bridge added (`7321c05`, `fbab0d2`,
  `docs/deployment_decisions.md`).
- **Kadir, 15:59.** Active-table routing made decisive: `missing_context` removed from the schema
  when active metadata exists; Q21 and Q15 descriptor scope sharpened; live Q21 3/3 and the
  construction-sector near miss N01 refused 3/3 (`3c9b7e5`).
- **Emre, 16:31-18:26. W4 live activation.**
  - **Q17 classified `guardrail`:** the live BDDK Excel (reviewed GlobalSign intermediate, 30 s
    ceiling for that recipe only) holds 12 monthly stocks, 436687.918 -> 512258.715 TRY million;
    the question asks for new lending, a flow; the verified result is
    `data_limitation_stock_flow`. This reversed the earlier cut of Q17 (T22).
  - **Q18** live: BIST gold PDF, 26166 -> 18696 kg against EVDS 6160 -> 7150 TL/gr.
    **Q19** live OCR: 23,122,195 / 26,783,572 million TL, +15.83 %.
  - Closure gates, 18:01: Q18 needs `web_bist.extraction_recomputed` (the verifier re-reads the
    stored PDF bytes; columns bound to header positions). Q19 needs a dated public HTTPS PNG with
    a pinned sha. Matrix 8/2/11 in the afternoon, **9 supported / 2 guardrail / 10 blocked** in
    the evening; "1269 passed, 6 skipped, 361 subtests" (`bd42930`, `83cf1f1`, `07f7755`;
    `docs/analysis/W4_Q17/Q18/Q19_ACTIVATION.md`, `Reports/2026-09-17_w4-live-activation.md`,
    `Reports/2026-09-17_q18-q19-close.md`).
- **Kadir, 18:13-18:15.** Recipes for Q04 (`analyze_credit_deposit_ratio`), Q09
  (`analyze_nonperforming_loan_ratio`) and the Q03 continuation `append_housing_price_index`;
  decision D2-D064: Q03 runs `lagged_association` with `claim_level="causal"`, and even a strong
  result resolves to `causal_claim_not_identified` (`2fd6456`). Published tables can be branched,
  not only extended, and the UI offers a version picker (`21e1183`, `fd1c927`).
- **Kadir, 18:14. Routing probe V3 and "why Q21 fell"** (`e5e9a3a`,
  `docs/analysis/MIA_ROUTING_PROBE_V3.md`). Accept 131/150 then 132/150; refuse 39/40 then 40/40.
  ANOM 10/10, CP 8/10, no confusion between change_point and anomaly. **Q21 fell from 10/10 to
  3/10.** Same fixture, only the registry varied: 8 recipes 10/10, 9 recipes 9/10, 12 recipes
  2/10. Two hypotheses refuted: that the Q15 recipe caused it, and that the selection mode did.
  The model does not pick a wrong recipe, it answers `unsupported`. Conclusion recorded as a
  scope decision: registry growth itself costs routing accuracy.
- **Kadir, 18:37.** Merge reconciling the two Q15 implementations again on main and renumbering
  colliding ids (Kadir's Q03 decision D2-D059 became D2-D064; negative cases N34-N36 became
  N41-N43). Seven tests failed on this merge and on origin/main alike (`467b97c`).

## 18 September

- **Can, 05:03-06:24.** T13 blocked on GitHub admin access requested from Emre (`8d37f91`).
  **T12:** generic Altair chart for any numeric column, regime bands, anomaly markers, locked dark
  theme (T12-D001..D004); "1300 passed, 2 pre-existing failures" (`b1d47b1`). **T14:** clean-clone
  install verified on both documented paths with statsmodels 0.15.0: 1300 passed, 2 failed (the
  Q19 narrow-eval fixture gap), 6 skipped (`dd254af`,
  `Reports/2026-09-18_t14-clean-install-verification.md`). **T15:** seven-turn demo script drafted
  (`2fcb4bd`, `docs/DEMO_SCRIPT.md`).
- **Can, 15:22-16:46. First live rehearsal and the Q09 bug.** Q03 needs two turns because the
  orchestrator runs only `plan.steps[0]`. Q09's ratio table passes 7/7 verifiers but the
  `change_point` continuation fails with `arguments_invalid` (`d66c54b`). Root cause
  (`fa65a09`): the ratio columns are not registry series, so `transform="auto"` cannot resolve
  them, and the selector never sees stock/flow semantics. **Narrow fix:** a deterministic
  post-selection override in `orchestration/execution.py` (`_apply_known_transform_default`,
  driven by `RATIO_COLUMN_TRANSFORM_HINTS`) plus two `DERIVED_COLUMN_LINEAGE` entries; made in
  Emir's and Kadir's files without review because of the freeze, and disclosed. "1302 passed"
  (`0390859`). Q21, Q18, Q19 reconfirmed live; evidence/trace panel redesigned (T12-D004,
  `63a609b`, `32876be`, `a0280a7`).
- **About 16:50. Mentor feedback:** the lakehouse must take a new, not yet named data source
  live "the same way" as BDDK/EVDS. Ticket T23 opened, framing the choice between reopening the
  cut T02/T04 (a) and one hand-written recipe per question (b) (`c8650e9`). Emir recorded (b) that
  evening.
- **Can, 17:19-17:51.** Second full rehearsal, all seven turns, zero drift (`6546f29`).
  **Decision T13-D005: public deployment dropped.** No answer on admin access by about 13:00; the
  organizer accepts local runs; local `streamlit run` or `peanottsmor.cli ask` counts as valid
  rehearsal. Nothing was ever deployed; `Dockerfile` and `requirements.txt` stay as the fallback
  (`8291fb3`). **T24:** data documents reconciled with the code: `normalized/`, `curated/`,
  `quality/`, `quarantine/` were never wired up, no DuckDB anywhere (`61c02f8`,
  `Reports/2026-09-18_data-docs-reconciliation.md`). This was true for one day (see 19 Sept).
- **Can, 20:37.** T12-D005: the regime band had never rendered. Four stacked silent Vega-Lite
  issues; fixed and verified live with 66 rects in 4 regime colors. Columns with a band lose
  pan/zoom and tooltips (`9625c6f`).
- **Kadir, 22:30. T23 resolved as "C+"** (`61ca32a`), a bounded middle path instead of (a) or
  (b): `build_registered_series_table` and `onboard_external_monthly_series`, runtime column
  semantics carried through continuations, and a **user confirmation gate the model cannot pass
  itself** (`confirmed` hidden from the schema and dropped if sent; the first turn fetches
  nothing). Ambiguous decimal/thousands values ("3,125") are refused. Live: selector v9 136/150 on
  v8's cases (v8 132/150), 145/164 overall; refusal v5 43/45; one new false accept N27 ->
  `analyze_consumer_loan_composition`. "1327 passed, 6 skipped, 362 subtests". Proof runs recorded
  in the ticket *(removed)*: a planted level shift found exactly at 2023-07, and a live UI run on
  the public FRED UNRATE CSV (69 rows, 3/3 verification).
- **Emir, 22:36. P2 close-out** (`Reports/2026-09-18_runtime-payload-closeout.md`): tool tables
  as active artifact (`99cd2e6`); **DuckDB decision text and doc/package alignment** (`68c6c18`;
  full text in ARCHITECTURE §9); routing fixtures for the KFE, CDR and NPL recipes and a
  single-pass analytics probe: recipe 30/30, recipe + arguments 26/30, refusals 7/7, p95 7.87 s
  (`63b0de1`, `docs/analysis/MIA_ANALYTICS_ROUTING_PROBE.md`); Q19 runs offline in the narrow
  eval (`5b4624e`); statsmodels 0.15 printed a 10.8 KB Granger table into `--json` stdout, now
  redirected (`68bed5f`); parser worker leaves no `%SystemDrive%` folder (`5662da1`); **analytics
  live smoke PASS**, 15/15 checks: one stable break at 2023-07 at penalties 2.5 / 5.0 / 7.5,
  lagged association lag 2 `weak_association`, 12 outlier months; finding: "seviyesi ne zaman
  değişti" routed to Q01 twice (`6d9d7ac`, `docs/analysis/ANALYTICS_LIVE_SMOKE.md`). Suite 1310
  passed, 6 skipped, 2 failed (`2dd8d75`). **Decision: Q10 declared out** "on a measured number,
  not on time pressure alone": V3 showed registry growth alone dropped Q21 from 10/10 at eight
  recipes to 2/10 at twelve, the menu already had eighteen descriptors, and Q10 is not in the demo.
- **Emir, 23:43. Reversal: the post-selection override is replaced by derived-column semantics**
  (`f8159f1`, `Reports/2026-09-18_derived-column-semantics.md`). `column_semantics` reads the kind
  of a derived column (ratio, change, deflated stock) from its name and lineage, so all three
  analytics tools accept such columns with `transform` at its default. "The orchestrator's
  post-selection override and its import of a recipe module were removed; validated arguments are
  executed exactly as validated." Can's lineage entries and tests were kept; on the Q09 table four
  continuations now publish with 5/5 verifiers. The misrouted phrasing became fixture case CP11
  (`f1e2c7f`).
- **Can, 23:57.** T12-D006: the anomaly marker plotted the wrong months (an Int64 mask used in
  `.loc[]` does label selection; 66 triangles at 2 positions instead of 7) and `anomaly` hit the
  same auto-transform wall; both fixed (`93bfb13`). The `execution.py` part conflicted with
  `f8159f1` in the merge `79ed6f7`; the override no longer exists in `src/`
  (`tests/test_derived_column_semantics.py` asserts it is gone).

## 19 September

- **Kadir, 01:11-01:29.** C+ finished; Q05's descriptor names its denominator, which made N27
  refuse 3/3 with Q05 still 10/10 (`1650e8a`). Handoff audit: 1365 passed, 6 skipped, 362
  subtests (`2ccbbaa`).
- **Can, 03:24.** Third rehearsal on `2ccbbaa`: 6 of 7 turns identical. **Drift in turn 4b
  (Q03):** `inconclusive` (cross-correlation 0.244, Granger p 0.3208) became `weak_association`
  (0.275, p 0.0979, 57 months, lag 2) because `transform_origin` changed from "derived" to
  "registry" after `f8159f1`. **The deadline was extended to 23 September**; the 18/19/20 Sept
  freeze dates are void and no new calendar was written (`464ddae`, `docs/DEMO_SCRIPT.md`).
- **Can, 03:54-13:07. Security plan audited against the code.** SSRF fetch and parser sandboxing
  were already implemented and never cross-referenced. Gaps closed: duplicate JSON keys rejected;
  more than one tool call rejected instead of taking the first; three `str(exc)` paths routed
  through `explain_refusal`; UI table path containment (`709fc68`, 1327 passed). Circuit breaker
  for the selector: 5 transient failures in 60 s open it, 30 s cooldown, one half-open trial; a
  content rejection resets it (`83ddfa1`, 1336). Whitespace-only and control-character questions
  refused; attack fixtures for the registry boundary and prompt injection; deliberately not built:
  a UTF-8 byte cap and a global concurrency cap (`7c0fb40`, 1353). 15 SSRF and 5 parser fixtures,
  all green on first run; acceptance summary with open risks (`a1693fe`, "1411 passed, 0 failed").
- **Kadir, 11:59. The freeze was cancelled and the generic core reopened** under a new phase plan
  (`docs/GENEL_CEKIRDEK_FINANS_FAZ_PLANI.md`). Two reorderings: a real medallion slice pulled
  forward, and a bounded chain instead of a free planner.
  - **Faz 0 (old T02 + Faz 2a)**, `a1182eb`: `apply_operator_to_active_table` and
    `append_catalog_series_to_active_table`. Proof of generality: Q01 -> append CPI -> generic
    deflate equals the Q02 recipe in all 60 months. 1398 passed. Live routing run 1: 100/106 and
    48/52; four descriptor exclusions; run 2: 125/132 and 49/52, remaining false accepts N47 and
    N35 (`docs/analysis/MIA_ROUTING_PROBE_T02.md`).
  - **Faz 1, medallion slice**, `6b95e14`: EVDS `TP.KTF12` Bronze -> Silver (288 weekly
    observations) -> Gold (`calendar_month_mean@1`, 66 months equal to the reviewed day-1 rates);
    `evds.housing_loan_rate` bound to the Gold snapshot; "Veri katmanları" trace card. Architecture
    diagram with implemented/partial/planned status (`31b5f7e`, now ARCHITECTURE §4).
  - **Third CRLF incident**, `6e75013` (Can, 12:53): the new curated file was not protected in
    `.gitattributes`; a Windows checkout converted it, its checksum failed and **222 tests failed
    on a clean pull**. Fix: `-text` rules for `data/raw/evds`, `data/normalized/evds`,
    `data/curated/evds`, `data/manifests/ingestion`. "1391 passed, 0 failed".
  - **Faz 2, bounded workflow**, `ea9cfd2`, `24bf452`: `workflow_ratio_change_anomaly` (table ->
    ratio -> monthly delta -> anomaly) from one prompt; each step verified and published as its own
    version. Step 3 is `delta` because a ratio's `pct_change` is refused by design. Workflow
    completion and the finding's grade became separate badges; the demo question was reworded so
    it does not promise a finding.
  - Plan corrections, a lakehouse closure plan (C0-C5, `docs/LAKEHOUSE_CLOSURE_PLANI.md`
    *(removed)*; its unbuilt parts are in OPEN_WORK §4) and demo rehearsal made a shared task
    (`9c0c6b8`).
  - **Faz 3, external append**, `4f8ed95`: `append_external_series_to_active_table` with an
    explicit `alignment_policy`; verifiers `continuation.parent_window_preserved` and
    `append.external_values`; the confirmation gate covers every script that fetches external
    data.
- **Can, admission control**, `fcbe73f`: `orchestration/concurrency.py` with a per-session rate
  limiter (10 runs / 60 s) and a process-wide concurrency guard (4), wired into `answer_question`
  in Emir's adapter after the replay and Q20 shortcuts; `rate_limited` added to the refusal
  wording. Two collisions found and fixed: shared singletons leaked state across the suite
  (autouse reset in new `tests/conftest.py`), and the narrow eval's single shared session id
  tripped the limiter (it now injects its own). Can also corrected his own earlier note: these
  two items, session authorization and the kill switch are P0 in the security plan, not P2.
  13 new tests; full suite 1426 passed.
- **Kadir, Faz 4.1**, `ee505f8` (merge `099a7c1`): catalog registries read from
  `data/catalog/registries.json`, sources from `config/catalog/sources.json`, `SourceId` replaces
  the closed `Source` enum in contracts, generic verifiers read `VerificationInput.repo_root`, and
  `tests/test_domain_canary.py` runs a synthetic energy domain through table, append, pct_change
  and anomaly with the real recipes, verifiers and renderer; an unregistered source label is
  refused. Full suite 1485 passed, 6 skipped. Handoff for 4.2-4.5 written in `88eed00`
  (now OPEN_WORK §4).
- **Can, recipe audit**, `d41bb02`: a methodology-first review of every recipe he did not write
  (Q01-Q05, Q09, Q13-Q15, Q17-Q21 and the Faz 2/3 capabilities). No methodology errors found; nearly
  every recipe has a verifier that recomputes from source. Three fixes: `housing_credit_share` used
  the weekly-derived `bddk.housing_loans.total` as numerator against a monthly-bulletin denominator,
  two series the catalog itself says differ in all 66 months (average 315M TRY), now
  `bddk.housing_loans.month_end`; `anomaly` (Emir's tool) scored regimes of any size, and a tiny
  regime's zero MAD silently scored everything 0.0, now regimes under `MIN_REGIME_GROUP_SIZE=6` are
  left unscored with a warning, with the same guard in its independent verifier; both pipeline
  recipes lacked `dataset_sha256` in evidence, so `common.evidence_binding` failed on every real run,
  unnoticed because their tests skipped `common.*` verifiers. One finding left open and handed to
  Kadir: those two recipes have no claim renderer and still fail live (OPEN_WORK §3). One left
  alone on purpose: Q20's literal-string guardrail. Full suite 1439 passed.
- **Documentation cleanup (Emir, on top of `88eed00`).** Markdown outside `Reports/`
  went from 99 files (1.16 MB) to 60 (0.66 MB): 43 planning documents, work-split files and closed
  tickets removed, 20 files corrected or trimmed, and `ARCHITECTURE.md`, `OPEN_WORK.md`, this file
  and `docs/analysis/MIA_ROUTING_PROBE_T02.md` added. No non-markdown file changed.
- **Codex, local live-web acceptance.** The private SearXNG backend was brought up on loopback and
  its session secret was made ephemeral. Two official-source searches plus the live BDDK Excel,
  Borsa Istanbul PDF, Kloudeks OCR and public-image integrity checks passed 6/6; the related
  offline regression set passed 79 with 6 live cases skipped by default. This closes the missing
  live-search proof, not public hosting. After a machine restart the operator still runs
  `colima start` once (`Reports/2026-09-19_live-web-smokes.md`).
- **Analysis-folder fold (19 Sept evening).** Live probes into `MIA_ROUTING_LOG.md`; W4 smokes
  into `W4_LIVE_ACTIVATION.md`; LangGraph spike + W2 into `ORCHESTRATION_ACCEPTANCE.md`;
  Q01/Q02/Q20 product proof into `W0_W3_ACCEPTANCE.md`; W0–W5 map into
  `DAY2_CURRENT_STATUS.md`. `Q15_ACCEPTANCE.md` removed (superseded recipe). Web URL plan and
  `W3_Q09_ACTIVATION.md` trimmed. Decision index added to `DAY2_DESIGN_DECISIONS.md`. Dated
  `Reports/` files still name the old paths.

## Decisions and reversals at a glance

| Date | Decision or reversal | Reason | Source |
|---|---|---|---|
| 13 Sept | LangGraph adopted; 14 Sept checkpoint/resume made mandatory | Spike proved resume across a process restart | `9ad8384`, `ORCHESTRATION_ACCEPTANCE.md` |
| 13 Sept | D2-D020 superseded by D2-D026 | Sum of log coefficients is not a percentage change of three-month sales | `DAY2_DESIGN_DECISIONS.md` D2-D026 |
| 13 Sept | `json_prompt`; thinking off; format repair off | `json_schema` and tool calling return empty on MIA; reasoning tokens starved the answer; parse was 50/50 | `8946a66`, `MIA_ROUTING_LOG.md` |
| 13 Sept | Derive the phase table from the registry: planned, never built | Hand-written table kept and documented | `46232e8`, TOOL_CONTRACT §5c |
| 15 Sept | Two BDDK housing-loan series kept separate | They differ in all 66 months and answer different questions | `1b06c55`, D2-D039 |
| 15 Sept | No query language; named versioned operators | No reference oracle for a run-time expression | `fee047e`, TOOL_CONTRACT §5d |
| 16 Sept | change_point band 0.5x-1.5x | Doubling dropped breaks PELT keeps up to 1.6x | `Reports/2026-09-16_analytics-tools.md` |
| 16 Sept | Judge routing changes by repeated cases, three repeats per probe case | Identical runs gave 106-110 of 110 | `5a5be31`, `5264420` |
| 17 Sept | DuckDB out of scope | CSV serves the registered data; DuckDB adds a security boundary and a dependency for no delivered question | `68c6c18` |
| 17 Sept | Q15: Can's implementation kept over Emre's | Decisions locked one by one; the other diverged from two locked decisions | `8082a7d`, `467b97c`; `Q15_ACCEPTANCE.md` *(removed)* |
| 17 Sept | Q17 reversed from cut to `guardrail` | Live Excel works; the bulletin is stock, the question asks for flow | `bd42930`, `W4_LIVE_ACTIVATION.md` |
| 17 Sept | Hugging Face -> Streamlit Cloud | Free Docker Spaces removed | `fbab0d2`, T13-D003/D004 |
| 18 Sept | Public deployment dropped | No admin access; organizer accepts local runs | `8291fb3`, T13-D005 |
| 18 Sept | Q10 declared out | Registry growth measured to hurt Q21 routing (10/10 -> 2/10) | `Reports/2026-09-18_runtime-payload-closeout.md` |
| 18 Sept | Post-selection transform override replaced by derived-column semantics | Validated arguments must run exactly as validated; one mechanism for every derived column | `0390859` -> `f8159f1` |
| 18-19 Sept | T23: neither full generic planner nor per-question recipe; "C+" | Bounded onboarding with a user-owned confirmation gate | `61ca32a`, `1650e8a` |
| 19 Sept | Deadline extended to 23 Sept; freeze cancelled; T02 reopened | Organizer extension | `464ddae`, `a1182eb` |
| 19 Sept | Medallion slice pulled forward; bounded workflow instead of a planner | Make the mandatory lakehouse layers and multi-step ability visible to the jury | `6b95e14`, `ea9cfd2` |
| 19 Sept | Workflow step 3 is `delta`, not `pct_change` | A ratio's percent change is refused by design | `9c0c6b8` |
| 19 Sept | Private loopback SearXNG activated; no shared public instance | Keep query handling under operator control while proving live source discovery | `Reports/2026-09-19_live-web-smokes.md` |

## Where the records disagree

1. **Test counts** come from different machines and branches. 16 Sept: Emir "333 to 527" (his
   branch), Kadir "1013" at `af5aa5a`, Emre 1,025 + 360 subtests. 17 Sept: Can "666 tests plus 360
   subprocess subtests", Emir 1042 -> 1052, Kadir 1,064 then 1,071, baseline 1,048/1,048 at
   `8082a7d`, Emre 1257 then 1269. 18 Sept: 1300/2 failed (Can), 1302/2 (Can), 1310/2 (Emir). 19
   Sept: 1365 (Kadir, `2ccbbaa`), 1327 -> 1336 -> 1353 -> 1411 (Can, with 41-53 Windows
   `tmp_path` environment errors counted separately), 1398 (Kadir, `a1182eb`), 1391 (Can,
   `6e75013`).
2. **109/110 vs 110/110.** `MIA_ROUTING_LOG.md` (V2 section) reports the first pass as 109/110 and, in the
   same section, the three-repeat run as 110/110 over 330 calls. Both are true for different
   runs.
3. **README vs probes.** `README.md` still says live routing for Q05, Q13, Q14, Q15, Q21 "has not
   been measured separately". V2 measured Q05, Q13, Q14, Q21 at 10/10; V3 measured Q15 at 6/10 and
   Q21 at 3/10.
4. **Q17-Q19 on 17 Sept.** The morning report says the live smokes were skipped and the questions
   stay blocked; the afternoon records say they ran; the evening report closes Q18 and Q19. These
   are three states of one day; only the evening one is timestamped.
5. **Q03 contract id.** Kadir's report, `DEMO_SCRIPT.md` and the removed work-split files cite
   D2-D059; after the merge `467b97c` the locked register holds it as D2-D064, and D2-D059 is a
   Q15 decision.
6. **Design version.** The register header says 1.8 but its lock stamp is the v1.7 lock
   (D2-D063, 16 Sept 16:35); README, status documents and the matrix say 1.7.
7. **Who wrote the derived-column semantics.** `DEMO_SCRIPT.md` calls it Kadir's merge; git and the
   report name Emir (`f8159f1`, `6debdeb`).
8. **Matrix vs later records.** `CAPABILITY_MATRIX.json` (17 Sept 18:00) lists Q03, Q04, Q09 as
   blocked; rehearsals and reports of 17-19 Sept show them working (OPEN_WORK §5).
9. **Deadline extension date.** The work-split task table said "moved +3 days on 18 Sept"; its
   header note and `464ddae` say 19 Sept.
10. **KFE/CDR/NPL routing.** The work-split files of 19 Sept 01:29 say these families were never
    measured live; the T02 record written after 11:59 reports 10/10 for each in run 2, but the raw
    logs were never committed.
11. **Medallion.** The 18 Sept reconciliation says `normalized/` and `curated/` were never built;
    since `6b95e14` (19 Sept) they hold the `TP.KTF12` slice.
12. **D01.** `D01_BDDK_ACCEPTANCE.json` lists `bddk.housing_loans.total` as not verified;
    `D_GATE_STATUS.json` lists both series verified after the separate Q01 weekly acceptance.

## State at the end (19 September 2026, `main@88eed00` plus the documentation cleanup)

**Registered:** 23 recipes, 6 operators, 1 workflow, all `1.0.0`
(`config/scripts/registry.v1.json`). Six public tools; `web_search` remains closed by default for a
clean clone, while the opt-in local SearXNG backend passed live acceptance on 19 Sept.

**Capability by question.** "Matrix" is `docs/analysis/CAPABILITY_MATRIX.json` (17 Sept 18:00,
pinned by `tests/test_capability_matrix.py`: 9 supported, 2 guardrail, 10 blocked, 0 unsupported,
`full_q01_q21_release: false`). "Latest" is the newest dated record.

| Q | Topic | Matrix | Latest record |
|---|---|---|---|
| Q01 | Housing credit and rate table | supported | live 14 Sept; rehearsed three times |
| Q02 | Deflate the active table | supported | rehearsed three times |
| Q03 | Add house price index, controlled association scan | blocked | works as two turns; `weak_association` on 19 Sept |
| Q04 | Credit/deposit ratio and regime change | blocked | recipe verified offline; no live record |
| Q05 | Consumer loan composition | supported | V3 routing 9/10; denominator locked 19 Sept |
| Q06 | FX deposit share vs exchange rate | blocked | cut |
| Q07 | SME loans vs commercial rate | blocked | cut |
| Q08 | Credit-card balance, inflation, policy rate | blocked | open (Kadir) |
| Q09 | Non-performing loans | blocked | live 7/7 verifiers; change_point continuation `inconclusive` |
| Q10 | Securities vs rate regime | blocked | declared out 18 Sept |
| Q11, Q12 | Weekly anomalies; FX position | blocked | out: weekly grain; the search gate is closed, but no Q11/Q12 pipeline recipe exists |
| Q13 | Province credit/deposit balance | supported | V3 routing 9/10 |
| Q14 | Province real per-capita growth | supported | TÜİK branch `not_testable` by design |
| Q15 | Province sector concentration | supported | V3 routing 6/10 |
| Q16 | Gold deposits vs gold price | blocked | cut (no panel deflate operator) |
| Q17 | BDDK Excel by URL, stock vs flow | guardrail | live; needs `WEB_CA_BUNDLE` |
| Q18 | BIST gold PDF by URL | supported | reconfirmed live 18 and 19 Sept, identical numbers |
| Q19 | OCR image by URL | supported | public HTTPS fixture, pinned sha |
| Q20 | Question/URL index conflict | guardrail | clarifies before any fetch |
| Q21 | Mortgaged sales share | supported | rehearsed; routing 3/10 at 15 recipes in V3, 10/10 in the T02 run 2 |

Beyond the 21 questions: generic table from catalog phrases, catalog-series append, operator
continuation, external-series onboarding and append behind a confirmation gate, one bounded
four-step workflow, and one real Bronze -> Silver -> Gold slice.

**External gates:** D01, D02, D05 pass; D03 (MIA limits) and D04 (definition of "EVDS all
series") are `waiting_external` (`docs/analysis/D_GATE_STATUS.json`).

**Full suite, measured during the cleanup** with `python -m pytest -q -p no:cacheprovider` on
Windows, Python 3.11, without the `ui` extra installed: **1482 passed, 6 skipped, 1 failed, 363
subtests passed** before and after the cleanup. The one failure,
`tests/test_w4_cli_ui_trace.py::test_anomaly_marker_only_plots_rows_the_recipe_actually_flagged`,
is `ModuleNotFoundError: No module named 'altair'` in that interpreter (altair ships with the `ui`
extra); it is unrelated to the documents. The last figure a teammate recorded is 1411 passed, 0
failed at `a1693fe`. The test `test_a_resubmitted_command_does_no_work_in_a_new_process` in
`tests/test_orchestration_graph.py` is a known timing flake under full-suite load and passes alone.

**Still open:** release evidence on the final commit (combined live probe, clean-clone run, matrix
and README alignment, rehearsal of the new content), the mentors' answers (D03, D04, four
questions, the real external source), Q08, a few code residues, and the unstarted core/finance
split with its non-finance canary. Details and owners: [OPEN_WORK.md](OPEN_WORK.md).
