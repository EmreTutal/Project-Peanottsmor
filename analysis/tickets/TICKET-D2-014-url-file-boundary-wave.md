# TICKET-D2-014: Activate the URL and file-boundary wave

## Status

Partial — Q17 live Excel is a verified stock/flow guardrail; Q18 live BIST PDF and
Q19 live OCR against a dated public HTTPS PNG are supported. Q20 remains the W1
clarification guardrail. Live Search is still not a release backend.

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
fixture search, MIA OCR and the web-specific semantic checks are implemented. W2 Q15,
a configured live Search backend, and Q17-Q19 registered recipe/evidence integration remain.

## Acceptance criteria

- URL scheme, host, redirects, size, media type, and timeout are policy-checked before parsing.
- Q17 distinguishes stock from flow and returns `data_limitation` rather than a false answer.
- Q18 keeps quantity and TL/USD/EUR volumes distinct and cites the parsed PDF period.
- Q19 OCR values reconcile with the lakehouse rows or fail visibly; the same PNG is
  fetchable over public HTTPS without private GitHub authentication.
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

- A live Search backend must be selected, configured and smoke-tested; the fixture backend is
  not a release backend.

## Dated live smoke — 2026-09-17 (evening close)

- Q18: official columns bound by header-label x positions; `web_bist.extraction_recomputed`
  re-parses stored PDF bytes. See `docs/analysis/W4_Q18_ACTIVATION.md`.
- Q19: public HTTPS fetch of
  `https://raw.githubusercontent.com/EmreTutal/peanottsmor-q19-fixture/main/q19_total_credit.png`
  (`image/png`, sha `94e7fdb347a3c168ab4efbb1c9551a47ed9db05b7c004e6d6731d45b3c832fc6`) passed
  `SafeFetcher` with TLS on. Golden question uses that URL. Matrix: supported.
  See `docs/analysis/W4_Q19_ACTIVATION.md`.

## Dated live smoke — 2026-09-17

Activation record, not a full W4 close.

- Q17: reviewed GlobalSign RSA OV SSL CA 2018 bundle (`WEB_CA_BUNDLE`), `application/ms-excel`
  MIME group, 30s fetch ceiling on the recipe path. Live `GelismisExceleAktar` workbook
  (sha `cfcc00f83e8b134d…`, 12 monthly housing-loan stocks) published
  `data_limitation_stock_flow`. TLS verification stayed on. See
  `docs/analysis/W4_Q17_ACTIVATION.md`.
- Q18: official `kmp_au.pdf` fixture (sha `b1b5dbce8665…`) plus live landing/PDF/EVDS overlap.
  Quantity 26166→18696 kg, EVDS 6160→7150 TL/gr, verifiers green. See
  `docs/analysis/W4_Q18_ACTIVATION.md`. Afternoon record: table/EVDS recompute. Evening
  close added PDF-byte reparse.
- Q19: live Unlimited-OCR with injected transport matched 23.122.195 / 26.783.572 and the
  lakehouse percent. Public HTTPS of the same PNG was dated the same evening (see evening
  close above). See `docs/analysis/W4_Q19_ACTIVATION.md`.
- No live Search backend is configured; no Search smoke is claimed.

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
