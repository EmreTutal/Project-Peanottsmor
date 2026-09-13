# Day 2 Artifact Contracts

## Directory contract

Use these locations unless the user requests another structure:

```text
analysis/
  decisions/day2_design_decisions.md
  plans/day2_analysis_plan.md
  logs/day2_decision_log.md
  tickets/TICKET-D2-<sequence>-<slug>.md
data/
  features/day2_feature_matrix.csv
  quality/day2_feature_quality.json
output/
  day2-analysis/<run_id>/
    input_manifest.json
    transformation_ledger.csv
    descriptive_statistics.csv
    model_registry.csv
    model_results.csv
    diagnostics.csv
    robustness_results.csv
    claim_audit.csv
    figures/
    day2_analysis_report.md
```

Do not put temporary exports, caches, credentials, or duplicate downloads in the final run
directory.

## Design-decision register

The register is user-owned and must precede the final pre-analysis plan. Each decision uses:

```text
Decision ID:
Status: proposed | approved | rejected | deferred | superseded
Question:
Options considered:
Agent recommendation and tradeoffs:
User decision:
User rationale:
Scientific implication:
Artifacts affected:
Timestamp:
Supersedes / superseded by:
```

The document header contains `design_version`, `lock_status`, `locked_at`, and the explicit user
message that authorized the lock. Do not infer a lock from progress, partial answers, or ticket
creation.

## Pre-analysis plan

The plan must contain:

- version, author/agent, timestamp, and input hash;
- research question and evidence goal;
- primary and secondary outcomes;
- exposure and intervention contrast;
- estimand and horizon;
- causal graph or edge list;
- adjustment set with causal roles;
- transformations and lag choices;
- primary model and uncertainty estimator;
- diagnostics and failure responses;
- robustness and falsification tests;
- exclusion rules, if any;
- claim-language ceiling;
- criteria for revising the plan.

Revisions append a dated amendment. Do not silently replace a plan after seeing results.

## Input manifest JSON

Required fields:

```json
{
  "run_id": "YYYYMMDDTHHMMSS",
  "created_at": "ISO-8601",
  "timezone": "Europe/Istanbul",
  "inputs": [
    {
      "path": "data/mart/p0_monthly_dataset.csv",
      "sha256": "...",
      "rows": 66,
      "first_month": "2021-01",
      "last_month": "2026-06"
    }
  ],
  "code_revision": null,
  "environment": {},
  "seed": null
}
```

Use `null` for genuinely unavailable information; do not invent a revision or seed.

## Transformation ledger CSV

Required columns:

```text
feature_name,source_columns,formula,unit,time_availability,lag_or_window,
missing_value_rule,economic_rationale,planned_role,implemented_in
```

Formulas must be executable or mathematically unambiguous. Record leading missing rows created
by lags and transformations.

## Feature-quality JSON

Include:

- input and output hashes;
- row and column counts;
- coverage and duplicate months;
- missing values by column;
- infinities and non-numeric values;
- logical-bound violations;
- rows lost by transformation;
- leakage checks performed;
- status and explicit failure reasons.

## Model registry CSV

Required columns:

```text
model_id,status,purpose,outcome,exposure,sample_start,sample_end,n_obs,
transformation,lags,controls,seasonality,trend,error_estimator,
identification_level,plan_version,code_path,notes
```

Register failed and rejected models as well as retained ones. Use stable model identifiers that
appear in results, diagnostics, figures, and the claim audit.

## Model results CSV

Required columns:

```text
model_id,term,horizon,estimate,std_error,ci_low,ci_high,p_value,
effect_unit,n_obs,interpretation_scope
```

Do not round stored machine-readable results aggressively. Apply human-readable rounding only
in reports and figures.

## Diagnostics CSV

Required columns:

```text
model_id,diagnostic,statistic,value,reference_or_threshold,status,interpretation
```

Include residual serial correlation, heteroskedasticity, stability, and other tests relevant to
the chosen model. A diagnostic threshold is context, not an automatic replacement for judgment.

## Robustness results CSV

Required columns:

```text
robustness_id,model_id,changed_assumption,changed_value,estimate,ci_low,ci_high,
direction_consistent,magnitude_assessment,diagnostic_status,conclusion
```

State whether the conclusion changes, not merely whether a p-value crosses a threshold.

## Decision log

Append one entry for every material choice:

```text
timestamp | decision | alternatives | evidence | impact | owner | plan amendment
```

Examples include changing an outcome transformation, adding a confounder, rejecting a model,
or downgrading causal language.

## Claim audit CSV

Required columns:

```text
claim_id,claim_text,evidence_level,result_reference,diagnostic_reference,
robustness_reference,key_assumption,alternative_explanation,approved_wording,status
```

A claim is shareable only when all references resolve to current-run artifacts and `status` is
`approved`.

## Report contract

The report should lead with the answer and evidence level, followed by:

1. question and estimand;
2. data and timing;
3. causal structure and identification limits;
4. descriptive evidence;
5. primary model and uncertainty;
6. diagnostics and robustness;
7. limitations and alternative explanations;
8. next data or design improvement;
9. links to machine-readable artifacts.

Every chart must name variables, units, period, transformation, and source. Every major result
must link to a model identifier. Do not paste screenshots of tables when a machine-readable
table exists.
