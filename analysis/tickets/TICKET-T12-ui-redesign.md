# TICKET-T12: Generic charting and a professional visual identity

## Status
Ready for review

## Context
`Temporary Work Split Folder/CAN.md` item 2 (task T12, payload P4): "the answer page charts
only two hardcoded columns, housing credit and the loan rate, keyed by `month_start`. Tables
from the Lakehouse tool are keyed by `period` and any other numeric column, including the
regime, anomaly flag and anomaly score columns the analytics tools add, appears only inside the
data grid. On stage a break or an outlier has to be visible as a picture." Separately, Can asked
for a professional, distinctive visual identity, worked through the same grill-me → research →
to-ticket discipline used for T13.

## Objective
Any numeric column of the active table charts against whichever month key it carries
(`month_start` or `period`), `regime_*` changes and `anomaly_*` flagged months are visible on
the chart itself, and the app has a deliberate, validated visual identity instead of Streamlit's
unstyled default.

## Non-goals
- The evidence card / debug-trace panel redesign — explicitly deferred by Can to a follow-up
  ticket (T12-D004) once this base theme is visible.
- Any new Python dependency, new external API/account, or AI-generated image assets — researched
  and rejected (T12-D001) as inappropriate for a freeze-day, code-quality-judged hackathon.
- Light-mode theme — a single dark theme is locked (T12-D003).

## Approved design decisions
See `docs/deployment_decisions.md`:
- T12-D001 — dark "finance-terminal" aesthetic, CSS-only decoration, no image-generation service.
- T12-D002 — Altair (`st.altair_chart`), zero new dependency.
- T12-D003 — one locked dark theme, not Streamlit's automatic light/dark switching.
- T12-D004 — evidence/trace panel redesign deferred to a follow-up ticket.

## Inputs and dependencies
- `src/peanottsmor/analytics/recipes/_common.py` (`ROW_KEYS`, `row_key`) — the source of truth
  for which column is a table's month key; the UI's `_month_key` mirrors it (different input
  shape: `polars.DataFrame` vs. row-dict tuples, so a direct import wasn't used).
- `src/peanottsmor/analytics/recipes/change_point.py` / `anomaly.py` — `regime_<column>`,
  `anomaly_<column>`, `anomaly_score_<column>` naming.
- The `dataviz` skill's `references/palette.md` — the pre-validated dark palette this ticket
  reuses verbatim (surfaces, 8-slot categorical set, fixed status colors).
- `tests/test_w4_cli_ui_trace.py::test_ui_does_not_enable_html_for_fetched_content` — pins the
  app to exactly one `unsafe_allow_html=True` call site; the CSS block was extended in place,
  not duplicated.

## Implementation contract
1. `.streamlit/config.toml` — locked dark theme (`base="dark"`, palette-derived colors).
2. Extend the existing single CSS block in `src/peanottsmor/ui/app.py::main` with: a Google
   Fonts import (Space Grotesk for display/chrome, JetBrains Mono for numeric/code values), CSS
   custom properties for the palette roles, and a CSS-only repeating-gradient geometric pattern
   on the page background — no new `unsafe_allow_html` call site, no fetched/remote content.
3. Add `_month_key(frame)` and `_render_generic_chart(st, frame)` to `app.py`; replace the
   hardcoded chart tail of `_render_answer` with a call to `_render_generic_chart`.
4. `_render_generic_chart` special-cases the exact Q01/Q02 columns first (unchanged look), then
   for every other numeric column not itself a month key/regime/anomaly column: a layered Altair
   chart (line in a fixed categorical color, `regime_<column>` as an underlying `mark_rect` band,
   `anomaly_<column>` as triangle point-markers in the reserved critical status color,
   `anomaly_score_<column>` surfaced via tooltip rather than a second axis) plus a hover/tooltip
   layer via `alt.selection_point`.

## Deliverables
- `.streamlit/config.toml`
- `src/peanottsmor/ui/app.py` (CSS block extension, `_month_key`, `_render_generic_chart`,
  `_render_answer`'s chart tail replaced)
- `docs/deployment_decisions.md` T12-D001–D004
- This ticket

## Acceptance criteria
- Any numeric column of the active table charts against its month key, whichever name it uses.
- A table with a `regime_<column>` shows a visible band/shading change at the regime boundary.
- A table with an `anomaly_<column>` shows a visible marker at each flagged month.
- A `status is INCONCLUSIVE` result still renders its table (already true before this ticket;
  verified unchanged — the table render in `_render_answer` was never gated on `status is OK`).
- Q01 and Q02's charts are visually unchanged from before this ticket (same titles, captions,
  `st.line_chart` call).
- `pytest tests/test_ui_state.py tests/test_w4_cli_ui_trace.py -q` passes unmodified.
- The categorical palette passes the `dataviz` skill's validator against the app's exact dark
  surface: `node <dataviz skill dir>/scripts/validate_palette.js
  "#3987e5,#d95926,#199e70,#c98500,#d55181,#008300,#9085e9,#e66767" --mode dark --surface
  "#1a1a19"` — confirmed PASS on all five checks 2026-09-18.

## Scientific validation
Not applicable — presentation-layer ticket, no analytical claims produced or changed.

## Risks and edge cases
- No MIA_API_KEY was available in this session to exercise the full live Q&A flow in a browser;
  the theme was verified visually (title/font/background pattern render correctly on the
  settings-error screen) and the chart logic was verified with synthetic `polars.DataFrame`
  inputs covering both the Q01/Q02 path and a generic `period`-keyed table with regime/anomaly
  columns (both produced the expected Streamlit/Altair calls with no errors). A live
  browser check with real data is recommended once the deployed Streamlit Cloud app (T13) is
  reachable.
- If a future analytics tool names its regime/anomaly columns with a different prefix than
  `regime_`/`anomaly_`/`anomaly_score_`, it won't be picked up by the shading/marker logic —
  same class of risk the month-key handling already had before this ticket, mitigated the same
  way (a small, named prefix list next to the code that produces the columns).

## Review instructions
Run the app locally (`streamlit run src/peanottsmor/ui/app.py` with a real `MIA_API_KEY`), ask
Q01, confirm the chart looks the same as before this ticket; ask a `change_point` or `anomaly`
question, confirm the regime/anomaly markers are visible on the chart, not only in the data
grid.

## Traceability
`docs/deployment_decisions.md` T12-D001–D004; `Temporary Work Split Folder/CAN.md` task T12;
`Temporary Work Split Folder/STATUS_AND_WORK_SPLIT.md` T12 row (owner UI-deploy).

## Blockers / open questions
None. The evidence/trace panel redesign (T12-D004) is intentionally a separate, not-yet-started
follow-up, not a blocker on this ticket's own acceptance criteria.
