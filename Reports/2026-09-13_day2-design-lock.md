# Day 2 result-blind scientific design lock

**Date:** 2026-09-13   **Owner:** Can Yüzbey   **Status:** done with limits

## What it does now

The project has an approved analysis design that says exactly what the housing benchmark will estimate before any coefficient is inspected. It fixes the exposure, outcome, three-month horizon, adjustment set, uncertainty policy, robustness checks, practical threshold, contradiction rule, and the strongest language the final answer may use.

## How it works

1. The primary question uses the monthly change in the housing-loan rate as the exposure and future mortgaged sales as the outcome.
2. The direct primary endpoint is the log of total mortgaged sales over `t+1` through `t+3`; three month-specific paths remain secondary.
3. The core adjustment set uses lagged sales, annual Fourier seasonality, lagged CPI change, and lagged real consumer-loan growth.
4. Contemporaneous and future housing-loan stocks are excluded because they can sit on the mechanism being studied.
5. The primary estimate uses time-series uncertainty and a matched exposure-free baseline; random train/test splitting is prohibited for this explanatory question.
6. Six bounded robustness and falsification checks are fixed in advance, including a future-rate placebo and a fixed early/late comparison.
7. A 5% exact back-transformed response is the project convention for practical importance, with the whole 95% interval required to clear it.
8. Diagnostics can withhold the numerical headline, and no result may be described above adjusted association.

## How we know it works

- Decisions D2-D015 through D2-D027 each record the alternatives, recommendation, user choice, rationale, implication, timestamp, and approval message.
- D2-D026 repaired the cumulative estimand before fitting: arithmetic three-month sales are modeled directly instead of mislabelling a sum of log-response coefficients.
- Dedicated runtime-test count for this documentation-only mission is 0→0; execution tests belong to D2-002 onward. The latest integrated repository run is 666 tests plus 360 subtests. Rerun with `python -m pytest -q`.
- The executable plan, causal graph, features, and diagnostics now trace back to the same locked decision identifiers.

## What it does not do

- Does not claim an identified causal effect; no exogenous rate variation has been established.
- Does not measure policy rate, income/employment, housing supply, exchange rate, expectations, regulation, or lending standards well enough to remove those explanations.
- Does not allow a better-looking coefficient to change the outcome, controls, lag window, or claim wording.
- Does not authorize an ARDL, ECM, event study, or mediation interpretation merely because software can fit one.

## How to show it

Open `docs/analysis/DAY2_DESIGN_DECISIONS.md` at D2-D015, then show D2-D026 and D2-D027. Point out the direct `t+1:t+3` endpoint, the list of absent confounders, and the explicit user message that locked version 1.0.

## Decisions worth knowing

- The goal is explanation at the adjusted-association level, not forecasting.
- The three-month total was chosen to match the business question without selecting a strongest lag after seeing results.
- Housing-credit stock is a mechanism variable in the primary question, so post-exposure adjustment is prohibited.
- Diagnostic failure removes the headline instead of leaving a fragile number with a footnote.

## Files

- Decision register: `docs/analysis/DAY2_DESIGN_DECISIONS.md`
- Combination review: `docs/analysis/DAY2_PRELOCK_COMBINATION_REVIEW.md`
- Implementation tickets: `analysis/tickets/TICKET-D2-001-gate0-input-integrity.md` through `TICKET-D2-005-robustness-claim-report.md`
- Executable plan: `analysis/plans/day2_analysis_plan.md`
- Causal edges: `analysis/plans/day2_causal_edges.csv`

