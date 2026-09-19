# Live web search, TLS, PDF and OCR acceptance

**Date:** 2026-09-19   **Owner:** Emre Tutal   **Status:** done with limits

## What it does now

The application can search the live web through a private SearXNG instance and surface reviewed official BDDK and Borsa Istanbul candidates. It can fetch the official BDDK Excel endpoint with verified TLS, parse the live Borsa Istanbul gold PDF, read the Q19 image with the Kloudeks OCR model, and prove that the public HTTPS image matches the reviewed fixture hash.

## How it works

1. Colima provides a local Docker runtime on the developer machine.
2. Docker Compose starts the pinned SearXNG image on `127.0.0.1:8080` only.
3. The container generates a fresh session-signing secret at startup instead of storing a secret in the repository.
4. The application sends a bounded JSON search request to the operator-controlled SearXNG endpoint.
5. Search results remain candidates and do not become evidence until the selected URL is fetched and verified.
6. The URL fetcher enforces the source policy, TLS verification, redirect limits, content limits and document hashing.
7. Excel and PDF content is parsed in an isolated worker; image text is extracted by the configured Kloudeks OCR model.
8. Recipe-specific verifiers independently recompute or compare the published result before it can be shown as supported.



## How we know it works

- Before this mission the six environment-dependent checks were skipped in the current setup because SearXNG and the live opt-in flags were not enabled; after setup the combined live run passed 6/6.
- The live search checks require an official `bddk.org.tr` result and an official `borsaistanbul.com` result; search candidates create no evidence by themselves.
- The Q17 check downloads the official Excel file, verifies the document and cells, and confirms that stock balances are not mislabeled as new loan originations.
- The Q18 check downloads the current official PDF, validates units and extracted values, and runs every bound web verifier.
- The Q19 checks call the live Kloudeks OCR model without exposing its key and compare the public image SHA-256 with the reviewed fixture.
- The four complete integration test files still pass 79 offline regressions; their six live cases remain skipped unless explicitly opted in.
- The combined acceptance run passed 6/6 tests in 13.65 seconds:
`PEANOTTSMOR_LIVE_SEARCH=1 PEANOTTSMOR_LIVE_Q17=1 PEANOTTSMOR_LIVE_Q18=1 PEANOTTSMOR_LIVE_OCR=1 PEANOTTSMOR_LIVE_Q19_PUBLIC=1 .venv/bin/python -m pytest -q tests/test_web_search_backend.py::test_live_search_surfaces_bddk_official_candidate tests/test_web_search_backend.py::test_live_search_surfaces_borsa_istanbul_official_candidate tests/test_q17_web_excel.py::test_live_q17_recipe_publishes_stock_flow_limitation tests/test_q18_web_pdf.py::test_live_bist_smoke tests/test_q19_web_ocr.py::test_live_mia_ocr_smoke_does_not_log_secrets tests/test_q19_web_ocr.py::test_live_q19_public_https_image_matches_fixture_hash`



## What it does not do

- SearXNG is not exposed to the public internet; the application must run on the same machine or use a separately administered private endpoint.
- Colima is not registered as a login service on this machine because that mode conflicted with an occupied local DNS port; after a reboot the operator runs `colima start` once.
- Web search queries leave the machine through the upstream engines configured by SearXNG, so secrets and personal data must not be placed in search text.
- Q17 does not calculate new loan originations from monthly stock balances; it returns the verified stock table with a stock/flow limitation.
- A live upstream site, search engine or Kloudeks outage still produces a typed unavailable or inconclusive result rather than a fabricated answer.



## How to show it

Run `colima start`, then `docker-compose -f deploy/searxng/compose.yaml up -d`, start the Streamlit app, and ask for an official-source search related to the BDDK monthly bulletin. Point to the official candidate host, the lack of evidence before URL verification, and the source/hash/verification card after the selected document is processed.

## Decisions worth knowing

- SearXNG is self-hosted and pinned because a public shared instance would expose queries and make availability uncontrolled.
- The container binds to loopback only because no remote client needs direct access.
- The session secret is generated at container startup because committing it or passing the application `.env` into the search container would widen secret exposure.
- Search results are candidates, not evidence, because titles and snippets cannot substantiate analytical claims.



## Files

- `deploy/searxng/compose.yaml`
- `deploy/searxng/settings.yml`
- `src/peanottsmor/web/search_searxng.py`
- `src/peanottsmor/web/fetch.py`
- `src/peanottsmor/web/tls.py`
- `src/peanottsmor/web/ocr.py`
- `tests/test_web_search_backend.py`
- `tests/test_q17_web_excel.py`
- `tests/test_q18_web_pdf.py`
- `tests/test_q19_web_ocr.py`

