# Deployment Design Decisions (T13)

```text
status: locked
locked_at: 2026-09-17
owner: Can Yüzbey (P4 Ship and show)
scope: TICKET-T13-deployment only; not part of the Day 2 scientific design register
```

Grill-me interview conducted 2026-09-17 for `Temporary Work Split Folder/CAN.md` task T13
("There is no deployment of any kind"). Recorded here rather than in
`docs/analysis/DAY2_DESIGN_DECISIONS.md` because it is an operational/deployment decision, not a
Day 2 scientific-analysis decision — the `housing-causal-analysis` skill's decision register is
scoped to the latter.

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
- **Supersedes / superseded by:** supersedes T13-D003
