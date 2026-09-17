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

TICKET-D2-012, TICKET-D2-007, and the locked Q03 demo claim contract in D2-D059.

## Acceptance criteria

- Change/anomaly methods declare window, minimum observations, missing-data policy, and threshold.
- Association methods declare temporal ordering, controls, uncertainty method, and claim ceiling.
- Q03 calls `lagged_association@1.0.0` with `claim_level="causal"`; a notable, significant,
  robust relationship is graded `causal_claim_not_identified`, never `hypothesis_supported`.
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

Plan 1.1; D2-D001-D2-D027 scientific rules; D2-D028; D2-D059; workplan W3.

## Blockers / open questions

Q03 scope and claim language are resolved by D2-D059. The Q02-to-KFE continuation is implemented
by `append_housing_price_index@1.0.0`; its end-to-end acceptance proves Q01 -> Q02 -> KFE as
versions 1-3 of one artifact and a causal-level `lagged_association@1.0.0` continuation as version
4. Q03 remains pending only on live selector measurement and deployed demo verification. Other
question activations tracked by this ticket retain their own recipe and routing blockers. Q04
and Q09 ratio production are implemented by `analyze_credit_deposit_ratio@1.0.0` and
`analyze_nonperforming_loan_ratio@1.0.0`; their live MIA routing measurement remains a T07
handoff rather than an analytical implementation blocker.
