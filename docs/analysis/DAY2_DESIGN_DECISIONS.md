# Day 2 Analysis Design Decisions

```text
design_version: 0.1-draft
lock_status: open
locked_at: null
lock_authorization: null
created_at: 2026-09-11T22:40:21.8891318+03:00
input_manifest: output/day2-analysis/20260911T224021/input_manifest.json
```

Only decisions explicitly approved by the user are executable. The register remains open until
the user approves a complete design lock.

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

## Open decision queue

All product-architecture and benchmark-policy decisions D2-D001 through D2-D014 are approved.
The register remains open pending an explicit design-lock confirmation and completion or
explicit deferral of the housing benchmark's research-specification decisions (primary
question, outcome, exposure, estimand/horizon, transformations, adjustment set, primary
statistical model/baseline, robustness scope, and practical effect threshold). The Kloudeks
model list/quota and benchmark-steward assignment remain external dependencies, not silent
design choices.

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
