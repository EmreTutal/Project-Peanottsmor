# Safe web document boundary

**Date:** 2026-09-16   **Owner:** Emre Tutal   **Status:** done with limits

## What it does now

The agent can look up web sources and fetch a public HTTPS document without treating a search hit as a fact. `web_search` returns at most five typed candidates and creates no evidence. `web_url` fetches one URL or candidate, parses the bytes as data, and publishes an immutable document artifact bound to the URL and a SHA-256 hash. A parsed document is not yet a verified number, so Q17–Q19 still cannot be answered as product questions.

## How it works

1. `web_search` runs only in series grounding: it takes a query, an optional date range and a source policy, and asks a search backend for candidates.
2. If no live backend is configured, the call returns `inconclusive` with `search_backend_unavailable`; a fixture backend exists for tests and does not count as a released search capability.
3. The model-facing digest carries only short titles, hosts and dates; the typed candidate list, including full URLs, stays in process and does not fill `sources` or `evidence_ids`.
4. `web_url` runs only in recipe execution and accepts exactly one of a URL or a candidate id.
5. The fetcher allows public HTTPS GET only: no cookies, credentials or non-443 ports. It resolves DNS, refuses any non-global address, pins the inspected IP for TLS, and rechecks every redirect, at most two.
6. Transfer stops at 10 MiB, expanded content at 25 MiB, and the wait at 15 seconds. Declared file type must match the sniffed bytes, or the call is refused.
7. Parsing runs in a keyless subprocess that cannot open sockets and is capped on CPU, memory, open files and wall-clock time. HTML yields visible text, tables and links with no JavaScript; Excel formulas become empty and macros are refused; PDF text keeps page markers and blank pages are marked for OCR; images are size-checked first.
8. Optical character recognition, if configured, receives a data URL built from already-fetched bytes, never the remote URL, so the OCR provider cannot fetch an unvalidated address.
9. The raw bytes are published atomically as `document.bin` with `extraction.json` and `metadata.json`. Domain checks then refuse stock-as-new-lending, mixed units or currencies, and OCR values that do not match a lakehouse row.

## How we know it works

- Fetch checks compare scheme, credentials, port, DNS answers and redirect targets against the public-HTTPS policy before any body is parsed, and they compare declared MIME type with sniffed bytes and size ceilings.
- Parser checks compare extracted locators (`sheet!cell`, `page[n]/table[…]`) with the source bytes, confirm formula cells are empty, confirm script text never enters the HTML extraction, and confirm a blank PDF page is the only page sent to OCR rendering.
- Tool-boundary checks compare the envelope with the contract: search writes no sources or evidence; five long candidates still fit the 1 KB summary budget; `web_url` writes a document artifact whose `document.bin` equals the fetched bytes.
- Verification helpers recompute stock-versus-flow, currency/unit comparability, and OCR-versus-lakehouse reconciliation, keeping both values when they disagree.
- Dedicated web-boundary tests went from 0 to 22. All 22 passed on 2026-09-17. Rerun: `.venv/bin/python -m pytest -q tests/test_safe_fetch.py tests/test_web_contracts.py tests/test_web_parsers.py tests/test_web_tools.py tests/test_web_verification.py`.
- On the 2026-09-16 diagnostic live run, Borsa İstanbul's Q18 market-data page fetched as public HTTPS (79,888 bytes, 240 discovered links, including the official `kmp_au.pdf` without JavaScript). The gold PDF parsed as one page, 142,691 bytes, SHA-256 prefix `b1b5dbce8665`, 1,221 text characters, no OCR required.

## What it does not do

- Does not ship a live search backend; unconfigured search is inconclusive, and the fixture backend is not a release backend.
- Does not activate Q17–Q19: there is no registered recipe or evidence binding, and a parsed document is not a numeric claim.
- Does not run JavaScript, reuse a browser session, follow cookies, or accept credentials in a URL.
- Does not execute Excel formulas or macros; formula cells are stored as empty and a workbook with `vbaProject.bin` is refused.
- Does not disable TLS verification. BDDK's Q17 Excel host failed certificate-chain validation on the same live run, so that endpoint stays blocked.
- Does not allow local HTTP in production; a loopback fixture is accepted only for an exact URL with an injected test transport.
- Does not treat OCR output as instructions or as a verified number; OCR text is data, and a mismatch with the lakehouse keeps both values and fails visibly.

## How to show it

Run `.venv/bin/python -m pytest -q tests/test_web_tools.py tests/test_safe_fetch.py tests/test_web_parsers.py`. Point at `test_search_returns_candidates_but_never_evidence_or_sources` (candidates, empty `evidence_ids`), `test_private_address_is_rejected_before_transport` (no request is sent to `127.0.0.1`), `test_xlsx_preserves_sheet_and_cell_and_never_executes_formula` (`Krediler!B2` is `125.5`, the formula cell is empty), and `test_web_url_publishes_hash_bound_document_not_claim` (`document.bin` matches the fetched bytes). Then open `analysis/tickets/TICKET-D2-014-url-file-boundary-wave.md` and show the dated live-smoke numbers and the remaining activation blockers.

## Decisions worth knowing

- Search candidates are not sources: a URL becomes a source only after a full `web_url` fetch, so a ranking snippet cannot enter evidence.
- Search is allowed only in series grounding and fetch only in recipe execution, so discovery cannot publish a document and a fetch cannot start a new search.
- Fetch ceilings may only be lowered from two redirects, 15 seconds, 10 MiB transferred and 25 MiB expanded, so tests cannot relax production policy.
- Playwright was not added: the official gold PDF link was present in static HTML.
- Certificate verification was left on when the BDDK Excel host failed TLS, so a live number from that file was not taken.

## Files

- Tools: `src/peanottsmor/tools/web_search.py`, `src/peanottsmor/tools/web_url.py`, envelope codes in `src/peanottsmor/tools/boundary.py`
- Fetch, parse, isolate, publish: `src/peanottsmor/web/fetch.py`, `parsers.py`, `isolation.py`, `worker.py`, `artifacts.py`, `search.py`, `ocr.py`, `verification.py`, `errors.py`
- Contracts and phases: `src/peanottsmor/contracts/web.py`, `src/peanottsmor/contracts/mvp.py`, `src/peanottsmor/orchestration/phases.py`
- Optional PDF/XLS/image readers: `pyproject.toml` extra `web`
- Contract note: `docs/TOOL_CONTRACT.md` section 5l
- Tests: `tests/test_safe_fetch.py`, `tests/test_web_contracts.py`, `tests/test_web_parsers.py`, `tests/test_web_tools.py`, `tests/test_web_verification.py`, fixture `tests/fixtures/web/q19_total_credit.png`
- Activation ticket and live smoke: `analysis/tickets/TICKET-D2-014-url-file-boundary-wave.md`
