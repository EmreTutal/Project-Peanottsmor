# Architecture

State: 19 September 2026, after core/finance Phase 4 closure. This file replaces the stale planning documents of
11-19 September (see [HISTORY.md](HISTORY.md) for what they said and when). It states only what
the code does today, the decisions behind it with their reasons, the project rules, and what was
deliberately not built. Open work is in [OPEN_WORK.md](OPEN_WORK.md). The tool contract is
[TOOL_CONTRACT.md](TOOL_CONTRACT.md); the typed-contract index is [SOZLESMELER.md](SOZLESMELER.md).

## 1. What the product is

A Turkish-language question-answering agent over BDDK, EVDS/TCMB, BIST and FinTürk data for the
KKB Hackathon 2026 ("Agentic Data Analytics / Lakehouse Agent Builder").

One sentence of design: **the model (MIA, `kkbhackathon2026/Qwen3.8-27B`) only selects one
registered recipe or workflow and fills typed arguments; Python computes; verifiers that share no
code with the producer recompute; the answer sentence is rendered from verified values only.**

The user's question may be hard (lagged association, change points). The model's task stays easy
(pick one entry from a menu). Three independent model decisions at 96 % each multiply to about
88.5 %, so the number of model decisions per run is kept at one.

## 2. Organizer requirements that shaped the design

From the kickoff speech of 7 September 2026 (full transcript: [`Acilis_Konusmasi.md`](../Acilis_Konusmasi.md),
the primary source; read it when a requirement is disputed) and the organizer's MIA guide:

- End to end: understand the question, plan, pick data and tool, run multi-step analysis, verify,
  produce a table/chart/report. A trust layer (sources, traceability, accuracy checks) spans all
  stages.
- A lakehouse with bronze/silver/gold-style layers is mandatory and must be usable by a data
  specialist without the AI.
- Data: BDDK weekly and monthly bulletins, FinTürk (province), TCMB EVDS. Window January 2021 to
  June 2026 (66 months). Teams fetch the data themselves. Some BDDK series are cumulative; a
  published value is never assumed to be a period flow. Mixed frequencies need a justified,
  recorded conversion.
- Big tables must not enter the LLM context.
- Nothing finance-hardcoded: the platform should work for another domain (health was the
  example). Modularity and extensibility are judged.
- Minimum tool set: Lakehouse, Web Search, Web URL (Excel, PDF, image, text), Anomaly, Causality,
  Change Detection. New tools must be addable.
- The demo is live with inputs given on the day. Follow-up questions must extend the same table
  ("without breaking the table").
- Python backend, open-source libraries, no fine-tuning, no ready cloud data platform. Only
  Kloudeks-hosted open-weight models through the OpenAI-compatible MIA API. Local installation is
  acceptable; cloud deployment is not required.
- The jury reads the code: style, modularity, lakehouse design, agentic architecture, generality,
  and security. A committed key costs points even in a private repo. The demo must run from the
  last commit before the freeze.
- No official score weights were published.

MIA facts and measured limits: [MIA_YETENEK.md](MIA_YETENEK.md).

## 3. Project rules

These hold everywhere. Code review rejects a change that breaks one.

**The model**
1. The model never produces SQL, Python, formulas, file paths, artifact ids, series ids or
   numbers. It returns `execute(script_id, arguments)` or `unsupported(reason_code)`. Model output
   is never executed as code.
2. A prompt is not a security boundary. Limits are enforced in executors. (Measured on
   `deepagents==0.6.12`: a tool told "SELECT only" executed `CREATE TABLE`.)
3. Tool existence is not tool permission. `orchestration/phases.py::ALLOWED_ACTIONS` refuses an
   action outside its phase even if the model asks for it.
4. The model cannot declare a run finished. `completion_blockers()` must be empty.
5. The model sees the question, server-verified metadata of the active table (producer, window,
   column names), the descriptors and the output schema. It never sees rows, artifact ids, paths,
   handler import paths, the operator list or keys. The raw model answer and the raw user text are
   not written to disk; only hashes are.
6. No semantic retry. A wrong recipe, wrong date, invalid JSON or `unsupported` is not asked
   again "until it comes out right". Only transport failures count toward the circuit breaker.

**Data**
7. Raw bytes are never edited. A re-fetch gets a new ingest id. `(artifact_id, version)` is
   immutable; a follow-up publishes a new version with `parent` and SHA-256 recorded.
8. No gap filling. A missing value is never zero-filled, interpolated or carried forward. A
   series that does not cover the window is refused (`data_out_of_range`, `series_not_ready`).
9. Stock, flow, rate, index, unit, currency and native frequency are preserved. Frequency
   conversion comes from the registry's `aggregation_rule`, never from the prompt, and a verifier
   recomputes that the recorded rule is the rule that ran. FinTürk stays quarterly.
10. Monthly stocks are never summed. A difference of two stocks is not "new lending" (it contains
    repayments and write-offs): Q17 returns `data_limitation_stock_flow`. Deflation is
    `real = nominal x CPI_base / CPI_t` with the base month stated. A ratio's change is a `delta`
    in percentage points; `pct_change` of a rate or ratio is refused (`measures.py`).
11. Only catalog series with status `ready` may back a published number.

**Evidence**
12. Every published number is bound to a source snapshot, a transformation and a `VerifiedValue`.
    `passed` is never taken from the model. A blocking `failed` or `not_testable` closes synthesis.
13. A verifier must not import the producer's helpers. Formulas and rounding are restated
    (`verification/` imports nothing from `analytics/operators`; a test asserts it). A verifier
    that cannot fail is not bound to a plan: it is listed in `PENDING_VERIFIERS` with a reason.
14. No causal language. Correlation, lagged association and Granger are never presented as
    causality. The verdict list is closed and has no "proven" grade; with `claim_level="causal"` a
    strong, robust relationship resolves to `causal_claim_not_identified` (decision D2-D064).
    Anomalies and breaks are not automatically errors or causes.
15. A refusal is a product decision, not a crash. User-facing text comes from the fixed table in
    `orchestration/refusal.py::explain_refusal`; no `str(exc)` reaches `answer_tr`.
16. Web content is data. Instructions inside a fetched page, PDF or OCR text are never followed,
    and raw document text never enters the selector prompt. `web_search` snippets are not evidence.

**Engineering**
17. Every module is unit-testable without LangGraph. Only `orchestration/langgraph_adapter.py`
    imports it. The UI computes nothing. `tools/` never takes a file path.
18. A contract change moves the Pydantic type, producers, consumers, a reject-old-format test and
    the registry export in one commit. No silent fallback.
19. Secrets live only in the environment (`.env` is git-ignored). The EVDS key travels only in the
    `key` request header. Automated tests need no network and no key; live probes are opt-in.
20. A live check that was not run is never written as "passed".
21. Any new checksummed data directory needs `-text whitespace=-blank-at-eol` in `.gitattributes`.
    Missing it broke 222 tests on a Windows checkout (19 Sept, `6e75013`).

## 4. Layers

```mermaid
flowchart TB
    subgraph SRC[Sources]
        S1[EVDS / TCMB]
        S2[BDDK monthly, weekly, FinTurk]
        S3[User HTTPS URL: PDF, Excel, image, text]
    end
    subgraph DATA[Data layer]
        ING[ingestion: raw bytes + SHA-256 manifest]
        BR[Bronze: data/raw + data/manifests]
        SI[Silver: data/normalized - one series]
        GO[Gold: data/curated - one series]
        HO[data/handoff: reviewed snapshot packages]
        CAT[Catalog = control plane: registry, aliases, bindings, datasets]
    end
    subgraph CORE[Agentic core]
        LH[lakehouse: snapshot-pinned read and join]
        SEL[MIA selector: one registered script]
        PLAN[plan template + LangGraph]
        GATE[user confirmation gate: external series]
        EXEC[recipe / operator / workflow execution]
        VER[independent verifiers]
        CLAIM[claim renderer: verified values only]
        REF[reasoned refusal]
    end
    subgraph EVID[Evidence]
        ART[versioned artifact + evidence.json]
        TRACE[run trace]
        UI[Streamlit UI / CLI]
    end
    S1 & S2 --> ING --> BR --> SI --> GO --> CAT
    HO --> CAT --> LH
    S3 --> GATE --> EXEC
    SEL --> PLAN --> EXEC --> LH
    SEL --> REF
    EXEC --> VER --> CLAIM --> ART --> TRACE --> UI
```

Status of each part (verified against the code on 19 Sept):

| Component | Status | Code | Evidence |
|---|---|---|---|
| Ingestion + Bronze | works | `ingestion/`, `data/raw`, `data/manifests` | D02 manifest |
| Silver | one series (`TP.KTF12`) | `normalization/materialize.py` | `tests/test_medallion_evds_rate.py` |
| Gold | one series | `curation/monthly.py` | same test; equals the reviewed day-1 rates in 66/66 months |
| Catalog | works | `catalog/`, `data/catalog/`, `scripts/build_catalog_bindings.py` | `tests/test_lakehouse_binding.py` |
| Lakehouse read and join | works | `lakehouse/` | `tests/test_lakehouse_*.py` |
| MIA selector + circuit breaker | works | `llm/selector.py`, `llm/circuit_breaker.py` | probe records in `docs/analysis/MIA_*` |
| Plan + LangGraph orchestration | works | `orchestration/` | `docs/analysis/ORCHESTRATION_ACCEPTANCE.md` |
| Generic operator continuation | works | `analytics/recipes/operator_continuation.py` | `tests/test_operator_continuation.py` |
| Append catalog series | works | `analytics/recipes/append_catalog_series.py` | `tests/test_append_catalog_series.py` |
| Bounded four-step workflow | works | `workflows/`, `orchestration/langgraph_adapter.py` | `tests/test_bounded_workflow.py` |
| Append short external series | works | `analytics/recipes/append_external_series.py`, `verification/append_series.py` | `tests/test_append_external_series.py` |
| Verifiers + claim renderer | works | `verification/`, `evidence/claims.py` | verifier tests |
| Six public tools | works; `web_search` defaults closed but has a recorded local SearXNG live pass | `tools/` | tool tests and `Reports/2026-09-19_live-web-smokes.md` |
| Evidence, trace, UI | works | `evidence/`, `orchestration/trace.py`, `ui/` | trace and UI tests |
| Physical core/finance split | works; Faz 4.1-4.5 complete | `domains/finance/`, `scripts/spec.py`, `config/domains/finance/` | `Reports/2026-09-19_core-finance-phase-4.md`, `tests/test_recipe_definitions.py` |
| Non-finance canary | works through recipe, verification and claim publication; import direction enforced | synthetic energy domain in a temporary repo | `tests/test_domain_canary.py` |

`handoff`, `catalog` and `artifacts` are not medallion layers: `handoff` is a reviewed
distribution package, `catalog` is metadata, `artifacts` are run results with evidence. Most series
are still read from `handoff`; the only series served from Gold is `evds.housing_loan_rate`.

**Reference medallion slice (EVDS `TP.KTF12`).** Bronze ingest `20260915T130224Z_1d809b37` ->
Silver via `evds.parse_series_response@1` (288 weekly observations, native frequency kept) -> Gold
via `calendar_month_mean@1` (window applied before grouping, no partial months, `Decimal`
`ROUND_HALF_UP`; 66 months 2021-01..2026-06) -> binding `evds.housing_loan_rate ->
gold.evds_housing_loan_rate` -> Q01 and the Lakehouse tool cite the Gold snapshot. The
out-of-window observation `2026-07-03` stays in Silver only. A tampered Bronze, a missing week, a
duplicate or a non-numeric value publishes nothing and leaves a quarantine record.
Rebuild: `python scripts/build_medallion_evds_rate.py` (must rewrite nothing).

## 5. Request path

1. `answer_question(...)` / `answer_clarification(...)` in `orchestration/langgraph_adapter.py`
   are the only entry points; Streamlit and the CLI call them directly. There is no REST layer.
2. **Select.** `llm/selector.py` sends one `json_prompt` request (thinking disabled, temperature 0,
   `max_tokens=512`, 30 s timeout, no retry). The parser is strict: `extra="forbid"`, duplicate
   JSON keys rejected, more than one tool call rejected. `registry.selectable()` = recipes +
   workflows; operators are never on the menu.
3. **Plan.** Each registered `RecipeDefinition` supplies the steps, verifier ids and requirement
   ids; the engine projects its plan from that definition. The model writes no step list.
   `orchestration/constraints.py` checks the
   reference month: a month the user stated must be bound (`explicit_constraint_unbound`); a month
   the user did not state must not be invented (`unexpected_constraint`).
4. **Confirm (external data only).** Scripts in `CONFIRMATION_SCRIPT_IDS` stop at a confirmation
   card showing URL, labels, unit, measure type and alignment policy. Nothing is fetched before the
   user confirms. `confirmed` is hidden from the selector schema and dropped if the model sends it.
5. **Execute.** Graph: `select_recipe -> validate_plan -> execute_step (loops per plan step) ->
   finish`, with exits to END on `INCONCLUSIVE`, `COMPLETED` or `WAITING_FOR_USER`. Separate small
   graphs handle the Q20 clarification and a declined confirmation.
6. **Verify, render, publish.** The registered definition selects the verifier ids, verified-value
   extractor, claim renderer, caveats and allowed result statuses. Publication still builds the
   answer only from `VerifiedValue` records. `evidence/artifacts.py` writes
   `data/artifacts/<artifact_id>/vNNNN/` atomically via
   `runtime/tmp/`: recipes write `table.csv`, `result.json`, `selection.json`, `evidence.json`;
   tool and operator steps write `table.csv` + `metadata.json`.
7. **Continue.** A follow-up keeps the `artifact_id`, takes the next free version and records
   `parent`. A published version can be branched; the UI offers a version picker. A failed or
   refused run never changes the active artifact.

**Persistence.** One SQLite file, `runtime/state/orchestrator.sqlite3`: LangGraph `SqliteSaver`
checkpoints (`thread_id = run_id`) plus two project tables, `sessions` (revision, active artifact,
pending run) and `domain_commands` (idempotency). A command runs once and a resubmit replays the
first result; a stale screen gets `revision_conflict`. The checkpoint holds ids and hashes, never
tables or prompt text. `LANGGRAPH_STRICT_MSGPACK=true` is forced before LangGraph is imported. A
node containing `interrupt()` re-runs from the top on resume, so nothing with side effects may
precede it; resume uses a one-time token (only its hash is stored) and never calls the model again.
Details and pins: `docs/analysis/ORCHESTRATION_ACCEPTANCE.md`.

**Admission control** (`orchestration/concurrency.py`, Can, `fcbe73f`): before any new work
`answer_question` checks an `IdentityRateLimiter` (10 runs per 60 s per session, sliding window)
and a `GlobalConcurrencyGuard` (4 concurrent runs, process-wide). Replays and the Q20
clarification shortcut are not charged. The slot is released in a `finally`. Exceeding either
is refused as `rate_limited`. Both default to process-wide singletons and can be injected;
`tests/conftest.py` resets them before every test, and `scripts/run_narrow_eval.py` injects its
own generous limiter because it reuses one session id for a whole batch. Built as defence in
depth: the multi-user scenario does not exist in the local single-operator deployment.

**Budgets** (`contracts/orchestration.py::RunBudget`): 4 script executions, 2 plan revisions, 1
selector call, 1 clarification round, 45 s runtime, 8 plan steps, 1 transport retry, 1 search call
with 5 candidates, 3 document fetches, 1 link hop, 5 OCR pages. An `execution_fingerprint` may run
once per run. Exceeding a budget ends the run as typed `inconclusive`. `FAILURE_REMEDIATIONS` is
empty: the mechanism exists, no automatic remediation is registered.

**Phases** (`contracts/run.py::Phase`): classify, series_grounding, method_grounding,
plan_validation, recipe_execution, result_verification, evidence_binding, synthesis,
waiting_for_user, apply_remediation, completed, inconclusive. The action table is hand-written in
`orchestration/phases.py`. The Lakehouse tool may run in grounding and execution but may publish
only in execution (`orchestration/materialise.py`); operators run only in execution.

## 6. Registry, recipes, operators, workflows

Spec and how to register a recipe: [SCRIPT_REGISTRY_PLANI.md](SCRIPT_REGISTRY_PLANI.md).
`config/scripts/registry.v1.json` is generated and compared byte for byte by
`tests/test_mvp_recipes.py`. Today: 23 recipes, 6 operators, 1 workflow, all `1.0.0`.

- **Question recipes:** `analyze_housing_credit_rate` (Q01), `deflate_housing_credit` (Q02),
  `append_mortgaged_sales_share` (Q21), `append_housing_price_index` (Q03 step a),
  `analyze_credit_deposit_ratio` (Q04), `analyze_nonperforming_loan_ratio` (Q09),
  `analyze_consumer_loan_composition` (Q05), `analyze_province_credit_deposit` (Q13),
  `analyze_province_real_per_capita_growth` (Q14), `analyze_province_sector_concentration` (Q15),
  `extract_bddk_monthly_web` (Q17), `analyze_bist_gold_web` (Q18), `reconcile_ocr_credit_web` (Q19),
  pipelines `housing_credit_share`, `real_housing_credit_index`.
- **Analytics (any numeric column of the active table):** `change_point` (PELT on the standardized
  series, rerun at 0.5x, 1x and 1.5x the penalty; a break is reported only if it survives all
  three; doubling was rejected because it dropped breaks PELT keeps up to 1.6x), `anomaly`
  (median/MAD robust score, flows deseasonalized, regime-aware), `lagged_association` (ADF guard,
  cross-correlation lags 0-6, Granger with corrected threshold, two perturbed-window reruns,
  minimum overlap 36 months; change_point and anomaly need 24 months).
- **Generic core:** `build_registered_series_table` (up to five catalog phrases -> table),
  `append_catalog_series_to_active_table` (series must cover every active month, so the short
  series goes first), `apply_operator_to_active_table` (one flat-parameter recipe for ratio, delta,
  pct_change, rebase_index, deflate; one menu entry instead of five because registry growth hurts
  routing), `onboard_external_monthly_series`, `append_external_series_to_active_table`
  (`alignment_policy`: `require_full_coverage` by default, `intersection` only on an explicit
  comparison request; no silent inner join, no padding; dropped months go into evidence).
- **Operators** (`analytics/operators/`): delta, pct_change, rebase_index, ratio, deflate,
  filter_months. An operator reads no bytes, never overwrites a column, carries snapshot ids and
  records `DerivedColumn(producer, inputs, params)`. `measures.py` decides output unit and measure
  type from the input, not from an argument. `filter_months` is not available as a continuation.
- **Workflow:** `workflow_ratio_change_anomaly` (table -> ratio -> monthly delta -> anomaly). The
  model picks the workflow and a window; steps, series, formulas and verifiers are fixed in code.
  Each step is verified and published as its own version and becomes the next step's active
  table; a step that fails publishes nothing and stops the run. Workflow completion ("4/4") and the
  finding's evidence grade are separate badges. Every other question still runs only
  `plan.steps[0]`, which is why Q03 takes two user turns.
- **Column semantics** (`analytics/column_semantics.py`): catalog columns resolve from the
  registry; derived columns (ratios, deltas, contributions, deflated stocks) resolve from column
  name plus lineage, and runtime semantics travel with external and operator-made columns. Derived
  columns must not be added to the series registry to make `transform="auto"` work.

**Routing is a measured property of the whole descriptor set.** Changing one descriptor changes
the selection problem for all. A descriptor is a matching surface, not prose: keep the words users
use; fix collisions with a minimal unit or scope phrase; an exclusion sentence can turn a wrong
accept into a wrong refusal. Single-pass totals vary by about +-3 cases at temperature 0, so a
change is judged by repeating the affected case, and probes count a case correct only if it is
correct in all repeats. Every selectable script needs positive and near-miss cases in
`tests/fixtures/mia_selector_variants.json` / `mia_selector_negative_variants.json`, or an entry in
`UNMEASURED_RECIPES` with a reason. Records: `docs/analysis/MIA_ROUTING_LOG.md`.

## 7. Catalog and lakehouse

- Faz 4 is complete: the generic registry and engine no longer branch centrally on finance recipe
  ids. Finance recipes, verifier implementations, claim renderers, value extractors and column
  semantics live under `domains/finance/`; compatibility aliases keep historical import paths
  working. The shared append primitive backs catalog append, KFE and Q21. Registry capability
  categories generate refusal guidance without a hard-coded finance menu. An AST canary prevents
  reusable core modules from importing the finance package.

- Since Faz 4.1 (`ee505f8`) the catalog is defined by data: which registry files exist comes from
  `data/catalog/registries.json` and which sources are legal from `config/catalog/sources.json`.
  The loader hard-codes no finance path and no source enum; contracts carry a shape-checked,
  registry-validated `SourceId` instead of the closed `Source` enum (the finance parsers keep
  their constants). `analytics/column_semantics.py` reads the same manifest. Generic verifiers
  (`flexible_series`, `series_binding`, `append_series`) re-read the root the run used
  (`VerificationInput.repo_root`), not this repository, which is what lets the energy canary run
  the real recipes, verifiers and renderer in a temporary repo.
- Two registries: `data/handoff/day1/series_registry.csv` (13 series, trust `authoritative`,
  never written by code) and `data/catalog/series_registry_full_v1.csv` (40 series, trust
  `verified`). An id present in both stops the load. 46 of 53 series are `ready`.
- `series_bindings.csv` maps series id -> dataset + column (+ optional finer `recompute_*` pair
  for replaying an aggregation rule). `datasets.csv` describes each reviewed file.
  `series_aliases.csv` is hand-written; the other three are generated by
  `scripts/build_catalog_bindings.py`.
- `catalog/resolve.py` binds a Turkish phrase deterministically: `exact`, `ambiguous`, `blocked`,
  `none`. A parenthetical in a series name never creates a match. No embeddings.
- Two BDDK housing-loan series stay separate on purpose: `bddk.housing_loans.month_end` (monthly
  bulletin) and `bddk.housing_loans.total` (weekly bulletin, last observation of the month). They
  differ in all 66 months (mean 315 m TRY); Q01 uses the weekly one (decision D2-D039).
- FinTürk is a province x quarter panel: `build_panel_table` returns an entity-keyed table,
  joins are outer (`YURT DIŞI` survives), `reduce_panel_to_series` is the only route into a
  time-series operator and takes an explicit entity.
- The tool boundary (`tools/boundary.py`) turns a raised library error with an `error_code` into
  `invalid` or `error`; an unclassified code becomes `error` with a warning. `data_out_of_range`
  is `invalid` (repairable); `series_not_materialised` is `error`. The summary budget is enforced:
  an oversized summary is replaced by its key list, never truncated.

## 8. Web boundary

- Production fetch goes to public HTTPS only: pinned-IP connection, private/loopback/link-local/
  metadata addresses refused (IPv4, IPv6, mapped), userinfo and non-standard ports refused, 2
  redirects, 15 s, 10 MiB download / 25 MiB expanded. TLS is never disabled; Q17 needs
  `WEB_CA_BUNDLE` (reviewed GlobalSign intermediate in `config/web/`) or returns `tls_unverified`.
- Parsing runs in a keyless subprocess with sockets disabled (`web/isolation.py`, `web/worker.py`).
  POSIX rlimits do not apply on Windows; only the wall-clock timeout does. HTML runs no JavaScript;
  Excel runs no formulas, macros or external links. Code limits: `MAX_PDF_PAGES=200`, 40 MP
  images, 2000 archive entries. A missing `[web]` extra returns `parser_unavailable`.
- "Official" is decided by `config/web/source_policy.v1.json`, not by a page title or the model.
- OCR goes only through MIA `Unlimited-OCR`; a deterministic parser runs first and model
  extraction is a candidate, never the verifying authority. Q18's verifier re-reads the stored PDF
  bytes and binds columns to header positions.
- Web recipes call `SafeFetcher` inside the recipe. Graph tool steps are record-only; nothing in
  `src/` calls `run_web_search` / `run_web_url` live. `WEB_SEARCH_BACKEND` defaults to
  `unavailable`; the opt-in private SearXNG (`deploy/searxng/`) passed the local live acceptance
  on 19 Sept. It is bound to `127.0.0.1`, not deployed as a shared public service.
- External onboarding verifies internal consistency against the stored source hash, extracted
  observations and confirmed semantics. It does not re-fetch and re-parse the upstream document.
- `WEB_URL_ENABLED` / `WEB_SEARCH_ENABLED` close the tools fail-closed. `PEANOTTSMOR_LIVE_*`
  variables only opt into live pytest smokes.
- Security status, enforced limits and accepted risks: the status block at the top of
  [GUVENLIK_GUARDRAIL_PLANI.md](GUVENLIK_GUARDRAIL_PLANI.md).

## 9. Decisions and their reasons

| Decision | Reason | Record |
|---|---|---|
| Structured output is `json_prompt` | On MIA, `response_format=json_schema` returns HTTP 200 with empty `choices`, tool calling returns no tool call, vLLM `guided_json` does not enforce the schema | `docs/analysis/MIA_ROUTING_LOG.md`, `8946a66` |
| Qwen thinking disabled | Reasoning tokens count against `max_tokens`; at 512 and at 4096 the answer was empty (`finish_reason=length`) | same |
| Format repair off (`MIA_ENABLE_FORMAT_REPAIR=0`) | Parsing never failed (50/50); a semantic error must not be "repaired" | same |
| LangGraph as control plane only, pinned `1.2.11` | Checkpoint, interrupt and resume were proven across a process restart; domain idempotency stays in project tables; removing LangGraph would cost only the adapter | `ORCHESTRATION_ACCEPTANCE.md`, `9ad8384` |
| No free SQL, no query language, named versioned operators instead | An expression invented at run time has no reference oracle, so no verifier can exist for it | TOOL_CONTRACT §5d |
| One registry for recipe/operator/workflow, exact semver, no `latest` | A silent version fallback would change published numbers | SCRIPT_REGISTRY_PLANI.md |
| CSV snapshots, no DuckDB, no Parquet | See below | `68c6c18` |
| Streamlit UI calling the application layer directly, no API/React | One execution path for four people | - |
| Local `streamlit run` is the delivery target | See cut list | `deployment_decisions.md` T13-D005 |
| change_point sensitivity band 0.5x-1.5x | Doubling dropped breaks that PELT keeps at every penalty up to 1.6x | `Reports/2026-09-16_analytics-tools.md` |
| Derived-column semantics instead of a post-selection argument override | Validated arguments are executed exactly as validated; the orchestrator no longer imports a recipe module | `f8159f1`, `Reports/2026-09-18_derived-column-semantics.md` |
| Registry growth is limited on purpose | Same Q21 fixture: 10/10 at 8 recipes, 9/10 at 9, 2/10 at 12 | `MIA_ROUTING_LOG.md` |
| Bounded code-owned workflow instead of a free planner | The model never invents a composition; each step is verified and published | `ea9cfd2` |
| Explicit `alignment_policy` for external series | No silent inner join; dropped months are evidence | `4f8ed95` |
| Q15: data owner's implementation kept | Decisions locked one by one (D2-D050..D063); the parallel implementation diverged from two locked decisions | `8082a7d`, `467b97c`; old `Q15_ACCEPTANCE.md` *(removed)* |

**DuckDB is out of scope (decided 17 Sept 2026, committed 18 Sept in `68c6c18`).** The DuckDB part
of the original storage decision was not implemented. `lakehouse/` builds series tables from CSV
snapshots registered in `data/catalog/datasets.csv` and bound by series id; no Python file imports
`duckdb`; artifact tables are `data/artifacts/<id>/vNNNN/table.csv`; there is no free-SQL path.
Reason: the registered monthly data is queried deterministically from CSV; DuckDB would add
another security boundary (file, network and extension access) and an install dependency, and no
delivered question needs it. Reopen condition: a measured query volume that CSV cannot serve on
one machine, or a table that needs several concurrent writers. Residue: `requirements.txt` still
lists `duckdb>=1.0` (see OPEN_WORK).

## 10. Deliberately not built

| Cut | Why |
|---|---|
| DuckDB, Parquet, Iceberg/Delta | Above |
| Embedding/vector retrieval (LanceDB), graph database | A similarity score is not correctness; the alias resolver is deterministic. To be added only if measured discovery improves |
| Model tool calling and schema-forced output | The endpoint does not serve them |
| Fine-tuning, model router, sub-agents, second narrator LLM, LLM critic | Organizer does not expect fine-tuning; extra model decisions multiply error; verifiers are deterministic |
| Free Python/SQL tool, SQL AST allowlist, code sandbox | Model output is not code |
| General planner, recovery/replanning LLM, free-text clarification interpreted by the LLM | Replaced by plan templates, one bounded workflow and typed clarification choices |
| REST API, React front end, microservices | One execution path |
| Public deployment (T13) | Dropped 18 Sept (T13-D005): Streamlit Cloud needed GitHub admin access that did not arrive, Hugging Face removed free Docker Spaces, and the organizer accepts local runs. `Dockerfile`, `requirements.txt` and the `st.secrets` bridge in `ui/app.py` are unused leftovers kept as the Render fallback |
| Day 2 housing causal model (D2-004) and robustness report (D2-005) | Never started; only plan, feature mart and descriptives exist (`analysis/plans/`, `output/day2-analysis/`). Claim ceiling would have been adjusted association |
| Sealed cross-domain benchmark (D2-008), model bake-off (D2-009), sealed 21-question release (D2-015) | No benchmark steward, no Kloudeks model/quota list. Design kept in `DAY2_DESIGN_DECISIONS.md` D2-D005, D2-D013, D2-D014 (3 domains, 6 datasets, 15 cases, tolerance `max(1e-8, 1e-6*abs(gold))`) |
| Q10 (securities share vs rate regime) | Declared out 18 Sept on the measured routing cost of registry growth |
| Q06, Q07, Q16; weekly questions Q11, Q12 | No pipeline recipe; Q16 lacks a panel deflate operator; analytics tools are monthly |
| Bulk "all EVDS series" ingestion, retry/backoff ingestion | D04 acceptance definition never received from mentors |
| Medallion for every source | One real vertical slice instead of cosmetic renaming |
| Session/principal authorization on artifact reads, feature-flag kill switch | Both are P0 in the security plan's own table, not P2; not built, accepted for a single local user. Rate limit and concurrency cap were on this list until 19 Sept and are now built (§5). Only S14 (broad fuzz/red-team, SBOM/CVE tracking, multi-host quota) is genuinely post-hackathon |
| UTF-8 byte cap on the question | Unreachable under the 4000-character cap |

## 11. Directory map

| Path | Holds |
|---|---|
| `src/peanottsmor/` | The application. Module table: [`src/README.md`](../src/README.md) |
| `config/` | Reviewed source definitions, window config, generated script registry, web source policy and CA bundle: [`config/README.md`](../config/README.md) |
| `data/` | Bronze/Silver/Gold slice, catalog, handoff packages, artifacts: [`data/README.md`](../data/README.md) |
| `runtime/` | SQLite state, tracked probe logs, temp files: [`runtime/README.md`](../runtime/README.md) |
| `scripts/` | Builders, validators, live probes, narrow eval: [`scripts/README.md`](../scripts/README.md) |
| `tests/` | Offline suite and fixtures: [`tests/README.md`](../tests/README.md) |
| `docs/` | This file, contracts, demo script, security status, history |
| `docs/analysis/` | Dated measurement, acceptance and decision records plus their JSON. New runs append to the combined logs (`MIA_ROUTING_LOG.md`, `W0_W3_ACCEPTANCE.md`, `W4_LIVE_ACTIVATION.md`, `ORCHESTRATION_ACCEPTANCE.md`); do not silently rewrite numbers |
| `analysis/plans/`, `output/day2-analysis/` | Hash-pinned Day 2 scientific plan and its two materialized runs |
| `analysis/tickets/` | Index plus the two tickets the capability matrix cites as evidence |
| `Reports/` | Per-person milestone reports (convention in `Reports/report.md`) |
| `deploy/searxng/` | Opt-in private search backend; local live acceptance passed 19 Sept |

## 12. Ownership

Recipes, verifiers, registry, plan templates, catalog: Kadir. Analytics tools, orchestration
runtime (`execution.py`, `langgraph_adapter.py`, `llm/`), live probes and their records: Emir.
Web, URL, OCR (`web/`, web recipes) and repository maintenance: Emre. Data packages, UI
(`ui/app.py`, `.streamlit/`), install path and `docs/DEMO_SCRIPT.md`: Can. If you change a file
someone else owns, say so in the commit message. Routing regressions go back to the descriptor
owner with the failing case ids.
