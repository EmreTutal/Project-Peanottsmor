# MIA routing measurements — 13–19 September 2026

Single chronology for live selector measurements. Raw logs were written under
`runtime/logs/` and most were never committed; the figures below are the only
in-repo copy of several runs. Model `kkbhackathon2026/Qwen3.8-27B`. Questions,
API keys and raw completions are not in these records (question SHA-256 only).

Scripts: `scripts/probe_mia_structured_output.py`,
`scripts/probe_mia_refusal_routing.py`, `scripts/probe_mia_analytics_routing.py`.
A passing script is not a gate without this record.

Earlier separate files (`MIA_SELECTOR_PROBE.md`, `MIA_REFUSAL_PROBE.md`,
`MIA_ROUTING_PROBE_V2.md`, `_V3.md`, `MIA_ANALYTICS_ROUTING_PROBE.md`,
`MIA_ROUTING_PROBE_T02.md`) were folded here on 19 September.

## Current headline (T02, 19 September)

After `apply_operator_to_active_table@1.0.0` and
`append_catalog_series_to_active_table@1.0.0` joined the menu, Kadir measured
two runs (`a1182eb`). Correct = correct on every repeat (3 repeats).

| Run | Menu | Accept | Refuse | Notes |
|---|---|---|---|---|
| 1, before descriptor fixes | 21 recipes | 100/106 | 48/52 | OPR02 fixture wording; false accepts N50, N53, N28, N47 |
| 2, after four exclusion sentences | 22 recipes | **125/132** | **49/52** | OP 6/6, OPR 4/4, APP 6/6, NPL/CDR/KFE/Q21/SHARE/INDEX 10/10, Q02 25/25 |

The seven accept misses on run 2 are known analytics argument errors (right
tool, one wrong argument: CP05, CP06, CP10, AN06, LG04, LG05) and CP11 → Q01.
Remaining false accepts, neither involving the new recipes:

- **N47** “İstanbul KFE” → `append_housing_price_index` 3/3 (national index would be appended).
- **N35** “aykırı ayları temizleyip düzeltilmiş seri üret” → `anomaly` 3/3.

Descriptor wording for N47, N35 and CP11 was then changed and is pinned by
`tests/test_mia_probe.py::test_descriptors_keep_the_exclusions_the_live_probes_needed`.
**Run 3** on the current menu (workflow WF01–08, N54/N55, external-append
EXT01–04, N56) has not been recorded; see `docs/OPEN_WORK.md`.

## Product decisions that still hold (M00, 13 September)

Measured against the live endpoint. Commit `8946a66`.

| Capability | Result |
|---|---|
| `response_format=json_schema` | Unusable: HTTP 200, empty `choices` |
| Tool calling | Unusable: `tool_calls` empty |
| vLLM `guided_json` | Returns JSON, does not enforce the schema |
| JSON-only prompt (`json_prompt`) | Works; product default |
| Qwen thinking | Must be off (`enable_thinking: False`). Reasoning tokens count against `max_tokens`; at 512 and at 4096 the answer was empty (`finish_reason=length`) |
| Format repair | Left off (`MIA_ENABLE_FORMAT_REPAIR=0`). Parse was 50/50; a semantic miss must not be “repaired” |

First positive probe: 50 phrasings (25 Q01, 25 Q02), parse 50/50, correct
recipe + arguments 48/50, mean 0.97 s, p50 0.62 s, p95 2.47 s.

- **Q01V21** first looked like a flake; V2 showed it was a collision with
  `housing_credit_share` once that recipe joined the menu.
- **Q02V16** dropped an explicit base month (`base_month: null`). Mitigation:
  surface the default in the answer (`base_month_defaulted`); do not invent the
  month. A later live Q02 smoke extracted `2024-06` correctly; that single run
  does not close the family.

Regression: `tests/test_mia_selector.py::test_selection_request_disables_qwen_thinking`.

## Refusal arm (16 September)

Positive-only probes cannot catch the expensive failure: the nearest recipe
runs, its verifiers pass, and the user gets a confident answer to a question
nobody asked.

| Run | Recipes on menu | Cases × repeats | Refused | False accept |
|---|---|---|---|---|
| First | 6 | 25 × 1 | 25/25 | 0 |
| Second | 8, with active-table near-misses | 33 × 3 = 99 | **33/33** | **0** |

Near-miss family 20/20 on the second run. Same day, same model: the accept arm
moved ±3 cases across repeats; the refuse arm did not move. Instability is in
selection, not in refusal.

A selector that refuses everything also scores 25/25. The pair is the
measurement: accept the in-scope question, refuse the neighbour.

## V2 — eight recipes, both arms, repeats (16 September)

First published 109/110 on one pass; repeats the same day showed 106–110.
Final: **110 cases × 3 = 330 calls, 110/110, no unstable case.** Mean 0.89 s,
p95 1.72 s on the first pass; p95 4.45 s on the three-repeat run.

| Family | Score |
|---|---|
| Q01 | 24/25 then, after a minimal unit phrase, 25/25 |
| Q02, Q05, Q13, Q14, Q21, SHARE, INDEX | 10/10 (Q02 25/25) |

**Q01V21** (“…bakiyesi ve oranı için 2021.01–2025.12 aylık seri”): selected
`housing_credit_share` 3/3. “Oran” collided with the share recipe; the chosen
recipe does not return the balance. Fix that worked: name the two returned
quantities with units (`stokunu (bakiye, TL)`, `faiz oranını (%)`). Exclusion
sentences turned a wrong accept into a wrong refuse and were reverted.
Rewriting away the user’s words dropped Q01V22. Lesson, still in
`docs/ARCHITECTURE.md` §6: a descriptor is a matching surface; the set is one
object.

A case counts only if every repeat is correct (`--repeats`, default 3).

## V3 — analytics tools and registry growth (17 September)

First measurement of `anomaly`, `change_point`, `lagged_association`. Scoring
changed because exact dict equality cannot score these tools: `hypothesis_tr`
is the user’s sentence; optional window fields may be omitted or defaulted.
New rule: `expected_arguments` exact, `free_arguments` present and non-empty,
`optional_arguments` from an allow-list, remaining fields only absent / `null`
/ schema default. The rule only loosens; V2’s 110/110 stays 110/110 under it.

150 variants × 3 = 450 accept calls (`guided_json`); 40 × 3 = 120 refuse
calls (`json_prompt`).

| | v7 (12 recipes) | v8 (15 recipes + `3c9b7e5` fix) |
|---|---|---|
| Accept | 131/150 | 132/150 |
| ANOM / Q02 / Q14 / SHARE / INDEX | 10/10 | 10/10 |
| Q01 | 23/25 | 23/25 |
| Q05 | 9/10 | 9/10 |
| CP | 8/10 | 8/10 |
| LAG | 8/10 | 9/10 |
| Q15 | 5/10 | 6/10 |
| Q13 | 10/10 | 9/10 |
| Q21 | 3/10 | 3/10 |
| Refuse | 39/40 (N01 false accept) | **40/40** |

Q21 isolated, same fixture, `json_prompt`, 3 repeats:

| Menu | Q21 |
|---|---|
| 8 recipes (V2) | 10/10 |
| 9 (+ Q15) | 9/10 |
| 12 (+ three analytics tools) | 2/10 or 3/10 |

The model was not picking a new recipe; it was returning `unsupported`. The
`3c9b7e5` descriptor/schema fix doubled Q21 at a frozen 12-recipe menu (3/10 →
6/10); adding three more recipes took the gain back. N01 (“inşaat kredisi
ağırlığı”) had been written before Q15 existed; the Q15 descriptor narrowing
closed that false accept.

CP and ANOM never swapped. Misses CP05, CP06, LG04, LG05 were argument-level
(see below). Probe-tool bugs from this run: mode gate depended on the first
Q01 variant being a correct route; no retry on that gate; reports written only
at the end.

## Analytics probe, one pass (18 September)

Purpose: re-see the three analytics tools after `0390859` post-selection fill,
without spending the 450+120 budget. 37 calls. Commit `9625c6f` worktree.

| Measure | Value |
|---|---|
| Parse | 30/30 |
| Correct recipe | 30/30 |
| Correct recipe + arguments | **26/30** (threshold ~85%, on the line) |
| CP | recipe 10/10, arguments 8/10 |
| ANOM | 10/10 |
| LAG | recipe 10/10, arguments 8/10 |
| Refuse | 7/7, false accept 0 |
| Latency mean / p50 / p95 | 4.70 s / 4.36 s / 7.87 s |

Same four argument misses as V3:

| Case | Wrong fields | Note |
|---|---|---|
| CP05 | `column` | “Konut kredisi serisi” is ambiguous (balance vs rate); fixture wants balance |
| CP06 | `transform` | Model wrote `pct_change`; schema default `auto` already chooses that for a stock. Scoring strictness |
| LG04 | `max_lag`, `transform` | Invented an unasked lag cap |
| LG05 | cause/effect + lag/transform | Direction reversed |

Same-day live smoke (`ANALYTICS_LIVE_SMOKE.md`) found a fixture-outside
phrasing that routed to Q01 twice: “faizinin seviyesi ne zaman değişti?”.

## Unapplied descriptor proposals (18 September)

Not applied when written; some wording later landed in T02’s exclusion
sentences (N47, N35, CP11). Still open in `docs/OPEN_WORK.md`:

1. `change_point` owns “seviyesi ne zaman değişti” / “ne zaman kırıldı” /
   “rejim değiştirdi”; it does not rebuild the table. Fixture `CP11` exists.
2. `lagged_association`: cause is the series named first in “X’in Y’ye etkisi”;
   fill `max_lag` only when the question states a cap.
3. Scoring: treat an explicit transform that `auto` would have chosen as a
   match (CP06 noise). Owner: Kadir.

## What this log does not claim

- End-to-end numerical correctness (see `W0_W3_ACCEPTANCE.md`,
  `ANALYTICS_LIVE_SMOKE.md`, `W4_LIVE_ACTIVATION.md`).
- A zero false-accept *rate*. Zero in 99 then 120 refuse calls is “not seen”.
- Run 3 on the workflow and external-append families.
