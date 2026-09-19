# TICKET-T23: Lakehouse/recipe flexibility for a mentor-supplied new data source

> **Korunan karar kaydı.** Uygulamanın güncel davranışı `docs/ARCHITECTURE.md` içindedir;
> bu ticket bilinmeyen mentor kaynağı için alternatifleri ve kabul ölçütlerini korur.

## Status
Implemented and live-UI verified — C+ bounded generic onboarding, 2026-09-19

## Context
Live mentor feedback in the 2026-09-18 review meeting (relayed by Can, ~16:50): the submission
must show the Lakehouse/processing path is flexible enough that, during the demo, mentors can ask
the team to pull data from a **different source** and have the app use it "the same way" as the
existing BDDK/EVDS series. The exact new source is not yet known — mentors said it will be
clarified later. Can's initial scoping instruction focused on the **processing** side. The selected
C+ design added only one bounded public-HTTPS fetch/onboarding boundary; general ingestion and
source discovery remain deferred.

This is a genuinely new delivery requirement, not something in `STATUS_AND_WORK_SPLIT.md`'s
original 22-task list, discovered after today's planned feature-freeze (18:00). It sits at the
exact spot the team already made a call on once: `EMIR.md`'s "Not yours" line says *"Generic
operator continuation and multi-step plans in the LangGraph adapter are cut before the freeze; do
not start them"* — Option (a) below is precisely that cut work. This ticket exists to put that
tension in front of the people who own it rather than silently reopening or silently ignoring it.

## Objective
Let a mentor-supplied monthly series become a verified active table without writing a
question-specific recipe, then use the existing generic analytics and chart path on it.

## Non-goals
- Autonomous multi-step planning or arbitrary operator composition (T02/T04 remain cut).
- Guessing a source's unit, monthly period column, value column, or stock/flow/rate/index/ratio
  meaning.
- Persistently adding an unknown source to the reviewed static catalog during a live request.

## Investigation so far (facts, not the decision)
Checked `build_registry()` directly against `main@a0280a7`: all 18 registered scripts are fixed,
per-question recipes (`analyze_housing_credit_rate`, `analyze_nonperforming_loan_ratio`, etc.) —
there is no generic "build a table from any catalog-registered series" tool exposed to MIA today.

What already **is** generic, and would need no change for a new source once its series are
registered in the catalog:
- `change_point`, `anomaly`, `lagged_association` (`src/peanottsmor/analytics/recipes/`) all take
  an arbitrary `column` parameter and work on any column of the active table.
- The UI's generic chart (T12, `ui/app.py::_render_generic_chart`) charts any numeric column
  against whichever month key it carries — not tied to specific series names.
- The Lakehouse table builder (`lakehouse/`) already builds tables from any registered series id
  the catalog resolves, per `V02`/`V06`/`V07` in `docs/YOL_HARITASI.md`.

What is **not** generic: getting from "a new source's series are in the catalog" to "a user can
ask a natural-language question about them and get an answer" currently requires a hand-written
recipe per question (the same pattern all 21 existing questions use) — there is no path for MIA to
assemble an answer from raw catalog series without one.

## Decision — C+

Kadir selected the bounded middle path after the demo date moved and correctness became more
important. C+ consists of two single-step recipes, not a reopened general planner:

- `build_registered_series_table@1.0.0` resolves up to five human series phrases
  deterministically against the reviewed catalog and calls the existing Lakehouse builder.
- `onboard_external_monthly_series@1.0.0` fetches one public HTTPS document and admits one monthly
  series only after the period label, value label, unit, measure type and confirmation are explicit.

Both publish an ordinary active table. A later turn may run `change_point`, `anomaly` or
`lagged_association`, and the UI's existing generic chart needs no special case. The runtime carries
the external source hash and confirmed semantics through continuation artifact versions.

## Alternatives considered

The original decision question was what "aynı şekilde kullanabilmeli" requires:

- **Option (a) — full generic capability.** MIA can answer a question about a brand-new,
  never-before-seen catalog series with **no new recipe code**, by composing existing generic
  operators/tools at request time. This is exactly the work `STATUS_AND_WORK_SPLIT.md` §5 and
  `EMIR.md`'s "Not yours" line already cut as T02 (generic operator continuation) and T04 (generic
  multi-step plans) — "high risk on the adapter two days before freeze." Reopening it now, after
  today's freeze time, repeats that risk under worse time pressure.
- **Option (b) — fast-onboarding, still per-question.** Once the new source's series are
  registered in the catalog (a CSV-registry addition, the same shape as any existing series), a
  **single new hand-written recipe** answers whatever specific question mentors ask about it —
  same pattern as Q01–Q21, reusing the already-generic analytics tools and UI chart for anything
  beyond the recipe's own published columns. Bounded, reviewable, matches how every other question
  in this codebase already works.

**Claude's recommendation: (b).** It does not contradict a decision the team already made this
week under the same time pressure, it is independently testable per question the way every
existing recipe is, and most of what "the same way" implies (generic charting, generic
change-point/anomaly/causality on any column) is already true today without further work. (a)
would be the architecturally more complete answer but was already judged too risky this close to
a deadline once; nothing about tonight's time budget makes that judgment less true.

Option (c), now C+, was chosen: one generic table-building boundary plus controlled external
onboarding, while leaving T02/T04 closed.

**EMIR's recorded choice (18 Sept, evening): option (b).** Reasons: it does not reopen the T02/T04 cut; every existing question already works this way; the generic tools and the generic chart already accept any column. One runtime change makes (b) cheaper and is started under EMIR.md item 8: `column_semantics.resolve` will answer for derived columns whose lineage is known, so a new source's ratio or delta columns are accepted by all three analytics tools without a per-column override. Waiting for KADIR's entry to close the decision.

## Inputs and dependencies
- Which source, in what shape (file format, series count, frequency) — **not yet known**, mentors
  to clarify.
- `data/catalog/series_registry_full_v1.csv` / `data/handoff/day1/series_registry.csv` — where a
  new series would be registered (Kadir's existing pattern).
- `src/peanottsmor/analytics/column_semantics.py`, `src/peanottsmor/lakehouse/` — where a new
  series becomes usable by the generic tools once registered.

## Implementation contract
- Public HTTPS only; existing SafeFetcher URL, redirect, size and MIME policy applies.
- One monthly series per onboarding call. Duplicate months and ambiguous table matches are refused.
- External semantics are executable only after the user answers the confirmation question. The
  `confirmed` field is hidden from the model schema and any model-supplied value is discarded;
  orchestration alone sets it from that answer. Status must then be `ready`, source hash must be
  SHA-256, coverage must enclose the table and all required labels/units must be present.
- Monthly dates may be ISO-like (`2024-01`, `2024/01`, including full dates), Turkish month names
  such as `Ocak 2024`, or two explicitly named columns via `period_label="Yıl|Ay"`.
- `application/csv` is normalized to the standard `text/csv` path after MIME compatibility
  checking, preserving bounded column-aware CSV parsing for common public endpoints.
- Artifact loading verifies both table and evidence hashes. Continuation recipes inherit the
  external dataset hash and runtime series metadata rather than substituting the Day-1 hash.
- Every result passes a dedicated replay/binding verifier plus the common evidence and series
  binding verifiers.

## Deliverables
- Two registered recipes and plan templates.
- Independent `flexible_series.*` verifiers.
- Runtime column semantics and source-lineage propagation across continuation artifacts.
- Registry export and end-to-end tests, including confirmed external CSV → artifact →
  `change_point` → `anomaly` through the real orchestrator.
- Live UI proof: public FRED UNRATE CSV, user confirmation card, 69-row active table, 3/3
  verification and generic chart.
- Final offline suite on the merged tree: **1365 passed, 6 skipped, 362 subtests passed**.

## Acceptance criteria
- A catalog phrase resolves to exactly one usable reviewed series or refuses; published values
  replay exactly from Lakehouse.
- An external monthly CSV/Excel/HTML/PDF/text/image with explicit labels and semantics publishes a
  verified active table; absent confirmation, duplicate months, ambiguous matches and incomplete
  evidence refuse.
- `change_point`, `anomaly` and `lagged_association` can select transforms from the carried external
  semantics and retain its source hash/evidence in later versions.
- Existing question-specific recipes remain selectable and the full offline suite stays green.

## Scientific validation
The ticket itself produces no causal claim. Its operational chain was verified with a planted
level shift: `change_point` found `2023-07` exactly and `anomaly` returned an honest
`inconclusive`. A real FRED UI run separately proved the fetch/confirmation/table/chart path.

## Known verification boundary
The result verifier replays internal consistency against the stored source hash, extracted
observations, confirmed semantics and artifact lineage. It does **not** re-fetch and independently
re-parse the upstream source document during result verification. Source authenticity outside the
captured HTTPS/hash evidence therefore remains a reviewed-input responsibility.

## Risks and edge cases
- The generic path is now ready without a new recipe, but the exact mentor document can still be
  malformed, ambiguous, inaccessible or outside the accepted formats. Rehearse its real URL and
  labels as soon as supplied; refusal is the correct outcome when structure or semantics are not
  explicit.
- C+ does not expand `EMIR.md`'s "Not yours" cut: autonomous operator composition and multi-step
  planning remain outside T23.

## Review instructions
Review the implementation against the C+ contract above, especially the user-owned confirmation
gate, source-lineage propagation, refusal cases and the explicit verifier boundary.

## Traceability
Relayed by Can from a live mentor meeting, 2026-09-18 ~16:50. Tension with `EMIR.md`'s cut-list
line and `STATUS_AND_WORK_SPLIT.md` §5 (T02/T04). C+ was selected to keep both cuts intact and
is recorded as completed in the main task table.

## Blockers / open questions (restated for the Ready-status gate)
None for the C+ capability. A source-specific rehearsal still requires the mentors' actual URL and
labels; that is fixture preparation, not a code blocker.
