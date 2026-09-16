# Q01 weekly BDDK source acceptance

**Date:** 2026-09-16   **Owner:** Can Yüzbey   **Status:** done

## What it does now

Q01's housing-loan balance is now independently tied to the live BDDK weekly `a) Konut` source instead of relying only on a packaged monthly table. The acceptance record proves every weekly value, the month-end reduction rule, and all 66 monthly values without changing Q01, Q02, or Q21 outputs.

## How it works

1. The acceptance pull requests BDDK item 5690, `Krediler / a) Konut`, for sector total TL.
2. It covers 2021-01-08 through 2026-06-26 and records the raw response hash and byte size.
3. Published values use decimal half-up rounding to two decimals, matching BDDK's displayed precision.
4. Every calendar month is reduced to its last weekly observation.
5. The resulting 66 monthly observations are compared independently with both the BDDK monthly handoff and the canonical P0 table.
6. Anchor months at the start, middle, and end keep the raw value, rounded value, and source date visible.
7. The gate fails on any weekly mismatch, missing month, changed reduction rule, hash mismatch, or source-identity change.

## How we know it works

- All 286 weekly observations match after the declared rounding rule; the maximum pre-rounding delta is 0.005 million TL.
- All 66 calendar-month last observations match both monthly tables exactly.
- The acceptance includes 32 half-quantum rounding cases, so the rule is exercised rather than merely stated.
- Gate acceptance tests went from no Q01 live-source record to a machine-readable passing record covered by `test_d_gate_acceptance.py`; the latest focused data/science run passed 49/49 and the full repository passed 666 tests plus 360 subtests. Rerun with `python scripts/validate_q01_bddk_weekly_gate.py` and `python -m pytest tests/test_d_gate_acceptance.py -q`.

## What it does not do

- Does not replace Q01 with the similarly named D01 monthly series; they remain separate identities.
- Does not rebaseline Q01, Q02, Q21, their hashes, or their published values.
- Does not disable TLS, store credentials, or accept a partial weekly window.
- Does not average weekly stock values inside a month.

## How to show it

Open `docs/analysis/D01_Q01_BDDK_WEEKLY_ACCEPTANCE.json`. Point at 286/286 weekly matches, 66/66 monthly matches, the three anchor comparisons, and `credential_recorded: false`.

## Decisions worth knowing

- Q01 keeps `bddk.housing_loans.total`; `bddk.housing_loans.month_end` is a separate D01 evidence series and is not silently substituted.
- Two-decimal half-up rounding is applied before equality testing because that is the published storage rule.
- Stock aggregation is calendar-month last observation, not mean or sum.

## Files

- Acceptance record: `docs/analysis/D01_Q01_BDDK_WEEKLY_ACCEPTANCE.json`
- Validator: `scripts/validate_q01_bddk_weekly_gate.py`
- Gate tests: `tests/test_d_gate_acceptance.py`
- Source definitions: `data/handoff/day1/series_registry.csv`
- Status record: `docs/D_GATE_STATUS.json`

