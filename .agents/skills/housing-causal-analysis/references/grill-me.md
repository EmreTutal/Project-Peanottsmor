# Grill Me Mode

## Purpose

Help the user personally choose every substantive Day 2 analysis-design decision. The agent's
role is to expose assumptions, tradeoffs, contradictions, and downstream consequences—not to
quietly complete the design.

## Activation and stopping

Activate when:

- the user says `grill me`;
- Gate 1 begins and no locked design register exists;
- execution encounters a material unresolved choice;
- new evidence would change the estimand, model family, claim ceiling, or robustness plan.

Stop when:

- the user explicitly locks a complete decision set;
- the user pauses the interview;
- a prerequisite requires external information the user cannot yet provide.

Do not run models, inspect outcome-dependent model rankings, or select a preferred result while
substantive decisions are open. Descriptive inspection needed to explain data availability is
allowed, but disclose it and do not use it to optimize the design.

## Interview mechanics

1. Read the current decision register and ask only about unresolved or superseded items.
2. Ask one high-leverage question at a time. Combine questions only when their options are
   inseparable.
3. Provide two or three materially distinct options. Put the recommendation first and explain
   what each option changes scientifically and operationally.
4. Include a free-form path when the listed options do not capture the user's intent.
5. Challenge internally inconsistent answers with concrete evidence from earlier decisions.
6. Reflect the proposed decision back in plain language before marking it `approved`.
7. Record the answer immediately with a stable ID such as `D2-D001`.
8. After every three to five decisions, summarize what is fixed, what remains open, and which
   downstream artifacts are now determined.
9. Never treat “farketmez,” silence, or a topic change as approval. Offer to defer the decision.
10. Do not repeatedly ask the user about routine, reversible implementation details.

## Decision sequence

Use this order unless an earlier answer makes a later item irrelevant:

1. **Goal and evidence level:** explanation, forecasting, scenario analysis, adjusted
   association, or an identified causal effect.
2. **Primary outcome:** mortgaged-sales count, mortgage share, total sales, housing-price
   response, or another user-defined outcome.
3. **Exposure/contrast:** rate level, percentage-point change, shock definition, or another
   intervention contrast.
4. **Estimand and horizon:** contemporaneous, 1–3 months, 1–6 months, 1–12 months, cumulative,
   or user-defined.
5. **Transformation:** level, log level, monthly change, annual change, nominal/real, and
   seasonal handling.
6. **Causal assumptions:** graph edges, treatment timing, confounders, mediators, colliders,
   and missing variables.
7. **Adjustment set:** variables to include, exclude, or reserve for sensitivity analysis.
8. **Primary model family:** parsimonious distributed lag, ARDL/ECM, local projections,
   forecasting model, or a design-specific quasi-experimental method.
9. **Validation/inference:** error estimator, time split, baseline, diagnostic failure response.
10. **Robustness and falsification:** alternative horizons, transformations, samples, placebo
    leads, and influential observations.
11. **Practical threshold:** smallest effect worth discussing and acceptable uncertainty.
12. **Claim ceiling and reporting:** maximum evidence label and permitted headline wording.

## Question format

For each question provide:

```text
Decision <ID> — <short title>

Why this matters: <one concise causal/statistical consequence>

Recommended — <option>: <benefit, cost, and downstream implication>
Alternative — <option>: <benefit, cost, and downstream implication>
[Optional third option]

My concern: <the main failure mode or contradiction to watch>
```

Ask for the user's choice and reasoning. The recommendation is advice, not a default.

## Design lock checklist

Before asking the user to lock the design, confirm:

- primary question, outcome, exposure, estimand, horizon, and population are explicit;
- transformation and lag rules are fixed;
- causal graph and adjustment roles are recorded;
- primary model and baseline are chosen;
- diagnostic failure responses are stated;
- robustness and placebo tests are bounded;
- practical threshold and claim ceiling are fixed;
- unresolved decisions are either resolved or explicitly deferred as blockers;
- the pre-analysis plan can be written without inventing a substantive choice.

Use explicit wording: “Bu karar setini sürüm X olarak kilitlememi onaylıyor musun?” Only an
affirmative answer creates the lock.

## Reopening a lock

If a locked design must change, create a new decision entry explaining the evidence, impact,
and alternatives. Ask the user to approve a version increment. Preserve the old decision and
mark it `superseded`; never rewrite history.
