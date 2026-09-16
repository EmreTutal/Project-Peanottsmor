# Day 1 verified housing-finance data handoff

**Date:** 2026-09-13   **Owner:** Can Yüzbey   **Status:** done

## What it does now

The team has one small, versioned housing-finance table that can be used from a clean checkout without an EVDS key. It joins BDDK credit stocks with EVDS rates, inflation, prices, and housing sales for every month from 2021-01 through 2026-06, and carries the definitions and checks needed to interpret each column.

## How it works

1. The EVDS pull reads the housing-loan rate, CPI, housing-price index, total sales, and mortgaged sales without storing the API key.
2. The BDDK cleaner keeps housing and consumer-loan stocks in million TL and excludes credit cards from the consumer-loan definition.
3. Weekly BDDK stocks are reduced to the last available observation in each calendar month.
4. EVDS and BDDK rows are joined one-to-one on `month_start` and incomplete joins are refused.
5. The package writes the combined table, source-specific tables, series registry, quality JSON files, input manifest, and SHA-256 checksums.
6. Git attributes preserve the package bytes so Windows line-ending conversion cannot create a false checksum failure.
7. The repository validator re-reads the files and fails on a changed schema, month gap, duplicate, missing value, invalid number, logical-bound error, or checksum mismatch.

## How we know it works

- The validator compares the table with the nine-column contract, the complete ordered 66-month calendar, logical bounds, every package checksum, and every source-quality status.
- The acceptance result is `PASS: 66 rows, 2021-01 through 2026-06`, with dataset SHA-256 `27af3b282d65f85c7911efe6df0f35cb92460f7a20ce200614b6a81a8dd58df5`.
- Dedicated handoff validation went from no repository handoff validator to one fail-closed validator; the latest integrated repository run is 666 tests plus 360 subprocess subtests. Rerun with `python scripts/validate_day1_handoff.py` and `python -m pytest -q`.
- The real package contains zero missing values and zero duplicate months across all 66 observations.

## What it does not do

- Does not store the EVDS key, raw authenticated responses, or local temporary files.
- Does not treat the EVDS consumer-credit-and-card series as the BDDK consumer-loan series, because their definitions differ.
- Does not turn a credit stock into new lending or a housing-sales association into a causal statement.
- Does not rewrite `input_manifest.json` to match the packaged file; that manifest preserves the original upstream artifact hash.

## How to show it

Run `python scripts/validate_day1_handoff.py`, point at the `PASS` line and hash, then open `data/handoff/day1/p0_monthly_dataset.csv` beside `data/handoff/day1/series_registry.csv` to show the values and their definitions.

## Decisions worth knowing

- BDDK monthly stocks use the last observation in each calendar month because stocks must not be averaged like flow rates.
- Consumer loans exclude credit cards; the similarly named EVDS series is comparison-only.
- The handoff is intentionally small and versioned; bulk raw downloads remain outside Git.
- The canonical analysis window is 66 months even though the first demo question uses a 60-month subset ending in 2025-12.

## Files

- Package: `data/handoff/day1/`
- Validator: `scripts/validate_day1_handoff.py`
- Rebuild scripts: `scripts/day1_handoff/`
- Provenance and definitions: `data/handoff/day1/input_manifest.json`, `series_registry.csv`, `quality/`
- Gate record: `analysis/tickets/TICKET-D2-001-gate0-input-integrity.md`

