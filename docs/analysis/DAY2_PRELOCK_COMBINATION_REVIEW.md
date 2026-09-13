# Day 2 Pre-lock Alternative-Combination Review

```text
reviewed_at: 2026-09-13T21:02:31.7016861+03:00
design_version_reviewed: 0.1-draft
result_blind: true
canonical_rows: 66
maximum_primary_common_sample: 61
adoption_status: approved
approved_at: 2026-09-13T21:07:35.7227106+03:00
locked_design_version: 1.0
```

## Conclusion

The selected product bundle remains the best first-release combination under the hackathon
deadline: typed planning, dataset-independent guarded tools, deterministic verification,
bounded recovery, paired model selection, hierarchical hidden evaluation plus bounded
leave-one-domain-out stress testing, and fail-closed reporting reinforce one another. No
rejected product option clearly dominates this bundle without adding unacceptable routing,
latency, leakage, or attribution risk.

One scientific definition should be revised before locking. Summing the three local-projection
log coefficients and exponentiating the sum does not directly estimate the percentage change
in the arithmetic total of mortgaged sales over the next three months. It is an integrated log
response index. Calling it a percentage change in cumulative sales would therefore create an
avoidable interpretation error.

## Combination review

| Combination | New possibility | Assessment for the first release |
|---|---|---|
| Typed planner + guarded universal tools + deterministic verifier | General analysis on unseen tabular data with reproducible numerical checks | Retain; strongest accuracy/auditability combination. |
| Free-form agent + unrestricted Python + aggressive retries | Wider short-term task coverage | Reject for release path; failure attribution, safety, and reproducibility degrade. |
| Fixed pipeline + domain-specific tools | High accuracy on known housing cases | Reject as product core; conflicts with unseen-dataset and global requirements. |
| Champion model + verifier-triggered runner-up | A second model can repair some planning/schema failures | Keep as a post-bake-off extension only if paired evidence shows a VTSR gain within the existing four-call/180-second ceiling; do not make it a release dependency now. |
| Full model router/ensemble | Specialist performance by task family | Defer; routing error, quota, latency, and configuration burden are too high for the current schedule. |
| Hidden complete datasets + bounded leave-one-domain-out stress | Measures both new-dataset and limited new-domain transfer | Retain; already the best hybrid among D2-D005 alternatives. |
| Direct three-month aggregate outcome + horizon-specific local projections | One interpretable total-sales estimand plus a visible monthly response path | Adopt if D2-D026 is approved. |
| Sum of horizon log coefficients | Compact integrated-response index | Scientifically valid only if labeled as an index, not as percentage change in three-month total sales. |
| Distributed-lag model + ARDL/ECM | Short-run lag decomposition or long-run equilibrium analysis | Keep out of the primary plan; they answer different questions and add assumptions not justified for the first demo. |

## Recommended revised housing plan

1. Define the primary endpoint as
   `log(sales[t+1] + sales[t+2] + sales[t+3])`.
2. Estimate one primary adjusted-association regression using the rate change at `t` and the
   approved `t-1` adjustment set.
3. Use the common, leakage-free sample; the current transformations and three-month forward
   endpoint permit at most 61 observations before any additional diagnostic loss.
4. Interpret `100 * (exp(beta) - 1)` as the percentage association with the next three
   months' total mortgaged sales. Apply the approved 5% practical threshold to this quantity.
5. Retain the three `t+1`, `t+2`, and `t+3` local projections as secondary path evidence, not
   as ingredients of a mislabeled total-sales percentage.
6. Use small-sample-corrected HAC inference for the primary overlapping endpoint and each
   horizon. Use a fixed-seed dependence-preserving bootstrap as corroboration and a failure
   diagnostic rather than as a way to select the narrower interval.
7. Preserve the approved adjustment set, falsification grid, negative prior direction,
   fail-closed policy, and adjusted-association claim ceiling.

## Lock impact

If approved, this revision changes only the cumulative estimand and its primary computation.
It clarifies D2-D016, D2-D020, D2-D021, D2-D023, and D2-D024; it does not reopen the product
architecture or allow outcome-dependent model selection. No fitted result was inspected in
this review.

## Adoption outcome

The user approved D2-D026 and authorized the revised design to be locked as version 1.0 on
2026-09-13. D2-D020 is preserved as superseded history; its horizon-specific local projections
remain in version 1.0 as secondary evidence.
