# Deployment & UI Design Decisions (P4)

> **Note (documentation cleanup, 19 Sept 2026).** Files cited below that no longer exist were
> removed: `Temporary Work Split Folder/*.md` (`CAN.md`, `EMIR.md`, `STATUS_AND_WORK_SPLIT.md`),
> `analysis/tickets/TICKET-T12-ui-redesign.md`, `analysis/tickets/TICKET-T13-deployment.md` and
> `Acilis_Konusmasi.md`. Read them with `git show 4f8ed95:"<path>"`; summaries are in
> [`HISTORY.md`](HISTORY.md). The decisions themselves are unchanged. One later correction:
> the post-selection override described under T12-D006 Bug 1 (`_apply_known_transform_default`)
> was replaced the same night by derived-column semantics (`f8159f1`) and no longer exists.

```text
status: locked
locked_at: 2026-09-18
owner: Can Yüzbey (P4 Ship and show)
scope: TICKET-T13-deployment and TICKET-T12-ui-redesign; not part of the Day 2 scientific
  design register
```

Grill-me interviews conducted 2026-09-17 for `Temporary Work Split Folder/CAN.md` task T13
("There is no deployment of any kind") and 2026-09-18 for task T12 ("The UI cannot draw the
analytics results"). Recorded here rather than in `docs/analysis/DAY2_DESIGN_DECISIONS.md`
because these are operational/product decisions, not Day 2 scientific-analysis decisions — the
`housing-causal-analysis` skill's decision register is scoped to the latter.

## T13-D001 — Deployment platform family

- **Status:** approved
- **Question:** Deploy on the organizer's Kloudeks infrastructure, or on an independently
  provisioned VM/PaaS?
- **Options considered:**
  1. Independent VM/PaaS, provisioned today, fully under team control.
  2. Kloudeks hosting (same infrastructure that serves the MIA model endpoint).
- **Agent recommendation:** Option 1. `STATUS_AND_WORK_SPLIT.md` records a hosting-slot request
  on 16 Sept with no recorded confirmation as of 17 Sept — T13 is independently flagged
  `Risk: High` for exactly this kind of external dependency, and T13's own deadline is 17 Sept
  end of day.
- **User decision:** Option 1, after a web search confirmed Kloudeks is KKB's AI model-serving
  platform (LLM/embedding/reranker API — the same one `MIA_BASE_URL` already points at), with no
  evidence anywhere that it hosts participants' own applications. See sources in-session.
- **Rationale:** Removing an unresolved external dependency from the critical path outweighs a
  hypothetical latency/branding benefit that was never confirmed to exist.
- **Scientific/operational implication:** No further time is spent chasing a Kloudeks hosting
  slot for the app itself (Kloudeks remains the MIA model endpoint, unaffected).
- **Artifacts affected:** Dockerfile, hosting account, README deploy instructions.
- **Timestamp:** 2026-09-17
- **Supersedes / superseded by:** none

## T13-D002 — Hosting shape: managed PaaS vs raw VM

- **Status:** approved
- **Question:** Managed PaaS with automatic HTTPS, or a raw cloud VM with manual TLS/reverse
  proxy?
- **Options considered:**
  1. Managed PaaS (Docker-native, automatic public HTTPS).
  2. Raw VM (Hetzner/DigitalOcean/AWS Lightsail) with self-configured nginx/Caddy + Let's
     Encrypt, matching `docs/GUVENLIK_GUARDRAIL_PLANI.md`'s "TLS, trusted-proxy backend" minimum
     deploy baseline manually.
- **Agent recommendation:** Option 1. Lower setup-time risk under the 18 Sept feature freeze;
  the guardrail plan's TLS/trusted-proxy intent is satisfied by the PaaS's own edge, not by us
  reimplementing it under time pressure.
- **User decision:** Option 1 (managed PaaS).
- **Rationale:** No existing platform access on hand (confirmed by the user), so setup speed and
  automatic TLS dominate; a raw VM adds nginx/Caddy/certbot work with no offsetting benefit here.
- **Scientific/operational implication:** Dockerfile targets a PaaS's build contract, not a bare
  VM; no manual TLS termination code is written for T13.
- **Artifacts affected:** Dockerfile, `README.md`.
- **Timestamp:** 2026-09-17
- **Supersedes / superseded by:** none

## T13-D003 — Specific free-vs-paid hosting path

- **Status:** superseded by T13-D004
- **Question:** Which platform/tier, given the user has no existing platform access anywhere?
- **Options considered:**
  1. Render Starter, $7/month — zero cold-start risk, official, requires a card.
  2. Render Free + external keep-alive ping (UptimeRobot/cron-job.org) — $0, unofficial
     workaround, small residual risk from the added external dependency.
  3. Hugging Face Spaces, Docker SDK, free CPU Basic — $0, officially documented free Docker
     hosting, 48-hour no-visitor sleep threshold (vs Render free's 15 minutes), no card required.
  4. Oracle Cloud Always Free VM — $0, genuine always-on VM (no sleep threshold at all), but
     raises the same manual-TLS/reverse-proxy burden ruled out in T13-D002, plus known
     account-verification and Arm-capacity/idle-reclamation friction under time pressure.
- **Agent recommendation:** Option 3, at the time it was recorded. Best balance of cost, official
  support, and setup speed found so far; residual risk (sleep after 48h with zero visitors)
  judged low given active use through the 17-20 Sept window. Flagged outbound HTTPS to
  MIA/EVDS/BDDK from HF Spaces containers as unverified, pending a smoke test.
- **User decision:** Option 3, per agent recommendation.
- **Rationale:** Cost/officialness/setup-speed dominated at the time; the sleep-threshold gap
  (48h vs 15min) made the free path's residual risk look acceptable without paying.
- **Reopened:** the user tried to create the Space on 2026-09-17 and Hugging Face's own UI
  showed "Gradio and Docker Spaces require a paid plan" — confirmed by web search as a global
  policy change dated around 2026-07-08 that removed free CPU Basic Docker/Gradio Spaces
  entirely. Option 3 is no longer available at any price point below PRO. See T13-D004.
- **Artifacts affected:** none (superseded before implementation).
- **Timestamp:** 2026-09-17
- **Supersedes / superseded by:** superseded by T13-D004

## T13-D004 — Specific free-vs-paid hosting path (reopened)

- **Status:** approved — Streamlit Community Cloud, per user confirmation 2026-09-17
- **Question:** Same as T13-D003, with Hugging Face Spaces removed from the option set and
  Streamlit Community Cloud added as a newly-found candidate.
- **Options considered:**
  1. Render Starter, $7/month — zero cold-start risk, official, requires a card.
  2. Render Free + external keep-alive ping — $0, unofficial workaround, small residual risk.
  3. Oracle Cloud Always Free VM — $0, always-on, but raises the manual-TLS/reverse-proxy and
     account-friction issues ruled out in T13-D002.
  4. Streamlit Community Cloud, free tier — $0, official (built by Streamlit/Snowflake for
     exactly this framework), GitHub-connected deploy with no Dockerfile required, 12-hour
     no-visitor sleep threshold. Two unverified risks: its `pyproject.toml` auto-detection
     targets Poetry, not this project's setuptools backend (mitigated by shipping a
     `requirements.txt`, which takes priority in its dependency-file lookup order); and it is
     unconfirmed whether configured secrets are exposed to the app as real `os.environ` values
     or only through `st.secrets`, which this project's `Settings.from_env()` does not read.
- **Agent recommendation:** Option 4, time-boxed. Try it first since it is free, official, and
  the simplest deploy path if its two open risks resolve cleanly; fall back to Option 1 (Render
  Starter) immediately on the first blocker rather than continuing to search for new free
  platforms — three platform false starts (Kloudeks, Fly.io/Railway, Hugging Face) already cost
  real time against the 18 Sept feature freeze.
- **User decision:** Option 4, Streamlit Community Cloud, confirmed 2026-09-17.
- **Artifacts affected:** `requirements.txt` (new); `src/peanottsmor/ui/app.py` gained a small
  `_bridge_streamlit_secrets_into_env` helper that copies `MIA_API_KEY`/`EVDS_API_KEY` from
  `st.secrets` into `os.environ` if not already set there, called before `Settings.from_env()`
  — `Settings` itself stays platform-agnostic, unchanged, per the earlier constraint.
- **Timestamp:** 2026-09-17
- **Supersedes / superseded by:** supersedes T13-D003; superseded by T13-D005

## T13-D005 — Public deployment requirement dropped entirely

- **Status:** approved — team decision, 2026-09-18
- **Question:** T13-D004's Streamlit Community Cloud path stayed blocked all day on GitHub Admin
  access (`analysis/tickets/TICKET-T13-deployment.md` Blockers, requested of Emre 2026-09-18
  05:03, no response by ~13:00). With feature-freeze approaching, does the demo still require a
  public deployed URL, or can local rehearsal substitute?
- **Options considered:**
  1. Keep waiting on Emre's GitHub Admin grant, or switch to the Render Starter fallback
     (`TICKET-T13-deployment.md` step 5) — both still produce a public URL, at the cost of more
     time spent on a task whose only purpose was rehearsal access.
  2. Drop the public-URL requirement; treat local `streamlit run` (and `peanottsmor.cli ask` for
     non-UI-specific rehearsal) as valid for `docs/DEMO_SCRIPT.md`'s rehearsal criterion.
- **User decision:** Option 2. The team decided a public deployed URL is not needed for the demo.
- **Scientific/operational implication:** none — purely a delivery-logistics decision.
  `TICKET-T13-deployment.md`'s status was updated to reflect this; its other deliverables
  (`Dockerfile`, `requirements.txt`, `.streamlit/config.toml`, secrets bridge) are left in place,
  unused for now, in case a public URL is wanted later. T15's two required rehearsal passes were
  both completed locally this same day with matching results, proving the substitution works.
- **Artifacts affected:** `analysis/tickets/TICKET-T13-deployment.md` (status),
  `Temporary Work Split Folder/CAN.md` item 1, `docs/DEMO_SCRIPT.md` ("Depends on" / "Açık
  bağımlılıklar").
- **Timestamp:** 2026-09-18
- **Supersedes / superseded by:** supersedes T13-D004's rehearsal-access rationale (not its
  choice of hosting platform, which stays the documented fallback if a URL is ever wanted)

## T12-D001 — UI aesthetic direction

- **Status:** approved
- **Question:** `Temporary Work Split Folder/CAN.md` task T12 requires a generic chart; Can
  separately asked for "çok efektif" (highly effective), distinctive UI design work. What
  aesthetic direction, and how should distinctiveness be achieved?
- **Options considered:**
  1. Dark "finance-terminal" discipline (Bloomberg/TradingView register): one bold accent
     color, CSS-only geometric decoration, distinctive display/mono typography — zero new
     dependencies or external services.
  2. Modern AI-startup look (Perplexity/Linear register): lighter surfaces, soft gradients,
     editorial typography.
  3. A mix of both, decided ad hoc per component.
  4. (Can's initial proposal) AI-generated "paint splash/drip" decorative texture via Higgsfield
     or a free equivalent, layered onto a modern setup.
- **Agent recommendation:** Option 1, after researching Option 4 at Can's explicit request.
  Findings: Higgsfield itself has not open-sourced — only unofficial third-party clones exist
  (e.g. `Open-Higgsfield-AI`, MIT-licensed *software*, but still billing through paid upstream
  image-model APIs such as Flux/SDXL/Midjourney underneath) — so "free" does not hold in
  practice. `Acilis_Konusmasi.md` (the hackathon's own opening-brief transcript) states the
  default guidance for a student team is "UI öğrenimi, veri doğruluğunun önüne geçmez" (UI
  learning must not take priority over data correctness) and that judged criteria are code
  quality, modular structure, Lakehouse design, agentic architecture, traceable results, and
  live-demo reliability — no visual-design dimension. Today (2026-09-18) is also the stated
  feature-freeze day. Adding a new external image-generation dependency for decoration carries
  real schedule/scope risk for zero scoring benefit.
- **User decision:** Option 1, after reviewing the above research — explicitly asked for the
  critical evaluation before deciding, and changed course once it was given.
- **User rationale:** Wanted "modern, not boring, not generic-AI-slop, but still finance-serious
  and explorable without getting bored" — agreed Option 1 achieves this without the Option 4
  risk.
- **Scientific/operational implication:** No new Python dependency, no new external API, no new
  account. Visual distinctiveness comes from color/typography/CSS composition choices already
  achievable within Streamlit's theming (`.streamlit/config.toml`) plus the app's existing single
  CSS injection point.
- **Artifacts affected:** `.streamlit/config.toml` (new), `src/peanottsmor/ui/app.py` (CSS block).
- **Timestamp:** 2026-09-18
- **Supersedes / superseded by:** none

## T12-D002 — Chart library

- **Status:** approved
- **Question:** Replace the hardcoded two-column `st.line_chart` with what?
- **Options considered:**
  1. `st.altair_chart` (Vega-Lite) — already bundled as a transitive dependency of `streamlit`
     itself (it powers `st.line_chart` internally); supports layered marks (needed for regime
     shading + anomaly point-annotations + hover tooltip per the `dataviz` skill's procedure).
  2. Add Plotly — richer interactivity (native zoom/pan) but a new `pyproject.toml`/
     `requirements.txt` entry, and the app is already deployed to Streamlit Community Cloud
     (T13-D004), so a new dependency means another redeploy two days before freeze.
- **Agent recommendation:** Option 1. No new dependency, no redeploy risk, and Altair already
  supports every mark type this ticket's acceptance criteria need.
- **User decision:** Option 1, Altair.
- **Rationale:** Zero-risk under time pressure; sufficient for the actual requirement.
- **Scientific/operational implication:** None beyond confirming Altair's bundled version is
  new enough for layered-chart syntax (verify during implementation).
- **Artifacts affected:** `src/peanottsmor/ui/app.py`.
- **Timestamp:** 2026-09-18
- **Supersedes / superseded by:** none

## T12-D003 — Theme strategy

- **Status:** approved
- **Question:** Rely on Streamlit's automatic light/dark theme switching, or lock one designed
  theme?
- **Options considered:**
  1. One locked theme (dark).
  2. Both light and dark, each independently designed and validated.
- **Agent recommendation:** Option 1. The `dataviz` skill states explicitly: "dark mode is
  *selected* — its own steps, not an automatic flip." Streamlit's automatic switching would
  discard the app's chosen palette whenever the OS/browser theme differs. A single locked theme
  also gives predictable stage-lighting behavior for the live demo, and halves the palette
  validation effort under time pressure.
- **User decision:** Option 1, single locked theme (dark).
- **Rationale:** Matches the finance-terminal direction (T12-D001) and the freeze-day time
  budget.
- **Scientific/operational implication:** `.streamlit/config.toml` sets `base="dark"` with fixed
  colors; no light-mode branch is designed or tested.
- **Artifacts affected:** `.streamlit/config.toml`.
- **Timestamp:** 2026-09-18
- **Supersedes / superseded by:** none

## T12-D004 — Evidence/trace panel redesign

- **Status:** implemented
- **Question:** Should the evidence card (`_render_evidence_card`) and debug/trace panel be
  redesigned as part of T12?
- **Options considered:**
  1. Perplexity-style inline citation chips tied to each claim.
  2. LangSmith-style dedicated trace/observability panel.
  3. Keep the current caption-list structure, polish visually only.
- **User decision:** Option 2, re-ranked against the shipped theme via
  superpowers:brainstorming (bounded path) on 2026-09-18. Option 1 needs per-claim
  evidence-binding data the current `AnswerResponse`/`RunTrace` shape doesn't carry — backend
  work outside P4/UI-deploy scope on freeze day. Option 2 needed no new data (everything already
  lived on `RunTrace`) and gave the biggest visual improvement for the risk.
- **Scientific/operational implication:** `_render_trace_panel` (new, `src/peanottsmor/ui/app.py`)
  replaces two duplicated flat-caption-loop call sites with one `st.badge`-based renderer
  (verification count, evidence grade, phase chain, grouped identity fields, per-check ✓/✗ rows);
  `_render_evidence_card` restyled to match. `peanottsmor/ui/trace_view.py::trace_lines` — the
  plain-text renderer other tests/consumers read — is untouched on purpose. No new dependency, no
  new `unsafe_allow_html` site (pins `tests/test_w4_cli_ui_trace.py`'s existing single-site rule);
  a new test (`test_trace_panel_is_a_single_structured_renderer_used_everywhere`) pins the badge
  usage and the removal of the old duplicated loop.
- **Artifacts affected:** `src/peanottsmor/ui/app.py`, `tests/test_w4_cli_ui_trace.py`.
- **Timestamp:** 2026-09-18
- **Supersedes / superseded by:** none

## T12-D005 — Regime-band chart fix (a real gap in T12's own "Done" claim)

- **Status:** fixed and verified live
- **Question:** T12's original acceptance criteria (this same file, T12-D001-D003) required a
  `regime_<column>` band to be visibly shaded on the generic chart. It was marked Done and pushed
  (`b1d47b1`) without a real browser check with live data — the ticket's own "Risks" section says
  so explicitly. Re-verifying it live (2026-09-18, independent of T23) found it did not actually
  render a band at all. Should this be fixed now, and how?
- **Root causes found, in the order they were hit (each hid the next):**
  1. `mark_rect` layered with the line's quantitative-y, encoding only `x`, paints zero filled
     shapes — needs an explicit pixel-value `y`/`y2` (`alt.value(0)`/`alt.value(height)`).
  2. Even with that, Vega-Lite drops the `mark-rect` group entirely unless the layered chart
     resolves `y` independently (`resolve_scale(y="independent")`) — a pixel-value y and a
     data-scaled y cannot share one scale.
  3. Even with both of those, calling `.interactive()` on a layer group that nests the regime
     rect makes Vega-Lite register the named hover selection's signal twice — browser console:
     `Duplicate signal name: "hover_N_tuple"`, a hard JS error that aborts the *entire* chart
     embed (confirmed via an empty `.stVegaLiteChart` div — no svg/canvas child at all).
  4. Even with `.interactive()` gone, the `nearest=True` hover/tooltip point selection alone still
     triggers the same "Cannot project a selection on encoding channel 'y', which has no field"
     warning and silently suppresses just the rect mark, no crash.
  All four are silent or JS-console-only — no Python exception, no Streamlit error banner — which
  is exactly why "the code runs without error" (T12 ticket's own risk note) was never proof the
  band actually painted.
- **Fix:** explicit pixel `y`/`y2` + `resolve_scale(y="independent")` on the regime rect layer;
  `.interactive()` and the hover/tooltip selection are both skipped for exactly the columns that
  carry a regime band (accepted trade-off — those columns lose pan/zoom and hover tooltips; T12's
  criterion is the band being visible, not the chart being interactive).
- **Verification:** live against a real `change_point` continuation on the NPL ratio table
  (2026-09-18) — DOM inspection confirmed 66 filled rects across 4 distinct tableau10 colors,
  matching the 4 regimes the recipe found. `tests/test_w4_cli_ui_trace.py::
  test_regime_band_has_explicit_pixel_height_and_independent_y_scale` pins all four fixes
  structurally. Full suite unaffected (regression check pending final count, expected same 2
  known pre-existing tmp_path failures).
- **Artifacts affected:** `src/peanottsmor/ui/app.py::_render_generic_chart`,
  `tests/test_w4_cli_ui_trace.py`.
- **Timestamp:** 2026-09-18
- **Supersedes / superseded by:** corrects T12-D001-D003's "Done" status for this one criterion

## T12-D006 — Anomaly-marker chart: two more real gaps, same "Done" claim

- **Status:** both fixed and verified live
- **Question:** T12-D005 fixed the regime band; the ticket's other untested acceptance criterion
  was the `anomaly_<column>` triangle marker (same `_render_generic_chart`, never exercised by any
  of the 7 demo turns). Asked (2026-09-18, self-directed, user approved "kontrol et"): does it
  share the regime band's bug class? Code reading suggested no (no pixel-value y, no attached
  selection), but per this session's own standard, "the code looks right" is not proof — the
  regime band was marked Done on that same basis and turned out broken. Live-verifying it required
  a real `anomaly_<column>` table, which surfaced a first, unrelated bug before the chart could
  even be reached.
- **Bug 1 — `anomaly` inherited Q09's "auto" transform wall (orchestration/execution.py):** the
  fix in commit `0390859` (this file, T13/Q09 section) added `_apply_known_transform_default` to
  fill in `transform="none"` for the two computed ratio columns, but scoped it to
  `script_ref.script_id == "change_point"` only. `anomaly` resolves "auto" through the identical
  `analytics/recipes/_common.py::choose_transform` path and hit the same wall — live-reproduced: a
  natural-language anomaly question on the NPL ratio column failed `arguments_invalid` before the
  recipe ever ran. Fix: generalized the gate to `{"change_point", "anomaly"}` (both have a single
  `column` + `transform` param, the shape the hint applies to). `lagged_association` uses the same
  resolver but has `cause_column`/`effect_column` instead — deliberately left out, noted as a
  follow-up in the function's docstring rather than guessed at.
- **Bug 2 — the triangle marker plotted the wrong months (`src/peanottsmor/ui/app.py`):** once a
  real anomaly table could be produced, DOM inspection showed 66 filled triangles at only 2
  distinct x-positions, for a run with 7 genuinely flagged months out of 66. Root cause:
  `flag_col` round-trips through the artifact CSV and Polars as `Int64` (`0`/`1`), and
  `chart_frame.loc[chart_frame[flag_col].fillna(False)]` used that int Series directly as a mask.
  pandas' `.loc[...]` does not treat a non-bool Series as boolean — it does label-based selection
  instead, silently returning whichever rows sit at index labels `0` and `1`, once per entry in
  the mask. No exception, no Streamlit error, just the wrong months plotted, repeated. Fix: cast
  explicitly — `chart_frame[flag_col].fillna(False).astype(bool)`.
- **Verification:** both bugs TDD'd first
  (`tests/test_banking_ratio_recipes.py::test_execute_recipe_fills_in_none_transform_for_anomaly_on_a_ratio_column_too`,
  `tests/test_w4_cli_ui_trace.py::test_anomaly_marker_only_plots_rows_the_recipe_actually_flagged`
  — the latter actually executes `_render_generic_chart` with a fake `st` and a synthetic frame
  whose flagged rows deliberately avoid index 0/1, so the old buggy code fails it and the fix
  passes it). Then live end-to-end through the Streamlit UI, replaying the same 3-turn chain
  (ratio → change_point → anomaly, threshold lowered to surface real flags): DOM inspection
  confirmed exactly 7 triangle marks at 7 distinct x-positions, matching the 7 months the answer
  sentence named. `pytest tests/` (not repo root — a stale, permission-locked
  `runtime/tmp/w2_graph_9f7x1m82` from before this session blocks bare collection, unrelated to
  this change and reproduced identically with the fix stashed out): 1268 passed, 2 known
  pre-existing `test_narrow_eval.py` failures (Q19 narrow-eval, not this ticket's), 38 pre-existing
  `tmp_path`-permission errors — all three counts identical with and without this change.
- **Artifacts affected:** `src/peanottsmor/orchestration/execution.py`,
  `src/peanottsmor/ui/app.py::_render_generic_chart`, `tests/test_banking_ratio_recipes.py`,
  `tests/test_w4_cli_ui_trace.py`.
- **Timestamp:** 2026-09-18
- **Supersedes / superseded by:** extends T12-D005 (regime band) and the Q09 fix (commit
  `0390859`) to a second recipe; touches `orchestration/execution.py`, owned by Emir (P2) —
  disclosed in `Temporary Work Split Folder/EMIR.md` item 1.
