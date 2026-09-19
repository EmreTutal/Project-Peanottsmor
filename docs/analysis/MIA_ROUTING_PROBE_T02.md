# MIA routing probe after the generic continuation recipes (T02 / Faz 2a)

Recorded 19 September 2026 by Kadir in `analysis/tickets/TICKET-T02-operator-continuation.md`
(commit `a1182eb`). The ticket was removed in the documentation cleanup of 19 September; this
file keeps its "Live routing" section verbatim because the numbers exist nowhere else. The raw
logs named below were never committed (`runtime/logs/` does not contain them), so these figures
cannot be re-derived from the repository. Context: `apply_operator_to_active_table@1.0.0` and
`append_catalog_series_to_active_table@1.0.0` had just joined the selector menu. Earlier probes:
`MIA_ROUTING_PROBE_V2.md`, `MIA_ROUTING_PROBE_V3.md`, `MIA_ANALYTICS_ROUTING_PROBE.md`.

## Measurement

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

## What was done with the result

The descriptor wording for N47 (KFE: named province/city examples), N35 (anomaly does not clean or
correct a series) and CP11 (`change_point` owns "seviyesi ne zaman değişti") was changed and is
pinned by `tests/test_mia_probe.py::test_descriptors_keep_the_exclusions_the_live_probes_needed`.
The live re-measurement ("run 3") on the current menu, which also has to cover the workflow
(WF01-WF08, N54, N55) and external-append (EXT01-EXT04, N56) fixtures, has not been recorded; see
`docs/OPEN_WORK.md`.
