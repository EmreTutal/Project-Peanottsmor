# EMRE — Payload P3: Web and package

Before doing anything: read every file in this folder, especially `STATUS_AND_WORK_SPLIT.md`, then compare it with the current state of the repository and with what you have already done. Something listed here may already be solved, partly solved, or solved differently; say which before you start, and update this file as items close.

Owner profile: web + docs-demo. Effort budget: about 10 points (Easy 1, Medium 3). Work in the order given. Feature work stops 18 Sept 18:00; freeze 19 Sept; submission 20 Sept 20:00.

## Problems to solve

### 1. Five mentor questions are still open and two of them decide scope (task T17, Easy) — send today
- Problem: the roadmap lists five questions never answered: what "all EVDS series" means for acceptance, what the organiser expects from the causality tool (association scan, Granger, or causal effect), whether the demo venue allows internet and URL downloads, whether a calibrated `inconclusive` counts as success, and whether the question text or the URL is authoritative in the BIST 100 example. The second and fourth decide how Q03 is graded; the third decides whether any web question can be shown live.
- Solved when: each question has a written answer or a written "no answer, we assume X" in `docs/YOL_HARITASI.md`, dated, and KADIR and CAN have been told the answers to questions 2, 3 and 4.

### 2. Q18 fetches and parses the gold PDF but publishes no number (task T10, Medium)
- Problem: the safe fetch reaches the Borsa İstanbul page and parses the gold-transactions PDF (recorded in `Reports/2026-09-16_safe-web-document-boundary.md`), but there is no registered step that turns the parsed text into a verified table of period, quantity and volume, and no verifier that checks units and periods. The capability matrix lists Q18 as blocked for exactly this.
- Solved when: the Q18 question publishes a verified table from the PDF with an evidence record that points back to the document hash and the cells it came from, and a verifier recomputes the extraction independently. A change in the PDF layout must produce a refusal, not a wrong number.
- Where it lives: `src/peanottsmor/web/parsers`, `src/peanottsmor/analytics/recipes/`, `src/peanottsmor/verification/`, registration files.

### 3. Q19's OCR path has never been run live and publishes nothing (task T11, Medium)
- Problem: the OCR client and a reconciliation verifier exist, and a fixture image is served locally in tests, but no registered flow takes an image URL, extracts the credit values, reconciles them against the lakehouse rows and publishes an answer. The live MIA OCR model has not been called against the fixture from this repo.
- Solved when: the Q19 question runs once against the live OCR endpoint, the extracted values are reconciled against the lakehouse, a mismatch publishes no number, a match publishes a verified table, and the run is recorded in `docs/analysis/` in the format of `W3_Q09_ACTIVATION.md`.
- Depends on: the MIA key; item 1's answer on venue internet decides whether this is shown live or from a recorded run.

### 4. The submission package does not exist as a package (task T16, Medium) — last, 19 Sept
- Problem: the deliverables list in `HACKATHON_KOORDINASYON_PLANI.md` asks for a data inventory, a series catalog with acquisition status, per-series semantic rules, a plan and tool-call trace, an acceptance scenario per tool, and an evidence record navigable from result to source. Most of this exists across `docs/`, `data/catalog/`, `Reports/` and `docs/analysis/`, but nothing ties it together, there is no architecture diagram, and the README still describes the state of an older commit. The submission format itself is still unknown (open question in the coordination plan).
- Solved when: one top-level document lists every deliverable with a link to the file that satisfies it, an architecture diagram shows the question-to-verified-answer path with the six tools, the README matches the frozen commit, and a reviewer can follow one evidence record from an answer sentence to the source URL without help.
- Depends on: everyone's work being merged; do this after the 19 Sept rehearsal, together with EMIR's matrix alignment.

## Not yours
- A live web search backend is cut; the fixture path's honest `inconclusive` is the demonstration.
- Q17 through the BDDK Excel host is cut; its TLS failure is shown as the guardrail it is.

## Deadlines
- 16 Sept: item 1 sent.
- 18 Sept 18:00: item 2 merged; item 3 recorded, or both declared partial with the reason.
- 19 Sept: item 4.
