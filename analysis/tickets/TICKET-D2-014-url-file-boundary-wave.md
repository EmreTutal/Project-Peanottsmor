# TICKET-D2-014: Activate the URL and file-boundary wave

## Status

Blocked

## Objective

Activate Q17-Q20 with safe URL handling, typed Excel/PDF/image routing, provenance capture,
content checks, and conflict-first refusal behavior.

## Non-goals

- No arbitrary URL execution, browser session reuse, or credential capture.
- No OCR/PDF value is accepted without reconciliation to its declared source context.
- No download for Q20 before clarification.

## Dependencies

TICKET-D2-010, safe fetch policy, file-size/type/time limits, OCR/PDF/Excel adapters, and QA
reference fixtures. Q20's baseline path is also covered by TICKET-D2-011.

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

Backend/agent-runtime and QA owners must agree on the safe-fetch and evidence contracts.
