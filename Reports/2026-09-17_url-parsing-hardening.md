# URL parsing hardening and extraction registry

**Date:** 2026-09-17   **Owner:** Emre Tutal   **Status:** done with limits

## What it does now

Fetched HTTPS documents keep a recorded redirect chain and a TLS trust policy that never turns certificate checks off. Parsers now attach stable HTML and PDF text locators, read `text/csv` as a bounded table, and document Excel date serials and merged ranges without inventing cell values. A versioned extractor registry can turn parsed tables into a `WebDataset`; unknown extractor id or version is refused, and a failed extraction does not return a partial dataset.

## How it works

1. `TlsTrustPolicy` builds a standard SSL context; if `WEB_CA_BUNDLE` is set it loads that reviewed file and records the SHA-256 of the file bytes, not of any certificate PEM.
2. `HttpsTransport` uses that context with hostname verification and certificate expiry still on. A certificate verification failure becomes `tls_unverified` with hostname and a short reason, never a PEM dump.
3. Redirect hops are stored only after URL userinfo and credential-like query values (including token, key, auth, credential and provider-prefixed signature forms) are redacted, and `web_url` writes that chain into document `metadata.json`.
4. HTML keeps JavaScript unexecuted and adds ordinal locators such as `html/p[1]`; CSV is routed before generic text and decoded only as UTF-8 or UTF-8-BOM.
5. Excel still refuses zip bombs, zip-slip, macros and formula execution. Date-styled numbers keep the serial and an optional timezone-free ISO date; merged ranges are listed and not filled; locale strings such as `1.234,56` stay strings.
6. PDF text blocks carry `page[n]/text[k]` anchors. An extractor `require_labels` helper raises `extraction_schema_mismatch` when expected labels are missing, so missing labels cannot fall back to the first numbers on the page.
7. Images are refused at 40 million pixels from the header and again after decode. OCR layout tokens map to `region` locators; raw OCR payloads and normalized text are hashed separately and no confidence score is invented.
8. `ExtractorRegistry` looks up an exact `ScriptRef` version. Its default registry contains the generic table-copy extractor plus the Q17 BDDK, Q18 BIST gold and Q19 OCR-credit extractors.

## How we know it works

- Fetch tests compare the SSL context object the transport actually uses with the policy’s context, map `SSLCertVerificationError` to `tls_unverified`, and assert signed query values are absent from stored redirect URLs and from published metadata.
- Parser tests compare HTML locators, CSV delimiter/header metadata, Excel serial `2024-01-01` without a timezone, unfilled merge cells, unparsed `1.234,56`, empty formula cells, PDF page anchors, and image bombs before and after decode.
- Isolation tests compare worker env keys against `MIA_API_KEY`, map zip bombs to `content_too_large` and timeouts to `parser_timeout`, and confirm socket creation is denied.
- Extractor tests compare exact-version lookup, `script_not_registered` for a wrong version, source locators on copied cells, and a PDF that has numbers but not the expected labels, which must raise `extraction_schema_mismatch`.
- The W4-3 gate is 87 passed. Rerun: `.venv/bin/python -m pytest tests/test_safe_fetch.py tests/test_web_parsers.py tests/test_web_extractors.py tests/test_web_tools.py tests/test_web_contracts.py tests/test_w4_error_status_matrix.py -q -p no:cacheprovider`.
- No live Q17 TLS smoke was run; the unverified-certificate path stays a limitation.

## What it does not do

- Does not disable TLS verification or ship a CA bundle in the repository. Q17 live fetch remains blocked until a reviewed bundle or an already-trusted official endpoint is available.
- Does not let a model or document choose an extractor by free text; only exact registered id/version pairs run.
- Does not execute JavaScript, Excel formulas, or cached formula values.
- The generic parser does not guess encodings beyond UTF-8 / UTF-8-BOM or infer locale decimals. A domain extractor must declare that rule explicitly; the BIST gold extractor contains the reviewed Turkish-number rule.
- Does not fill merged Excel cells or invent a table from the first numbers on a PDF page.
- Does not pass API keys into the parser worker or let that worker open sockets.
- Does not raise fetch size, time or redirect ceilings above 10 MiB transfer, 25 MiB expanded, 15 seconds and two redirects.

## How to show it

Run the gate command above. Point at `tests/test_safe_fetch.py` for `tls_unverified` and redirect redaction, `tests/test_web_parsers.py` for locators and Excel/PDF/image fixtures, and `tests/test_web_extractors.py` for exact-version lookup plus label mismatch.

## Decisions worth knowing

- Optional CA trust is a file path plus file SHA-256, not `verify=False` and not a PEM dump in traces.
- Date serials stay numeric on the cell; ISO date is extra metadata and has no timezone.
- Cached formula values stay unused so a later opt-in can be tested off-by-default.
- Extractor failure raises `WebError` instead of returning a short `WebDataset`.

## Files

- TLS: `src/peanottsmor/web/tls.py`, `src/peanottsmor/web/fetch.py`
- Parsers and isolation: `src/peanottsmor/web/parsers.py`, `src/peanottsmor/web/isolation.py`, `src/peanottsmor/web/ocr.py`, `src/peanottsmor/web/artifacts.py`, `src/peanottsmor/tools/web_url.py`
- Extractors: `src/peanottsmor/web/extractors/`
- Tests: `tests/test_safe_fetch.py`, `tests/test_web_parsers.py`, `tests/test_web_extractors.py`, `tests/test_web_tools.py`
