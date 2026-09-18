# TICKET-T24: Reconcile data-pipeline docs with what the code actually does

## Status
Ready

## Context
Team request following the 2026-09-18 mentor meeting (via Can): clean up/reconcile the markdown
files describing the "pulled data" pipeline, which were written 2026-09-11–13 and describe an
architecture that has since diverged from what was actually built — in particular a DuckDB
catalog/query layer that task T18 explicitly decided to skip
(`Temporary Work Split Folder/STATUS_AND_WORK_SPLIT.md` §T18: "Decide DuckDB: skip for this
submission and correct the roadmap, file layout and gate G2 text"). `docs/YOL_HARITASI.md` and
`docs/VERI_DOSYA_YAPISI.md` are the two files T18 names explicitly; this ticket's investigation
found `docs/ILK_VERI_CEKIMI.md` and `data/README.md` also carry the same staleness and were not
named in T18, so are folded in here rather than left for someone else to notice separately.

Scope was narrowed by investigation before this ticket was written (see "Investigation" below):
of ~15 candidate files, only 3 need changes. The three `data/handoff/*/README.md` files and
`scripts/day1_handoff/README.md` were checked and are already accurate — not touched.

## Objective
`docs/ILK_VERI_CEKIMI.md`, `docs/VERI_DOSYA_YAPISI.md`, and `data/README.md` describe only what
the code actually does today: no DuckDB, no working `normalized/`/`curated/`/`quality/`/
`quarantine/` layers (folders exist, nothing reads or writes them), a CSV-based catalog. A short
historical note records what the original 2026-09-11 plan was and which parts of it shipped.

## Non-goals
- Designing how a *future* new data source (T23) gets onboarded — explicitly deferred until
  KADIR/EMIR decide T23's direction; documenting today's reality first, cleanly, is what makes
  that design easier later, not a substitute for it.
- Touching `docs/analysis/*_ACCEPTANCE.md` or other kabul/kalite evidence records — those are
  historical test records, not architecture docs; "cleaning them up" would destroy provenance.
- Deleting or removing the empty `data/normalized/`, `curated/`, `quality/`, `quarantine/`
  directory skeletons — out of scope, low value, and not what was asked.
- Touching `docs/YOL_HARITASI.md`'s own DuckDB references — that file is explicitly T18's (Emir's,
  P2), already named there; redundant to duplicate here.

## Investigation (facts gathered before scoping, not repeated in Implementation contract)
- `peanottsmor-ingest` CLI (`src/peanottsmor/ingestion/cli.py:39-60`) still has exactly the
  `bddk-monthly`/`evds`/`first-slice` subcommands `ILK_VERI_CEKIMI.md` documents, with matching
  manifest paths (`ingestion/common.py:81`) — this doc's CLI section is accurate and stays as-is;
  only its "Sonraki mimari adım" (next architecture step) section, which promises a DuckDB/Parquet
  catalog, is stale.
- DuckDB: `grep -rn -i duckdb src/` matches only a comment and a stale `egg-info/requires.txt`
  line, no actual import. `runtime/db/` holds only `.gitkeep`.
- `data/normalized/`, `curated/`, `quality/`, `quarantine/`: `grep` for these paths inside
  `src/peanottsmor/normalization/` and `src/peanottsmor/validation/` returns nothing; both modules
  are imported only by tests, not by any script or production code path.
- The real catalog is CSV, loaded by `src/peanottsmor/catalog/loader.py:25-27,49,121` and
  `src/peanottsmor/analytics/column_semantics.py:88-91,118` from `data/handoff/day1/
  series_registry.csv`, `data/catalog/series_registry_full_v1.csv`, `series_bindings.csv`,
  `series_aliases.csv` — not a DuckDB/Parquet catalog.
- `data/README.md`'s closing line ("Yerel DuckDB dosyası `runtime/db/` altında tutulur") is the
  one stale claim in that file; its folder table is otherwise accurate (the folders exist by that
  name) but doesn't distinguish implemented from vestigial.

## Approved design decisions
Per Can, 2026-09-18 (grill-me round, this session):
1. Scope: architecture/process docs only ((a)+(b) in the original framing), not acceptance/
   evidence records.
2. Handling: rewrite to match reality, don't delete originals outright; add a short historical
   reconciliation note.
3. The "future data onboarding algorithm" is explicitly out of scope for this ticket — deferred to
   whatever T23 decides.

## Implementation contract
1. `docs/ILK_VERI_CEKIMI.md`: keep the CLI/setup/quality-gate sections unchanged (still accurate);
   rewrite only "## Sonraki mimari adım" to state what actually happened — no DuckDB/Parquet
   catalog step; the catalog is the CSV registry files, loaded by `catalog/loader.py` and
   `analytics/column_semantics.py`; real credit deflate formula still applies but is computed
   directly in recipe code (`analytics/recipes/`), not a separate curated layer.
2. `docs/VERI_DOSYA_YAPISI.md`: correct the repo tree and folder table to mark
   `normalized/`, `curated/`, `quality/`, `quarantine/` explicitly as **not implemented / no code
   path writes or reads them** (kept as placeholders only), remove `runtime/db/` DuckDB framing,
   and replace the Parquet-catalog description with the actual CSV registry mechanism and its
   file paths. Keep the raw/manifest/artifacts sections, which are accurate.
3. `data/README.md`: fix the closing DuckDB line; add one sentence noting which folders in its
   table are active vs. vestigial, cross-referencing the corrected `VERI_DOSYA_YAPISI.md`.
4. New short note: `Reports/2026-09-18_data-docs-reconciliation.md` — 2-3 paragraphs: what the
   2026-09-11 plan proposed (medallion + DuckDB), what actually shipped (raw ingest + CSV catalog
   + artifact store, no medallion normalize/curate/quality layers), and a pointer to T18's decision
   as the reason. This is the "what happened vs. plan" record the three edited docs themselves
   don't need to carry inline.

## Deliverables
- Updated `docs/ILK_VERI_CEKIMI.md`, `docs/VERI_DOSYA_YAPISI.md`, `data/README.md`.
- New `Reports/2026-09-18_data-docs-reconciliation.md`.

## Acceptance criteria
- `grep -i duckdb docs/VERI_DOSYA_YAPISI.md docs/ILK_VERI_CEKIMI.md data/README.md` returns
  nothing describing DuckDB as current/planned (a historical mention inside the new Reports note
  is fine and expected).
- `docs/VERI_DOSYA_YAPISI.md`'s folder table explicitly marks which folders are unused by any code
  path today, not silently implying all nine are active.
- No claim in any of the three edited files can be checked against `src/` and found false.
- The three `data/handoff/*/README.md` files and `scripts/day1_handoff/README.md` are unchanged
  (already correct; touching them isn't this ticket's job).

## Scientific validation
Not applicable — documentation-only, no analytical claims produced or changed.

## Risks and edge cases
- Risk of scope creep into rewriting `docs/YOL_HARITASI.md` (Emir's T18) — explicitly excluded
  above; if Emir has already started T18 work, this ticket's edits should not conflict since they
  touch different files, but worth a quick check before push in case T18 landed in the meantime.
- The historical note must not read as a criticism of the original plan — the medallion design was
  a reasonable starting plan; it was consciously simplified under time pressure (T18), which is
  worth stating plainly rather than glossing over.

## Review instructions
Read the three edited files against the "Investigation" section's citations above; spot-check one
or two of the `grep` claims directly.

## Traceability
Requested by Can, 2026-09-18, following the mentor meeting; ties to T23's "fast onboarding"
option (b) as future-facing motivation, but this ticket itself only documents present-day reality.
`Temporary Work Split Folder/STATUS_AND_WORK_SPLIT.md` T18.

## Blockers / open questions
None.
