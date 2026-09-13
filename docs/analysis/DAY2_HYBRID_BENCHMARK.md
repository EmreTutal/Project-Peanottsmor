# Day 2 Hybrid Generalization Benchmark Proposal

```text
proposal_id: D2-D005-H1
status: approved
created_at: 2026-09-12T04:49:30.2428092+03:00
approved_at: 2026-09-13T17:57:16.5689683+03:00
approval_evidence: 'User message: onaylıyorum'
delivery_window: 2026-09-12 through 2026-09-20
target_freeze: 2026-09-18 18:00 Europe/Istanbul
target_final_run: 2026-09-19
submission_time_on_2026-09-20: unconfirmed
```

## Decision intent

Combine a practical hidden dataset/domain split with a time-boxed leave-one-domain-out stress
test. The design must test transfer without consuming the remaining delivery window with a
large benchmark campaign.

This proposal measures evidence of cross-dataset and cross-domain generalization. It does not
claim that three domains prove universal generalization.

## Fixed scope ceiling

- Three tabular domains.
- Two independently sourced datasets per domain; six datasets total.
- Fifteen benchmark cases total: twelve successful analysis cases and three controlled failure
  cases. Four successful cases belong to development; the sealed Track A set contains eight
  successful cases and all three controlled failure cases, for eleven sealed cases total.
- Two successful cases per dataset. Each case may exercise multiple task families so the
  complete D2-D004 task taxonomy is covered as a matrix rather than repeated for every dataset.
- At least one input is obtained through a URL and at least one is an Excel or table-bearing PDF
  source, while the analytical payload remains tabular.
- No random row split, fine-tuning campaign, additional modality, or fourth domain before the
  September 20 delivery.

Proposed domains are housing/finance, retail/commerce, and energy/public services. Exact public
datasets remain a reversible implementation choice only if they satisfy the independence,
licensing, provenance, and gold-answer requirements below.

## Track A — Primary release evaluation

Track A supplies the primary Verified Task Success Rate.

1. Use one development dataset from housing/finance and one from retail/commerce.
2. Seal four test datasets:
   - a separately sourced dataset from housing/finance;
   - a separately sourced dataset from retail/commerce;
   - both datasets from the unseen energy/public-services domain.
3. Keep complete source families, files, URLs, schemas, aliases, and derived copies in exactly
   one partition. Similar rows in different files do not count as independent datasets.
4. Use chronological cutoffs inside any forecasting task. Future observations, full-series
   normalization, and centered windows are prohibited.
5. A teammate acting as benchmark steward owns the sealed manifest, expected outputs, and
   SHA-256 hashes. The agent-development owner does not inspect final answers before system
   freeze.
6. Score the first sealed run as the official Track A result. If a defect is fixed afterward,
   preserve the first score and record the rerun under a new benchmark version.

Track A reports:

- overall Verified Task Success Rate;
- success by task family;
- success on new datasets from represented domains;
- success on the entirely held-out domain;
- failure-gate causes and execution time.

## Track B — Time-boxed leave-one-domain-out stress test

Track B is diagnostic and must not displace Track A as the primary release metric.

1. Freeze one planner schema, tool registry, validation policy, prompt version, and model
   configuration before the run.
2. Run three configurations. In each configuration, remove examples, catalog aliases, and
   domain-specific hints for one domain, then evaluate that domain's four successful cases and
   one controlled failure case.
3. Do not tune between folds. Run all folds from the same frozen commit/configuration.
4. Time-box the complete Track B run to four hours. If infrastructure failure prevents a fold,
   report it as incomplete rather than silently excluding it.
5. Report the median domain VTSR, worst-domain VTSR, range across domains, failure categories,
   and elapsed time. Do not report only a pooled average.

Because the underlying open-weights model may have encountered related concepts during
pretraining, Track B measures transfer without domain-specific in-context examples or local
configuration. It does not prove absence of pretraining exposure.

## Mandatory correctness gates per case

A case passes only when all applicable gates pass:

1. The intended source and columns are selected.
2. Dates, units, missing values, and frequency alignment follow the case contract.
3. Deterministic calculations match the gold result within a predeclared tolerance.
4. No time leakage or partition leakage is detected.
5. Every reported number resolves to a tool output and source reference.
6. Statistical and causal language stays within the evidence supported by the method.
7. Expected failure cases stop safely and explain the blocking condition without inventing an
   answer.

Numerical tolerances follow approved decision D2-D013: exact typed facts match exactly;
deterministic floating-point values use
`abs(error) <= max(1e-8, 1e-6 * abs(gold))` unless documented source precision or method
justifies a case-specific tolerance declared before execution. The approved D2-D014 release
threshold requires at least 10 of 11 sealed Track A cases, all three controlled failure cases,
the primary housing scenario, zero critical failures, complete Track B folds, and at least 4 of
5 cases in the worst Track B domain before using the cross-domain-capable claim.

## Schedule and stop rules

| Date | Deliverable | Stop rule |
|---|---|---|
| 12 Sep | Approve benchmark design, domain list, owners, and case template | Do not collect extra domains |
| 13 Sep | Register six candidate datasets and their provenance | Reject sources without stable access or clear licensing |
| 14 Sep | Complete gold computations and fifteen case contracts | Drop a case that cannot be independently verified |
| 15 Sep | Implement evaluator, leakage audit, and mandatory gates | Do not add model features to compensate for evaluator gaps |
| 16 Sep | Run development cases and correct generic failures | Use development partitions only |
| 17 Sep | Run a full rehearsal with non-sealed fixtures | Freeze unresolved scope changes by end of day |
| 18 Sep | Freeze planner, tools, prompts, model configuration, manifests, and hashes by 18:00 | No tuning against sealed answers |
| 19 Sep | Run Track A once, then the four-hour Track B stress test; publish report | Preserve first-run results and all failures |
| 20 Sep | Package repository, documentation, demo, and submission | Assume no engineering time until the official hour is confirmed |

Daily regression uses a three-case smoke subset. The complete Track B suite is run only at the
September 19 gate unless an infrastructure-only failure requires a documented rerun.

## Team dependency required now

- One teammate must act as benchmark steward and keep the sealed fixtures and expected answers
  separate until the September 18 freeze.
- One teammate must ask the organizers in Slack for the exact September 20 submission hour and
  required submission artifacts.
- If no independent steward is available by September 13, replace human sealing with a
  precommitted encrypted/hash manifest and explicitly downgrade the independence claim.

## Approval consequence

Approval of D2-D005-H1 freezes the evaluation structure and scope ceiling, but not the numerical
pass threshold, tool interface, model choice, or failure/retry policy. Those remain in the open
decision queue. The user approved this proposal on 2026-09-13.
