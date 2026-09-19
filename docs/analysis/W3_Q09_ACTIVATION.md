# Q09 / Q04 — oran adımı (16–17 September 2026)

First activation attempt **blocked**: `ratio@1.0.0` is a `RegisteredOperator`,
not a continuation recipe. `execute_recipe` refuses it. Operators run only
inside a fixed pipeline body, not as a follow-up on an active table. Q04
(credit/deposit) hit the same gap.

17 September (T01): two pipeline recipes closed it —
`analyze_nonperforming_loan_ratio@1.0.0` and
`analyze_credit_deposit_ratio@1.0.0`. Raw source columns are kept; ratio and
delta are recomputed independently; the ratio column is then valid input for
`change_point` with `transform="none"`.

The same 16 September run also found that `ArtifactStore.load` could not load a
tool-published table (`metadata.json` vs `result.json`). That gap closed
17 September (`tests/test_tool_table_continuation.py`;
`Reports/2026-09-17_tool-table-continuation.md`).

`CAPABILITY_MATRIX.json` still lists Q04 and Q09 as `blocked` (T19 has not
moved the 17 September baseline). Do not quote the 16 September
`change_point` sentence on the NPL *level* column as the Q09 product answer;
`docs/DEMO_SCRIPT.md` Tur 5 uses the T01 recipe run instead.

Original blocked-run hashes and the proof-of-concept change_point on NPL
level: git history of this file before 19 September.
