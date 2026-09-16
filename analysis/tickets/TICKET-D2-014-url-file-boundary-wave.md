# TICKET-D2-014: Activate the URL and file-boundary wave

## Status

In progress — boundary foundation landed; activation gates remain blocked

## Objective

Activate Q17-Q20 with safe URL handling, typed Excel/PDF/image routing, provenance capture,
content checks, and conflict-first refusal behavior.

## Non-goals

- No arbitrary URL execution, browser session reuse, or credential capture.
- No OCR/PDF value is accepted without reconciliation to its declared source context.
- No download for Q20 before clarification.

## Dependencies

TICKET-D2-010 and the Q20 baseline path in TICKET-D2-011 passed. Safe fetch,
file-size/type/time limits, HTML/Excel/PDF/image routing, immutable document publication,
fixture search, MIA OCR and the web-specific semantic checks are implemented. W2 Q14/Q15,
a configured live Search backend, and Q17-Q19 registered recipe/evidence integration remain.

## Acceptance criteria

- URL scheme, host, redirects, size, media type, and timeout are policy-checked before parsing.
- Q17 distinguishes stock from flow and returns `data_limitation` rather than a false answer.
- Q18 keeps quantity and TL/USD/EUR volumes distinct and cites the parsed PDF period.
- Q19 OCR values reconcile with the lakehouse rows or fail visibly; the local fixture is usable
  without private GitHub authentication.
- Q20 detects the BIST 100/XTUMY conflict without a fetch and asks for clarification.

## Scientific validation

Parsed values retain file hash, page/sheet/region, period, unit, and extraction method. OCR
confidence cannot override a numerical mismatch.

## Review and rollback

Test redirects, wrong media types, oversized files, malformed documents, OCR digit errors, prompt/
URL conflicts, and unavailable private URLs. Disable the affected adapter on any safety failure.

## Traceability

Plan 1.1; D2-D006, D2-D007, D2-D009, D2-D028; workplan W4.

## Blockers / open questions

- Q14 and Q15 must close before W4 is claimed as supported.
- A live Search backend must be selected, configured and smoke-tested; the fixture backend is
  not a release backend.
- Q17-Q19 need registered execution/evidence bindings and dated live BDDK/Borsa/OCR smoke records.
- PDF and legacy XLS runtime dependencies must be installed from the `web` optional group in the
  release environment and exercised by the live smoke suite.

## Dated live smoke — 2026-09-16

This is a diagnostic record, not an activation approval.

- Borsa İstanbul's Q18 market-data page passed public-HTTPS fetch and static HTML parsing
  (79,888 bytes; 240 discovered links). The official `kmp_au.pdf` link was found without
  JavaScript or a browser, so Playwright is not added.
- The discovered official gold PDF passed the isolated PDF parser (142,691 bytes in the recorded
  response; SHA-256 prefix `b1b5dbce8665`; one page; 1,221 extracted text characters; no OCR
  required). Its current layout did not yield a structured table, so Q18 value binding still
  requires a registered text extractor/verifier before activation.
- BDDK's Q17 Excel endpoint was reachable with a general HTTP client but failed `SafeFetcher` TLS
  verification because the server did not provide a chain Python could validate (`unable to get
  local issuer certificate`). Certificate verification was not disabled. Q17 live activation
  remains blocked until the endpoint presents a verifiable chain or an explicitly reviewed trust
  configuration is supplied.
- No live Search backend is configured; no Search smoke was claimed.
