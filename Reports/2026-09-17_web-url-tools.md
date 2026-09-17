# Web URL tools (W4 seal)

**Date:** 2026-09-17   **Owner:** Emre Tutal   **Status:** done with limits

## What it does now

The agent can fetch a public HTTPS document, parse HTML, CSV, Excel, PDF or an image, and turn a registered extractor into a table with cell or page locators. Q17 reads the BDDK monthly Excel as end-of-month stock and stops with a verified stock/flow limitation; it does not publish new originations. Q18 reads the BIST gold PDF with units, aligns overlapping months to EVDS gold close, and publishes an independent direction comparison. Q19 reads two labelled total-credit stocks from a fixture image, matches them to the lakehouse series, and either publishes a verified percent change or keeps both observations and blocks the derived percent. Q20 still asks which index is meant before any fetch. Search writes run-scoped candidates; a search hit is not evidence.

## How it works

1. The selector picks a registered recipe; the graph compiles a typed plan and runs the next step without asking the model what to do next.
2. `web_search` talks only to an admin-configured SearXNG or fixture backend, ranks by source policy, and stores candidates per run so a restart can read them back.
3. `web_url` fetches public HTTPS with TLS verification on, re-checks every redirect, and records a redacted URL chain. Graph `web_url` steps are recorder-only: they write a step output key, leave `document_artifact` unset, and do not repeat live I/O.
4. Parsers run in a network-denied worker. Excel formulas, macros and zip bombs are refused. PDF and HTML keep locators; images refuse decompression bombs.
5. A versioned extractor registry maps a parsed document to a `WebDataset`. Missing labels raise `extraction_schema_mismatch` instead of reading the first numbers on the page.
6. Independent verifiers re-read the table and evidence. Q17’s measure check turns stock-versus-flow into `data_limitation_stock_flow`. Q18 recomputes direction. Q19 recomputes lakehouse match and percent change.
7. A verified answer is rendered only from verifier-confirmed values. A verified limitation keeps sources plus the observation table and evidence files, and does not synthesise the unsupported derived claim. That table does not become the session’s active follow-up table.
8. The UI renders the single canonical Q01–Q21 list with capability-matrix status; the duplicate hand-written Q17–Q20 demo list was removed so a localhost fixture cannot look like a production example.

## How we know it works

- Q17: fixture Excel yields 12 stock rows with sheet/cell locators; `web_bddk.measure_semantics` fails as `data_limitation_stock_flow`; the graph finish publishes table and evidence and leaves the session active table empty. A summed “kullandırım” row and a sheet without an explicit million-TL unit are rejected.
- Q18: fixture PDF plus EVDS series produces unit-preserving rows; independent direction recomputation matches the recipe; a PDF with numbers but no labels raises `extraction_schema_mismatch`. Fetching is capped at the landing page plus two reviewed PDF links, and a PDF redirect outside the reviewed source is rejected.
- Q19: matching OCR publishes a recomputed percent; a mismatched pair keeps both observations and sets `source_reconciliation_failed` with no derived percent. Graph finish of that mismatch publishes table and evidence, uses the fixed refusal sentence, and leaves the session active table empty.
- Q20: `tests/test_w4_question_dispositions.py` reads Q17–Q20 from `tests/fixtures/agent_questions_v1.json`. `tests/test_clarification_resume.py` asks before any script and resumes across the product entry point.
- Faults: network-denied (`tests/test_safe_fetch.py`, `tests/test_web_parsers.py`, `tests/test_q19_web_ocr.py`); fetch and parser timeout (`tests/test_safe_fetch.py`, `tests/test_web_parsers.py`); malformed document (`tests/test_web_parsers.py`); OCR missing/unavailable (`tests/test_q19_web_ocr.py`); process restart (`tests/test_web_candidate_store.py`, `tests/test_orchestration_graph.py`, `tests/test_langgraph_q20_spike.py`).
- Full suite on 2026-09-17, after integrating the worktree with `main@1ebe4b5`: **1257 passed, 5 skipped, 0 failed, 360 subtests passed.** Exit code 0. Command: `.venv/bin/python -m pytest tests -q -p no:cacheprovider`. The run was allowed to bind the Q19 local fixture socket. Skipped because the live-smoke env vars were not `1`: `test_live_search_surfaces_bddk_official_candidate`, `test_live_search_surfaces_borsa_istanbul_official_candidate`, `test_live_q17_fetch_never_disables_tls`, `test_live_bist_smoke`, `test_live_mia_ocr_smoke_does_not_log_secrets`.
- Audit regressions cover the global URL kill switch before transport, broader signed-URL/userinfo redaction, configured source-policy loading, cross-run candidate rejection, Turkish grouped-number parsing, bounded Q18 document reads, reviewed final redirect targets, and mixed verifier failures that must not be promoted to a verified limitation.
- Clean install note: `pip install -e ".[web,orchestration,ui]"` for the product; add `dev` for pytest (`pip install -e ".[dev,web,orchestration,ui]"`). Docker is not a required Python runtime. A separate empty-machine clone install was not run in this seal.

## What it does not do

- Does not mark Q17, Q18 or Q19 `supported`. Live BDDK TLS, live BIST fetch and live MIA OCR were skipped on 2026-09-17, not passed. Official BDDK TLS remains unverifiable in the approved trust store. TLS verification is never turned off (`verify=False` is forbidden).
- Does not treat search titles or snippets as evidence. Q20 still clarifies before fetch.
- Does not record live `elapsed_ms` for those skipped smokes. Live fetch timings were not invented.
- Does not perform live I/O inside `dispatch_recorded_tool_step`. After a recorded `web_url` step the checkpoint leaves `document_artifact` unset; the recorder does not invent an `ArtifactPointer`. Recipes fetch with an injected or live transport.
- Q17–Q19 recipes still fetch and parse inside the recipe instead of consuming a document artifact created by a live graph tool step. Therefore the candidate → document → dataset lineage is implemented in the tool boundary and recipe evidence, but not yet one continuous resumable graph workflow.
- Does not promote a verified-limitation table to the active follow-up table. Stock rows and OCR mismatch rows stay inspectable artifacts.
- Does not run JavaScript, Excel formulas, or a public SearXNG instance. Default search backend is `unavailable`.
- Does not use `evds.bist_gold_close.try_per_gram` as a standalone series; `common.series_binding` allows that `comparison_only` series only for `analyze_bist_gold_web`.

## How to show it

Run `.venv/bin/python -m pytest tests/test_q17_web_excel.py tests/test_q18_web_pdf.py tests/test_q19_web_ocr.py tests/test_w4_question_dispositions.py tests/test_clarification_resume.py -q`. Point at Q17’s limitation sentence and published `table.csv`/`evidence.json` with no origination number in the answer; Q18’s unit columns and direction sentence; Q19’s match percent versus mismatch rows; Q20’s two-choice question with zero fetch. Full offline rerun: `.venv/bin/python -m pytest tests -q -p no:cacheprovider`.

## Decisions worth knowing

- Q17–Q19 stay `blocked` in `docs/analysis/CAPABILITY_MATRIX.json` even though offline execution, evidence, independent verifiers and claim/limitation gates passed. Live TLS/Search/OCR is the remaining activation gate. Q20 stays `guardrail`. `full_q01_q21_release` stays false.
- A recorded graph `web_url` step is not a document pointer. The checkpoint field `document_artifact` stays unset; inventing an `ArtifactPointer` would pretend a fetch happened.
- A verified limitation publishes the observation table and keeps sources; it uses the fixed refusal sentence and does not render a derived claim.
- `PEANOTTSMOR_LIVE_SEARCH`, `PEANOTTSMOR_LIVE_Q17`, `PEANOTTSMOR_LIVE_Q18` and `PEANOTTSMOR_LIVE_OCR` only opt live pytest smokes in. Runtime URL and search kill switches are `WEB_URL_ENABLED` and `WEB_SEARCH_ENABLED`; configured Q19 OCR uses `MIA_API_KEY` and returns `ocr_required` when no key exists.
- A verified stock/flow or OCR-reconciliation limitation table remains inspectable but cannot be manually reactivated as continuation input. Other legitimate inconclusive analytical findings remain loadable, preserving the post-pull anomaly and change-point behavior.
- After the Q17–Q19 entries were added, `config/scripts/registry.v1.json` was compared with the deterministic registry export and matches it exactly.

## Files

- Fetch, TLS, search, candidates: `src/peanottsmor/web/fetch.py`, `tls.py`, `search_searxng.py`, `candidates.py`, `config/web/source_policy.v1.json`
- Extractors and recipes: `src/peanottsmor/web/extractors/`, `src/peanottsmor/analytics/recipes/extract_bddk_monthly_web.py`, `analyze_bist_gold_web.py`, `reconcile_ocr_credit_web.py`
- Verifiers and claims: `src/peanottsmor/verification/web_bddk.py`, `web_bist.py`, `web_ocr.py`, `src/peanottsmor/evidence/claims.py`
- Orchestration finish: `src/peanottsmor/orchestration/execution.py`, `langgraph_adapter.py`
- Registry: `config/scripts/registry.v1.json` (deterministic export matches)
- Matrix and report: `docs/analysis/CAPABILITY_MATRIX.json`, `Reports/2026-09-17_web-url-tools.md`
- Tests: `tests/test_w4_*.py`, `tests/test_q17_web_excel.py`, `tests/test_q18_web_pdf.py`, `tests/test_q19_web_ocr.py`, `tests/test_web_search_backend.py`, `tests/test_web_candidate_store.py`
