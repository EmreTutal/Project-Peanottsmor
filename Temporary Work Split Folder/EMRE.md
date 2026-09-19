# EMRE — Payload P3: Web and package

Before doing anything: read every file in this folder, especially `STATUS_AND_WORK_SPLIT.md`, then compare it with the current state of the repository and with what you have already done. Something listed here may already be solved, partly solved, or solved differently; say which before you start, and update this file as items close.

Owner profile: web + docs-demo. Effort budget: about 10 points (Easy 1, Medium 3). Work in the order given. Feature work stops 18 Sept 18:00; freeze 19 Sept; submission 20 Sept 20:00. **Update 2026-09-19 (Can): hackathon deadline extended to 23 September — see `STATUS_AND_WORK_SPLIT.md`.**

## Problems to solve

### 1. Five mentor questions are still open and two of them decide scope (task T17, Easy) — send today
- Problem: the roadmap lists five questions never answered: what "all EVDS series" means for acceptance, what the organiser expects from the causality tool (association scan, Granger, or causal effect), whether the demo venue allows internet and URL downloads, whether a calibrated `inconclusive` counts as success, and whether the question text or the URL is authoritative in the BIST 100 example. The second and fourth decide how Q03 is graded; the third decides whether any web question can be shown live.
- Solved when: each question has a written answer or a written "no answer, we assume X" in `docs/YOL_HARITASI.md`, dated, and KADIR and CAN have been told the answers to questions 2, 3 and 4.

#### Status as of 2026-09-17 (`main@bd42930`)
**OPEN.** The five questions remain listed as open in `docs/YOL_HARITASI.md`. Do not invent mentor answers. A dated working assumption for venue internet exists only in `Reports/2026-09-17_w4-live-activation.md` (assume outbound HTTPS; recorded `W4_*` runs as fallback). That assumption is not written into `YOL_HARITASI.md`. Remaining close criteria: the original "Solved when" above; T17 is overdue versus the 16 Sept send.

### 2. Q18 fetches and parses the gold PDF but publishes no number (task T10, Medium)
- Problem: the safe fetch reaches the Borsa İstanbul page and parses the gold-transactions PDF (recorded in `Reports/2026-09-16_safe-web-document-boundary.md`), but there is no registered step that turns the parsed text into a verified table of period, quantity and volume, and no verifier that checks units and periods. The capability matrix lists Q18 as blocked for exactly this.
- Solved when: the Q18 question publishes a verified table from the PDF with an evidence record that points back to the document hash and the cells it came from, and a verifier recomputes the extraction independently. A change in the PDF layout must produce a refusal, not a wrong number.
- Where it lives: `src/peanottsmor/web/parsers`, `src/peanottsmor/analytics/recipes/`, `src/peanottsmor/verification/`, registration files.

#### Status as of 2026-09-17 (evening close)
**DONE.** Closed against the written T10 criterion. Recipe `analyze_bist_gold_web@1.0.0`, label-anchored official extractor (`bist_gold.py`: header x-positions, no 0/3/6/9 fallback), `web_bist.extraction_recomputed` re-parses stored PDF bytes independently of the recipe. Live/regression numbers 26166→18696 kg vs EVDS 6160→7150 TL/gr, document sha `b1b5dbce8665…`. Evidence carries `document_sha256`, `document_base64`, and cell locators. Layout mismatch → `extraction_schema_mismatch`. Record: `docs/analysis/W4_Q18_ACTIVATION.md`. Matrix: supported.

### 3. Q19's OCR path has never been run live and publishes nothing (task T11, Medium)
- Problem: the OCR client and a reconciliation verifier exist, and a fixture image is served locally in tests, but no registered flow takes an image URL, extracts the credit values, reconciles them against the lakehouse rows and publishes an answer. The live MIA OCR model has not been called against the fixture from this repo.
- Solved when: the Q19 question runs once against the live OCR endpoint, the extracted values are reconciled against the lakehouse, a mismatch publishes no number, a match publishes a verified table, and the run is recorded in `docs/analysis/` in the format of `W3_Q09_ACTIVATION.md`.
- Depends on: the MIA key; item 1's answer on venue internet decides whether this is shown live or from a recorded run.

#### Status as of 2026-09-17 (evening close)
**DONE.** Closed against the written T11 criterion plus the extra product gate. Recipe `reconcile_ocr_credit_web@1.0.0`, live Unlimited-OCR match 23.122.195 / 26.783.572, recorded in `docs/analysis/W4_Q19_ACTIVATION.md`. Golden URL is public HTTPS `https://raw.githubusercontent.com/EmreTutal/peanottsmor-q19-fixture/main/q19_total_credit.png` (`image/png`, sha `94e7fdb3…`), dated with `PEANOTTSMOR_LIVE_Q19_PUBLIC=1`. TLS stayed on; no third-party object store. Local fixture server remains only for offline script tests. Matrix: supported.

### 4. The submission package does not exist as a package (task T16, Medium) — last, 19 Sept
- Problem: the deliverables list in `HACKATHON_KOORDINASYON_PLANI.md` asks for a data inventory, a series catalog with acquisition status, per-series semantic rules, a plan and tool-call trace, an acceptance scenario per tool, and an evidence record navigable from result to source. Most of this exists across `docs/`, `data/catalog/`, `Reports/` and `docs/analysis/`, but nothing ties it together, there is no architecture diagram, and the README still describes the state of an older commit. The submission format itself is still unknown (open question in the coordination plan).
- Solved when: one top-level document lists every deliverable with a link to the file that satisfies it, an architecture diagram shows the question-to-verified-answer path with the six tools, the README matches the frozen commit, and a reviewer can follow one evidence record from an answer sentence to the source URL without help.
- Depends on: everyone's work being merged; do this after the 19 Sept rehearsal, together with EMIR's matrix alignment.

#### Status as of 2026-09-17 (`main@bd42930`)
**NOT STARTED** (scheduled 19 Sept). No top-level deliverable index, no six-tool architecture diagram. README was updated 17 Sept for current capabilities; freeze commit not tagged yet. Remaining close criteria: the original "Solved when" above, after the 19 Sept rehearsal.

## Handoff from Kadir, 19 Sept — independent verification line
Plan: `docs/GENEL_CEKIRDEK_FINANS_FAZ_PLANI.md` §2.2 (the builder passes the cheap, deterministic gates; this line produces the expensive, repeated, network-dependent release evidence). Work under review: commit `a1182eb` (T02 operator continuation, Faz 2a catalog append, Faz 0 descriptor fixes) and the medallion commit after it (EVDS TP.KTF12 Bronze → Silver → Gold, catalog binding, trace card). Record: `analysis/tickets/TICKET-T02-operator-continuation.md`.

1. **Alignment after Can's full suite:** capability matrix, status document, test count and the
   frozen commit must describe the same commit (T02 row, medallion slice).
2. **`docs/VERI_DOSYA_YAPISI.md` is now stale for two folders:** `data/normalized/` and
   `data/curated/` are marked [KULLANILMIYOR] but hold the TP.KTF12 Silver and Gold. Mark them as
   used for this one slice (not for every source), and keep `handoff`/`artifacts` described as what
   they are — the plan explicitly rejects calling them Silver/Gold.

## Not yours
- A live web search backend is still cut; the fixture path's honest `inconclusive` is the demonstration (T21).
- Q17 through the BDDK Excel host was cut on the 16 Sept sheet as a TLS failure. That cut was reversed: live Excel is a verified stock/flow guardrail with reviewed GlobalSign CA (`WEB_CA_BUNDLE`). Record: `docs/analysis/W4_Q17_ACTIVATION.md`. Matrix: guardrail, not supported. Live web search remains cut.

## Deadlines
- 16 Sept: item 1 sent. **Actual:** overdue; T17 still open in `docs/YOL_HARITASI.md` as of 17 Sept.
- 18 Sept 18:00: item 2 merged; item 3 recorded, or both declared partial with the reason. **Actual:** T10 closed 17 Sept evening (PDF reparse verifier); T11 closed 17 Sept evening (dated public HTTPS PNG).
- 19 Sept: item 4. Still pending.
