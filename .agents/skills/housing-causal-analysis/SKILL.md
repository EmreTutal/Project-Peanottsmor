---
name: housing-causal-analysis
description: Plan, execute, review, and revise the project's Day 2 scientific analysis of the monthly housing-finance dataset with user-owned design decisions, explicit causal assumptions, time-series safeguards, robustness checks, auditable artifacts, and grill-me/to-ticket modes. Use when continuing Day 2, choosing an analysis design, engineering features, exploring relationships, estimating models, interpreting evidence, or converting an approved design into work tickets. Do not use for Day 1 source acquisition or presentation-only work.
---

# Housing Causal Analysis

## Purpose

Turn the project's cleaned monthly data into evidence that is reproducible, inspectable,
editable, and honest about what the design can identify. Treat scientific credibility as a
property of the complete chain from research question to claim, not merely of a model or a
p-value.

## Canonical project inputs

Use these as the default Day 2 inputs:

- `data/mart/p0_monthly_dataset.csv`: canonical monthly analysis input.
- `data/quality/p0_monthly_dataset_quality.json`: input quality gate.
- `data/catalog/series_registry.csv`: definitions, units, frequencies, and sources.
- `data/README.md`: transformation and provenance notes.

The current sample is monthly from 2021-01 through 2026-06. It contains 66 observations.
Credit stocks come from the BDDK weekly bulletin and use the last available weekly
observation in each month. Consumer loans exclude credit cards. Do not silently substitute
the similarly named EVDS consumer-credit-and-card series.

In the shared `Project-Peanottsmor` repository, the reviewed Git handoff equivalents are under
`data/handoff/day1/`; use `p0_monthly_dataset.csv`, its adjacent `quality/` reports,
`series_registry.csv`, and `input_manifest.json` there until the team explicitly promotes one
snapshot into the repo's normalized/curated lakehouse contract. Do not create a second silent
copy or change the recorded hash during that promotion.

Before acting, read the references required by the task:

- Always read [references/day2-protocol.md](references/day2-protocol.md) when starting or
  resuming a Day 2 run.
- Read [references/causal-methods.md](references/causal-methods.md) before selecting a model,
  interpreting coefficients, or using causal language.
- Read [references/artifact-contracts.md](references/artifact-contracts.md) before creating or
  editing analysis outputs.
- Read [references/grill-me.md](references/grill-me.md) when a substantive design decision is
  unresolved, when beginning Gate 1 for the first time, or when the user says `grill me`.
- Read [references/to-ticket.md](references/to-ticket.md) when the user says `to ticket`, asks
  for a ticket, or wants an approved design converted into implementation tasks.

## Interaction modes

### `grill-me`

Use this mode to elicit and challenge the user's analysis-design decisions before execution.
Ask one high-leverage question at a time, present a small set of materially distinct options,
state a recommendation and its tradeoffs, and record the user's answer. Do not manufacture
consensus or interpret silence as approval. Exit only when the user explicitly locks the
decision set or asks to stop.

### `to-ticket`

Use this mode to convert a locked decision set into one or more implementation-ready tickets.
Tickets must trace every substantive choice to a user-approved decision identifier. Unresolved
design choices become blockers or return the workflow to `grill-me`; they must not be filled in
by the agent. Creating a local draft ticket does not authorize creating or updating an external
GitHub, Jira, Linear, or other tracker item.

### `execute`

Use this mode only after the required design decisions are locked. Implement the approved plan,
run the scientific gates, and produce the contracted artifacts. If evidence forces a material
design change, stop execution and return to `grill-me` with the reason and impact.

## Design-decision authority

The user owns substantive design decisions. The agent may recommend and challenge, but must
not silently choose:

- the primary research goal and claim ceiling;
- primary and secondary outcomes;
- exposure or intervention contrast;
- estimand, population, horizon, and date-window exclusions;
- causal graph assumptions and adjustment strategy;
- core transformations and lag horizon;
- primary model family and comparison baseline;
- robustness/falsification scope;
- thresholds for practically meaningful results;
- headline interpretation and team-facing framing.

The agent owns routine implementation choices that do not alter the estimand or interpretation,
such as deterministic file handling, schema validation, plotting mechanics, numerical precision,
and diagnostics required by the user-selected method. Document these choices. If two reasonable
technical options could materially change the conclusion, treat the choice as substantive and
ask the user.

Maintain `analysis/decisions/day2_design_decisions.md` as the decision register. Each entry must
have a stable ID, status (`proposed`, `approved`, `rejected`, `deferred`, or `superseded`), options,
the agent recommendation, the user's decision, rationale, implications, and timestamp. Only
`approved` decisions are executable. A design lock requires explicit user confirmation and the
register must state the locked version.

## Required operating invariants

1. **Preserve raw and canonical inputs.** Do not overwrite files under `data/raw/` or alter
   `p0_monthly_dataset.csv` to make a result easier to obtain. Derived features belong in a
   separate feature mart.
2. **Freeze the question before testing it.** Write the outcome, exposure, estimand, time
   ordering, lag window, adjustment set, and expected sign before fitting the primary model.
3. **Separate evidence levels.** Label findings as descriptive, associational, predictive,
   quasi-experimental, or causal. Time precedence, regression adjustment, or Granger
   predictability alone does not establish causality.
4. **Make assumptions visible.** Record the causal graph, adjustment logic, measurement
   choices, and known unobserved confounders. Never hide an identification gap behind model
   complexity.
5. **Respect time.** No future-derived features, centered rolling windows, full-sample
   normalization, random train/test splits, or revised information that would not have been
   available at the observation date when evaluating forecasts.
6. **Protect against false precision.** The sample is small. Prefer parsimonious models,
   report uncertainty, use time-series-appropriate errors, and limit the number of primary
   hypotheses and lag specifications.
7. **Do not repair data silently.** Keep missing values missing until a documented rule is
   approved. Flag outliers; do not delete or winsorize them merely because they weaken a
   result.
8. **Keep an audit trail.** Every material decision must be reconstructible from an input
   manifest, analysis plan, transformation ledger, model registry, diagnostics, and decision
   log.
9. **Make reruns deterministic.** Set seeds where randomness exists, record environment and
   package versions, and generate artifacts from scripts rather than manual spreadsheet
   edits.
10. **Use one source of truth per concept.** If an alternative definition is used for a
    robustness check, give it a distinct name and document the comparison; never splice
    definitions without an overlap study.

## Day 2 workflow

Follow the gates below in order. A failed gate stops downstream interpretation, but does not
prevent diagnostic work aimed at resolving the failure.

### Gate 0 — Input integrity

- Confirm the P0 quality report is `pass`.
- Recompute row count, coverage, duplicates, missingness, numeric types, and core logical
  constraints.
- Hash all canonical inputs and write a run-specific provenance manifest.
- Stop if the observed input hash differs from the hash recorded for the current plan unless
  the plan is explicitly revised.

### Gate 1 — Research specification

- Run `grill-me` and create the decision register before drafting the final pre-analysis plan.
- State one primary research question and at most two secondary questions.
- Define outcome, exposure, estimand, unit, population, time window, expected mechanism, and
  sign before inspecting fitted results.
- Mark whether the goal is explanation, forecasting, scenario analysis, or causal effect
  estimation. Do not optimize one goal and report another.
- List the evidence that would contradict the proposed mechanism.

### Gate 2 — Causal structure and identification

- Draft a directed acyclic graph or an explicit edge list with exposure, outcome,
  confounders, mediators, colliders, and measurement variables.
- Classify each proposed control variable by causal role before including it.
- Identify which confounders are measured, proxied, or absent.
- Write the identification claim and its weakest assumption.
- If the design lacks credible exogenous variation, downgrade the goal to an adjusted
  association or dynamic response analysis and use non-causal language.

### Gate 3 — Feature engineering

- Create economic features only from documented formulas and time-available information.
- Preserve both nominal and real versions when deflating monetary stocks.
- Define rate changes, log changes, annual growth, mortgage share, seasonality indicators,
  and lags in a transformation ledger.
- Choose lag windows from the mechanism and monthly cadence before model comparison.
- Produce a feature-quality report covering infinities, missingness, extreme changes,
  alignment, and leakage.

### Gate 4 — Descriptive evidence

- Plot levels and transformed series with units, source definitions, and important regime
  markers.
- Report distribution, persistence, trends, seasonality, structural breaks, and pairwise
  relationships without implying causality.
- Use real and nominal views where inflation materially changes interpretation.
- Treat unusual observations as events to investigate, not automatic deletion candidates.

### Gate 5 — Model and diagnostic selection

- Select the simplest method capable of answering the pre-specified question.
- Test or account for trend, seasonality, serial correlation, non-stationarity, and structural
  instability.
- Keep parameter count proportionate to 66 monthly observations.
- Use time-ordered validation for predictive tasks and time-series-appropriate uncertainty
  for inferential tasks.
- Record rejected models and the reason for rejection; do not keep only the preferred result.

### Gate 6 — Robustness and falsification

- Run a pre-declared compact set of alternative lag windows, transformations, and sample
  windows.
- Check placebo leads when the proposed cause should precede the outcome.
- Compare nominal versus real credit specifications where relevant.
- Examine influential observations and regime sensitivity without deleting them by default.
- Adjust the strength of the conclusion when sign, magnitude, or uncertainty is unstable.

### Gate 7 — Interpretation and review

- Report magnitude and uncertainty in domain units, not only statistical significance.
- Distinguish contemporaneous association from delayed response.
- State what the design rules out, what it does not rule out, and which missing data would
  most improve identification.
- Tie every headline claim to a result row, diagnostic, and model specification.
- Complete a claim audit before sharing results or building slides.

## Scientific claim ladder

Use the strongest label supported by all completed gates:

- **Descriptive:** what changed and when.
- **Associational:** variables moved together after named adjustments.
- **Predictive:** past information improved out-of-sample forecasts.
- **Quasi-experimental:** a documented design supplies plausibly exogenous variation and
  passes its design-specific diagnostics.
- **Causal:** the estimand, identification assumptions, design, diagnostics, and robustness
  jointly support a causal interpretation.

Never promote a claim because its p-value is small. If reviewers could reasonably dispute the
identification strategy, state the result at the lower evidence level and document what would
be required to strengthen it.

## Collaboration checkpoints

Tell the user to inform the team when any of these occurs:

- the primary outcome, exposure, estimand, or date window is frozen or revised;
- a source definition or unit changes;
- additional data are required for a confounder or identification strategy;
- a robustness test materially changes the conclusion;
- an auditable Day 2 package is ready for repository review.

Offer `to-ticket` after the user locks the design. Tell the user when a ticket is blocked by an
unresolved decision, external dependency, missing dataset, or repository permission.

When a GitHub repository becomes available, prepare a focused commit containing code,
machine-readable outputs, plans, logs, and documentation. Do not commit credentials, local
temporary files, downloaded duplicates, or manually edited derived results.

## Completion criteria

Day 2 is complete only when all of the following exist and agree:

- an input manifest with hashes;
- a locked, user-approved design-decision register;
- a pre-analysis plan and causal graph or edge list;
- a feature mart and transformation ledger;
- a feature-quality report;
- descriptive figures and summary statistics;
- a model registry, results table, diagnostics, and robustness table;
- a decision log and limitations statement;
- a claim audit linking narrative statements to evidence;
- reproducible scripts that regenerate the package from canonical inputs.

If identification remains weak, a high-quality associational package that states the gap is a
valid completion. Manufacturing a causal conclusion is not.
