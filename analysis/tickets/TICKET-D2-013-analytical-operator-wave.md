# TICKET-D2-013: Activate change, anomaly, and association operators

## Status

Blocked

## Objective

Activate Q03, Q04, Q06-Q12, and Q16 through registered, versioned analytical operators with
time-series safeguards and evidence-ladder claim control.

## Non-goals

- No unrestricted Python or model-authored estimator.
- No causal-effect claim from the current observational data.
- No result-dependent method, lag, threshold, or window selection.

## Dependencies

TICKET-D2-012, TICKET-D2-007, and the locked Day 2 scientific specification for Q03.

## Acceptance criteria

- Change/anomaly methods declare window, minimum observations, missing-data policy, and threshold.
- Association methods declare temporal ordering, controls, uncertainty method, and claim ceiling.
- Leakage, future-data use, unsupported frequency conversion, and causal overclaim fail closed.
- Results remain stable under the pre-specified robustness set or are reported as fragile.
- Each case passes deterministic result checks plus method-eligibility and wording gates.

## Scientific validation

Use time-ordered validation, small-sample-aware inference, placebo/lead checks where specified,
and versioned diagnostic artifacts. Preserve contradictory evidence instead of redesigning after
observing results.

## Review and rollback

Seed future leakage, false anomalies, sign reversals, missing periods, unstable breakpoints, and
causal language. A failed family remains unsupported without affecting passed deterministic cases.

## Traceability

Plan 1.1; D2-D001-D2-D027 scientific rules; D2-D028; workplan W3.

## Blockers / open questions

D2-007 verification layer and operator implementations are not yet complete.
