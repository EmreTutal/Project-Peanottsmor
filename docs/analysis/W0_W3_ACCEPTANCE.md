# W0–W3 product acceptance — Q01, Q02, Q20 (14 September 2026)

Folds `MVP_LIVE_SMOKE.md` (M11/M12 live numbers), `W3_ACCEPTANCE.md` (renderer,
month extractor, revision) and `MVP_NARROW_ACCEPTANCE.md` (trace panel and live
UI). Live routing families beyond Q01/Q02 belong in `MIA_ROUTING_LOG.md`.

```text
model          : kkbhackathon2026/Qwen3.8-27B
endpoint       : https://mia.csp.kloudeks.com/v1
mode           : json_prompt
format repair  : off
input          : peanottsmor.cli ask / Streamlit UI
data           : data/handoff/day1/p0_monthly_dataset.csv
                 sha256 27af3b282d65f85c7911efe6df0f35cb92460f7a20ce200614b6a81a8dd58df5
```

API keys, full prompts and raw completions are not in this record.

## Q01 — housing credit and rate (live)

Question: 2021-01–2025-12, 60 months, total housing-loan stock and housing-loan
rate.

```text
run_id          : run_6b62fe378e19494b837651dafc19796e
status          : ok
selected_script : analyze_housing_credit_rate@1.0.0
arguments       : {"start_month":"2021-01","end_month":"2025-12"}
artifact        : artifact_51c8e9de4b854869afd49e43a8ba8561 v1
table.csv       : 8b855621f3ebb3a793ee550527c8a9f932e2b23a1479ede53787595f69514a51
```

Mandatory warning: values are nominal TL, not inflation-adjusted.

| Check | Expected | Observed |
|---|---|---|
| Rows | 60 | 60 |
| Months the rate fell | 32 | 32 |
| Rate fell and stock did not rise | 4 | 4 |
| Exception months | 2021-02, 2021-05, 2023-12, 2024-01 | same |
| First / last stock | 276870.67 / 673903.45 | same |

UI (same `answer_question()` entry): table, two unit-separated line charts,
sources, nominal warning, script badge. W0 gate opened on this run.

## Q02 — deflate the active table (live)

Question: make this table real at June 2024 prices. Active artifact bound by
the server; the model did not see the id.

```text
run_id          : run_7c4e33ba820b49a2a72395049e5c5cab
status          : ok
selected_script : deflate_housing_credit@1.0.0
arguments       : {"base_month":"2024-06"}
artifact        : artifact_51c8e9de4b854869afd49e43a8ba8561 v2
parent          : v1
deflation_reference_month_defaulted : false
```

Q01 columns unchanged; one new column
`housing_loans_real_2024_06_try_million`; at the base month real = nominal
447103.26. M00’s Q02V16 miss did not repeat here; that does not close the
family (see `MIA_ROUTING_LOG.md`).

## Refusal paths (live)

| Scenario | Observed |
|---|---|
| Q02 with no active table | `invalid` / `missing_context`, no script, no artifact |
| Out-of-domain weather/market question | `invalid` / `unsupported_question`, no script, no artifact |

## W3 — renderer, month extractor, Q20, revision

User-accepted W3 slice, 14 September. Fixture selector for the automated
suite; live proof of Q01/Q02/Q20 is the sections above and below.

- Q01/Q02 verifiers run from the registry. A blocking failure or
  `not-testable` does not publish; the session keeps its last good artifact.
- Month extractor: 23-phrase fixture
  (`tests/fixtures/reference_month_expressions_v1.json`). Dropping an explicit
  month is `explicit_constraint_unbound`; inventing one is
  `unexpected_constraint`.
- Q20 BIST 100 / XTUMY conflict is detected before URL fetch and before the
  selector. LangGraph interrupt then typed resume on the same run; no data
  path → `data_limitation`.
- `AnswerResponse.session_revision` is the next UI command’s
  `expected_revision`. Stale revision → visible `revision_conflict`.

Renderer review, three fixes: published sentences are built only from
`VerifiedValue` records (recipe `answer_tr` is not the source); the nominal
caveat is added at publish time even if the recipe forgets it; Q01/Q02 publish
at grade `descriptive`. The old `execute_and_publish` helper that skipped
verification was removed.

Deferred then (some later closed): Q02 `unresolved|multiple` typed resume;
Q20 pending-token replay; checkpoint vs domain-command crash window; Q03
renderer (later D2-D064). W3 suite at the time: 294 passed.

## Trace panel and live UI (narrow acceptance)

`orchestration/trace.py` reads the run record; it recomputes nothing.
`tests/test_run_trace.py` includes
`test_nothing_is_shown_that_the_record_does_not_contain`.

Live from the browser, real MIA:

| Step | Result |
|---|---|
| Q01 table + nominal warning + 5/5 verification | PASS |
| Q02, explicit month (June 2024) | PASS, v2 lineage |
| Q02, vague month (“geçen yılın haziranı”) | PASS, compute stops, exact month asked |
| Q20 | PASS, asks first, then `data_limitation` |
| Out of scope | PASS, `unsupported_question`, no artifact |

UI Q01 run (distinct from the CLI smoke id above):

```text
run             : run_7ef4b88192694c629c0fb0d0bd76e21b
script          : analyze_housing_credit_rate@1.0.0
artifact        : artifact_154998224db64f559ed6d50f7a837602 v1
verification    : 5/5
answer          : 60 ay incelendi; faiz 32 ayda düştü, bu ayların 4'ünde konut kredisi stoku artmadı.
```

Live narrow eval (`python scripts/run_narrow_eval.py --selector live`): Q01
and Q02 `routing=ok`; Q20 74 ms, no model call. A bug that labelled Q20
`routing=ok` was fixed afterwards to `not_measured`; Q01/Q02 were not rerun.

Stale notes from the 14 September narrow record, **do not reuse**: Q21
`not_implemented` and Q03 “closed at the gate”. Both have recipes now; Q21 is
`supported` in the matrix, Q03 is still `blocked` pending T19.
