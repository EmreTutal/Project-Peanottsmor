# Day 2 Status: frozen phase-0 baseline (17 September 2026)

> **Frozen record.** This file is the phase-0 baseline of 17 September 2026 and is kept because
> `tests/test_capability_matrix.py::test_matrix_pins_the_phase_zero_repository_baseline` asserts
> strings in the block below. It is not the current state. The narrative sections (position,
> critical paths, team needs, next actions) were removed on 19 September; they are summarized in
> [`docs/HISTORY.md`](../HISTORY.md), and what is still open is in
> [`docs/OPEN_WORK.md`](../OPEN_WORK.md). Per-question status is read only from
> [`CAPABILITY_MATRIX.json`](CAPABILITY_MATRIX.json). Do not edit the block without changing the
> test in the same commit.

```text
status_at: 2026-09-17T16:05:00+03:00
design_version: 1.7
design_status: locked
gate_0_status: pass
phase_0_status: pass
scope_wave_w0: pass
scope_wave_w1: pass
scope_wave_w2: pass (Q05/Q13/Q14/Q15 independently verified)
scientific_gate_3: pass (D2-002 plan/DAG/feature mart independently verified)
scientific_gate_4: pass (D2-003 descriptives/pre-model diagnostics independently verified)
dataset_sha256: 27af3b282d65f85c7911efe6df0f35cb92460f7a20ce200614b6a81a8dd58df5
branch: main
baseline_commit: 8082a7d
capability_matrix: docs/analysis/CAPABILITY_MATRIX.json
capability_summary: 9 supported; 2 guardrail; 10 blocked; 0 unsupported
baseline_test_result: 1,048/1,048 passed; 360 subtests passed
current_worktree_test_result: 1,310 passed, 6 skipped, 2 failed; 361 subtests passed (measured 2026-09-18 on main@c9c09ce plus Emir's uncommitted P2 work; the 2 failures are the known Q19 narrow-eval fixture-wiring gap recorded in Reports/2026-09-18_t14-clean-install-verification.md; live Search/Q17/Q18/OCR/Q19 public URL opt-in)
```

## D-gate evidence closure

- `docs/analysis/D_GATE_STATUS.json` is now the machine-readable source of truth; Markdown is
  an explanatory view and tests no longer depend on its Turkish prose.
- D01 proves both BDDK housing-loan definitions under separate identities. For
  `bddk.housing_loans.month_end`, the signed
  `TP + YP - Toplam` distribution is `-1: 4, 0: 52, +1: 10`, so the maximum one-million-TL
  discrepancy is consistent with bounded rounding rather than a one-sided systematic shift.
- Q01's `bddk.housing_loans.total` is separately accepted from the live BDDK weekly
  `5690 / a) Konut` response: 286/286 weekly values reconcile after the declared two-decimal
  half-up storage rule, and 66/66 calendar-month last observations match both the BDDK monthly
  handoff and canonical P0 table. Q01/Q02/Q21 values and hashes were not rebaselined.
- D02 records the single `2026-07-03` weekly boundary observation and requires observations
  after the requested end to be discarded before calendar-month averaging.
- D03 and D04 remain explicitly `waiting_external`; D05 remains `pass`.

## Gate 0 verification

Gate 0 has passed. `python scripts/validate_day1_handoff.py` passed on the `main` baseline:

```text
PASS: 66 rows, 2021-01 through 2026-06, sha256=27af3b282d65f85c7911efe6df0f35cb92460f7a20ce200614b6a81a8dd58df5
```

The observed dataset hash matches `data/handoff/day1/CHECKSUMS.sha256`. No data-integrity issue
blocks modeling.

An old Windows checkout can still report mismatches because its tracked handoff files were
previously converted to CRLF. In that case, pull the latest branch and validate from a fresh
checkout. The hash stored in `input_manifest.json` belongs to the original upstream
`data/mart` artifact; it is intentionally not the packaged dataset hash and must not be changed
to make the two values equal.

## Day 2 scientific track: where it stopped

D2-001 (Gate 0), D2-002 (plan, causal graph, 66 x 42 feature mart, run `20260916T173242`) and
D2-003 (descriptive diagnostics, run `20260916T180000`) passed. D2-004 (primary model) and
D2-005 (robustness and claim report) were never started, so no adjusted coefficient exists in
the repository. The locked plan is `analysis/plans/day2_analysis_plan.md` (hash-pinned; do not
edit); its claim ceiling is adjusted association. Report:
`Reports/2026-09-17_day2-scientific-pipeline.md`.
