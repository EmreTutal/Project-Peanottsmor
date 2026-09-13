# Causal and Time-Series Method Guide

## Identification before estimation

A causal estimand requires a source of variation that makes the exposure comparable across
otherwise similar potential outcomes. Regression adjustment is credible only when the causal
graph supports conditional exchangeability and the required confounders are measured with
adequate timing and quality.

For this project, ask in order:

1. What intervention or contrast does the exposure represent?
2. Why did the housing-loan rate change at that time?
3. Which causes of both the rate and housing demand are measured?
4. Could expected housing demand influence the offered rate or credit supply?
5. Is there a policy, threshold, eligibility rule, or heterogeneous exposure that creates
   plausibly exogenous variation?
6. Are contemporaneous macro shocks separable from the exposure?

If these questions do not have defensible answers, estimate dynamic associations and avoid
causal verbs such as “caused,” “led to,” or “effect.”

## Variable roles

- **Confounder:** a pre-exposure common cause of exposure and outcome; generally adjust when
  measured well.
- **Mediator:** lies on the causal path from exposure to outcome; exclude when estimating the
  total effect unless performing explicit mediation analysis.
- **Collider:** is caused by two variables on relevant paths; conditioning can create bias.
- **Proxy:** imperfectly measures another construct; document the assumed relationship and
  measurement error risk.
- **Precision variable:** predicts the outcome without causing exposure; may improve precision
  but costs degrees of freedom.

Roles can change with timing. For example, housing price measured before a rate change may be
a demand-state proxy, while a later price may be a mediator or outcome.

## Method selection

### Distributed-lag regression

Use for pre-specified delayed associations. Include outcome persistence and a parsimonious lag
structure. Report individual and cumulative lag effects. High correlation among adjacent lags
can make individual coefficients unstable; do not interpret them in isolation.

### ARDL and error-correction models

Use when levels may share a stable long-run relationship and diagnostics support the required
integration/cointegration structure. Do not apply an error-correction interpretation merely
because a software package returns one.

### Local projections

Use for horizon-specific dynamic responses when the sample can support the number of horizons
and controls. With 66 observations, keep horizons and regressors few, report widening
uncertainty, and avoid presenting the response as causal without identified shocks.

### Granger predictability

Use only for incremental forecasting information conditional on the chosen lag set. A Granger
result is predictive temporal evidence, not proof of structural causality.

### Interrupted time series or event study

Use only when the intervention date is externally defined, the pre-intervention trajectory is
long enough, concurrent shocks are addressed, and the functional form is credible. Do not
choose an event date from the outcome series.

### Difference-in-differences

Requires treated and comparison units with a defensible treatment assignment and credible
counterfactual trends. A single national monthly series cannot supply a standard DiD design.

### Instrumental variables

Requires a documented instrument relevant to the exposure and excluded from the outcome
except through that exposure. Policy rates or macro shocks are not automatically valid
instruments because they can directly affect demand and expectations.

## Inference and validation

- Match standard errors to serial correlation and heteroskedasticity; document bandwidth or
  lag choices.
- For forecasts, use rolling or expanding time splits. Never randomize monthly observations.
- Compare against a naive persistence/seasonal baseline before claiming predictive value.
- Report confidence intervals and economically meaningful effect sizes.
- Limit primary tests. Clearly separate confirmatory tests from exploratory analysis.
- If many exploratory specifications are shown, disclose the search and avoid binary
  significance language.

## Falsification logic

A mechanism claiming that rates precede sales should not require future rate values to explain
past sales. Placebo leads with material effects weaken the interpretation. Likewise, a result
that exists only in nominal credit but disappears after deflation may reflect inflation rather
than real credit expansion.

Falsification does not prove the preferred mechanism; it removes some alternatives. Report
which alternatives remain.

## Claim language

Preferred wording by evidence:

| Evidence | Wording |
|---|---|
| Descriptive | “Mortgaged sales declined while rates increased during…” |
| Associational | “A one-point rate increase was associated with…” |
| Predictive | “Lagged rates improved out-of-sample prediction relative to…” |
| Quasi-experimental | “Under the stated design assumptions, the estimated effect was…” |
| Causal | “The estimated causal effect for the defined population and period was…” |

Always state the period, transformation, horizon, uncertainty, and main identifying assumption.
