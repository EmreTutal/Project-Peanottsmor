# Data

State: 19 September 2026. Everything under `data/` is git-ignored except what `.gitignore` lists
explicitly: the reviewed handoff packages, the catalog, one Bronze -> Silver -> Gold slice and the
Day 2 feature mart. Files that are hashed (handoff, catalog, the medallion slice, the feature
mart) carry `-text` in `.gitattributes`; a new checksummed directory needs the same rule or a
Windows checkout breaks its checksums.

## Layout

| Path | Written by | What it holds | Tracked |
|---|---|---|---|
| `raw/{bddk/{weekly,monthly,finturk},evds,web}/<ingest_id>/part-0001.<ext>` | `ingestion/common.py` | Bronze: the exact bytes of the HTTP response, never edited | only `raw/evds/20260915T130224Z_1d809b37/` |
| `manifests/ingestion/<ingest_id>.json` | ingestion | safe request parameters, source URL, UTC times, HTTP metadata, size, SHA-256; never the EVDS key | the same ingest id |
| `normalized/evds/<ingest_id>/` | `normalization/materialize.py` | Silver: typed observations at native frequency, `quality.json`, `normalization_manifest.json`, `CHECKSUMS.sha256` | yes (one series, `TP.KTF12`) |
| `curated/evds/housing_loan_rate_monthly/<ingest_id>/` | `curation/monthly.py` | Gold: `calendar_month_mean@1`, 66 months, `gold_manifest.json`, checksums | yes |
| `quarantine/` | `normalization/materialize.py` on failure | records of input that was refused | empty |
| `catalog/` | `scripts/build_catalog_bindings.py` generates `datasets.csv`, `series_bindings.csv`, `series_registry_full_v1.csv`; `series_aliases.csv` is hand-written | the control plane: which series exist, their status, and which file and column hold them. CSV, not Parquet | yes; without it a clean clone refuses every series |
| `handoff/day1/` | Can (13 Sept) | 13-series registry, `p0_monthly_dataset.csv` (66 months), quality files, checksums. Its registry is never written by code | yes |
| `handoff/agent_questions_v1/`, `handoff/agent_questions_full_v1/` | `scripts/build_agent_question_*.py` | data for the locked four questions, and for all 21 questions (BDDK, EVDS, TCMB, BIST, FinTürk) | yes; each has its own README |
| `features/day2_feature_matrix.csv`, `quality/day2_feature_quality.json` | `scripts/build_day2_feature_mart.py` | Day 2 housing feature mart (66 x 42) | yes |
| `artifacts/<artifact_id>/vNNNN/` | `evidence/artifacts.py` | one immutable version per answer or step. Recipe run: `table.csv`, `result.json`, `selection.json`, `evidence.json`. Tool or operator step: `table.csv`, `metadata.json` | no |
| `manifests/snapshots/`, `normalized/{bddk,web}/`, `runs/` | nothing | empty scaffold from 11 Sept. Run state lives in `runtime/state/orchestrator.sqlite3`, not in `runs/` | `.gitkeep` only |

`handoff`, `catalog` and `artifacts` are not medallion layers. Most series are still read from
`handoff`; the only series served from Gold is `evds.housing_loan_rate`. There is no DuckDB and no
Parquet (decision of 17 Sept, [`docs/ARCHITECTURE.md`](../docs/ARCHITECTURE.md) §9).

## Rules

- Raw bytes are never edited. Every successful request gets a new `ingest_id`; an earlier download
  is never replaced.
- A missing value is never turned into zero. Native frequency is never changed in Bronze or
  Silver. Frequency conversion happens under a named, versioned rule (`calendar_month_mean@1`,
  `last_observation`) that a verifier recomputes.
- A layer is never rewritten with different bytes. A tampered Bronze, a missing week, a duplicate
  or a non-numeric value publishes nothing.
- Keys, raw downloads and temporary files never enter Git.

## Fetching raw data

Python 3.11+, `python -m pip install -e .` (the ingestion module has no third-party dependency).
The EVDS key comes from `EVDS_API_KEY` (environment or the git-ignored `.env`); if it is absent the
command asks for it without echo. It travels only in the `key` request header.

```powershell
peanottsmor-ingest bddk-monthly --start 2021-01 --end 2026-06
peanottsmor-ingest first-slice  --start 2021-01 --end 2026-06
peanottsmor-ingest evds --dataset-id housing_loan_rate_flow_weekly --series TP.KTF12 --start 01-01-2021 --end 30-06-2026
python scripts/build_medallion_evds_rate.py     # Bronze -> Silver -> Gold; must rewrite nothing
```

| Need | Source and series | Native frequency | Rule |
|---|---|---|---|
| Housing loan balance | BDDK monthly advanced report, `kalemSutun=1534`, sector | monthly | TP, YP and total kept; a stock |
| New housing loan rate | EVDS `TP.KTF12` | weekly | stays weekly in Silver; Gold is the calendar-month mean; the out-of-window `2026-07-03` observation is dropped before averaging |
| House price index | EVDS `TP.KFE.TR` | monthly | joined in the Q03 continuation |
| Price level | EVDS `TP.FE25.OKTG01` (historical bridge candidate `TP.FE.OKTG01`) | monthly | deflation with a stated base month |

BDDK column id `1534` is not a versioned public API; it returned 66 rows when re-checked on 15
Sept. Source definitions: `config/sources/`. Acceptance records of the fetches:
`docs/analysis/D01_BDDK_ACCEPTANCE.json`, `D01_Q01_BDDK_WEEKLY_ACCEPTANCE.json`,
`D02_EVDS_ACCEPTANCE.json`.

## Which package serves which question

Data readiness is not product support; support is recorded only in
`docs/analysis/CAPABILITY_MATRIX.json`. The mapping of sources to series ids is
`config/data/agent_question_sources_v1.json`.

| Questions | Package | Readiness |
|---|---|---|
| Q01-Q03, Q21 | BDDK monthly + EVDS monthly | housing credit, rate, CPI, house price index, sales and mortgaged sales share 66 common months |
| Q04-Q10 | BDDK monthly + EVDS + TCMB policy rate | banking items 66/66; policy rate by month-end rule 66/66 |
| Q11-Q12 | BDDK weekly + EVDS weekly USD/TL | 286 Fridays match one to one |
| Q13-Q16 | FinTürk + EVDS | 22 quarters; 81 provinces plus `YURT DIŞI` (82 entities) in credits, deposits, gold and sectoral files, 81 in population/branches; no `TOPLAM` row |
| Q17 | official BDDK Excel URL + monthly stock | expected result `data_limitation` (stock, not flow) |
| Q18 | official BIST gold transactions PDF + EVDS gold | quantity and three-currency volume kept separate |
| Q19 | fixed OCR PNG fixture + BDDK monthly | image values equal the Dec-2025 and Jun-2026 lakehouse rows |
| Q20 | question/URL text only | BIST 100 vs XTUMY conflict is clarified first; nothing is fetched |
