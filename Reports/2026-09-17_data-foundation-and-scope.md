# Verified data foundation and 21-question scope

**Date:** 2026-09-17   **Owner:** Can Yüzbey   **Status:** done with limits

## What it does now

The project has one reproducible housing-finance dataset and a question-scoped data package for Kadir's 21-question system test. The canonical table contains 66 complete monthly observations from 2021-01 through 2026-06; the wider package supplies the registered BDDK, EVDS, FinTürk, TCMB, and BIST inputs needed by the test list. Nineteen questions are data-ready, while Q17 and Q20 are intentionally guardrail-ready because answering them without qualification would invent a flow or silently resolve a source conflict.

## How it works

1. BDDK credit stocks are cleaned in million TL and reduced from weekly observations to the last available value in each calendar month.
2. EVDS rates, inflation, prices, and housing sales are joined one-to-one to the BDDK table; incomplete months, duplicate keys, and invalid bounds are rejected.
3. A registry records each series' identity, unit, frequency, aggregation, and interpretation; checksums bind the delivered files to their manifests.
4. The 21 questions are mapped to only the sources they require instead of triggering a bulk download of every available table.
5. FinTürk remains quarterly, TCMB policy decisions remain events, and BIST/EVDS series retain their original identities rather than being silently resampled or substituted.
6. Data readiness is kept separate from product support: a question becomes answerable only after its recipe and independent verifier pass.
7. Q01's housing-loan balance is additionally reconciled against the live BDDK weekly source, including the declared two-decimal half-up rounding and month-end rule.

## How we know it works

- The Day 1 validator passes 66 rows, nine columns, zero missing values, zero duplicate months, and SHA-256 `27af3b282d65f85c7911efe6df0f35cb92460f7a20ce200614b6a81a8dd58df5`.
- `question_coverage.json` records 19 `data_ready`, two `guardrail_ready`, and zero missing-data questions.
- Q01 independently matches all 286 weekly observations and all 66 derived month-end observations; the largest pre-rounding difference is 0.005 million TL and 32 half-quantum cases exercise the rounding rule.
- The latest focused data/science run passes 49 tests; the integrated repository run passes 666 tests plus 360 subprocess subtests. Rerun the core checks with `python scripts/validate_day1_handoff.py`, `python scripts/validate_q01_bddk_weekly_gate.py`, and `python -m pytest tests/test_agent_question_full_data.py tests/test_agent_question_data_handoff.py tests/test_d_gate_acceptance.py -q`.

## What it does not do

- Does not store EVDS credentials, authenticated raw responses, or indiscriminate bulk downloads in Git.
- Does not call all 21 questions product-supported merely because their source data exist.
- Does not average stocks, invent missing values, treat balances as new lending, or combine incompatible currencies and index identities.
- Does not overwrite `input_manifest.json`; its different hash intentionally preserves the original upstream artifact.

## How to show it

Run `python scripts/validate_day1_handoff.py`, then open `data/handoff/agent_questions_full_v1/question_coverage.json` beside `docs/data/AGENT_QUESTION_DATA_MATRIX.md`. Show the 66-month PASS and fixed hash, the 19/2 readiness split, and `docs/analysis/D01_Q01_BDDK_WEEKLY_ACCEPTANCE.json` with its 286/286 and 66/66 matches.

## Decisions worth knowing

- The data package follows the question list; it is not a general-purpose dump of every provider table.
- Month-end stock, monthly flow, quarterly panel, and policy-event data keep distinct aggregation rules.
- Consumer loans exclude individual credit cards, and similarly named BDDK/EVDS series are not treated as interchangeable.
- Q17 and Q20 are successful only when the system stops and explains the unsupported interpretation or source conflict.

## Files

- Canonical package and validator: `data/handoff/day1/`, `scripts/validate_day1_handoff.py`
- Full question package: `data/handoff/agent_questions_full_v1/`
- Coverage and source definitions: `docs/data/AGENT_QUESTION_DATA_MATRIX.md`, `config/data/agent_question_sources_v1.json`
- Q01 acceptance: `docs/analysis/D01_Q01_BDDK_WEEKLY_ACCEPTANCE.json`, `scripts/validate_q01_bddk_weekly_gate.py`
- Package tests: `tests/test_agent_question_full_data.py`, `tests/test_agent_question_data_handoff.py`, `tests/test_d_gate_acceptance.py`
