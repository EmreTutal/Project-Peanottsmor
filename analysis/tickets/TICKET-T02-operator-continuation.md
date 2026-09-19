# TICKET-T02: Generic operator continuation on the active table (narrow)

## Status
Implemented, offline-verified and live-measured 2026-09-19, together with Faz 2a
(`append_catalog_series_to_active_table`, section below). Open routing items that do not involve
the new recipes: N47, N35, CP11 (see "Live routing").

## Context
The KKB brief (`Acilis_Konusmasi.md` l.33, l.79) scores the platform on being general-purpose:
"içi boşaltıldığında sağlık gibi tamamen farklı bir alandaki verilerle de çalışabilmesi".
Before this ticket every ratio, growth or index column a question needed was a recipe written
for that question (`banking_ratios.py`, `housing_credit_share.py`, Q02, Q21). Six registered,
verified operators existed (`analytics/operators/`) but the model could not reach them:
`ScriptRegistry.descriptors()` hides operators and `lookup()` refuses them, by design, because an
operator takes a table rather than an `ExecutionContext`. T02 was cut from the original plan
before the freeze; the freeze was cancelled on 19 Sept and T02 reopened as the first step of
"generic core + finance pack".

## Decision
One generic **recipe**, `apply_operator_to_active_table@1.0.0`, that calls one operator on the
active table and publishes the parent plus exactly one column. The operator invariants are kept:
operators are still never selected; the operation is a closed `Literal`.

| Choice | Chosen | Why |
|---|---|---|
| One recipe vs one per operator | One, flat params (`operation`, `column`, `other_column`, `base_period`) | One menu entry instead of five; V3 measured that registry growth alone dropped Q21 from 10/10 to 2/10. A flat schema is easier for a small model than a union. |
| Provenance of lifted input columns | Parent artifact version (`dataset_id = artifact:<id>@v<n>`, `snapshot_id` = parent table hash) | Q02's lakehouse re-read only works for catalog columns; external and previously derived columns have no lakehouse file. The parent version is the bytes the numbers came from. Evidence still binds to real series via `column_semantics.lineage`. |
| Chaining | In scope | The new column is written into `runtime_column_semantics` with `inputs`; `lineage()` expands `inputs`, so a later turn can analyse it with `transform=auto`, run another operator on it, and bind evidence to both series behind a ratio. |
| Defaulted base period | Rebase → first month, deflate → last month, always warned | Same pattern as Q02's defaulted reference month. |

`filter_months` is out of scope: it drops rows, so it needs its own preservation rule (its
pending-verifier note in `verification/registry.py` names exactly this continuation case).

## What changed
- `src/peanottsmor/analytics/recipes/operator_continuation.py`: recipe, lift, semantics mapping
  (analytics kinds `stock/flow/rate/index/ratio/change` ↔ operator `MeasureType`).
- `src/peanottsmor/analytics/column_semantics.py`: `lineage()` expands runtime `inputs`.
- `src/peanottsmor/verification/operator_continuation.py`: `continuation.parent_preserved`,
  `continuation.inputs_match_parent`, `continuation.matches_operator`. `operator.lineage_intact`
  is deliberately not bound (published rows are parent + one column, not the operator table).
- `orchestration/engine.py` plan template; `verification/registry.py` verified values;
  `evidence/claims.py` renderer (answer built from verified names and counts only);
  `scripts/registry.py` + regenerated `config/scripts/registry.v1.json`.
- Fixtures: `OP01–OP06` (Q01 table), `OPR01–OPR04` (Q02 table), near misses `N50` (12-month
  change) and `N51` (moving average) aimed at the new recipe.
- Tests: `tests/test_operator_continuation.py` (24), including a four-turn orchestrator run with
  no question-specific recipe: generic Lakehouse table → ratio → `change_point(auto)` on the ratio
  → delta of the ratio, with lineage reaching both BDDK series.

## Acceptance
- [x] Every operation publishes parent + one column; continuation checks and its own
      recomputation pass; the other four recomputations report NOT_APPLICABLE.
- [x] Each continuation check fails on a payload tampered in its own seam.
- [x] A confirmed external series continues with runtime semantics and series binding.
- [x] Refusals keep their layer's code (`column_not_found`, `measure_type_unsupported`,
      `column_already_exists`, `base_period_out_of_range`, `column_semantics_unknown`).
- [x] Full offline suite green (with Faz 2a): 1398 passed, 6 skipped, 362 subtests.
- [x] Live MIA routing: OP/OPR/APP accepted, no regression on Q02/SHARE/INDEX/Q21/KFE/NPL/CDR,
      every near miss aimed at the new recipes refused 3/3.

## Faz 2a: `append_catalog_series_to_active_table@1.0.0`
Appends 1–3 registered monthly catalog series to any monthly active table by month, every parent
cell unchanged. The series must cover every active month (`common.series_binding` refuses a
narrower series, and a padded column would be a filled gap), so the join direction is: short
external series first, long catalog series appended to it. Verifiers:
`continuation.parent_preserved` (generalised to the evidence's `added_columns`) and the new
`append.catalog_values`, which re-resolves the phrases from the arguments and re-reads the
lakehouse independently. Proof of generality: Q01 → "TÜFE ekle" → generic `deflate` reproduces the
Q02 recipe's real column in all 60 months (`tests/test_append_catalog_series.py`). Fixtures
`APP01–APP06`, near misses `N52` (series not in catalog) and `N53` (daily frequency).

## Live routing
Model `kkbhackathon2026/Qwen3.8-27B`, `json_prompt`, temperature 0, 3 repeats, correct = correct
every time.

**Run 1 (21-recipe menu, before descriptor fixes)** — `runtime/logs/mia_selector_probe_t02_operator_v1.json`:
106 cases, 100 correct. OP 6/6, OPR 3/4 (OPR02 went to `real_housing_credit_index`, which does
exactly what that phrasing asked; the fixture was reworded to target the active column). Q02 25/25,
SHARE/INDEX/Q21/KFE 10/10. Negative arm (`mia_refusal_probe_t02_operator_v1.json`, 22-recipe menu):
48/52 refused; false accepts N50 → `apply_operator_to_active_table` (12-month change would have
been computed as monthly), N53 → `append_catalog_series_to_active_table`, N28 →
`analyze_nonperforming_loan_ratio` (refused in every run v2–v5: a menu-growth regression), N47 →
`append_housing_price_index` (first measurement of this case).

**Fix:** one exclusion sentence each in four descriptors — operator continuation (no 12-month
change, moving average, cumulative sum), catalog append (monthly only, no province split), NPL
(denominator is total credit only; same method as the Q05 denominator lock), KFE (national only).

**Run 2 (22-recipe menu, after fixes)** — `runtime/logs/mia_selector_probe_t02_faz2_v2.json`:
132 cases, 125 correct. OP 6/6, OPR 4/4, APP 6/6, NPL 10/10, CDR 10/10, KFE 10/10, Q21 10/10,
Q02 25/25, SHARE 10/10, INDEX 10/10. The seven misses are the known analytics argument errors
(right tool, one wrong argument: CP05, CP06, CP10, AN06, LG04, LG05) and the known CP11 → Q01
routing. Negative arm (`mia_refusal_probe_t02_faz2_v2.json`): 49/52 refused. N50, N51, N52, N53,
N28 refused 3/3. Remaining false accepts, neither involving the new recipes:
- **N47** "İstanbul KFE" → `append_housing_price_index` 3/3; the national-only sentence was not
  enough. Silent-wrong risk: the recipe appends the national index.
- **N35** "aykırı ayları temizleyip düzeltilmiş seri üret" → `anomaly` 3/3; already 2/3 accepted
  in v5 (18 Sept), a pre-existing borderline case.
N36 had one unparsed attempt, not an accept.

## Follow-ups
- Routing hardening round (Faz 0 of `docs/GENEL_CEKIRDEK_FINANS_FAZ_PLANI.md`): descriptors for
  N47 (KFE: named province/city examples), N35 (anomaly does not clean or correct) and CP11
  (`change_point` owns "seviyesi ne zaman değişti") changed and locked by
  `test_descriptors_keep_the_exclusions_the_live_probes_needed`; the combined live probe is handed
  to the independent verification line.
- Faz 2b: append a short confirmed external series to a longer active table, trimming to the
  overlap window and saying so (`filter_months` is a predicate filter, not a window trim, so it
  cannot serve here).
- Faz 3: move the finance-specific derived-column regexes in `column_semantics.py` and the
  per-script `if/elif` chains in `claims.py` / `verification/registry.py` behind registrations.
- `filter_months` as a continuation, with its pending verifier bound.
