# TICKET-D2-015: Enforce the sealed Q01-Q21 release gate

## Status

Blocked

## Objective

Evaluate the integrated system on the complete 21-question acceptance suite and publish an
auditable capability matrix without tuning on hidden answers.

## Non-goals

- No compensating score: a mandatory numerical, evidence, permission, or claim failure cannot be
  averaged away.
- No full-support claim based on data coverage or partial-wave success.

## Dependencies

TICKET-D2-008, TICKET-D2-009, TICKET-D2-013, and TICKET-D2-014.

## Acceptance criteria

- An independent benchmark steward freezes cases, gold answers, tolerances, split manifest, and
  first-run record before model selection.
- Every question receives the correct answer/clarification/limitation disposition.
- Values, dates, units, population, lineage, method eligibility, evidence, and claim language pass
  their mandatory gates.
- Results report per-question and per-capability outcomes, latency, recovery use, and abstentions.
- Full Q01-Q21 support is claimed only if every mandatory release condition passes; otherwise the
  capability matrix names the supported subset and exact blockers.

## Scientific validation

Hidden evaluation remains isolated from prompt, method, and threshold tuning. Housing causal
language remains bounded by the locked evidence level regardless of task score.

## Review and rollback

Retain immutable run traces and artifact hashes. A failed release leaves the last passing
capability matrix active and returns failed cases to their owning wave.

## Traceability

Plan 1.1; D2-D002, D2-D004, D2-D005, D2-D007, D2-D008, D2-D028; workplan W5.

## Blockers / open questions

Independent benchmark steward, completed runtime/verifier waves, and exact Kloudeks model limits.
