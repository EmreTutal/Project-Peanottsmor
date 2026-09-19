# Day 2 Analysis Design Decisions

```text
design_version: 1.8
lock_status: locked
locked_at: 2026-09-16T16:35:39.2638189+03:00
lock_authorization: User message: "1" (D2-D063)
created_at: 2026-09-11T22:40:21.8891318+03:00
input_manifest: output/day2-analysis/20260911T224021/input_manifest.json
```

Only decisions explicitly approved by the user are executable. Version 1.0 remains the
preserved scientific-design baseline. Version 1.1 adds the approved product-scope activation
in D2-D028. Version 1.2 adds the Q05 denominator policy in D2-D029 after its pre-implementation
source reconciliation passed. Version 1.3 locks the Q13 province-ranking contract in D2-D030
through D2-D037. Version 1.4 locks the integration-first sequencing decision in D2-D038 and
adopts the merged operator-backed Q05/Q13/Q21 baseline without changing their estimands.
Version 1.5 keeps Q01 on its weekly-bulletin last-observation series and requires a separate
acceptance record in D2-D039. Version 1.6 locks the Q14 design in D2-D040 through D2-D049.
Version 1.7 locks the Q15 sector-concentration design in D2-D050 through D2-D063.
Version 1.8 locks the bounded Q03 demo claim contract in D2-D064. Any further substantive
change requires a preserved amendment and a user-approved new version.

| ID | Title | In lock |
|---|---|---|
| D2-D001 | Primary goal and evidence level | 1.0 |
| D2-D002 | Primary accuracy metric | 1.0 |
| D2-D003 | Agent control architecture | 1.0 |
| D2-D004 | Benchmark task-family scope | 1.0 |
| D2-D005 | Generalization test split | 1.0 |
| D2-D006 | Analytical tool interface | 1.0 |
| D2-D007 | Verification architecture | 1.0 |
| D2-D008 | LLM candidate-selection policy | 1.0 |
| D2-D009 | Recovery and failure policy | 1.0 |
| D2-D010 | Causal-claim guardrail | 1.0 |
| D2-D011 | Per-task latency and quota ceiling | 1.0 |
| D2-D012 | User-facing reporting contract | 1.0 |
| D2-D013 | Numerical correctness tolerances | 1.0 |
| D2-D014 | Release and global-readiness threshold | 1.0 |
| D2-D015 | Primary housing benchmark question | 1.0 |
| D2-D016 | Primary response horizon | 1.0 |
| D2-D017 | Outcome transformation and seasonal handling | 1.0 |
| D2-D018 | Target pathway and housing-credit role | 1.0 |
| D2-D019 | Primary adjustment set | 1.0 |
| D2-D020 | Primary model family | superseded by D2-D026 |
| D2-D021 | Inference and diagnostic-failure policy | 1.0 |
| D2-D022 | Bounded robustness and falsification grid | 1.0 |
| D2-D023 | Practical-importance and uncertainty threshold | 1.0 |
| D2-D024 | Claim ceiling and result-dependent wording | 1.0 |
| D2-D025 | Expected direction and contradiction rule | 1.0 |
| D2-D026 | Direct cumulative estimand repair | 1.0 |
| D2-D027 | Design version 1.0 lock | 1.0 |
| D2-D028 | Staged activation of the 21-question acceptance scope | 1.1 |
| D2-D029 | Q05 consumer-loan denominator | 1.2 |
| D2-D030–D2-D037 | Q13 province-ranking contract | 1.3 |
| D2-D038 | Integrate operator-backed baseline before Q14 | 1.4 |
| D2-D039 | Preserve Q01 weekly source | 1.5 |
| D2-D040–D2-D049 | Q14 design | 1.6 |
| D2-D050–D2-D063 | Q15 sector-concentration design | 1.7 |
| D2-D064 | Q03 causal-question contract without a causal claim | 1.8 |

## D2-D001 — Primary goal and evidence level

- **Status:** approved
- **Question:** What is the primary purpose of the Day 2 analysis, and what is the maximum
  evidence level we should target with the current or expanded data?
- **Options considered:**
  1. Adjusted dynamic association and mechanism-focused explanation using the current national
     monthly dataset.
  2. Time-ordered forecasting of mortgaged housing activity.
  3. Identified causal-effect estimation after collecting data that can support a credible
     quasi-experimental design.
- **Agent recommendation and tradeoffs:** Option 1. It is feasible with the current 66-month
  dataset and can produce transparent, useful evidence without overstating identification.
  It cannot by itself support a strong causal claim. Option 2 prioritizes prediction over
  explanation. Option 3 offers the strongest potential claim but requires additional data and
  a defensible source of exogenous variation before modeling.
- **User decision:** Cross-dataset analytical task accuracy is the product objective. The
  system will use a dataset-independent, provider-agnostic, tool-orchestrated architecture;
  the housing workflow is a benchmark scenario rather than hard-coded product logic.
- **User rationale:** Accuracy must not be sacrificed, and the system must work globally across
  different and previously unseen datasets rather than only on the local housing dataset.
- **Scientific implication:** Determines the estimand family, model validation approach,
  required data expansion, and claim-language ceiling.
- **Artifacts affected:** pre-analysis plan, causal graph, feature ledger, model registry,
  validation plan, claim audit.
- **Timestamp:** 2026-09-11T22:40:21.8891318+03:00
- **Supersedes / superseded by:** none
- **Approval timestamp:** 2026-09-12T03:33:07.7031062+03:00
- **Approval evidence:** User message: "onaylıyorum"

### Clarification recorded on 2026-09-12

- **User constraint:** Accuracy should not be sacrificed. The delivered LLM system must work
  across previously unseen datasets and URL/file inputs; it must not be specialized to the
  current housing dataset.
- **Brief evidence:** The hackathon expects an end-to-end agent that understands questions,
  selects tools, performs and validates multi-step analysis, reads new URL/file inputs during
  the demo, uses Python/open-source libraries and open-weights models, and does not depend on
  third-party LLM APIs.
- **Revised agent recommendation:** Treat cross-dataset analytical task accuracy as the product
  objective. Use a provider-agnostic, tool-orchestrated architecture in which the LLM produces
  a typed analysis plan and routes work, while deterministic Python/DuckDB tools perform
  calculations and an independent validation layer checks results and evidence. Use the
  housing workflow as one benchmark scenario, not as hard-coded product logic.
- **Decision status:** Approved by the user on 2026-09-12. This approves D2-D001 only; the
  complete design remains unlocked.

## D2-D002 — Primary accuracy metric

- **Status:** approved
- **Question:** Which top-level metric should determine whether the agent succeeds on unseen
  analytical tasks?
- **Options considered:**
  1. Verified Task Success Rate: a task succeeds only if all mandatory correctness gates pass.
  2. Weighted composite score across answer, tool choice, evidence, and formatting dimensions.
  3. LLM-judge score of the final response.
- **Agent recommendation and tradeoffs:** Option 1 as the primary metric, with component scores
  reported secondarily. It prevents a numerically wrong or unsupported answer from being hidden
  by strong formatting or fluent language. It is stricter and requires task-specific executable
  checks. Option 2 is easier to optimize but can mask critical failures through averaging.
  Option 3 scales quickly but is less reproducible and can reward plausible wording over factual
  correctness.
- **User decision:** Option 1. Verified Task Success Rate is the primary metric. Component
  scores are secondary diagnostic metrics and cannot compensate for a failed mandatory gate.
- **User rationale:** Not separately stated; the user selected option 1.
- **Scientific implication:** Determines benchmark labels, pass/fail gates, model comparison,
  release thresholds, and regression-test behavior.
- **Artifacts affected:** benchmark specification, evaluator schemas, test fixtures, model
  selection report, release gate.
- **Timestamp:** 2026-09-12T03:33:07.7031062+03:00
- **Supersedes / superseded by:** none
- **Approval timestamp:** 2026-09-12T03:40:58.7689826+03:00
- **Approval evidence:** User message: "1"

## D2-D003 — Agent control architecture

- **Status:** approved
- **Question:** How should the LLM represent and execute multi-step analytical work across
  previously unseen datasets?
- **Options considered:**
  1. Typed plan plus controlled state graph: the LLM emits schema-validated JSON steps; a
     deterministic orchestrator executes tools and enforces validation gates.
  2. Free-form ReAct loop: the LLM repeatedly reasons and calls tools with minimal workflow
     constraints.
  3. Fixed pipeline: every request follows the same hard-coded ingestion, analysis, and report
     sequence.
- **Agent recommendation and tradeoffs:** Option 1. It preserves flexibility while making each
  step inspectable, retryable, testable, and rejectable before execution. It costs more initial
  schema/orchestrator work. Option 2 is fast to prototype but is harder to reproduce and can
  drift or loop. Option 3 is deterministic but cannot generalize well to unrelated datasets and
  prompt types.
- **User decision:** Option 1. The system will use a typed analysis plan and controlled state
  graph. The LLM will propose schema-validated steps; deterministic tools will execute them and
  mandatory validation gates will control progression.
- **User rationale:** Not separately stated; the user selected option 1.
- **Scientific implication:** Determines reproducibility, tool-selection accuracy, failure
  isolation, benchmark observability, and the ability to enforce evidence/causality guardrails.
- **Artifacts affected:** planner schema, orchestrator state machine, tool contracts, execution
  trace, evaluator, retry/failure policy.
- **Timestamp:** 2026-09-12T03:40:58.7689826+03:00
- **Supersedes / superseded by:** none
- **Approval timestamp:** 2026-09-12T04:04:46.6643973+03:00
- **Approval evidence:** User message: "1"

## D2-D004 — Benchmark task-family scope

- **Status:** approved
- **Question:** Which analytical task families must the first globally applicable benchmark
  cover?
- **Options considered:**
  1. Bounded multi-domain tabular benchmark: cover ingestion/schema discovery, cleaning,
     filtering/aggregation, joins and transformations, descriptive statistics, time-series,
     statistical inference with causal-language guardrails, and evidence-linked reporting
     across several unrelated domains.
  2. Narrow statistical-analysis benchmark: prioritize descriptive statistics, regression,
     and time-series tasks while treating ingestion, cleaning, and reporting as supporting
     utilities rather than scored capabilities.
  3. Maximum-breadth benchmark: include tabular data plus unstructured text, images,
     geospatial data, streaming sources, and domain-specific workflows in the first release.
- **Agent recommendation and tradeoffs:** Option 1. It tests the complete analytical chain on
  unrelated datasets and supports the global requirement without making the first release
  unmanageably broad. It requires a deliberately balanced task matrix and multiple fixtures.
  Option 2 is easier to optimize but can report high model accuracy while failing at real-world
  ingestion or cleaning. Option 3 demonstrates breadth but spreads evaluation and engineering
  effort too thin, making accuracy and failure diagnosis harder.
- **User decision:** Option 1. The first benchmark will cover a bounded but complete set of
  tabular-analysis tasks across unrelated domains: ingestion and schema discovery, cleaning,
  filtering and aggregation, joins and transformations, descriptive statistics, time-series,
  statistical inference with causal-language safeguards, and evidence-linked reporting.
- **User rationale:** Not separately stated; the user selected option 1.
- **Scientific implication:** Determines what “generalization” means, which mandatory gates
  feed Verified Task Success Rate, the benchmark dataset portfolio, and the minimum tool set.
- **Artifacts affected:** benchmark specification, task taxonomy, dataset registry, evaluator
  fixtures, tool backlog, release criteria.
- **Timestamp:** 2026-09-12T04:04:46.6643973+03:00
- **Supersedes / superseded by:** none
- **Approval timestamp:** 2026-09-12T04:43:24.9921022+03:00
- **Approval evidence:** User message: "1"

## D2-D005 — Generalization test split

- **Status:** approved
- **Question:** How should benchmark data be divided so that measured success represents
  performance on genuinely unseen datasets rather than memorized schemas or leaked rows?
- **Options considered:**
  1. Hierarchical held-out split: keep complete datasets and source schemas separated across
     development and hidden test sets; include both unseen datasets from represented domains
     and at least one held-out domain. Use chronological splits inside forecasting tasks.
  2. Random row split within every dataset: distribute rows from each dataset among training,
     validation, and test sets.
  3. Strict leave-one-domain-out evaluation: repeat evaluation with each entire domain held out
     in turn, including its datasets, schemas, and vocabulary.
  4. Time-boxed hybrid (`D2-D005-H1`): use hierarchical held-out datasets and one entirely
     unseen domain for the primary release metric, then run a frozen three-fold
     leave-one-domain-out diagnostic stress test within a fixed four-hour budget.
- **Agent recommendation and tradeoffs:** Option 4, proposal `D2-D005-H1`. It retains Option
  1's practical hidden release test and adds Option 3's cross-domain stress signal, while
  capping the work at three domains, six datasets, fifteen cases, and four stress-test hours.
  The tradeoff is that three domains provide evidence of transfer but cannot establish
  universal generalization. Option 2 is simple and data-efficient but can substantially
  overstate real-world accuracy. Full Option 3 remains stronger at larger scale but exceeds
  the current delivery window.
- **User decision:** Option 4, proposal `D2-D005-H1`. Use hierarchical hidden dataset/domain
  evaluation as the primary release track and a frozen, four-hour leave-one-domain-out run as
  the diagnostic stress track, within the approved three-domain/six-dataset scope ceiling.
- **User rationale:** Preserve the stronger cross-domain test without exceeding the hackathon
  delivery window.
- **Scientific implication:** Determines whether Verified Task Success Rate estimates
  interpolation, new-dataset transfer, or new-domain transfer and whether time-series results
  are protected from future leakage.
- **Artifacts affected:** dataset registry, split manifest, benchmark runner, hidden evaluator,
  leakage audit, model-selection report.
- **Timestamp:** 2026-09-12T04:43:24.9921022+03:00
- **Supersedes / superseded by:** none
- **Approval timestamp:** 2026-09-13T17:57:16.5689683+03:00
- **Approval evidence:** User message: "onaylıyorum"

### Hybrid proposal D2-D005-H1 — 2026-09-12

- **Status:** approved
- **Scope:** Three domains, two independent datasets per domain, twelve successful cases and
  three controlled failure cases.
- **Primary track:** Hidden complete-dataset split with new datasets in represented domains and
  one entirely held-out domain; chronological splitting for forecasting tasks.
- **Stress track:** Three frozen leave-one-domain-out configurations, no tuning between folds,
  maximum four hours total.
- **Schedule:** Build and rehearse through September 17, freeze by September 18 at 18:00, run
  sealed evaluation September 19, package on September 20.
- **Audit rule:** Preserve first-run results; any post-test repair creates a new benchmark
  version and cannot overwrite the official first score.
- **Detailed proposal:** `analysis/plans/day2_hybrid_benchmark_proposal.md`
- **Approval timestamp:** 2026-09-13T17:57:16.5689683+03:00
- **Approval evidence:** User message: "onaylıyorum"

## D2-D006 — Analytical tool interface

- **Status:** approved
- **Question:** How much freedom should the LLM have when translating a typed plan into
  executable data operations?
- **Options considered:**
  1. Layered universal interface with a guarded escape hatch: the normal path uses a compact
     set of schema-validated, dataset-independent operations over immutable dataset handles;
     unsupported calculations may use restricted Python only after policy checks and must pass
     the same output/evidence validators.
  2. Unrestricted generated Python: the LLM writes and runs arbitrary analysis code for every
     task.
  3. Large domain-specific tool registry: provide separate purpose-built tools for housing,
     retail, energy, and each future domain.
- **Agent recommendation and tradeoffs:** Option 1. Typed universal operations maximize
  reproducibility and validation coverage, while the restricted fallback prevents the fixed
  tool vocabulary from blocking genuinely new analyses. It requires clear dataset-handle,
  operation-result, provenance, and sandbox contracts. Option 2 has maximum short-term
  flexibility but makes safety, repeatability, and numerical verification harder. Option 3
  can be accurate inside known domains but scales poorly and contradicts the global-system
  objective.
- **User decision:** Option 1. Use schema-validated, dataset-independent operations over
  immutable dataset handles as the normal path, with restricted Python available only as a
  policy-checked fallback whose outputs must pass the same validators.
- **User rationale:** Not separately stated; the user selected option 1.
- **Scientific implication:** Determines whether computations are reproducible, whether every
  result can be traced to source rows and transformations, how unsupported operations fail,
  and whether new datasets require new domain code.
- **Artifacts affected:** tool schemas, dataset-handle contract, planner schema, execution
  sandbox, provenance trace, validation layer, integration tests.
- **Timestamp:** 2026-09-13T17:57:16.5689683+03:00
- **Supersedes / superseded by:** none
- **Approval timestamp:** 2026-09-13T17:58:56.3473179+03:00
- **Approval evidence:** User message: "1"

## D2-D007 — Verification architecture

- **Status:** approved
- **Question:** What should independently determine whether an executed analytical result is
  safe to present as correct?
- **Options considered:**
  1. Risk-tiered deterministic verifier: validate schemas and assumptions before execution,
     enforce invariants and lineage during execution, independently recompute critical numbers
     with reference functions afterward, and use an LLM critic only for narrative/evidence
     consistency rather than as the numerical authority.
  2. Second-LLM verification: send the plan, tool trace, and answer to another model and let its
     verdict determine acceptance.
  3. Tool self-verification: accept a result when the executing tool returns success and its
     output matches the declared schema.
- **Agent recommendation and tradeoffs:** Option 1. It makes mandatory accuracy gates
  reproducible and catches plausible-looking numerical, unit, time-alignment, lineage, and
  claim-language errors. Recomputing only critical outputs keeps it feasible within the
  schedule, but requires separate reference functions and explicit invariants. Option 2 is
  useful as a secondary semantic critic but can agree with the original model's mistake and is
  not deterministic. Option 3 is fastest but cannot detect a validly shaped yet incorrect
  calculation or a flawed method choice.
- **User decision:** Option 1. Use risk-tiered deterministic verification: pre-execution schema
  and assumption checks, execution-time invariants and lineage, independent recomputation of
  critical values, and an LLM critic only for secondary narrative/evidence review.
- **User rationale:** Not separately stated; the user selected option 1.
- **Scientific implication:** Determines the independence of Verified Task Success Rate,
  numerical trustworthiness, protection against shared failure modes, and whether narrative
  claims can exceed their supporting evidence.
- **Artifacts affected:** verifier contracts, reference computations, invariant registry,
  evidence graph, claim checker, benchmark gates, failure reports.
- **Timestamp:** 2026-09-13T17:58:56.3473179+03:00
- **Supersedes / superseded by:** none
- **Approval timestamp:** 2026-09-13T18:00:27.1336955+03:00
- **Approval evidence:** User message: "1"

## D2-D008 — LLM candidate-selection policy

- **Status:** approved
- **Question:** How should the team choose the primary open-weights LLM from the models that
  Kloudeks makes available?
- **Options considered:**
  1. Fixed paired bake-off: shortlist two or three available models, hold prompts, tool schemas,
     temperature, step limits, and development cases constant, run repeated paired trials, and
     select by Verified Task Success Rate; use worst-family accuracy, variance, latency, and
     resource use as ordered tie-breakers.
  2. Choose the largest or most capable-looking available model from published specifications
     and perform only a smoke test.
  3. Multi-model router or ensemble from the first release: classify each request and dispatch
     it to different specialist models, possibly adding a separate critic model.
- **Agent recommendation and tradeoffs:** Option 1. It measures actual tool-planning and
  analytical accuracy under the project's constraints instead of assuming that parameter size
  predicts success. A single selected model also keeps failures attributable and deployment
  manageable. It consumes a bounded evaluation budget and depends on receiving the exact
  Kloudeks model list and quotas. Option 2 is faster but risks choosing a model that is weak at
  structured outputs or tool use. Option 3 may eventually improve accuracy, but routing errors,
  extra latency, and additional configurations are difficult to diagnose before September 20.
- **User decision:** Option 1. Shortlist two or three Kloudeks models and compare them under
  fixed prompts, tool schemas, sampling settings, limits, and paired development cases. Select
  primarily by Verified Task Success Rate with the declared ordered tie-breakers.
- **User rationale:** Not separately stated; the user selected option 1.
- **Scientific implication:** Determines whether model selection is evidence-based, whether
  comparisons are paired and reproducible, and whether performance differences can be
  separated from prompt, tool, and sampling changes.
- **Artifacts affected:** model candidate registry, evaluation matrix, run manifests,
  model-selection report, deployment configuration, regression baseline.
- **Timestamp:** 2026-09-13T18:00:27.1336955+03:00
- **Supersedes / superseded by:** none
- **Approval timestamp:** 2026-09-13T18:03:02.0368931+03:00
- **Approval evidence:** User message: "1"

## D2-D009 — Recovery and failure policy

- **Status:** approved
- **Question:** When a tool call, plan step, or verification gate fails, how aggressively
  should the agent attempt recovery before refusing to produce a result?
- **Options considered:**
  1. Error-aware bounded recovery with fail-closed behavior: do not retry deterministic data,
     schema, permission, or scientific-validity failures unchanged; allow one retry for a
     transient infrastructure error and one schema-constrained replan for a correctable plan
     or verification failure, with at most two recovery actions overall. If the gate still
     fails, return an explicit partial/abstaining answer with the trace and required remedy.
  2. Aggressive autonomous recovery: let the agent repeatedly revise code, tools, parameters,
     and plans until it succeeds or reaches a high global step/time limit.
  3. Immediate stop: perform no automatic retry or replan after any failure; always return the
     first error to the user.
- **Agent recommendation and tradeoffs:** Option 1. It recovers from common transient and
  repairable mistakes without allowing loops, silent assumption changes, or repeated attempts
  to optimize against a failed correctness gate. The fixed recovery budget improves latency
  predictability but may abstain on a task that a longer search could solve. Option 2 may solve
  more edge cases, but it increases latency, nondeterminism, and the risk of changing the
  question merely to obtain a passing result. Option 3 is maximally predictable but too brittle
  for live URL, file, and model-service failures.
- **User decision:** Option 1. Use error-aware bounded recovery with at most one transient retry,
  one schema-constrained replan, and two recovery actions overall. Deterministic, permission,
  data-availability, or scientific-validity failures fail closed; unresolved cases return an
  explicit partial or abstaining answer with the trace and remedy.
- **User rationale:** Not separately stated; the user selected option 1.
- **Scientific implication:** Determines reproducibility, abstention quality, protection
  against result-seeking specification changes, and how failures contribute to Verified Task
  Success Rate.
- **Artifacts affected:** state graph, error taxonomy, retry controller, audit trace,
  user-facing failure schema, benchmark failure cases, latency budget.
- **Timestamp:** 2026-09-13T18:03:02.0368931+03:00
- **Supersedes / superseded by:** none
- **Approval timestamp:** 2026-09-13T18:04:52.1595468+03:00
- **Approval evidence:** User message: "1"

## D2-D010 — Causal-claim guardrail

- **Status:** approved
- **Question:** Under what conditions may the global analysis agent describe a relationship as
  causal rather than descriptive, associational, or predictive?
- **Options considered:**
  1. Evidence-ladder hard gate: classify the requested claim level before analysis; require an
     explicit exposure, outcome, estimand, timing, causal graph/variable roles, credible
     identification mechanism, design-specific diagnostics, and bounded falsification checks
     before permitting causal language. If any required element is absent, automatically
     downgrade the wording and state the identification gap. Require human confirmation of the
     design before releasing a causal headline.
  2. Statistical-consensus rule: permit cautious causal wording when regression, temporal
     precedence, Granger tests, and several robustness specifications point in the same
     direction.
  3. Complete causal-language ban: never allow causal analysis or causal wording, regardless of
     dataset or study design.
- **Agent recommendation and tradeoffs:** Option 1. It generalizes across domains by testing
  the identification argument rather than relying on a particular statistical method. It
  allows genuine experiments and defensible quasi-experiments while safely downgrading ordinary
  observational analyses. It requires a typed causal-design record and may reject valid but
  insufficiently documented causal requests. Option 2 can convert correlated trends or shared
  confounding into a false causal claim; agreement among tests does not create exogenous
  variation. Option 3 is safe but needlessly prevents the system from handling datasets that
  genuinely support causal identification.
- **User decision:** Option 1. Apply an evidence-ladder hard gate. Permit causal language only
  when the typed causal-design record contains the estimand, timing, variable roles, credible
  identification mechanism, required diagnostics, and falsification checks, followed by human
  confirmation. Otherwise downgrade the claim and expose the identification gap.
- **User rationale:** Not separately stated; the user selected option 1.
- **Scientific implication:** Sets the maximum evidence label, prevents correlation or Granger
  predictability from being promoted to causation, and determines when missing confounders or
  identification assumptions must block a headline claim.
- **Artifacts affected:** intent/claim classifier, causal-design schema, DAG/role registry,
  method eligibility rules, claim audit, verifier gates, user-facing limitations.
- **Timestamp:** 2026-09-13T18:04:52.1595468+03:00
- **Supersedes / superseded by:** none
- **Approval timestamp:** 2026-09-13T18:06:54.4775487+03:00
- **Approval evidence:** User message: "1"

## D2-D011 — Per-task latency and quota ceiling

- **Status:** approved
- **Question:** What execution budget should the live agent receive before it must return a
  verified partial result or abstain?
- **Options considered:**
  1. Accuracy-first bounded tiers: target at most 60 seconds for simple inspection/aggregation
     and 150 seconds for multi-step analysis, with a 180-second hard cap, at most four LLM
     calls, and at most ten executed tool steps. The D2-D009 recovery attempts count inside
     these limits; reaching a cap produces a traced partial/abstaining result.
  2. Correctness-at-any-latency: allow up to ten minutes and a high call/step budget whenever
     the agent believes more work may improve the answer.
  3. Latency-first demo mode: impose a 30-second hard cap, at most two LLM calls, and at most
     five tool steps for every task.
- **Agent recommendation and tradeoffs:** Option 1. It protects the user's accuracy priority
  while keeping live demonstration behavior bounded and measurable. Separate simple and
  complex targets avoid penalizing necessary validation work, while the hard cap prevents an
  unbounded demo. The provisional numbers must be checked against the actual Kloudeks latency
  and quota during the paired model bake-off; any material revision requires a recorded
  amendment before the September 18 freeze. Option 2 may improve rare complex cases but can
  exhaust quota or fail within the unknown demo duration. Option 3 is responsive but conflicts
  with independent verification and can sacrifice multi-step task accuracy.
- **User decision:** Option 1. Use accuracy-first bounded tiers: target 60 seconds for simple
  tasks and 150 seconds for multi-step analysis, with a 180-second hard cap, four LLM calls,
  and ten tool steps. Recovery counts inside the budget; a cap produces a traced partial or
  abstaining result. Validate the provisional limits during the model bake-off.
- **User rationale:** Not separately stated; the user selected option 1.
- **Scientific implication:** Determines whether model comparisons use equal compute, whether
  VTSR can be improved by silently spending more inference, and how timeout/abstention cases
  enter the benchmark.
- **Artifacts affected:** orchestrator limits, benchmark manifest, model-comparison protocol,
  latency report, quota monitor, timeout response schema.
- **Timestamp:** 2026-09-13T18:06:54.4775487+03:00
- **Supersedes / superseded by:** none
- **Approval timestamp:** 2026-09-13T18:08:58.2129544+03:00
- **Approval evidence:** User message: "1"

## D2-D012 — User-facing reporting contract

- **Status:** approved
- **Question:** How should the agent balance a concise answer with the evidence and execution
  detail required for auditability?
- **Options considered:**
  1. Answer-first progressive disclosure: lead with the verified result in the user's language;
     show the evidence level, period, units, transformation, uncertainty, verification status,
     and direct source references beside the relevant claim; select a table or chart only when
     it improves comprehension; keep the full step trace and machine-readable artifacts
     available behind an expandable/downloadable detail layer.
  2. Executive-summary output: provide a polished short narrative and final chart/table while
     hiding most method, provenance, and verification details unless the user explicitly asks.
  3. Full audit output by default: display the complete plan, every tool input/output,
     diagnostics, logs, and source metadata before presenting the conclusion.
- **Agent recommendation and tradeoffs:** Option 1. It makes the answer immediately useful
  without separating claims from their essential evidence, while retaining a full audit trail
  for reviewers. It requires a structured response schema and two presentation layers. Option
  2 is visually simple but makes unsupported or mis-scoped claims harder to detect during the
  demo. Option 3 maximizes transparency but burdens ordinary users and can obscure the actual
  answer in implementation detail.
- **User decision:** Option 1. Use answer-first progressive disclosure in the user's language,
  with claim-adjacent period, unit, transformation, uncertainty, evidence level, verification
  status, and source references, plus an expandable/downloadable full trace.
- **User rationale:** Not separately stated; the user selected option 1.
- **Scientific implication:** Determines whether reported claims retain their units, time
  scope, uncertainty, evidence level, and provenance, and whether reviewers can reconstruct
  the result without overwhelming the primary user experience.
- **Artifacts affected:** response schema, UI result view, evidence cards, chart/table selector,
  downloadable trace, claim audit, demo script.
- **Timestamp:** 2026-09-13T18:08:58.2129544+03:00
- **Supersedes / superseded by:** none
- **Approval timestamp:** 2026-09-13T18:11:02.2870911+03:00
- **Approval evidence:** User message: "1"

## D2-D013 — Numerical correctness tolerances

- **Status:** approved
- **Question:** How close must a computed value be to the sealed gold result for its numerical
  correctness gate to pass?
- **Options considered:**
  1. Precision-aware typed tolerances declared before execution: require exact matches for
     dates, categories, row membership, integer counts, booleans, and failure classes; compare
     unrounded deterministic floating-point results using
     `abs(error) <= max(1e-8, 1e-6 * abs(gold))` by default; override this only when a case's
     documented source precision or method justifies a predeclared tolerance. A numerically
     close result still fails if its method, filter, unit, or time alignment is wrong.
  2. Universal percentage tolerance: accept every numerical answer within plus or minus one
     percent of the gold result, regardless of data type, source precision, or operation.
  3. Semantic/manual tolerance: let a human or LLM judge decide whether the answer is close
     enough after reading the final response.
- **Agent recommendation and tradeoffs:** Option 1. It is strict for exact analytical facts,
  handles floating-point behavior without confusing presentation rounding with calculation
  accuracy, and permits justified source-specific precision rules without changing them after
  seeing the answer. It requires the benchmark steward to store type and tolerance metadata in
  every case contract. Option 2 is simple but is too permissive for small values and exact
  counts and too strict or meaningless near zero. Option 3 is flexible but not reproducible and
  can reward plausible prose over correct computation.
- **User decision:** Option 1. Require exact matching for typed exact facts and use
  `abs(error) <= max(1e-8, 1e-6 * abs(gold))` for deterministic floating-point results unless
  documented source precision or method justifies a case-specific tolerance declared before
  execution. Numerical proximity cannot excuse a wrong method, filter, unit, or time alignment.
- **User rationale:** Not separately stated; the user selected option 1.
- **Scientific implication:** Determines false-pass and false-fail rates in Verified Task
  Success Rate and prevents rounding, unit, filter, or alignment errors from being hidden by a
  broad tolerance.
- **Artifacts affected:** case schema, gold-answer registry, numeric comparator, benchmark
  report, verifier tests, presentation-rounding policy.
- **Timestamp:** 2026-09-13T18:11:02.2870911+03:00
- **Supersedes / superseded by:** none
- **Approval timestamp:** 2026-09-13T18:19:32.8849051+03:00
- **Approval evidence:** User message: "1"

## D2-D014 — Release and global-readiness threshold

- **Status:** approved
- **Question:** What minimum sealed-benchmark performance permits the team to present the
  system as release-ready and cross-domain capable?
- **Options considered:**
  1. Critical-zero high bar: require at least 10 of 11 sealed Track A cases to pass (90.9%),
     all three controlled failure cases and the primary housing scenario to pass, and zero
     critical failures involving fabricated evidence, wrong headline units/dates/population,
     leakage, causal overclaim, or unsafe execution. Track B remains diagnostically separate
     from Track A VTSR, but every fold must complete and the worst domain must pass at least 4
     of 5 cases before using the “cross-domain capable” claim.
  2. Perfect-score release: require all 11 Track A cases and all 5 cases in every Track B fold
     to pass with no exceptions.
  3. Aggregate-only threshold: allow release when at least 8 of 11 Track A cases pass, without
     mandatory case classes or a worst-domain floor.
- **Agent recommendation and tradeoffs:** Option 1. It allows one non-critical sealed failure
  while making correctness, safe abstention, provenance, leakage, and causal integrity
  non-negotiable. The worst-domain floor prevents a strong average from hiding failure on the
  unseen domain. With only eleven sealed cases, the estimate remains coarse and must be shown
  as 10/11 rather than as false-precision percentages alone. Option 2 is an excellent target
  but turns one minor presentation or parser defect into total release failure in a small
  hackathon benchmark. Option 3 is easier to meet but conflicts with the approved accuracy
  objective and can hide catastrophic failures through averaging.
- **User decision:** Option 1. Require at least 10 of 11 sealed Track A cases, all three
  controlled failure cases, the primary housing scenario, and zero critical failures. Complete
  every Track B fold and require at least 4 of 5 cases in the worst domain before using the
  cross-domain-capable claim.
- **User rationale:** Not separately stated; the user selected option 1.
- **Scientific implication:** Defines the product claim supported by the sealed evaluation,
  separates critical from non-critical failures, and prevents aggregate accuracy from masking
  unsafe behavior or domain collapse.
- **Artifacts affected:** release gate, benchmark report, failure severity taxonomy,
  global-readiness claim, demo checklist, regression baseline.
- **Timestamp:** 2026-09-13T18:19:32.8849051+03:00
- **Supersedes / superseded by:** none
- **Approval timestamp:** 2026-09-13T18:29:22.7663466+03:00
- **Approval evidence:** User message: "1"

## Pre-lock decision queue — resolved

All product-architecture and benchmark-policy decisions D2-D001 through D2-D014 and housing
research decisions D2-D015 through D2-D026 are resolved. D2-D020 is superseded by the clearer
primary computation in D2-D026; the remaining approved decisions form locked version 1.0.
The Kloudeks model list/quota and benchmark-steward assignment remain explicit implementation
dependencies, not silent design choices and not reasons to alter the scientific estimand.

## D2-D015 — Primary housing benchmark question

- **Status:** approved
- **Question:** Which question should be the primary scientific benchmark for the existing
  2021-01 through 2026-06 monthly housing-finance dataset?
- **Options considered:**
  1. Adjusted delayed association: estimate how a one-percentage-point monthly change in the
     housing-loan rate is associated with subsequent mortgaged-housing-sales count, while
     accounting for outcome persistence, seasonality, inflation, and pre-exposure
     macro-financial conditions supported by the causal graph.
  2. Time-ordered forecasting: test whether lagged housing-loan rates and macro-financial
     variables improve out-of-sample forecasts of mortgaged sales relative to a seasonal
     persistence baseline.
  3. Mediation/mechanism analysis: estimate how much of the rate-to-sales relationship operates
     through changes in real housing-loan stock.
- **Agent recommendation and tradeoffs:** Option 1. It directly exercises the project's
  highest-value data relationships, delayed effects, time-series safeguards, adjustment logic,
  uncertainty, and causal-language guardrails while remaining honest at the associational
  evidence level. Option 2 is more objectively validated out of sample but changes the primary
  goal from explanation to prediction. Option 3 is substantively interesting but the current
  66-month observational series and incomplete confounder set cannot support a strong mediation
  interpretation.
- **User decision:** Option 1. Use the adjusted delayed association between the monthly
  housing-loan-rate change and subsequent mortgaged-housing-sales count as the primary
  scientific housing benchmark, with outcome persistence, seasonality, inflation, and only
  causally justified pre-exposure macro-financial conditions considered for adjustment.
- **User rationale:** Not separately stated; the user selected option 1.
- **Scientific implication:** Freezes the primary outcome/exposure family and whether the
  housing benchmark evaluates explanation, prediction, or mediation.
- **Artifacts affected:** pre-analysis plan, causal graph, transformation ledger, model
  registry, robustness plan, claim audit, benchmark case contract.
- **Timestamp:** 2026-09-13T18:31:34.4313046+03:00
- **Supersedes / superseded by:** none
- **Approval timestamp:** 2026-09-13T18:43:51.5494873+03:00
- **Approval evidence:** User message: "1"

## D2-D016 — Primary response horizon

- **Status:** approved
- **Question:** Over which post-rate-change horizon should the primary housing benchmark
  summarize the association with mortgaged housing sales?
- **Options considered:**
  1. Cumulative 1–3 month response: treat months `t+1`, `t+2`, and `t+3` as the pre-specified
     response window and make their cumulative association the primary estimate; show the
     month-specific pattern as secondary detail.
  2. One-month response only: estimate the association with `t+1` mortgaged sales as the sole
     primary horizon.
  3. Cumulative 1–6 month response: use months `t+1` through `t+6` as the primary response
     window.
- **Agent recommendation and tradeoffs:** Option 1. Mortgage applications and completed sales
  can react with administrative and behavioral delay, so a three-month window is more credible
  than an immediate-only effect while remaining parsimonious for 66 monthly observations. It
  also reduces the temptation to select whichever single lag looks strongest after estimation.
  Option 2 preserves the most observations and simplest interpretation but can miss a delayed
  response. Option 3 captures a slower mechanism but consumes more degrees of freedom, raises
  multicollinearity and structural-instability risk, and makes a cumulative result harder to
  localize in this short sample.
- **User decision:** Option 1. Use the cumulative association across months `t+1`, `t+2`, and
  `t+3` as the primary horizon; retain horizon-specific estimates as supporting evidence.
- **User rationale:** Not separately stated; the user selected option 1.
- **Scientific implication:** Freezes the temporal target before model fitting and bounds the
  lag features, cumulative-effect calculation, placebo leads, and robustness horizons. The
  outcome transformation and final effect unit will be fixed in the next decision.
- **Artifacts affected:** pre-analysis plan, transformation ledger, feature matrix, model
  registry, model results, robustness grid, benchmark gold answer.
- **Timestamp:** 2026-09-13T18:59:56.1775136+03:00
- **Supersedes / superseded by:** cumulative horizon retained; primary aggregate computation
  clarified by D2-D026
- **Approval timestamp:** 2026-09-13T19:06:00.8017598+03:00
- **Approval evidence:** User message: "1"

## D2-D017 — Outcome transformation and seasonal handling

- **Status:** approved
- **Question:** How should monthly mortgaged-sales counts be transformed and seasonality be
  represented in the primary specification?
- **Options considered:**
  1. Natural-log count with parsimonious annual Fourier seasonality: model
     `log(housing_sales_mortgaged_count)` and represent the smooth annual cycle with one sine
     and one cosine term. Interpret the rate-change association approximately in percentage
     terms and report the exact back-transformation.
  2. Year-over-year log change: model
     `100 * (log(sales_t) - log(sales_t-12))`; annual differencing absorbs much seasonality but
     discards the first twelve observations and changes the target to annual sales growth.
  3. Raw count with month-of-year fixed effects: keep the outcome in housing-sale counts and
     include eleven monthly indicators; interpretation is direct in counts but the scale is
     heteroskedastic and seasonality consumes many degrees of freedom.
- **Agent recommendation and tradeoffs:** Option 1. All observed counts are positive, the log
  scale makes proportional changes comparable across low- and high-sales months, and two
  Fourier terms preserve far more information than eleven month indicators in a 66-month
  sample. Its cost is that seasonality is assumed to vary smoothly and coefficients require
  careful exact percentage back-transformation. Option 2 offers a strong seasonal comparison
  but reduces the usable sample and entangles the response with the prior year's base. Option
  3 gives intuitive count units but risks unstable variance and overfitting.
- **User decision:** Option 1. Use the natural log of monthly mortgaged-sales count as the
  primary outcome and represent annual seasonality parsimoniously with one sine and one cosine
  Fourier term. Report exact percentage back-transformations for effects.
- **User rationale:** Not separately stated; the user selected option 1.
- **Scientific implication:** Fixes the primary outcome scale, the meaning of the cumulative
  1–3 month estimate, the number of seasonal parameters, and how effect sizes will be reported.
- **Artifacts affected:** pre-analysis plan, feature matrix, transformation ledger, model
  registry, model results, diagnostics, robustness grid, figures, benchmark gold answer.
- **Timestamp:** 2026-09-13T19:06:00.8017598+03:00
- **Supersedes / superseded by:** none
- **Approval timestamp:** 2026-09-13T19:53:48.9671065+03:00
- **Approval evidence:** User message: "1"

## D2-D018 — Target pathway and housing-credit role

- **Status:** approved
- **Question:** Should the primary analysis preserve the pathway through housing-credit stock,
  or condition on that pathway to target a narrower direct association?
- **Options considered:**
  1. Total delayed association: treat post-exposure housing-loan stock as a mediator on the
     path `rate change → mortgage demand/credit stock → mortgaged sales`; exclude its
     contemporaneous and future values from the primary adjustment set. Pre-exposure credit
     conditions may be used as baseline proxies if justified separately.
  2. Direct association net of credit stock: include contemporaneous or post-exposure real
     housing-loan stock so the rate coefficient represents only the remaining pathway not
     carried through observed credit volume.
  3. Parallel mechanism analysis: keep the total association as primary and add a formal
     mediation decomposition through real housing-loan stock as a co-primary result.
- **Agent recommendation and tradeoffs:** Option 1. It matches the approved question about the
  overall delayed rate-sales relationship and avoids controlling away a mechanism the project
  is trying to observe. Its limitation is that the estimate combines all rate-related paths
  and remains associational because important common causes are unmeasured. Option 2 answers a
  narrower question but conditioning on a post-exposure mediator can create overcontrol or
  collider bias. Option 3 is informative in principle, but 66 national monthly observations
  and incomplete confounder measurement are not sufficient for a defensible mediation claim.
- **User decision:** Option 1. Target the total delayed association and treat contemporaneous
  or post-exposure housing-loan stock as a mediator excluded from the primary adjustment set.
  Permit only separately justified pre-exposure credit conditions as baseline proxies.
- **User rationale:** Not separately stated; the user selected option 1.
- **Scientific implication:** Determines the estimand's pathway, the causal graph role of
  housing-loan stock, and which time-indexed credit variables are prohibited or eligible in the
  primary adjustment set.
- **Artifacts affected:** causal graph, adjustment-set registry, pre-analysis plan, feature
  matrix, model registry, limitations statement, claim audit.
- **Timestamp:** 2026-09-13T19:53:48.9671065+03:00
- **Supersedes / superseded by:** none
- **Approval timestamp:** 2026-09-13T20:27:09.8695110+03:00
- **Approval evidence:** User message: "1"

## D2-D019 — Primary adjustment set

- **Status:** approved
- **Question:** Which pre-exposure variables should the primary model use to reduce confounding
  while remaining parsimonious enough for 66 monthly observations?
- **Options considered:**
  1. Parsimonious graph-based core: include lagged log mortgaged sales for persistence; the
     approved sine/cosine pair for seasonality; lagged monthly log CPI change for inflation;
     and lagged monthly log change in real consumer-loan stock as a broad credit/demand proxy.
     Reserve lagged housing-price growth and pre-exposure housing-loan-stock growth for
     sensitivity analyses. All time-varying controls are measured at `t-1` relative to the
     rate change at `t`.
  2. Rich current-data adjustment: use the core set and also include lagged housing-price
     growth plus lagged real housing-loan-stock growth in the primary model.
  3. Dynamics-only adjustment: include only lagged outcome and the seasonal Fourier pair;
     leave CPI and broad credit conditions out of the primary model.
- **Agent recommendation and tradeoffs:** Option 1. It honors the approved requirement to
  account for persistence, seasonality, inflation, and prior macro-financial conditions while
  limiting parameter count and blocking future leakage. It does not eliminate confounding:
  policy rate, income/employment, housing supply, exchange rate, lending standards, regulation,
  and expectations remain absent and must cap the claim at adjusted association. Option 2 uses
  more observed context but risks multicollinearity and overcontrol, especially because prior
  housing credit can reflect earlier rate exposure. Option 3 is statistically lean but leaves
  the most obvious observed macro confounding unaddressed and conflicts with D2-D015.
- **User decision:** Option 1. For the first demo, use the parsimonious graph-based core with
  lagged log mortgaged sales, the seasonal Fourier pair, lagged monthly log CPI change, and
  lagged monthly log change in real consumer-loan stock. Keep lagged housing-price growth and
  pre-exposure housing-loan-stock growth for sensitivity analyses.
- **User rationale:** The user selected option 1 specifically for the first demo.
- **Scientific implication:** Freezes the primary adjustment variables, their timing, and the
  known unmeasured-confounder list; determines which extra variables are robustness checks
  rather than result-selected controls.
- **Artifacts affected:** causal graph, adjustment-set registry, transformation ledger,
  feature mart, pre-analysis plan, model registry, robustness table, limitations statement.
- **Timestamp:** 2026-09-13T20:27:09.8695110+03:00
- **Supersedes / superseded by:** none
- **Approval timestamp:** 2026-09-13T20:36:06.8398782+03:00
- **Approval evidence:** User message: "1 ile devam edelim o zaman ilk demo için"

## D2-D020 — Primary model family

- **Status:** superseded
- **Question:** Which model family should estimate the approved horizon-specific and cumulative
  1–3 month adjusted association in the first demo?
- **Options considered:**
  1. Parsimonious local projections: fit three pre-specified horizon regressions for `t+1`,
     `t+2`, and `t+3` using the same exposure and `t-1` adjustment set; report each horizon and
     a pre-specified cumulative statistic whose uncertainty preserves cross-horizon covariance.
  2. Single distributed-lag autoregression: regress current log sales on rate changes lagged
     one to three months plus the approved controls; use the sum of lag coefficients as the
     cumulative association.
  3. ARDL/error-correction model: estimate short- and long-run level relationships after
     integration and cointegration diagnostics.
- **Agent recommendation and tradeoffs:** Option 1. It maps directly to D2-D016's question—one
  rate change at month `t` followed by outcomes at `t+1` through `t+3`—and produces a clear
  three-point response path with only three small regressions. It costs some precision at later
  horizons and requires joint uncertainty for the cumulative result. Option 2 is compact and
  familiar, but its sum answers how several prior rate changes relate to one current outcome,
  which is not exactly the approved forward-horizon estimand. Option 3 is poorly aligned with
  the first-demo question and would require stronger long-run time-series assumptions than the
  current design has established.
- **User decision:** Option 1. Use three parsimonious local-projection regressions for `t+1`,
  `t+2`, and `t+3`, with the same exposure and `t-1` adjustment set, and construct the
  cumulative 1–3 month statistic with cross-horizon dependence retained in its uncertainty.
- **User rationale:** Not separately stated; the user selected option 1.
- **Scientific implication:** Determines how the `t` exposure maps to `t+1`–`t+3` outcomes,
  how the cumulative result is constructed, and which model diagnostics and uncertainty
  calculations are required.
- **Artifacts affected:** pre-analysis plan, model registry, model results, diagnostics,
  robustness table, claim audit, benchmark gold computation.
- **Timestamp:** 2026-09-13T20:36:06.8398782+03:00
- **Supersedes / superseded by:** superseded by D2-D026; the three local projections are
  retained as secondary horizon-path models rather than the source of the primary cumulative
  scalar
- **Approval timestamp:** 2026-09-13T20:40:38.1170334+03:00
- **Approval evidence:** User message: "1"

## D2-D021 — Inference and diagnostic-failure policy

- **Status:** approved
- **Question:** How conservative should the first demo be about uncertainty, validation, and
  models that fail time-series diagnostics?
- **Options considered:**
  1. Two-layer inference with a hard downgrade rule: use small-sample-corrected Newey–West/HAC
     intervals for each horizon, with lag length tied to the horizon; obtain the cumulative
     1–3 month interval from a fixed-seed moving-block bootstrap that preserves serial and
     cross-horizon dependence. Compare against the identical persistence/seasonal/macro model
     with the rate exposure removed; do not use a random train/test split for this explanatory
     estimand. If the design is rank-deficient, the effective sample is inadequate, residual
     dependence remains severe, estimates are unstable, or the bootstrap fails, remove the
     headline estimate and label the result diagnostic-failed/exploratory.
  2. HAC-only inference with a warning rule: use horizon-specific HAC intervals and an analytic
     approximation for the cumulative interval; retain a headline estimate when diagnostics
     warn, but display the warning and sensitivity results beside it.
  3. Prediction-style validation: use a chronological holdout and select/report the model with
     the best out-of-sample prediction error, with conventional regression intervals for its
     coefficients.
- **Agent recommendation and tradeoffs:** Option 1. It treats monthly serial dependence and
  the covariance among the three horizons explicitly, keeps the comparison fair through an
  exposure-free baseline, and prevents a fragile estimate from becoming the demo headline.
  The cost is wider intervals and more computation; with roughly 66 months, the bootstrap is
  still an approximation rather than a guarantee. Option 2 is simpler but its cumulative
  uncertainty is easier to understate and a warning-only policy can leave an unstable number
  in the headline. Option 3 is useful for forecasting, but predictive fit is not validation of
  the approved adjusted-association estimand and model selection on a small holdout would add
  avoidable variance.
- **User decision:** Option 1. Use two-layer time-series inference, an exposure-free matched
  baseline, no random train/test split, and a hard downgrade rule that withholds the headline
  estimate when the primary specification fails material diagnostics.
- **User rationale:** The user selected option 1 because it is the most scientifically robust
  route among the presented choices.
- **Scientific implication:** Fixes the primary standard-error method, cross-horizon
  uncertainty calculation, baseline comparison, role of time splitting, and the rule for
  withholding an unreliable headline result.
- **Artifacts affected:** pre-analysis plan, inference specification, model registry, model
  results, diagnostics, robustness table, claim audit, benchmark gold answer.
- **Timestamp:** 2026-09-13T20:40:38.1170334+03:00
- **Supersedes / superseded by:** primary cumulative-interval computation clarified by
  D2-D026; matched baseline, hard downgrade rule, horizon HAC intervals, and two-layer
  dependence-aware verification remain approved
- **Approval timestamp:** 2026-09-13T20:47:00.8405984+03:00
- **Approval evidence:** User message: "1 en sağlam yol oysa"

## D2-D022 — Bounded robustness and falsification grid

- **Status:** approved
- **Question:** How broad should the pre-declared robustness and falsification package be for
  the first demo?
- **Options considered:**
  1. Compact six-part grid: keep the full-sample primary estimate unchanged and test only
     (a) a 1–6 month secondary horizon, (b) mortgage share as an alternative outcome,
     (c) annual log change in mortgaged sales as an alternative outcome transformation,
     (d) the two reserved pre-exposure controls—lagged housing-price growth and lagged real
     housing-loan-stock growth—added as a richer adjustment set, (e) pre-specified future-rate
     placebo leads, and (f) leave-one-month-out influence plus a fixed early/late-sample
     stability comparison. Never delete an unusual month from the primary estimate; judge
     robustness jointly by direction, magnitude, interval width, and diagnostics.
  2. Minimal three-part grid: run only the richer adjustment set, future-rate placebo leads,
     and leave-one-month-out influence analysis.
  3. Broad multiverse: try all plausible outcomes, transformations, lag windows, control
     combinations, seasonality encodings, and sample cuts, then summarize the distribution of
     estimates.
- **Agent recommendation and tradeoffs:** Option 1. It directly probes the principal threats
  to the approved interpretation—horizon choice, outcome definition, transformation,
  measured confounding, reverse timing/common shocks, and single-month or regime dependence—
  without allowing an open-ended specification search. It costs several secondary fits and
  some checks will be imprecise in 66 months, so none may replace the primary result. Option 2
  is faster but leaves the headline vulnerable to outcome and horizon definitions. Option 3
  looks comprehensive, but in this sample it creates severe multiplicity and researcher-
  degrees-of-freedom risk unless treated as a separate exploratory study.
- **User decision:** Option 1. Use the compact six-part robustness and falsification grid,
  retain every unusual month in the primary full-sample estimate, and prohibit expansion into
  an outcome-driven specification search.
- **User rationale:** Not separately stated; the user selected option 1.
- **Scientific implication:** Fixes which alternatives may challenge the primary conclusion,
  which results are explicitly secondary, and how sensitivity changes the conclusion without
  result-selected exclusions.
- **Artifacts affected:** pre-analysis plan, model registry, robustness results, diagnostics,
  figures, limitations statement, claim audit.
- **Timestamp:** 2026-09-13T20:47:00.8405984+03:00
- **Supersedes / superseded by:** none
- **Approval timestamp:** 2026-09-13T20:49:05.8244691+03:00
- **Approval evidence:** User message: "1"

## D2-D023 — Practical-importance and uncertainty threshold

- **Status:** approved
- **Question:** What minimum magnitude and uncertainty standard must the cumulative 1–3 month
  estimate meet before the demo describes it as a practically meaningful association?
- **Options considered:**
  1. Conservative minimum-effect rule: define an exact back-transformed cumulative response
     of 5% in either direction per `+1` percentage-point monthly rate increase as the smallest
     practically meaningful association. Call the direction and magnitude supported only
     when the entire 95% confidence interval lies beyond `-5%` or `+5%`; call a point estimate
     beyond 5% but an interval crossing that boundary suggestive but uncertain; otherwise
     report the result as small or inconclusive. This 5% threshold is a pre-analysis project
     convention, not a claim that the market has a universal cutoff.
  2. Conventional significance plus magnitude rule: retain the same 5% point-estimate
     threshold but call it supported whenever the 95% interval excludes zero, even if the
     interval still includes effects smaller than 5%.
  3. Continuous reporting only: pre-specify no minimum effect; always report the estimate and
     interval and leave practical importance to the reader without a pass/fail label.
- **Agent recommendation and tradeoffs:** Option 1. It requires the data to support not merely
  a nonzero association but one large enough to matter under the chosen project convention,
  which best matches the accuracy-first policy. It will often return “inconclusive” with only
  66 months, but that is the appropriate cost of a strong claim. Option 2 is more likely to
  produce a headline but can certify a statistically detectable yet practically small effect.
  Option 3 avoids an arbitrary cutoff but makes downstream benchmark labels and team wording
  less reproducible and easier to reinterpret after seeing the result.
- **User decision:** Option 1. Use a 5% exact back-transformed cumulative response per `+1`
  percentage-point monthly rate increase as the smallest practically meaningful association,
  and require the entire 95% confidence interval to lie beyond that threshold before calling
  the magnitude and direction supported.
- **User rationale:** Not separately stated; the user selected option 1.
- **Scientific implication:** Fixes the smallest effect size of interest and the interval rule
  separating supported, suggestive, small, and inconclusive results; it does not override the
  diagnostic or robustness requirements in D2-D021 and D2-D022.
- **Artifacts affected:** pre-analysis plan, model results interpretation, robustness table,
  report headline, claim audit, benchmark gold answer.
- **Timestamp:** 2026-09-13T20:49:05.8244691+03:00
- **Supersedes / superseded by:** threshold retained and attached by D2-D026 to the direct
  next-three-month total-sales estimand
- **Approval timestamp:** 2026-09-13T20:50:47.8881108+03:00
- **Approval evidence:** User message: "1"

## D2-D024 — Claim ceiling and result-dependent wording

- **Status:** approved
- **Question:** What is the strongest headline claim the housing benchmark may produce, and
  how must that wording change when evidence is weak or diagnostics fail?
- **Options considered:**
  1. Strict adjusted-association ceiling: even if every diagnostic, robustness check, placebo,
     and practical threshold passes, use only wording of the form “In Türkiye's 2021-01 to
     2026-06 monthly data, a one-percentage-point monthly increase in the housing-loan rate was
     associated with an estimated X% cumulative change in mortgaged sales over the following
     1–3 months, after the pre-specified adjustments (95% CI: L to U).” Explicitly state that
     unmeasured policy, income/employment, supply, exchange-rate, expectations, regulation,
     and lending-standard factors prevent a causal interpretation. If robustness is mixed,
     say specification-sensitive; if D2-D023 is not met, say small/inconclusive or suggestive
     but uncertain; if D2-D021 fails, withhold the numerical headline and report only the
     diagnostic failure and descriptive evidence.
  2. Mechanism-suggestive ceiling: allow “rate increases contributed to/led to lower mortgaged
     sales” when the sign, placebo, robustness, and threshold checks agree, while retaining a
     general observational-data caveat.
  3. Numerical-first reporting: always headline the point estimate and 95% interval, then put
     evidence-level, diagnostic, and confounding qualifications in a limitations section.
- **Agent recommendation and tradeoffs:** Option 1. The national observational series has no
  independently justified exogenous rate variation and lacks several common causes, so even a
  stable temporal pattern supports an adjusted association rather than a causal effect. This
  rule also makes the benchmark's language deterministic across supported, sensitive,
  inconclusive, and diagnostic-failed outcomes. Its cost is a more cautious demo headline.
  Option 2 sounds more explanatory but “contributed to” or “led to” implies identification the
  design does not possess. Option 3 preserves numbers but can mislead because most readers
  anchor on the headline before reaching caveats.
- **User decision:** Option 1. Cap the housing result at an adjusted-association claim, require
  the period, contrast, horizon, adjustments, and uncertainty in the headline, prohibit causal
  verbs, and follow the pre-specified downgrade or withholding rules when evidence is weak or
  diagnostics fail.
- **User rationale:** Not separately stated; the user selected option 1.
- **Scientific implication:** Fixes the maximum evidence label, permitted verbs, mandatory
  context and uncertainty fields, and the downgrade path for weak, sensitive, or failed
  results.
- **Artifacts affected:** pre-analysis plan, report, figures, claim audit, benchmark gold
  answer, demo script, team-facing summary.
- **Timestamp:** 2026-09-13T20:50:47.8881108+03:00
- **Supersedes / superseded by:** claim ceiling retained; cumulative headline quantity
  clarified by D2-D026
- **Approval timestamp:** 2026-09-13T20:54:18.6731652+03:00
- **Approval evidence:** User message: "1"

## D2-D025 — Expected direction and contradiction rule

- **Status:** approved
- **Question:** Before fitting the primary model, what sign should the economic mechanism
  predict, and what evidence should count against that prediction?
- **Options considered:**
  1. Pre-specify a negative directional expectation: a `+1` percentage-point monthly increase
     in the housing-loan rate is expected to be associated with lower cumulative mortgaged
     sales over `t+1` to `t+3`, because higher borrowing cost should reduce mortgage-financed
     demand. Treat a supported positive association, material future-rate placebo relations,
     or sign reversal across the central robustness checks as evidence against this simple
     mechanism; report such evidence rather than redefining the hypothesis.
  2. Pre-specify a non-directional hypothesis: either a positive or negative cumulative
     adjusted association is compatible with the primary question, using two-sided inference
     and no directional contradiction criterion beyond a null or unstable result.
  3. Pre-specify a regime-dependent sign: allow the association to differ across low/high-rate
     or early/late regimes and make the regime interaction part of the primary model.
- **Agent recommendation and tradeoffs:** Option 1. It records the economically natural
  mechanism before results are visible and makes contradictory evidence auditable. The
  expectation is not proof: policy responses, anticipation, rationing, or omitted macro shocks
  could produce a positive or unstable observed association, which would weaken the mechanism
  story. Option 2 is safer if no directional theory is intended but is less discriminating as
  a falsifiable benchmark. Option 3 may be plausible economically, yet defining regimes or
  estimating interactions with 66 observations would add substantial discretion and
  imprecision to the first demo.
- **User decision:** Option 1. Pre-specify a negative association between a `+1` percentage-
  point monthly housing-loan-rate increase and cumulative mortgaged sales over `t+1` to
  `t+3`; treat a supported positive result, material future-rate placebo relation, or central
  robustness sign reversal as evidence against the simple borrowing-cost mechanism.
- **User rationale:** Not separately stated; the user selected option 1.
- **Scientific implication:** Freezes the expected sign and the evidence that contradicts the
  proposed borrowing-cost mechanism without changing the adjusted-association claim ceiling.
- **Artifacts affected:** pre-analysis plan, causal graph narrative, robustness interpretation,
  report, claim audit, benchmark gold answer.
- **Timestamp:** 2026-09-13T20:54:18.6731652+03:00
- **Supersedes / superseded by:** none
- **Approval timestamp:** 2026-09-13T20:56:00.8075008+03:00
- **Approval evidence:** User message: "1"

## D2-D026 — Direct cumulative estimand repair

- **Status:** approved
- **Question:** After the result-blind combination audit found that summing log local-
  projection coefficients is not the same as a percentage change in arithmetic three-month
  sales, how should the primary cumulative estimand be defined?
- **Options considered:**
  1. Direct three-month aggregate endpoint: make
     `log(sales[t+1] + sales[t+2] + sales[t+3])` the primary outcome, regress it on the rate
     change at `t` and the approved `t-1` controls, and interpret
     `100 * (exp(beta) - 1)` as the adjusted percentage association with total mortgaged sales
     over the next three months. Keep the three horizon-specific local projections as
     secondary path evidence. Use small-sample-corrected HAC for the overlapping primary
     endpoint and a dependence-preserving bootstrap as corroboration.
  2. Integrated local-projection index: keep the sum of the `t+1`, `t+2`, and `t+3` log
     coefficients as primary, but label its back-transformation an integrated multiplicative
     response index rather than a percentage change in three-month total sales.
  3. Equal-weight horizon average: average the three horizon-specific proportional responses
     and interpret the result as the average monthly association over the next three months,
     not as an association with total sales.
- **Agent recommendation and tradeoffs:** Option 1. It directly matches the approved phrase
  “cumulative 1–3 month sales,” gives the 5% practical threshold an unambiguous domain meaning,
  and avoids estimating cross-horizon covariance merely to construct the primary scalar. It
  adds one pre-specified regression, but the primary common sample still has at most 61 rows
  and remains parsimonious; the local projections preserve timing detail. Option 2 requires
  the fewest code changes but produces a less intuitive index that is easy to misreport.
  Option 3 is understandable but answers an average-month question instead of the approved
  total-sales question.
- **User decision:** Option 1. Use the log of the direct next-three-month mortgaged-sales total
  as the primary endpoint, retain `t+1`, `t+2`, and `t+3` local projections as secondary path
  evidence, apply the 5% threshold directly to the total-sales percentage association, and
  use HAC inference with dependence-preserving bootstrap corroboration.
- **User rationale:** The user approved the revised design after requesting a result-blind
  review of the rejected option combinations and the new possibilities they could create.
- **Scientific implication:** Supersedes D2-D020 and clarifies the cumulative-statistic
  portions of D2-D016, D2-D021, D2-D023, and D2-D024 while retaining their horizon,
  adjustment, robustness, threshold, and claim-ceiling policies.
- **Artifacts affected:** pre-analysis plan, transformation ledger, feature matrix, model
  registry, model results, diagnostics, robustness table, report, claim audit, benchmark gold
  answer.
- **Timestamp:** 2026-09-13T21:02:31.7016861+03:00
- **Supersedes / superseded by:** supersedes D2-D020 and clarifies the cumulative-statistic
  portions of D2-D016, D2-D021, D2-D023, and D2-D024
- **Approval timestamp:** 2026-09-13T21:07:35.7227106+03:00
- **Approval evidence:** User message: "evet yeni tasarımı onaylıyorum"

Result-blind combination review (same evening, no fitted result inspected): the
typed-planner + guarded-tools + deterministic-verifier bundle remains the first
release; summing three local-projection log coefficients is an integrated
log-response index, not a percentage change in arithmetic three-month total
sales — that is the error this decision repairs. Maximum leakage-free primary
sample under the current transformations is 61 rows. Standalone review file
folded here on 19 September; original
`docs/analysis/DAY2_PRELOCK_COMBINATION_REVIEW.md` remains in git history.

## D2-D027 — Design version 1.0 lock

- **Status:** approved
- **Question:** Should the result-blind, fully resolved decision set including D2-D026 be
  frozen as the executable Day 2 design?
- **Options considered:**
  1. Lock version 1.0 and require a preserved, user-approved version amendment for any future
     substantive change.
  2. Keep the design open for additional pre-model alternatives.
- **Agent recommendation and tradeoffs:** Option 1. The alternative-combination review found
  no stronger first-release product bundle and repaired the only material scientific
  interpretation issue before any fitted result was inspected. Locking now prevents
  result-dependent redesign; the cost is that genuinely new evidence will require an explicit
  amendment rather than an informal edit.
- **User decision:** Option 1. Lock the revised design as version 1.0 and close `grill-me`.
- **User rationale:** The user explicitly approved the new design after asking the agent to
  lock `grill-me` if the review was complete.
- **Scientific implication:** Establishes the executable pre-analysis specification and the
  immutable reference point for later diagnostics, robustness checks, claims, and amendments.
- **Artifacts affected:** decision register, pre-analysis plan, tickets, implementation,
  model registry, report, claim audit, benchmark gold answer.
- **Timestamp:** 2026-09-13T21:07:35.7227106+03:00
- **Supersedes / superseded by:** none
- **Approval timestamp:** 2026-09-13T21:07:35.7227106+03:00
- **Approval evidence:** User message: "evet yeni tasarımı onaylıyorum"

## D2-D028 — Staged activation of the 21-question acceptance scope

- **Status:** approved
- **Question:** Now that the reviewed data package covers all 21 acceptance questions, how
  should the product scope expand beyond the four-question v1 lock?
- **Options considered:**
  1. Treat all 21 questions as the release acceptance target, but activate capabilities in
     risk-ordered waves. Integrate and verify the catalog/lakehouse foundation first; then
     enable deterministic table work, panel and frequency-aware work, advanced analytical
     operators, and URL/OCR work. A question is supported only after its own deterministic
     verification gate passes.
  2. Enable all 21 questions in one delivery without intermediate capability gates.
  3. Keep the product scope at Q01, Q02, Q20, and Q21 while storing the broader data package
     only as future catalog material.
- **Agent recommendation and tradeoffs:** Option 1. It satisfies the team's 21-question
  system objective without converting data availability into an unsupported product claim.
  It preserves accuracy through per-wave lineage, unit, frequency, numerical, and claim
  gates. Option 2 has the shortest nominal schedule but couples unrelated failure modes and
  makes regressions harder to localize. Option 3 is safest operationally but does not meet the
  broadened acceptance objective.
- **User decision:** Option 1. The release target is all 21 questions, activated in verified,
  risk-ordered waves; unverified questions remain explicitly unsupported until their gate
  passes.
- **User rationale:** Not separately stated; the user selected option 1.
- **Scientific implication:** The existing housing estimand, pre-analysis specification, and
  adjusted-association claim ceiling do not change. Advanced questions must still satisfy the
  evidence ladder; broader data coverage cannot upgrade an associational result to a causal
  claim.
- **Artifacts affected:** scope fixture, capability matrix, catalog/lakehouse integration,
  runtime registry, verifier suite, benchmark split, release report, current-status document,
  and implementation tickets.
- **Timestamp:** 2026-09-15T03:33:47.4690149+03:00
- **Supersedes / superseded by:** amends the product-scope portion of D2-D027; preserves the
  scientific design and claim limits of version 1.0
- **Approval timestamp:** 2026-09-15T03:33:47.4690149+03:00
- **Approval evidence:** User message: "1"

## D2-D029 — Q05 consumer-loan denominator and direct-source control

- **Status:** approved
- **Question:** Which denominator should Q05 use for the year-end shares of housing, vehicle,
  and personal loans within consumer loans?
- **Options considered:**
  1. Use the sum of the three monthly BDDK component stocks as the operational denominator,
     but activate it only after reconciling that sum to BDDK's direct monthly consumer-loans
     total.
  2. Use the Day 1 weekly-bulletin series monthly last observation, accepting that it is a
     different observation date from the monthly component stocks.
  3. Use only BDDK's direct monthly consumer-loans total as the denominator and do not retain
     a component-sum control.
- **Agent recommendation and tradeoffs:** Option 1. It keeps numerator and denominator on the
  same BDDK monthly, month-end basis and makes the classification identity independently
  testable. Option 2 mixes the last Friday with month-end stocks. Option 3 is authoritative but
  would lose the explicit component reconciliation that detects scope drift or accidental
  inclusion of individual credit cards.
- **User decision:** Option 1, conditional on comparing several values with the direct BDDK
  monthly total and proceeding only if they agree.
- **User rationale:** The user required the direct-source comparison before implementation.
- **Pre-implementation evidence:** BDDK monthly item `1533`, Sector / Total (TL), was compared
  with items `1534 + 1535 + 1536` over all 66 months from 2021-01 through 2026-06. The
  pre-specified pass rule was absolute difference at most 1 million TL because each published
  component is rounded to whole millions. All 66 months passed; 45 were exact and the maximum
  absolute difference was 1 million TL. The five requested-period year ends, 2021-12 through
  2025-12, matched exactly: 776,748; 1,084,553; 1,517,449; 2,022,087; and 2,939,960 million TL.
- **Scientific implication:** Q05 uses monthly month-end stocks only. The operational share
  denominator is `housing + vehicle + personal`; the direct item is a mandatory terminal
  reconciliation and never includes individual credit cards. The Day 1 weekly-last total is
  not mixed into Q05.
- **Artifacts affected:** BDDK monthly source configuration and handoff, catalog binding,
  Q05 recipe, verifier, capability matrix, benchmark, and ticket D2-012.
- **Timestamp:** 2026-09-15T04:12:42.8933676+03:00
- **Supersedes / superseded by:** none
- **Approval timestamp:** 2026-09-15T04:12:42.8933676+03:00
- **Approval evidence:** User message: "1 fakat uygulamadan önce birkaç değeri 3. maddedeki bddk verileriyle karşılaştır. tutuyorsa uygula"

## D2-D030 — Q13 primary province-ranking measure

- **Status:** approved; included in locked version 1.3
- **Question:** Which metric should determine the highest and lowest ten provinces in Q13?
- **Options considered:**
  1. Rank the 81 provinces by the credit-to-deposit ratio; retain total credit and total
     deposits as displayed context columns, and report `YURT DIŞI` separately.
  2. Rank by total credit stock and show the ratio only as context.
  3. Produce three co-primary rankings for the ratio, total credit, and total deposits.
- **Agent recommendation and tradeoffs:** Option 1. It answers the stated credit/deposit
  balance question directly and avoids allowing province size to substitute for balance-sheet
  intensity. Option 2 would be dominated by large provincial economies. Option 3 is broader
  but makes the requested highest/lowest result ambiguous and increases output complexity.
- **User decision:** Option 1. The primary highest/lowest-ten ordering is the credit-to-deposit
  ratio; credit and deposit stocks remain visible in the result.
- **User rationale:** Not separately stated; the user selected option 1.
- **Scientific implication:** The descriptive population is the 81 provinces observed in
  2026-Q2. `YURT DIŞI` is preserved as a separate contextual row and excluded from the ranking.
  Missing or non-positive deposit denominators cannot enter the ranking and must trigger a
  typed limitation or explicit exclusion record rather than imputation.
- **Artifacts affected:** Q13 recipe, result table, map encoding, verifier, evidence payload,
  capability matrix, narrow evaluation, and TICKET-D2-012.
- **Timestamp:** 2026-09-15T15:34:19.3019287+03:00
- **Supersedes / superseded by:** none
- **Approval timestamp:** 2026-09-15T15:34:19.3019287+03:00
- **Approval evidence:** User message: "1"

## D2-D031 — Q13 total-credit definition and optional decomposition

- **Status:** approved; included in locked version 1.3
- **Question:** Should Q13 use the official total cash-credit field alone, the narrower cash-
  credit field, or a total-credit ratio with an optional performing/non-performing detail?
- **Options considered:**
  1. Use `toplam_nakdi_krediler` as the ratio numerator and do not expose its components.
  2. Use only `nakdi_krediler`, excluding `takipteki_alacaklar` from the numerator.
  3. Use `toplam_nakdi_krediler` as the numerator and expose `nakdi_krediler` plus
     `takipteki_alacaklar` only as optional detail when the source supports the decomposition.
- **Agent recommendation and tradeoffs:** The initial recommendation was option 1 because it
  preserves the official total and minimizes output and portability requirements. After the
  user asked about option 3's disadvantages, the recommendation was revised to option 3 with
  optional—not mandatory—decomposition. This preserves the same primary ratio while allowing
  source-supported audit detail without causing otherwise answerable datasets to fail.
- **User decision:** Revised option 3. Compute the primary ratio as
  `toplam_nakdi_krediler / toplam_mevduat`; show `nakdi_krediler` and
  `takipteki_alacaklar` only in optional evidence/detail when both are available and reconcile.
- **User rationale:** The user approved the revised hybrid after reviewing option 3's risks.
- **Pre-lock evidence:** In the 2026-Q2 FinTürk slice, all 82 records satisfy
  `toplam_nakdi_krediler = nakdi_krediler + takipteki_alacaklar`. The slice contains 81
  provinces plus one `YURT DIŞI` row, no `TOPLAM` row, and no non-positive total-deposit
  denominator.
- **Scientific implication:** The province ranking and map never change according to whether
  the optional decomposition exists. Missing decomposition columns suppress only the detail;
  missing/non-positive `toplam_mevduat` still blocks or explicitly excludes the affected ratio.
- **Artifacts affected:** Q13 recipe schema, optional evidence detail, catalog requirements,
  verifier, portability tests, capability matrix, and TICKET-D2-012.
- **Timestamp:** 2026-09-15T15:45:21.0614645+03:00
- **Supersedes / superseded by:** none
- **Approval timestamp:** 2026-09-15T15:45:21.0614645+03:00
- **Approval evidence:** User message: "onaylıyorum"

## D2-D032 — Q13 map as a conditional presentation artifact

- **Status:** approved; included in locked version 1.3
- **Question:** Should missing or incomplete province geometry block Q13's verified financial
  answer, permit a geometry fallback, or limit only the map artifact?
- **Options considered:**
  1. Verify and return the numerical table independently; produce the choropleth only when a
     trusted entity-to-geometry crosswalk covers every ranked province, otherwise attach a
     typed `map_limitation`.
  2. Treat the map as mandatory and fail the complete Q13 answer if any province geometry is
     missing or ambiguous.
  3. Fall back to province-centroid points when administrative boundaries are unavailable.
- **Agent recommendation and tradeoffs:** Option 1. It preserves a verified financial result
  across datasets without representing point locations as administrative-area intensity.
  Option 2 is strict but unnecessarily couples financial coverage to geospatial coverage.
  Option 3 increases visual availability but can misrepresent the quantity being mapped.
- **User decision:** Option 1. The table and ranking may pass independently; the map requires
  a complete trusted geometry join and otherwise returns an explicit map-only limitation.
- **User rationale:** Not separately stated; the user selected option 1.
- **Scientific implication:** A missing map cannot upgrade, alter, or invalidate the verified
  financial ranking. Map coverage, unmatched keys, boundary source, and geometry hash must be
  audited separately. No centroid or fuzzy-name fallback is permitted silently.
- **Artifacts affected:** Q13 artifact contract, geometry registry/crosswalk, map verifier,
  evidence payload, typed limitation, portability tests, capability matrix, and TICKET-D2-012.
- **Timestamp:** 2026-09-15T15:48:35.0540010+03:00
- **Supersedes / superseded by:** none
- **Approval timestamp:** 2026-09-15T15:48:35.0540010+03:00
- **Approval evidence:** User message: "1"

## D2-D033 — Q13 typed currency and scale preservation

- **Status:** approved; included in locked version 1.3
- **Question:** Should FinTürk monetary amounts remain only in source-scale thousand TRY,
  be permanently converted, or use a preserved source layer plus a readable display layer?
- **Options considered:**
  1. Preserve source values with explicit `currency=TRY` and `scale=thousand` metadata,
     compute ratios from the same-scale source values, and display an exact derived million-TRY
     view while retaining the raw values in evidence/download detail.
  2. Keep and display only the source-scale thousand-TRY values.
  3. Permanently convert the stored values to million TRY and omit the source-scale values
     from the result contract.
- **Agent recommendation and tradeoffs:** Option 1. It includes option 2's audit value without
  forcing readers to parse very large source-scale numbers. Option 2 is exact but less
  readable. Option 3 is readable but weakens lineage and increases silent scale-error risk.
- **User decision:** Option 1. Source-scale values remain authoritative; the main table uses
  million TRY, with raw thousand-TRY values and the `/1000` conversion available in evidence.
- **User rationale:** The user considered option 1 more correct and confirmed it after the
  agent clarified that option 2's raw data remains the foundation of option 1.
- **Scientific implication:** Ratio calculations are scale-invariant only after numerator and
  denominator currency/scale compatibility is verified. Stored and verified values are not
  rounded for presentation. Unknown currency or scale fails closed, and no FX conversion is
  allowed without an explicit source and policy.
- **Artifacts affected:** Q13 result schema, catalog unit metadata, transformation lineage,
  verifier, evidence/download detail, portability tests, and TICKET-D2-012.
- **Timestamp:** 2026-09-15T16:10:30.5163392+03:00
- **Supersedes / superseded by:** none
- **Approval timestamp:** 2026-09-15T16:10:30.5163392+03:00
- **Approval evidence:** User message: "1 onaylıyorum"

## D2-D034 — Q13 incomplete-entity coverage behavior

- **Status:** approved; included in locked version 1.3
- **Question:** How should Q13 behave when a requested entity is missing a credit/deposit row
  or has a missing/non-positive deposit denominator?
- **Options considered:**
  1. Return verified calculations for valid entities as a typed `partial_result`, list every
     exclusion and coverage count, and withhold any claim that the ranking covers the complete
     requested universe.
  2. Fail the complete Q13 answer when any requested entity is invalid or absent.
  3. Silently exclude invalid entities and present the remaining ranking as complete.
- **Agent recommendation and tradeoffs:** Option 1. It preserves usable, explicitly bounded
  evidence without fabricating complete-universe coverage. Option 2 maximizes strictness but
  makes the system unnecessarily brittle across datasets. Option 3 can change the observed
  extremes while hiding the selection mechanism and is unacceptable.
- **User decision:** Option 1. Valid rows may be returned only with `partial_result`, explicit
  missing/excluded entities, valid/expected coverage, and no complete-universe headline.
- **User rationale:** Not separately stated; the user selected option 1.
- **Scientific implication:** Top/bottom claims are valid only for a complete declared entity
  universe. Partial results describe the observed valid subset and cannot be synthesized as
  national or full-population extremes. Missing or non-positive denominators are never zero-
  filled or imputed.
- **Artifacts affected:** Q13 execution status, coverage metadata, verifier, claim gate,
  renderer, fault-injection tests, portability benchmark, and TICKET-D2-012.
- **Timestamp:** 2026-09-15T16:12:28.8871712+03:00
- **Supersedes / superseded by:** none
- **Approval timestamp:** 2026-09-15T16:12:28.8871712+03:00
- **Approval evidence:** User message: "1 ile devam et"

## D2-D035 — Q13 top/bottom cutoff ties

- **Status:** approved; included in locked version 1.3
- **Question:** How should Q13 handle equal credit-to-deposit ratios at the tenth-position
  boundary of the highest or lowest group?
- **Options considered:**
  1. Rank on the unrounded ratio and include every entity exactly tied at the boundary, even
     when this makes a group contain more than ten entities.
  2. Force exactly ten entities and break ties alphabetically by entity name.
  3. Force exactly ten entities and break ties by total credit stock.
- **Agent recommendation and tradeoffs:** Option 1. It avoids a financially arbitrary
  tiebreaker and keeps display rounding from changing membership. Option 2 is deterministic but
  substantively meaningless. Option 3 adds a size preference to a ratio-based estimand.
- **User decision:** Option 1. Use full-precision ratios for ranking and include all exact
  boundary ties; round only the displayed value.
- **User rationale:** Not separately stated; the user selected option 1.
- **Scientific implication:** The requested groups may contain more than ten rows and must be
  labeled as top/bottom-ten ranks including boundary ties. Rounded display equality alone does
  not create a tie. Stable ordering inside an exact tie is presentation-only and cannot affect
  membership or claims.
- **Artifacts affected:** Q13 ranking algorithm, result schema, verifier, renderer, tie fault-
  injection tests, benchmark gold answer, and TICKET-D2-012.
- **Timestamp:** 2026-09-15T16:14:11.2475639+03:00
- **Supersedes / superseded by:** none
- **Approval timestamp:** 2026-09-15T16:14:11.2475639+03:00
- **Approval evidence:** User message: "1"

## D2-D036 — Q13 descriptive claim ceiling with separated research hypotheses

- **Status:** approved; included in locked version 1.3
- **Question:** Should Q13 remain purely descriptive, add untested possible explanations, or
  explain provincial ratio differences causally?
- **Options considered:**
  1. Report only verified descriptive rankings and values; state that the source does not
     identify why a province's ratio is high or low.
  2. Add possible economic explanations beside the descriptive result, risking that readers
     treat hypotheses as findings.
  3. Explain the differences causally from the single-quarter cross-section.
  4. Hybrid revision: keep the primary answer strictly descriptive and add a physically and
     semantically separate `research_hypotheses` section whose items are marked `untested`,
     never assign a cause to a specific province, and name the additional data/test required.
- **Agent recommendation and tradeoffs:** The initial recommendation was option 1. After the
  user proposed retaining option 2's benefits inside option 1's accuracy boundary, the
  recommendation was revised to option 4. It provides useful next-step guidance without
  promoting speculation into evidence; it adds a claim-gate and rendering contract.
- **User decision:** Option 4, the hybrid. The verified answer remains descriptive. A separate
  hypothesis section may mention general mechanisms such as deposit base, credit demand,
  headquarters registration, or sector structure only as untested research directions with
  explicit data requirements.
- **User rationale:** The user wanted option 2's research value while preserving option 1's
  evidence discipline.
- **Scientific implication:** No Q13 headline or province-level sentence may attribute cause.
  Hypotheses cannot affect rankings, verification, or support status. The claim gate blocks
  wording equivalent to “province X is high because Y”; each hypothesis must carry an
  `untested` label and a falsifiable next-data/test field.
- **Artifacts affected:** Q13 answer contract, hypothesis schema, renderer separation, claim
  verifier, evidence card, additional-data guidance, fault-injection tests, and TICKET-D2-012.
- **Timestamp:** 2026-09-15T16:16:23.2964871+03:00
- **Supersedes / superseded by:** none
- **Approval timestamp:** 2026-09-15T16:16:23.2964871+03:00
- **Approval evidence:** User message: "onaylıyorum"

## D2-D037 — Lock the Q13 design as version 1.3

- **Status:** approved
- **Question:** Is the complete Q13 decision set in D2-D030 through D2-D036 ready to be frozen
  as the next executable design version?
- **Options considered:**
  1. Lock the complete set as version 1.3 and enter implementation.
  2. Keep grill-me open and revise one or more Q13 choices before implementation.
- **Agent recommendation and tradeoffs:** Option 1. The ranking metric, entity population,
  numerator/denominator, optional decomposition, unit lineage, incomplete-coverage behavior,
  map boundary, tie policy, and claim ceiling are explicit enough to implement without adding
  a result-dependent substantive choice.
- **User decision:** Option 1. Lock the Q13 design as version 1.3 and proceed to implementation.
- **User rationale:** Not separately stated; the user explicitly approved the proposed lock.
- **Scientific implication:** Q13 implementation and verification must trace to D2-D030 through
  D2-D036. Evidence cannot be used to rewrite those choices without a new approved amendment.
- **Artifacts affected:** decision register header, Q13 recipe/verifier/evidence contracts,
  fixture activation, narrow evaluation, capability matrix, and TICKET-D2-012.
- **Timestamp:** 2026-09-15T16:18:36.4781278+03:00
- **Supersedes / superseded by:** extends locked version 1.2; superseded by none
- **Approval timestamp:** 2026-09-15T16:18:36.4781278+03:00
- **Approval evidence:** User message: "onaylıyorum"

## D2-D038 — Integrate the operator-backed baseline before Q14

- **Status:** approved; included in locked version 1.4
- **Question:** Should the next implementation step begin Q14 directly, or first integrate and
  regression-test Kadir's operator-library changes with the already approved Q05/Q13/Q21 flows?
- **Options considered:**
  1. Integrate first: fast-forward the reconciled operator branch, synchronize the latest main
     documentation, run the union regression suite, close the D-gate evidence gaps, then design
     Q14 against the resulting baseline.
  2. Start Q14 on the pre-integration branch and reconcile both lines afterward.
- **Agent recommendation and tradeoffs:** Option 1. The operator library changes the reusable
  execution and lineage substrate used by later questions. Integrating it first prevents Q14
  from being built against a temporary contract and makes regressions visible before another
  panel recipe is added. It delays Q14 by one bounded integration gate but reduces duplicate
  implementation and merge risk.
- **User decision:** Option 1. The team message was sent and the integration-first plan was
  approved.
- **User rationale:** Not separately stated; the user explicitly approved after notifying the
  team.
- **Scientific implication:** Q05/Q13/Q21 estimands, units, claim ceilings, and approved result
  behavior remain unchanged. The merged operator lineage and independent verification become
  the executable baseline. Q14 remains closed until its own panel, join, frequency, unit, and
  limitation decisions are approved and tested.
- **Implementation record:** `origin/feat/catalog-series-bindings` was fast-forwarded through
  `e9ae497`; `origin/main` was synchronized through `5955b56`. The combined operator/recipe and
  D-gate focused suite passed after integration.
- **Artifacts affected:** decision register, scope-expansion workplan, current status, ticket
  index, D-gate acceptance/status records, validator scripts, and regression tests.
- **Timestamp:** 2026-09-15T20:19:07.8674548+03:00
- **Supersedes / superseded by:** extends locked version 1.3; superseded by none
- **Approval timestamp:** 2026-09-15T20:19:07.8674548+03:00
- **Approval evidence:** User message: "mesajı ilettim, onaylıyorum"

## D2-D039 — Preserve Q01 and independently accept its weekly source

- **Status:** approved; included in locked version 1.5
- **Question:** How should the D01 evidence gap for Q01's
  `bddk.housing_loans.total` series be closed?
- **Options considered:**
  1. Preserve Q01's weekly-bulletin `last_observation` definition and produce a separate live
     source acceptance record.
  2. Migrate Q01 to the already accepted monthly-bulletin `month_end` series and rebaseline all
     dependent outputs.
  3. Support both series behind an explicit measure choice.
  4. Temporarily disable Q01 and its Q02/Q21 continuation chain.
- **Agent recommendation and tradeoffs:** Option 1, with a bounded attempt and option 2 only as
  fallback if the official weekly source could not be retrieved. The repository already carries
  the 286 weekly observations, a discriminating frequency-rule verifier, and 66/66 monthly
  last-observation equality. A separate acceptance therefore closes provenance without changing
  Q01, Q02, Q21, their artifact hashes, or their estimands. Option 2 retains functionality but
  changes the measurement definition and every dependent baseline. Option 3 adds avoidable
  product and verification complexity. Option 4 is containment, not closure.
- **User decision:** Option 1.
- **User rationale:** Not separately stated; the user selected option 1 after the cost and
  fallback comparison.
- **Scientific implication:** `bddk.housing_loans.total` remains a weekly BDDK stock reduced by
  the last available observation in each calendar month. It is not interchangeable with
  `bddk.housing_loans.month_end`; the two series keep separate identities and evidence records.
- **Implementation record:** The official weekly `5690 / Krediler / a) Konut / Toplam (TL)`
  response supplied 286 unique observations from 2021-01-08 through 2026-06-26. Declared
  half-up two-decimal storage reconciled 286/286 weekly values, and independent calendar-month
  reduction reconciled 66/66 values to both the BDDK monthly handoff and canonical P0 table.
- **Artifacts affected:** Q01 D01 acceptance record and validator, D-gate status, tests, current
  status, and workplan. Q01/Q02/Q21 outputs are intentionally unaffected.
- **Timestamp:** 2026-09-16T00:25:53.6078070+03:00
- **Supersedes / superseded by:** extends locked version 1.4; superseded by none
- **Approval timestamp:** 2026-09-16T00:25:53.6078070+03:00
- **Approval evidence:** User message: "1"

## D2-D040 — Q14 uses separate credit and deposit growth rankings

- **Status:** approved; included in locked version 1.6
- **Question:** What should “the ten fastest-growing provinces” mean when Q14 asks for both
  real per-capita credit and real per-capita deposit changes?
- **Options considered:**
  1. Produce two separate top-ten rankings—one for real per-capita credit growth and one for
     real per-capita deposit growth—and report their intersection.
  2. Rank only by real per-capita credit growth and show deposit growth as context.
  3. Rank by the gap between credit growth and deposit growth.
- **Agent recommendation and tradeoffs:** Option 1. It gives both requested measures equal
  status and avoids inventing a composite score with no economic weighting rule. It produces a
  slightly longer result than option 2. Option 3 answers a leverage-divergence question rather
  than the requested fastest-growth question and can be dominated by a deposit contraction.
- **User decision:** Option 1. Q14 will return separate credit and deposit top-ten lists plus
  their overlap; no composite ranking will be used.
- **User rationale:** Not separately stated; the user selected option 1.
- **Scientific implication:** Membership in one ranking cannot be described as membership in
  the other. Any overlap statement is a descriptive set comparison, not a combined performance
  score or causal finding.
- **Artifacts affected:** Q14 result schema, ranking verifier, renderer, evidence payload,
  capability fixture, and TICKET-D2-012.
- **Timestamp:** 2026-09-16T00:46:01.1206691+03:00
- **Supersedes / superseded by:** none
- **Approval timestamp:** 2026-09-16T00:46:01.1206691+03:00
- **Approval evidence:** User message: "1"

## D2-D041 — Q14 primary per-capita values with independent population robustness

- **Status:** approved; included in locked version 1.6
- **Question:** Should Q14 use FinTürk's published per-capita credit/deposit values, recompute
  them from a population denominator, or combine both approaches?
- **Options considered:**
  1. Use FinTürk's published per-capita credit and total-deposit fields as the primary values;
     use available totals and population information only for consistency checks.
  2. Recompute per-capita values from FinTürk totals and population inferred from branch count
     times population per branch.
  3. Use a separately collected official TÜİK province-population dataset as the primary
     denominator.
  4. Hybrid revision: keep FinTürk's published per-capita fields primary, and—only where an
     official TÜİK population observation is definitionally and temporally compatible—recompute
     an independent robustness view from the total credit/deposit panels. Never substitute an
     interpolated, projected, or mismatched annual population into the primary ranking.
- **Agent recommendation and tradeoffs:** The initial recommendation was option 1. After the
  user challenged option 3, the recommendation was revised to option 4. This preserves the
  source-published measure and cross-dataset portability while gaining an independent denominator
  check. It adds a TÜİK acquisition and crosswalk gate; if exact 2021-Q1/2026-Q2 alignment cannot
  be established, the robustness result is reported as not testable rather than affecting the
  primary answer.
- **User decision:** Option 4, the hybrid.
- **User rationale:** The user wanted the independent TÜİK population advantage without losing
  the lower-assumption primary path.
- **Scientific implication:** The primary Q14 estimand uses source-published nominal TRY per
  person before deflation. A TÜİK-derived value is explicitly secondary robustness evidence and
  may not change list membership or support status unless a later approved amendment promotes it.
  Differences between the two denominators are reported, not silently reconciled.
- **Artifacts affected:** Q14 series requirements, optional TÜİK source/crosswalk, coverage
  report, transformation lineage, robustness payload, verifier, renderer, and TICKET-D2-012.
- **Timestamp:** 2026-09-16T00:50:41.3387413+03:00
- **Supersedes / superseded by:** none
- **Approval timestamp:** 2026-09-16T00:50:41.3387413+03:00
- **Approval evidence:** User message: "tamamdır bu hibriti kullan"

## D2-D042 — Q14 deflates quarter-end stocks with quarter-end CPI

- **Status:** approved; included in locked version 1.6
- **Question:** Which CPI observation should deflate the 2021-Q1 and 2026-Q2 quarter-end
  per-capita credit and deposit stocks?
- **Options considered:**
  1. Use March 2021 CPI for 2021-Q1 and June 2026 CPI for 2026-Q2, expressing levels in
     constant 2025 TRY.
  2. Use the three-month average CPI for each quarter.
  3. Calculate only a real-growth index without reporting interpretable constant-price levels.
- **Agent recommendation and tradeoffs:** Option 1. The FinTürk observations are quarter-end
  stocks, so matching them to the corresponding quarter-end month CPI preserves timing. A
  quarterly-average CPI is smoother but mismatches a point-in-time stock. An index-only result
  can preserve the ranking but removes constant-price level interpretation.
- **User decision:** Option 1. Use March 2021 and June 2026 CPI.
- **User rationale:** Not separately stated; the user selected option 1.
- **Scientific implication:** Q14 measures province financial values adjusted by a common
  national inflation index. It does not estimate province-specific prices, purchasing power,
  or cost-of-living differences. Real levels use `nominal_value * CPI_2025_base / CPI_t`, and
  endpoint growth is calculated from those deflated levels.
- **Artifacts affected:** Q14 transformation recipe, CPI join contract, unit lineage, result
  schema, verifier, evidence payload, renderer, and TICKET-D2-012.
- **Timestamp:** 2026-09-16T00:54:12.2390453+03:00
- **Supersedes / superseded by:** none
- **Approval timestamp:** 2026-09-16T00:54:12.2390453+03:00
- **Approval evidence:** User message: "1"

## D2-D043 — Q14 ranks cumulative real percentage growth

- **Status:** approved; included in locked version 1.6
- **Question:** Which change metric should define the fastest-growing provinces between
  2021-Q1 and 2026-Q2?
- **Options considered:**
  1. Rank by cumulative real percentage change and report annualized growth plus the absolute
     real TRY-per-person change as context.
  2. Rank by the absolute real TRY-per-person change.
  3. Rank by annualized real percentage growth.
- **Agent recommendation and tradeoffs:** Option 1. Percentage change makes provinces with
  different starting levels comparable and directly represents endpoint change. Absolute change
  can privilege high-base provinces. Annualized growth is useful for interpretation but, because
  all provinces share the same endpoints, it produces the same ordering as cumulative percentage
  growth.
- **User decision:** Option 1. Rank by cumulative real percentage change; retain annualized
  growth and absolute real TRY-per-person change as secondary fields only.
- **User rationale:** Not separately stated; the user selected option 1.
- **Scientific implication:** Credit and deposit rankings use
  `(real_value_2026Q2 / real_value_2021Q1) - 1`. Secondary measures cannot change rank or top-ten
  membership. Annualization uses the exact common quarter span and must be formula-verified.
- **Artifacts affected:** Q14 transformation recipe, ranking schema, verifier, evidence payload,
  renderer, and TICKET-D2-012.
- **Timestamp:** 2026-09-16T00:55:32.4983515+03:00
- **Supersedes / superseded by:** none
- **Approval timestamp:** 2026-09-16T00:55:32.4983515+03:00
- **Approval evidence:** User message: "1"

## D2-D044 — Q14 uses one complete-case province universe

- **Status:** approved; included in locked version 1.6
- **Question:** How should Q14 define ranking eligibility when an endpoint value is missing or
  invalid?
- **Options considered:**
  1. Use one balanced province universe: require valid, positive credit and deposit per-capita
     values at both endpoints for every included province; do not impute and report exclusions.
  2. Use separate eligibility universes for the credit and deposit rankings.
  3. Fill missing endpoints from the nearest quarter or interpolation.
- **Agent recommendation and tradeoffs:** Option 1. It makes the two top-ten lists and their
  intersection directly comparable. It can discard a valid observation for one metric when the
  other metric is missing, but avoids presenting overlap computed from different populations.
  Option 2 preserves more observations but weakens cross-list comparison. Option 3 changes the
  requested endpoint estimand and adds unverifiable assumptions.
- **User decision:** Option 1. Use a shared complete-case universe with no imputation.
- **User rationale:** Not separately stated; the user selected option 1.
- **Scientific implication:** Eligibility requires finite, strictly positive FinTürk-published
  per-capita credit and deposit values at both 2021-Q1 and 2026-Q2. Excluded province names and
  reason codes are mandatory evidence. Fewer than ten eligible provinces produces a shorter list
  and an explicit coverage limitation rather than fabricated membership. Missing optional TÜİK
  robustness data does not exclude a province from the primary universe under D2-D041.
- **Artifacts affected:** Q14 coverage gate, eligibility schema, exclusion report, ranking
  verifier, evidence payload, renderer, and TICKET-D2-012.
- **Timestamp:** 2026-09-16T00:58:52.4731743+03:00
- **Supersedes / superseded by:** none
- **Approval timestamp:** 2026-09-16T00:58:52.4731743+03:00
- **Approval evidence:** User message: "1"

## D2-D045 — Q14 requires exact common endpoint coverage

- **Status:** approved; included in locked version 1.6
- **Question:** What conditions should make Q14's common-period coverage gate pass?
- **Options considered:**
  1. Require exact 2021-Q1 and 2026-Q2 FinTürk observations for both measures plus exact March
     2021 and June 2026 CPI observations; permit no date substitution or interpolation.
  2. Substitute the nearest observation within the requested quarter when an endpoint is absent.
  3. Interpolate missing financial or price observations.
- **Agent recommendation and tradeoffs:** Option 1. It keeps every province on the requested
  endpoints and makes a coverage failure explicit. Options 2 and 3 increase completion but can
  silently compare different reference dates or estimated rather than observed endpoint values.
- **User decision:** Option 1. Require exact endpoint and price-month coverage.
- **User rationale:** Not separately stated; the user selected option 1.
- **Scientific implication:** The primary calculation runs only when both financial measures
  have exact 2021-Q1 and 2026-Q2 records and national CPI has exact March 2021 and June 2026
  observations. No nearest-date, forward/backward-fill, or interpolation operator is allowed.
  With at least ten eligible provinces, rankings may be produced alongside disclosed exclusions;
  with fewer than ten, the output is shorter and explicitly coverage-limited. Optional TÜİK
  robustness remains outside this primary gate under D2-D041.
- **Artifacts affected:** Q14 temporal coverage gate, failure taxonomy, recipe, verifier,
  evidence payload, renderer, and TICKET-D2-012.
- **Timestamp:** 2026-09-16T01:00:52.4746333+03:00
- **Supersedes / superseded by:** none
- **Approval timestamp:** 2026-09-16T01:00:52.4746333+03:00
- **Approval evidence:** User message: "1"

## D2-D046 — Q14 preserves boundary ties and uses absolute change only for display order

- **Status:** approved; included in locked version 1.6
- **Question:** How should Q14 handle exact cumulative-growth ties at the tenth-rank boundary?
- **Options considered:**
  1. Include every province exactly tied at the boundary using full-precision growth, allowing
     more than ten rows.
  2. Force exactly ten rows and break ties alphabetically.
  3. Force exactly ten rows and break ties by absolute real TRY-per-person change.
  4. Hybrid revision: preserve all exact boundary ties as in option 1, then order tied rows for
     display by absolute real TRY-per-person change without changing membership.
- **Agent recommendation and tradeoffs:** The initial recommendation was option 1. After the
  user asked why option 3 was not preferred, the recommendation was revised to option 4. Using
  absolute change to exclude a tied province would favor higher starting levels even though the
  growth rate is identical. Using it only for presentation retains its informative value without
  changing the percentage-growth estimand.
- **User decision:** Option 4, the hybrid.
- **User rationale:** The user approved retaining the informational benefit of option 3 without
  using it to remove an exactly tied province.
- **Scientific implication:** Rank membership is computed from unrounded cumulative real growth
  and includes every exact tenth-boundary tie. Within an exact tie, descending absolute real
  TRY-per-person change determines display order only; a final normalized province-name order
  provides deterministic presentation if the secondary value is also equal. Display rounding
  never creates or breaks a tie.
- **Artifacts affected:** Q14 ranking algorithm, result schema, verifier, renderer, tie fault-
  injection tests, evidence payload, and TICKET-D2-012.
- **Timestamp:** 2026-09-16T01:07:18.3793539+03:00
- **Supersedes / superseded by:** none
- **Approval timestamp:** 2026-09-16T01:07:18.3793539+03:00
- **Approval evidence:** User message: "onaylıyorum"

## D2-D047 — Q14 remains strictly descriptive

- **Status:** approved; included in locked version 1.6
- **Question:** Should Q14 report only verified descriptive comparisons, add explicitly untested
  hypotheses, or attribute province growth differences to economic causes?
- **Options considered:**
  1. Report only verified real-growth values, rankings, overlap, coverage, and robustness; make
     no province-level causal attribution.
  2. Add a separately labeled section of untested economic hypotheses.
  3. Explain province differences causally after collecting additional data.
- **Agent recommendation and tradeoffs:** Option 1. Q14 is a deterministic comparison and
  coverage task, not an approved identification design. Additional observational covariates can
  support later descriptive or associational research but do not alone establish causality.
  Option 2 is allowed under strict labels but is unnecessary for the requested answer. Option 3
  requires a separate causal design, credible exogenous variation, diagnostics, falsification,
  and human confirmation under D2-D010.
- **User decision:** Option 1. Keep Q14 strictly descriptive.
- **User rationale:** The user selected option 1 after confirming that project rules permit
  additional data acquisition but do not permit unsupported causal conclusions.
- **Scientific implication:** Q14 may not state or imply why a province's credit or deposit grew.
  It must disclose that a common national CPI changes real growth magnitudes but cannot change
  province ordering relative to nominal percentage growth, and that the result does not measure
  province-specific cost of living. A determinants or causal study requires a separately approved
  design and ticket.
- **Artifacts affected:** Q14 claim schema, claim-language gate, renderer, evidence payload,
  verifier, causal-overclaim fault tests, and TICKET-D2-012.
- **Timestamp:** 2026-09-16T01:10:31.7927728+03:00
- **Supersedes / superseded by:** none
- **Approval timestamp:** 2026-09-16T01:10:31.7927728+03:00
- **Approval evidence:** User message: "1"

## D2-D048 — Q14 TÜİK robustness is diagnostic, not thresholded

- **Status:** approved; included in locked version 1.6
- **Question:** When a definitionally and temporally compatible official TÜİK province-
  population series is available, how should the independent denominator robustness result be
  evaluated?
- **Options considered:**
  1. Report structured diagnostics without an arbitrary pass/fail threshold: top-ten overlap,
     full-universe rank correlation, changed ranks, and median/maximum value differences.
  2. Require a fixed value tolerance and identical top-ten membership.
  3. Check only a small selection of large provinces.
- **Agent recommendation and tradeoffs:** Option 1. It exposes both rank and value sensitivity
  without pretending that differently timed or defined population publications must agree within
  an invented tolerance. Option 2 is decisive but lacks a defensible equivalence margin. Option 3
  is faster but cannot validate the full ranking.
- **User decision:** Option 1. Use structured, non-thresholded robustness diagnostics.
- **User rationale:** Not separately stated; the user selected option 1.
- **Scientific implication:** If compatible TÜİK endpoint population is available, the robustness
  payload separately reports credit and deposit top-ten overlap, a full-eligible-universe rank
  correlation, province rank changes, and median/maximum relative value differences. These fields
  cannot replace or fail the FinTürk primary result. If compatible population is unavailable, the
  robustness status is `not_testable` with a typed timing or definition reason; no projection or
  interpolation is permitted.
- **Artifacts affected:** optional TÜİK acquisition/crosswalk, Q14 robustness schema, reference
  calculation, verifier, evidence payload, renderer, and TICKET-D2-012.
- **Timestamp:** 2026-09-16T01:12:00.7850674+03:00
- **Supersedes / superseded by:** none
- **Approval timestamp:** 2026-09-16T01:12:00.7850674+03:00
- **Approval evidence:** User message: "1"

## D2-D049 — Lock the Q14 design as version 1.6

- **Status:** approved; included in locked version 1.6
- **Question:** Is the complete Q14 decision set in D2-D040 through D2-D048 ready to be frozen
  as the next executable design version?
- **Options considered:**
  1. Lock the complete set as version 1.6 and enter implementation.
  2. Keep grill-me open and revise one or more Q14 choices before implementation.
- **Agent recommendation and tradeoffs:** Option 1. The primary and robustness denominators,
  deflator timing, growth metric, balanced province universe, exact-period gate, boundary-tie
  behavior, claim ceiling, and robustness diagnostics are explicit enough to implement without
  adding a result-dependent substantive choice.
- **User decision:** Option 1. Lock the Q14 design as version 1.6 and proceed to implementation.
- **User rationale:** Not separately stated; the user explicitly approved the proposed lock.
- **Scientific implication:** Q14 implementation and verification must trace to D2-D040 through
  D2-D048. Observed results cannot be used to revise these choices without a new preserved and
  user-approved amendment.
- **Artifacts affected:** decision register header, Q14 recipe/verifier/evidence contracts,
  fixture activation, capability matrix, narrow evaluation, and TICKET-D2-012.
- **Timestamp:** 2026-09-16T01:13:32.5375500+03:00
- **Supersedes / superseded by:** extends locked version 1.5; superseded by none
- **Approval timestamp:** 2026-09-16T01:13:32.5375500+03:00
- **Approval evidence:** User message: "1"

## D2-D050 — Q15 uses the 81 domestic provinces as its concentration universe

- **Status:** approved; included in locked version 1.7
- **Question:** Which entity universe and denominator should define each province's share of
  tourism and agriculture credit in a quarter?
- **Options considered:**
  1. Use the 81 domestic provinces as both the ranking universe and sector-total denominator;
     exclude `YURT DIŞI` from both and report its balance separately for transparency.
  2. Include `YURT DIŞI` in the sector-total denominator while excluding it from the province
     ranking.
  3. Use the domestic-only share as primary and add a second all-location share including
     `YURT DIŞI`.
- **Agent recommendation and tradeoffs:** Option 1. It answers the province-distribution
  question directly, makes displayed province shares sum to 100% within each sector-quarter,
  and prevents changes outside the province universe from mechanically changing every
  province's primary share. It does not reconcile the primary denominator to the source's
  all-location total, so the excluded `YURT DIŞI` balance and exclusion rule must remain visible.
  Option 2 produces province shares that do not sum to 100%. Option 3 provides more context but
  creates two valid share definitions and a larger verification surface without being required
  by the question.
- **User decision:** Option 1. Each primary sector share uses the sum across the 81 domestic
  provinces in the same quarter. `YURT DIŞI` is excluded from the denominator and ranking and
  retained as a separately reported transparency field.
- **User rationale:** Not separately stated; the user selected option 1.
- **Scientific implication:** Q15 measures concentration within Türkiye's province universe,
  not each province's share of the source's worldwide total. Tourism and agriculture each use
  their own same-quarter domestic total. The two sectors' denominators may not be mixed, and
  `YURT DIŞI` may not silently enter a province share or ranking.
- **Artifacts affected:** Q15 entity filter, denominator contract, result schema, chart/map
  totals, evidence payload, independent verifier, fixture activation, and TICKET-D2-012.
- **Timestamp:** 2026-09-16T01:56:16.5590208+03:00
- **Supersedes / superseded by:** none
- **Approval timestamp:** 2026-09-16T01:56:16.5590208+03:00
- **Approval evidence:** User message: "1"

## D2-D051 — Q15 ranks both endpoints and tracks their union

- **Status:** approved; included in locked version 1.7
- **Question:** How should Q15 select the provinces described as having the greatest sectoral
  concentration over 2021-Q1 through 2026-Q2?
- **Options considered:**
  1. Calculate separate top-ten lists at 2021-Q1 and 2026-Q2 for each sector, then track the
     union of the two endpoint lists across all 22 quarters.
  2. Select only the 2026-Q2 top ten and show their historical trajectories.
  3. Select the ten provinces with the highest average share across all 22 quarters.
- **Agent recommendation and tradeoffs:** Option 1. It captures both provinces that became
  prominent and former leaders that lost share, avoids conditioning the entire historical view
  on the final quarter, and keeps the selection rule bounded and reproducible. The union can
  contain more than ten provinces per sector, so its charts and tables are longer than option 2.
  Option 2 can hide declining former leaders; option 3 emphasizes persistent concentration but
  can smooth away structural endpoint change.
- **User decision:** Option 1. Produce separate 2021-Q1 and 2026-Q2 top-ten lists for tourism
  and agriculture and track each sector's endpoint-list union across every quarter.
- **User rationale:** Not separately stated; the user selected option 1.
- **Scientific implication:** Endpoint membership, entry, exit, share change, and rank change
  are descriptive results under a pre-specified selection rule. A province need not be in the
  final top ten to remain visible when it was a starting-period leader. Tourism and agriculture
  keep separate tracking universes and may not share a forced common province list.
- **Artifacts affected:** Q15 endpoint ranking tables, trajectory-selection logic, chart series,
  map layers, evidence payload, independent verifier, fixture activation, and TICKET-D2-012.
- **Timestamp:** 2026-09-16T01:58:00.1548348+03:00
- **Supersedes / superseded by:** none
- **Approval timestamp:** 2026-09-16T01:58:00.1548348+03:00
- **Approval evidence:** User message: "1"

## D2-D052 — Q15 measures endpoint share change in percentage points

- **Status:** approved; included in locked version 1.7
- **Question:** Which metric should be primary when describing how a province's sector share
  changed from 2021-Q1 to 2026-Q2?
- **Options considered:**
  1. Use endpoint percentage-point share change as primary, accompanied by start/end ranks and
     rank change; retain relative share change only as secondary context.
  2. Use relative percentage change in province share as primary.
  3. Use nominal sector-credit balance growth as primary.
- **Agent recommendation and tradeoffs:** Option 1. Percentage-point change directly measures
  redistribution of a fixed 100% domestic-sector total, remains defined when a starting share
  is zero, and does not let tiny bases dominate the headline. Relative change can still expose
  proportional movement but is unstable around zero. Balance growth answers a different scale-
  growth question and can rise everywhere without any change in concentration.
- **User decision:** Option 1. Primary endpoint movement is
  `share_pct_2026Q2 - share_pct_2021Q1`, with start/end rank and rank change. Relative share
  change is secondary and may not determine rankings or headline wording.
- **User rationale:** Not separately stated; the user selected option 1.
- **Scientific implication:** Q15's change claims concern redistribution of sector balances
  across provinces rather than nominal credit growth. A positive percentage-point change means
  a province gained domestic sector share; it does not by itself mean that its nominal balance
  increased or identify a cause.
- **Artifacts affected:** Q15 endpoint comparison table, trajectory summary, ranking schema,
  evidence payload, renderer, independent verifier, fixture activation, and TICKET-D2-012.
- **Timestamp:** 2026-09-16T02:02:36.1665883+03:00
- **Supersedes / superseded by:** none
- **Approval timestamp:** 2026-09-16T02:02:36.1665883+03:00
- **Approval evidence:** User message: "1"

## D2-D053 — Q15 supplements province rankings with quarterly CR10 and HHI

- **Status:** approved; included in locked version 1.7
- **Question:** Should Q15 measure overall sector concentration in addition to naming the
  provinces with the largest shares?
- **Options considered:**
  1. Keep province shares and rankings primary and add quarterly CR10 and HHI series for each
     sector.
  2. Report only province shares and top-ten lists.
  3. Summarize concentration only with HHI.
- **Agent recommendation and tradeoffs:** Option 1. Rankings answer where balances are
  concentrated, while CR10 and HHI show whether the full domestic distribution is becoming more
  or less concentrated. This adds explanation and independent-verification work but avoids
  inferring system-wide concentration solely from selected leaders. Option 2 is simpler but can
  miss redistribution outside the displayed top ten. Option 3 hides which provinces generate
  the concentration and does not satisfy the province-list portion of the question.
- **User decision:** Option 1. Province shares and endpoint rankings remain primary. For each
  sector-quarter, also calculate CR10 as the sum of that quarter's actual ten largest domestic
  province shares and HHI as the sum of squared shares across all 81 domestic provinces.
- **User rationale:** Not separately stated; the user selected option 1.
- **Scientific implication:** CR10 membership is recalculated independently in every quarter
  and must not be restricted to the D2-D051 endpoint-union tracking set. HHI and CR10 describe
  concentration but do not explain its causes. Tourism and agriculture are calculated against
  their separate same-quarter domestic totals before comparison.
- **Artifacts affected:** Q15 concentration time series, result schema, charts, evidence
  payload, renderer, independent reference calculations, fixture activation, and TICKET-D2-012.
- **Timestamp:** 2026-09-16T02:09:32.7522271+03:00
- **Supersedes / superseded by:** none
- **Approval timestamp:** 2026-09-16T02:09:32.7522271+03:00
- **Approval evidence:** User message: "1"

## D2-D054 — Q15 preserves exact ties at the published top-ten boundary

- **Status:** approved; included in locked version 1.7
- **Question:** How should Q15 handle exact province-share ties at the tenth position of a
  published endpoint ranking?
- **Options considered:**
  1. Use unrounded shares and include every province exactly tied at the tenth-place boundary;
     use normalized province name only to order tied rows for display.
  2. Force exactly ten published rows by breaking the tie alphabetically.
  3. Force exactly ten published rows using the previous quarter's share as a tie-breaker.
- **Agent recommendation and tradeoffs:** Option 1. It does not exclude an observationally
  equal province using an economically arbitrary rule and keeps display rounding from changing
  membership. A published list can contain more than ten rows. Option 2 is fixed-length but
  arbitrary; option 3 changes the endpoint ranking by introducing another period.
- **User decision:** Option 1. Preserve all exact tenth-boundary ties using full-precision
  shares; normalized province-name order affects presentation only.
- **User rationale:** Not separately stated; the user selected option 1.
- **Scientific implication:** Display rounding never creates or breaks a ranking tie. The
  expanded-tie rule applies to published province lists. Quarterly CR10 remains the sum of
  exactly the ten largest shares by definition; if the tenth share is tied, selecting any ten
  tied observations produces the same numerical CR10 and the tie is recorded as metadata.
- **Artifacts affected:** Q15 endpoint ranking algorithm, ranking schema, renderer, tie metadata,
  fault-injection tests, independent verifier, fixture activation, and TICKET-D2-012.
- **Timestamp:** 2026-09-16T02:11:10.0097876+03:00
- **Supersedes / superseded by:** none
- **Approval timestamp:** 2026-09-16T02:11:10.0097876+03:00
- **Approval evidence:** User message: "1"

## D2-D055 — Q15 requires a complete balanced province-quarter panel

- **Status:** approved; included in locked version 1.7
- **Question:** How should Q15 respond to a missing, duplicate, or invalid required
  province-sector-quarter observation?
- **Options considered:**
  1. Require a unique, complete 81-province by 22-quarter panel for both sectors, with finite
     non-negative values and a positive domestic sector total in every quarter; otherwise return
     a typed coverage failure rather than a partial ranking.
  2. Recalculate each quarter's denominator from whichever provinces are observed.
  3. Treat missing values as zero balances.
- **Agent recommendation and tradeoffs:** Option 1. It keeps the province universe and
  denominator comparable through time, distinguishes a true zero from missing data, and fails
  visibly when the requested comparison is not supported. It sacrifices partial answers when a
  single required cell is unavailable. Option 2 lets data absence mechanically change every
  province's share; option 3 conflates no observation with no credit.
- **User decision:** Option 1. Q15 requires all 81 domestic provinces at every quarter from
  2021-Q1 through 2026-Q2 for tourism and agriculture, with unique, finite, non-negative values
  and strictly positive sector-quarter totals. Violations produce a typed unsupported result.
- **User rationale:** Not separately stated; the user selected option 1.
- **Scientific implication:** A numeric zero remains valid evidence of zero recorded sector
  balance, but an absent or non-numeric value may never be imputed as zero. Q15 will not compare
  shares computed from changing province populations or silently aggregate duplicates.
- **Artifacts affected:** Q15 panel coverage gate, failure taxonomy, eligibility report, recipe,
  evidence payload, independent verifier, fault-injection tests, fixture activation, and
  TICKET-D2-012.
- **Timestamp:** 2026-09-16T02:12:20.8672002+03:00
- **Supersedes / superseded by:** none
- **Approval timestamp:** 2026-09-16T02:12:20.8672002+03:00
- **Approval evidence:** User message: "1"

## D2-D056 — Q15 computes shares from source stocks and reports nominal balance context

- **Status:** approved; included in locked version 1.7
- **Question:** Which unit and inflation treatment should Q15 use for sector balances and
  concentration calculations?
- **Options considered:**
  1. Compute shares and concentration directly from source thousand-TRY stocks, present endpoint
     balance context in nominal million TRY, and do not add an inflation adjustment.
  2. Deflate every province balance with national CPI before calculating shares.
  3. Publish shares and concentration measures without any balance values.
- **Agent recommendation and tradeoffs:** Option 1. The same-quarter province shares, rankings,
  CR10, and HHI are invariant to a common national deflator, so CPI would add dependency and
  verification surface without changing the requested concentration results. Nominal endpoint
  balances retain useful scale context but must be labeled as stocks rather than flows or real
  growth. Option 3 is simpler but removes scale context.
- **User decision:** Option 1. Use the source's thousand-TRY sector-credit stocks for all
  calculations; report selected balances in nominal million TRY and apply no CPI transformation.
- **User rationale:** Not separately stated; the user selected option 1.
- **Scientific implication:** Q15 describes the geographic distribution of recorded nominal
  sector-credit stock. A balance is not new loan origination or a within-quarter credit flow.
  Nominal balance movement is not labeled real growth. Unit conversion is exactly
  `million_try = thousand_try / 1000` and cannot affect shares or rankings.
- **Artifacts affected:** Q15 unit lineage, transformation contract, result schema, evidence
  payload, renderer labels, independent verifier, fixture activation, and TICKET-D2-012.
- **Timestamp:** 2026-09-16T03:10:06.0584741+03:00
- **Supersedes / superseded by:** none
- **Approval timestamp:** 2026-09-16T03:10:06.0584741+03:00
- **Approval evidence:** User message: "1"

## D2-D057 — Q15 shows unsmoothed quarterly shares

- **Status:** approved; included in locked version 1.7
- **Question:** How should Q15 display the 22-quarter path of province sector shares?
- **Options considered:**
  1. Plot observed quarterly shares without smoothing or indexing, using separate tourism and
     agriculture panels; display CR10 and HHI in separate concentration views.
  2. Rebase every province's 2021-Q1 share to 100 and plot relative paths.
  3. Plot four-quarter moving averages of province shares.
- **Agent recommendation and tradeoffs:** Option 1. It preserves actual share levels, keeps the
  paths directly consistent with endpoint tables, and does not hide abrupt redistribution. It
  can create dense charts because the endpoint-union set can exceed ten provinces, so layout
  must manage complexity without changing the calculation. Option 2 hides actual concentration
  levels; option 3 loses boundary observations and smooths real movements.
- **User decision:** Option 1. Show all 22 observed quarterly shares for each sector's endpoint-
  union province set, with no smoothing or rebasing. Plot quarterly CR10 and HHI separately.
- **User rationale:** Not separately stated; the user selected option 1.
- **Scientific implication:** Every plotted province point is an observed share of the same-
  quarter domestic sector total. Visual layout or interactive filtering may improve readability,
  but no hidden smoothing, interpolation, or index transformation may replace the primary series.
- **Artifacts affected:** Q15 chart contract, result schema, renderer, evidence payload,
  independent verifier, snapshot tests, fixture activation, and TICKET-D2-012.
- **Timestamp:** 2026-09-16T03:12:35.8085973+03:00
- **Supersedes / superseded by:** none
- **Approval timestamp:** 2026-09-16T03:12:35.8085973+03:00
- **Approval evidence:** User message: "1"

## D2-D058 — Q15 maps both endpoints without coupling map availability to numeric support

- **Status:** approved; included in locked version 1.7
- **Question:** Which periods should Q15 map, and should missing trusted province geometry block
  the verified financial answer?
- **Options considered:**
  1. Produce separate 2021-Q1 and 2026-Q2 maps for tourism and agriculture, using a fixed color
     scale within each sector; allow numeric outputs to pass independently and return a typed
     map-only limitation when a complete trusted geometry join is unavailable.
  2. Map only 2026-Q2 for each sector.
  3. Produce an animated map for all 22 quarters.
- **Agent recommendation and tradeoffs:** Option 1. Four endpoint maps make the requested
  geographic change visible without the implementation and review burden of 22-frame animation.
  Separating financial verification from geometry availability preserves a correct table across
  datasets while preventing fuzzy joins or misleading point substitutes. It produces more
  artifacts than option 2.
- **User decision:** Option 1. Produce four endpoint choropleths; use one fixed scale across the
  two endpoints within each sector. Require an audited complete 81-province geometry crosswalk
  for maps, otherwise return `map_limitation` without invalidating verified numeric outputs.
- **User rationale:** Not separately stated; the user selected option 1.
- **Scientific implication:** Colors are directly comparable through time within tourism and
  within agriculture, but not necessarily across the two sector-specific scales. Geometry
  coverage, unmatched keys, boundary source, and geometry hash are separate evidence. No fuzzy-
  name or centroid fallback may silently substitute for province polygons.
- **Artifacts affected:** Q15 map contract, geometry coverage report, color-scale metadata,
  evidence payload, renderer, map verifier, fixture activation, and TICKET-D2-012.
- **Timestamp:** 2026-09-16T03:14:32.0339989+03:00
- **Supersedes / superseded by:** none
- **Approval timestamp:** 2026-09-16T03:14:32.0339989+03:00
- **Approval evidence:** User message: "1"

## D2-D059 — Q15 keeps registered sector loans primary and bounds a broad-exposure robustness view

- **Status:** approved; included in locked version 1.7
- **Question:** Should Q15's tourism and agriculture balances use the registered primary loan
  fields alone or combine them with non-performing and non-cash sector fields?
- **Options considered:**
  1. Use only registered `turizm` and `ziraat_ve_balikcilik` fields.
  2. Add the corresponding non-performing (`takipteki_*`) fields to the registered fields.
  3. Add registered, non-performing, and non-cash (`gayrinakdi_*`) fields into one primary
     measure.
  4. Hybrid: keep option 1 as the primary Q15 contract and calculate option 3 only as a separately
     labeled broad-sector-exposure robustness view when source metadata proves the components are
     definitionally compatible and non-overlapping.
- **Agent recommendation and tradeoffs:** The initial recommendation was option 1 because it
  matches the registered question series, preserves portability, and avoids silently combining
  funded loans, non-performing balances, and contingent non-cash obligations. After the user
  asked about option 3, option 4 was proposed to preserve its risk-context benefit without
  changing the primary estimand. It adds a metadata/composition gate and may legitimately return
  `not_testable` on datasets without compatible component definitions.
- **User decision:** Option 4. Primary rankings, shares, CR10, and HHI use only
  `finturk.sectoral.tourism` and `finturk.sectoral.agriculture`. A separate broad-exposure view
  may sum primary, corresponding `takipteki_*`, and corresponding `gayrinakdi_*` fields only
  after a documented non-overlap and definition-compatibility check.
- **User rationale:** The user wanted the broader exposure information from option 3 without
  sacrificing the safer and more portable registered-series primary result.
- **Scientific implication:** Broad exposure is not called sector-credit balance and cannot
  replace, rerank, pass, or fail the primary Q15 result. Its coverage, formula, component
  definitions, and differences from the primary rankings are reported separately. If component
  disjointness or comparability is not established, robustness status is `not_testable`; no
  silent summation is allowed.
- **Artifacts affected:** Q15 primary series contract, optional component-metadata gate,
  robustness schema, transformation lineage, evidence payload, renderer, independent verifier,
  portability tests, fixture activation, and TICKET-D2-012.
- **Timestamp:** 2026-09-16T03:16:25.1937678+03:00
- **Supersedes / superseded by:** none
- **Approval timestamp:** 2026-09-16T03:16:25.1937678+03:00
- **Approval evidence:** User message: "4 ile devam et"

## D2-D060 — Q15 remains strictly descriptive

- **Status:** approved; included in locked version 1.7
- **Question:** What is the strongest permitted claim level for Q15's province shares and
  sector-concentration changes?
- **Options considered:**
  1. Report only verified descriptive levels, rankings, entries/exits, share changes, CR10, HHI,
     coverage, and bounded robustness; make no causal or explanatory attribution.
  2. Add a separately labeled section of untested economic hypotheses.
  3. Add external tourism, production, income, or policy data and explain the differences.
- **Agent recommendation and tradeoffs:** Option 1. Q15 is a deterministic distribution and
  concentration task with no approved identification strategy. It can state where and how the
  distribution changed but not why. Option 2 risks readers treating hypotheses as findings;
  option 3 is a separate associational or causal study requiring new data, design decisions,
  diagnostics, and validation gates.
- **User decision:** Option 1. Q15 may describe province shares, ranks, endpoint movements, and
  concentration changes but may not attribute them to demand, production, disasters, policy,
  bank behavior, or other causes.
- **User rationale:** Not separately stated; the user selected option 1.
- **Scientific implication:** A higher province share, CR10, or HHI means greater observed
  geographic concentration of the recorded stock under the named metric. It does not establish
  sector development, credit supply, economic performance, risk, or a causal mechanism. The
  optional broad-exposure view cannot raise this evidence ceiling.
- **Artifacts affected:** Q15 claim schema, renderer wording, evidence payload, claim verifier,
  causal-overclaim fault tests, fixture activation, and TICKET-D2-012.
- **Timestamp:** 2026-09-16T16:00:30.8607262+03:00
- **Supersedes / superseded by:** none
- **Approval timestamp:** 2026-09-16T16:00:30.8607262+03:00
- **Approval evidence:** User message: "1"

## D2-D061 — Q15 uses HHI as the primary sector-wide concentration measure

- **Status:** approved; included in locked version 1.7
- **Question:** Which metric should govern a sector-wide statement that tourism credit is more
  or less geographically concentrated than agriculture credit?
- **Options considered:**
  1. Use HHI as the pre-declared primary full-distribution measure and CR10 as secondary top-tail
     context; disclose any disagreement.
  2. Permit an unqualified concentration comparison only when HHI and CR10 agree in direction.
  3. Normalize and combine HHI and CR10 into a composite concentration score.
- **Agent recommendation and tradeoffs:** Option 1. HHI uses all 81 province shares and gives a
  single pre-declared basis for sector-wide comparison, while CR10 explains how much of the
  sector sits in the largest ten provinces. It requires clear interpretation because HHI gives
  larger shares more weight. Option 2 is conservative but makes one metric's interpretation
  contingent on another metric measuring a different feature. Option 3 invents an unsupported
  weighting rule.
- **User decision:** Option 1. HHI determines the primary sector-wide concentration comparison;
  CR10 remains a separately reported secondary measure. If their directional readings differ,
  the difference is stated explicitly and CR10 does not replace the HHI headline.
- **User rationale:** Not separately stated; the user selected option 1.
- **Scientific implication:** HHI is calculated from all 81 same-quarter domestic shares and is
  fixed before outcome inspection. CR10 describes top-ten mass rather than the entire shape.
  Neither metric identifies a cause, and a metric disagreement is evidence about distribution
  shape rather than permission to select the preferred result.
- **Artifacts affected:** Q15 concentration contract, result schema, renderer wording, evidence
  payload, claim verifier, independent calculations, fixture activation, and TICKET-D2-012.
- **Timestamp:** 2026-09-16T16:01:40.0452775+03:00
- **Supersedes / superseded by:** none
- **Approval timestamp:** 2026-09-16T16:01:40.0452775+03:00
- **Approval evidence:** User message: "1"

## D2-D062 — Q15 reports exact change magnitudes without invented materiality thresholds

- **Status:** approved; included in locked version 1.7
- **Question:** How should Q15 describe numerically non-zero changes when no domain-validated
  practical-importance threshold exists?
- **Options considered:**
  1. Report exact province-share, CR10, and HHI changes and use directional language without
     calling them meaningful, significant, sharp, or economically important.
  2. Define fixed thresholds such as one percentage point for province share, five percentage
     points for CR10, and 100 HHI points.
  3. Derive thresholds from historical volatility or standard deviations in the analyzed data.
- **Agent recommendation and tradeoffs:** Option 1. It preserves measured direction and
  magnitude without importing unsupported competition-law cutoffs or result-dependent
  classifications into a descriptive geographic-credit task. It does not provide a binary
  importance label. Option 2 is easy to communicate but arbitrary here; option 3 adds a model-
  dependent threshold selected from the same outcomes being described.
- **User decision:** Option 1. Report full-precision stored values and appropriately rounded
  display values for all changes, but do not label a change economically meaningful or
  statistically significant without a separately approved and justified threshold.
- **User rationale:** Not separately stated; the user selected option 1.
- **Scientific implication:** Q15 can say a share or concentration metric was higher, lower,
  increased, or decreased by a named amount. It cannot infer practical importance from a non-
  zero value, and generic HHI thresholds from other regulatory contexts are not transferred to
  provincial sector-credit distribution.
- **Artifacts affected:** Q15 claim gate, result schema, renderer wording, evidence payload,
  independent verifier, overstatement fault tests, fixture activation, and TICKET-D2-012.
- **Timestamp:** 2026-09-16T16:34:08.5025732+03:00
- **Supersedes / superseded by:** none
- **Approval timestamp:** 2026-09-16T16:34:08.5025732+03:00
- **Approval evidence:** User message: "1"

## D2-D063 — Lock the Q15 design as version 1.7

- **Status:** approved; included in locked version 1.7
- **Question:** Is the complete Q15 decision set in D2-D050 through D2-D062 ready to be frozen
  as the next executable design version?
- **Options considered:**
  1. Lock the complete set as version 1.7, update the implementation ticket, and proceed to
     execution.
  2. Keep grill-me open and revise one or more Q15 choices before implementation.
- **Agent recommendation and tradeoffs:** Option 1. The entity universe, sector definitions,
  denominators, endpoint and trajectory rules, concentration measures, ties, units, coverage,
  maps, bounded robustness, claim ceiling, and change-language policy are explicit enough to
  implement and independently verify without inventing a result-dependent choice. Later
  substantive changes require a preserved amendment rather than an informal edit.
- **User decision:** Option 1. Lock D2-D050 through D2-D062 as design version 1.7 and proceed to
  ticketing and implementation.
- **User rationale:** Not separately stated; the user selected option 1.
- **Scientific implication:** Q15 execution and verification must trace to D2-D050 through
  D2-D062. Observed province rankings, CR10, HHI, maps, or robustness results cannot be used to
  revise those choices without a new user-approved version.
- **Artifacts affected:** decision-register header, Q15 ticket, recipe, verifier, evidence and
  rendering contracts, fixture activation, capability matrix, narrow evaluation, current status,
  and TICKET-D2-012.
- **Timestamp:** 2026-09-16T16:35:39.2638189+03:00
- **Supersedes / superseded by:** extends locked version 1.6; superseded by none
- **Approval timestamp:** 2026-09-16T16:35:39.2638189+03:00
- **Approval evidence:** User message: "1"
## D2-D064 — Q03 uses a causal-question contract without making a causal claim

- **Status:** approved; included in locked version 1.8
- **Question:** When the bounded Q03 demo finds a strong lagged relationship between house-price
  growth and subsequent real housing-credit growth, should it force the result down to
  `weak_association` or report that the causal claim is not identified?
- **Options considered:**
  1. Cap every computable Q03 result at `weak_association`, including a relationship that passes
     the pre-specified significance and robustness checks.
  2. Run the registered association tool with `claim_level="causal"`: return
     `causal_claim_not_identified` when a notable, significant, robust relationship is found;
     otherwise retain `weak_association`, `inconclusive`, or `not_testable` according to the
     verified result.
- **Agent recommendation and tradeoffs:** Option 2. It distinguishes a strong observed
  relationship from causal identification and reuses the registered executor, independent
  verifier, renderer, and mandatory confounder warning. Option 1 would make the current fixed
  `weak_association` sentence claim that significance or robustness conditions were not fully
  met even when they were, unless Q03 introduced a second grade vocabulary and renderer.
- **User decision:** Option 2. The user selected `CAUSAL_CLAIM_NOT_IDENTIFIED` while exercising
  the Q03 decision authority delegated by Can.
- **User rationale:** No more scientifically accurate supported alternative was identified; the
  selected result states both facts that the demo may establish: an observed relationship was
  found, but the observational analysis does not identify a causal effect.
- **Scientific implication:** The Q03 demo preserves the active Q02 table, appends the monthly
  EVDS house-price index, and examines pre-specified lagged relationships between house-price
  growth and subsequent real housing-credit growth. It invokes `lagged_association@1.0.0` with
  `claim_level="causal"`. The complete allowed grade mapping is: failed eligibility guard to
  `not_testable`; no consistent signal to `inconclusive`; a non-robust or weak signal to
  `weak_association`; and a notable, significant, robust relationship to
  `causal_claim_not_identified`. Q03 must never emit `hypothesis_supported`, a positive causal
  grade, a causal effect size, or a claim that house-price growth explains why credit did not
  respond to lower rates. It does not identify mediation, control for all confounders, or
  complete the full D2-D002 causal research design.
- **Artifacts affected:** Q03 continuation recipe and plan template, selector parameters,
  lagged-association evidence and trace fixtures, capability metadata, demo wording, and
  TICKET-D2-013.
- **Timestamp:** 2026-09-17T16:17:38+03:00
- **Supersedes / superseded by:** supersedes the `weak_association`-only ceiling in section 9,
  item 8 of `docs/L3_COK_ADIMLI_ORKESTRASYON_PLANI.md`; superseded by none
- **Approval timestamp:** 2026-09-17T16:17:38+03:00
- **Approval evidence:** User message: "can bana yetki verdi bu konuda ikisinden ziyade daha
  doğru bir seçenek yoksa `CAUSAL_CLAIM_NOT_IDENTIFIED` uygulayalım"
