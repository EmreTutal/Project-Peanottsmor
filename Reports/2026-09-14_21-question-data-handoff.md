# Data handoff for the 21-question system test

**Date:** 2026-09-14   **Owner:** Can Yüzbey   **Status:** done with limits

## What it does now

Kadir's full 21-question test list has a reviewed data package instead of an instruction to download every available series. Nineteen questions have the required source data, while Q17 and Q20 are deliberately marked guardrail-ready because a correct system must refuse to invent new lending or silently resolve a conflicting market index.

## How it works

1. Each question is mapped to required series, source files, frequency, units, and expected guardrails.
2. BDDK monthly and weekly tables cover credit, deposits, foreign-currency position, asset, arrears, securities, and product components.
3. EVDS monthly and weekly tables cover rates, inflation, prices, sales, exchange rates, and gold prices with their source aggregation rules intact.
4. FinTürk files remain quarterly and retain 81 provinces plus the separate `YURT DIŞI` row where the source provides it.
5. TCMB policy decisions and BIST gold files are stored as distinct event/monthly sources instead of being spliced into unrelated series.
6. Cross-source scale, currency, holiday alignment, missing-value, stock/flow, and index-identity decisions are written into manifests and the coverage matrix.
7. Checksums bind every delivered file, while tests verify coverage, row counts, units, guarded questions, and source identity.
8. Data readiness remains separate from product support: a question activates only after its recipe and independent verifier pass.

## How we know it works

- `question_coverage.json` reports 19 `data_ready`, two `guardrail_ready`, and zero missing-data questions.
- The full package records 66 monthly BDDK rows, 286 weekly rows, 22 FinTürk quarters, and 14 documented USD-week alignment exceptions.
- Dedicated coverage tests went from 0 to 11 across `test_agent_question_full_data.py` and `test_agent_question_data_handoff.py`; both are part of the latest 49-test focused data/science run and the 666-test full run. Rerun with `python -m pytest tests/test_agent_question_full_data.py tests/test_agent_question_data_handoff.py -q`.
- Q05's direct consumer-loan total reconciles with its three components within 1 million TL in all 66 months; no forward fill was applied to the missing 2026-06 gold observation.

## What it does not do

- Does not declare all 21 questions product-supported; data availability is only the first gate.
- Does not combine different currencies into one BIST volume or treat a credit stock as a flow of new loans.
- Does not fill missing source values or fabricate an answer for Q20's BIST 100 versus XTUMY conflict.
- Does not replace the smaller Day 1 housing table or silently rebind its established series.

## How to show it

Run `python -m pytest tests/test_agent_question_full_data.py -q`, then open `data/handoff/agent_questions_full_v1/question_coverage.json` and `docs/data/AGENT_QUESTION_DATA_MATRIX.md`. Point at the 19/2 split and the separate data-ready versus supported columns.

## Decisions worth knowing

- Data was selected from the question list, not by bulk-downloading every available provider table.
- FinTürk stays quarterly; converting it to monthly would invent observations.
- Q17 and Q20 are successful guardrails only when the system stops and explains the conflict.
- The release target is 21 questions, activated in risk-ordered waves rather than all at once.

## Files

- Full package: `data/handoff/agent_questions_full_v1/`
- Narrow locked package: `data/handoff/agent_questions_v1/`
- Coverage matrix: `docs/data/AGENT_QUESTION_DATA_MATRIX.md`
- Source configuration: `config/data/agent_question_sources_v1.json`
- Builder and tests: `scripts/build_agent_question_full_data.py`, `tests/test_agent_question_full_data.py`, `tests/test_agent_question_data_handoff.py`

