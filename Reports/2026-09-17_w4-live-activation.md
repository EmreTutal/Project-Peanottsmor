# W4 live URL/PDF/Excel/OCR activation

**Date:** 2026-09-17   **Owner:** Emre   **Status:** done with limits

## What it does now
A judge can paste the official Borsa İstanbul gold-market URL and get a verified table of
report period, quantities in kg, and TL/USD/EUR volumes, aligned to EVDS gold close on the
overlapping months. The official BDDK monthly Excel is fetched with TLS still on, the 2024
housing-loan stocks are read, and the product refuses to invent new originations. The fixture
total-credit image, when OCR'd by the live Unlimited-OCR model, matches the lakehouse pair and
publishes a recomputed percent; that path is not yet a public-HTTPS product claim.

## How it works
1. Mentor question 3 has no organiser answer; the dated assumption is outbound HTTPS at the
   venue, with the recorded `docs/analysis/W4_*_ACTIVATION.md` runs as the fallback.
2. Q18 downloads the Borsa İstanbul landing page, follows the official `kmp_au.pdf` link, and
   reads the published year-month table (not a positional first-number fallback).
3. Independent verifiers recompute period, units, EVDS overlap and direction from the table and
   the pinned EVDS CSV; they do not re-parse the PDF bytes.
4. Q17 loads a reviewed GlobalSign intermediate CA, accepts `application/ms-excel` as Excel, and
   uses a 30-second fetch ceiling only on that recipe; the default remains 15 seconds.
5. The official export's year and month columns plus the Konut (milyon TL) Toplam header are
   read as twelve month-end stocks; the measure-semantics verifier publishes
   `data_limitation_stock_flow`.
6. Q19 sends the PNG to Unlimited-OCR, strips layout tokens, binds 2025-12 and 2026-06, and
   either publishes the lakehouse percent on a match or keeps both observations on a mismatch.
7. The golden Q19 URL stays `http://127.0.0.1:8765/q19_total_credit.png`. A public HTTPS fetch
   of the same bytes is still waiting on CAN's T13 host.

## How we know it works
- Q18 live: `PEANOTTSMOR_LIVE_Q18=1` pytest; quantity 26166→18696 kg, EVDS 6160→7150 TL/gr,
  document sha `b1b5dbce86659e70d3186ba22e5414e1df44eb7d777d3b36cf963f76072f5831`.
- Q17 live: `PEANOTTSMOR_LIVE_Q17=1` with `WEB_CA_BUNDLE`; 12 stocks, 2024-01 436687.918 to
  2024-12 512258.715 TRY million, document sha
  `cfcc00f83e8b134d9b7a423b3192462c10a658a0a6a5babf553734476fc93691`;
  `web_bddk.measure_semantics` is `data_limitation_stock_flow`.
- Q19 live OCR: `PEANOTTSMOR_LIVE_OCR=1`; match 23.122.195 / 26.783.572, percent from the
  lakehouse pair, image sha `94e7fdb347a3c168ab4efbb1c9551a47ed9db05b7c004e6d6731d45b3c832fc6`.
  `extraction_schema_mismatch` no longer passes that smoke.
- Short MIA routing, 12 URL-anchored Turkish phrasings: Q18 4/4, Q19 4/4, Q17 3/4 when the
  official Excel URL is in the question; no wrong-recipe collisions. Descriptors were not
  edited. Fixture variants Q17V01–Q19V04 and near-misses N34–N36 record that surface.
- Offline pytest after this wave: **1269 passed, 6 skipped, 361 subtests**. Command:
  `.venv/bin/python -m pytest -q`. Live smokes stay opt-in.

## What it does not do
- It does not answer an arbitrary URL pasted on demo day. Q17 is the reviewed BDDK Excel, Q18
  is the default BIST landing, Q19 is the fixed 2025-12/2026-06 total-credit pair.
- Q17 does not publish new originations and is not `supported`.
- Q19's afternoon OCR run with injected transport was not yet a live URL claim; the evening
  close dated the public HTTPS host (see below).
- TLS is never disabled. If `WEB_CA_BUNDLE` is missing on the deployed host, Q17 returns
  `tls_unverified`.
- As of the afternoon record the Q18 verifier did not re-parse the PDF; the evening close
  added `web_bist.extraction_recomputed`.
- Public SearXNG is not expected. Graph `web_url` remains recorder-only.

## How to show it
Ask the opening BIST gold question (README item 8). Point at the kg column, the three volume
columns, the EVDS direction sentence, and `docs/analysis/W4_Q18_ACTIVATION.md`. For Q17, paste
the official `GelismisExceleAktar` URL and point at the stock table plus the kullandırım
refusal. For Q19, paste the public PNG URL from the golden question.

## Decisions worth knowing
- Venue internet: dated assumption, not a mentor answer; recorded runs are the fallback.
- Q17 stays `guardrail` on purpose: the bulletin is stock, the question asked for flow.
- Q19 public hosting waits on T13; third-party file hosts were not used.
- Capability matrix after this wave: 8 supported, 2 guardrail, 11 blocked;
  `full_q01_q21_release` remains false. Phase-0 baseline pin `main@8082a7d` is unchanged.

## Evening close — 2026-09-17
Q18 now re-parses stored PDF bytes (`web_bist.extraction_recomputed`) and binds official
columns by header-label x positions. Q19 golden URL is public HTTPS
`https://raw.githubusercontent.com/EmreTutal/peanottsmor-q19-fixture/main/q19_total_credit.png`
(`image/png`, sha `94e7fdb3…`); `PEANOTTSMOR_LIVE_Q19_PUBLIC=1` passed. Matrix after that
close: 9 supported, 2 guardrail, 10 blocked. Detail: `Reports/2026-09-17_q18-q19-close.md`.

## Files
- Recipes: `src/peanottsmor/analytics/recipes/analyze_bist_gold_web.py`,
  `extract_bddk_monthly_web.py`, `reconcile_ocr_credit_web.py`
- Fetch/TLS/OCR: `src/peanottsmor/web/fetch.py`, `tls.py`, `parsers.py`, `ocr.py`,
  `extractors/bist_gold.py`, `extractors/bddk_monthly.py`, `extractors/ocr_credit.py`
- Trust bundle: `config/web/globalsign-rsa-ov-ssl-ca-2018.pem`
- Records: `docs/analysis/W4_Q17_ACTIVATION.md`, `W4_Q18_ACTIVATION.md`, `W4_Q19_ACTIVATION.md`
- Claims: `docs/analysis/CAPABILITY_MATRIX.json`, `tests/test_capability_matrix.py`
