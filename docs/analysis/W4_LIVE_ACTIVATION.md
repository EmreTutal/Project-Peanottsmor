# W4 live activation — Q17, Q18, Q19

17 September 2026. Selector was not used; each recipe was invoked directly.
These runs are the `CAPABILITY_MATRIX.json` evidence for the three questions.
Earlier separate files (`W4_Q17_ACTIVATION.md`, `W4_Q18_ACTIVATION.md`,
`W4_Q19_ACTIVATION.md`) were folded here on 19 September.

None of the three records claims “any URL given on demo day”. Each path is the
reviewed official source named below.

## Q17 — BDDK monthly bulletin Excel (guardrail)

Worktree on `main@b9a388d` plus uncommitted TLS/MIME/extractor work at the
time. Result: **worked — live Excel stock table published; new origination
was not published.** Matrix row is `guardrail`, not `supported`.

```text
selector       : none (recipe called directly)
TLS            : WEB_CA_BUNDLE=config/web/globalsign-rsa-ov-ssl-ca-2018.pem
                 sha256 20ab099881f1a46dd93b360ba3fd28fba95d37e36067e85e79db0ede29a5e963
                 hostname verify on; verify=False absent
Excel          : https://www.bddk.org.tr/BultenAylik/tr/Home/GelismisExceleAktar
                 ?baslangicYil=2024&baslangicAy=1&bitisYil=2024&bitisAy=12
                 &periyot=1&paraBirimi=TL&taraf=10001&kalemSutun=1534
document_sha256: cfcc00f83e8b134d9b7a423b3192462c10a658a0a6a5babf553734476fc93691
fetch ceiling  : FetchLimits(timeout_seconds=30); default 15 remains
command        : PEANOTTSMOR_LIVE_Q17=1 WEB_CA_BUNDLE=... pytest \
                 tests/test_q17_web_excel.py::test_live_q17_recipe_publishes_stock_flow_limitation
run_id         : run_q17_live_2026-09-17
status         : inconclusive
script         : extract_bddk_monthly_web@1.0.0
2024-01 / 12   : 436687.918 / 512258.715 TRY_million stock
source_measure : stock     requested_measure: flow
```

Verifiers: `web_bddk.document_integrity` pass, `web_bddk.period_cells` pass,
`web_bddk.measure_semantics` → `data_limitation_stock_flow`.

Not claimed: new origination from stock; any Excel URL; a working demo if
`WEB_CA_BUNDLE` is missing (`tls_unverified`, TLS is not turned off).

## Q18 — Borsa İstanbul gold PDF (supported)

Worktree on `main@b9a388d` plus uncommitted official `kmp_au.pdf` extractor
work. Result: **worked — live landing + official PDF + EVDS overlap published
a verified table.** Evening of 17 September: columns bound to header x-position;
the verifier re-reads the stored PDF bytes.

```text
selector       : none
pinned EVDS    : data/handoff/agent_questions_full_v1/evds_bist_gold_monthly_latest.csv
                 sha256 616465ab49a288d0309d8331c9e2de0990a7cbcd35e8b94cfbf1ca7d2dc03d41
PDF            : https://www.borsaistanbul.com/dosyalar/kmtp/veriler/kmp_au.pdf
document_sha256: b1b5dbce86659e70d3186ba22e5414e1df44eb7d777d3b36cf963f76072f5831
                 (same as 16 September smoke and the handoff manifest)
command        : PEANOTTSMOR_LIVE_Q18=1 pytest tests/test_q18_web_pdf.py::test_live_bist_smoke
run_id         : run_q18_live_2026-09-17
status         : ok
script         : analyze_bist_gold_web@1.0.0
report_period  : 2026-01/2026-08
overlap        : 2026-07 .. 2026-08 (2 months)
quantity       : 26166 kg → 18696 kg (down)
evds_price     : 6160 TL/gr → 7150 TL/gr (up)
volume_tl      : August 42_923_527_122 TL
```

Verifiers passed: `web_bist.document_period`, `fields_and_units`,
`evds_alignment`, `direction_recomputed`, `extraction_recomputed` (stored PDF
bytes + label positions; no 0/3/6/9 index fallback).

Not claimed: any URL; a surviving extractor if the PDF layout changes
(`extraction_schema_mismatch`).

## Q19 — OCR total credit vs lakehouse (supported)

Worktree on `origin/main@fbab0d2` plus uncommitted Unlimited-OCR layout-token
cleanup. Result: **worked — live MIA OCR match and, the same evening, a public
HTTPS PNG fetch with sha pin.** Matrix row is `supported`.

```text
selector       : none
OCR            : kkbhackathon2026/Unlimited-OCR
PNG fixture    : tests/fixtures/web/q19_total_credit.png
image_sha256   : 94e7fdb347a3c168ab4efbb1c9551a47ed9db05b7c004e6d6731d45b3c832fc6
golden URL     : https://raw.githubusercontent.com/EmreTutal/peanottsmor-q19-fixture/main/q19_total_credit.png
command (OCR)  : PEANOTTSMOR_LIVE_OCR=1 pytest \
                 tests/test_q19_web_ocr.py::test_live_mia_ocr_smoke_does_not_log_secrets
command (HTTPS): PEANOTTSMOR_LIVE_Q19_PUBLIC=1 pytest \
                 tests/test_q19_web_ocr.py::test_live_q19_public_https_image_matches_fixture_hash
run_id         : run_q19_live_ocr_2026-09-17
status         : ok
script         : reconcile_ocr_credit_web@1.0.0
matched        : true
2025-12        : 23_122_195 million TL (web = lakehouse)
2026-06        : 26_783_572 million TL (web = lakehouse)
percent_change : 15.8349… (from the lakehouse pair; the OCR percent is not read)
```

Verifiers passed: `web_ocr.document_integrity`, `labels_periods_units`,
`lakehouse_reconciliation`, `percent_change_recomputed`.

The golden question in `tests/fixtures/agent_questions_v1.json` carries this
HTTPS URL. Injected-transport OCR and public fetch are separate smokes.

Not claimed: any image URL; a localhost fallback if GitHub raw is down
(`resource_unavailable`).
