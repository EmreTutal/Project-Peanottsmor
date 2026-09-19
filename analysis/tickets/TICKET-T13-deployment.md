# TICKET-T13: Deploy the app to a public URL

## Status
**Superseded 2026-09-18 — no longer required.** The team decided a public deployed URL is not
needed for the demo; local `streamlit run` (or `peanottsmor.cli ask`) with real `.env` keys now
counts as a valid rehearsal, and `docs/DEMO_SCRIPT.md`'s two required rehearsal passes were both
done this way. The Blockers section below (GitHub Admin access) is now moot — left in place as a
historical record, not something to chase further. See `docs/deployment_decisions.md` T13-D005.

**2026-09-19 (Can):** every `Dockerfile`/`Render Starter fallback` mention below (Inputs and
dependencies, Implementation contract step 5, Risks and edge cases) describes a fallback plan that
T13-D005 also makes moot, since it isn't just Streamlit Community Cloud that's unneeded — no
deployment at all is required anymore. `Dockerfile` and `.dockerignore` were removed from the repo
root for this reason. Left the rest of this ticket's body untouched as the historical record it
already says it is.

## Context
`Temporary Work Split Folder/CAN.md` item 1 (task T13, payload P4): "the app runs only as
`streamlit run` on a laptop... nobody has checked that a server can reach the MIA endpoint, BDDK
and EVDS over HTTPS." This is P4's first task because it has the longest external wait, and T12,
T14, and T15 all depend on it being reachable.

## Objective
The app is reachable at a public HTTPS URL, with secrets supplied from the hosting platform's
environment (never the repository), and outbound access to MIA, EVDS, and BDDK confirmed from
that server.

## Non-goals
- Generic operator continuation, multi-step plans, weekly Q11/Q12 support — explicitly cut per
  `STATUS_AND_WORK_SPLIT.md` §5.
- A custom domain, load balancing, or autoscaling — out of scope for a hackathon demo.
- Chasing a Kloudeks hosting slot further (closed by T13-D001).

## Approved design decisions
See `docs/deployment_decisions.md`:
- T13-D001 — independent VM/PaaS, not Kloudeks.
- T13-D002 — managed PaaS, not a raw VM.
- T13-D003 — Hugging Face Spaces (superseded: HF removed free Docker/Gradio Spaces on 2026-07-08,
  confirmed live in the account-creation UI on 2026-09-17).
- T13-D004 — Streamlit Community Cloud free tier, trial in progress; Render Starter ($7/mo) is
  the named fallback on the first blocker, not a return to platform-hunting.

## Inputs and dependencies
- `pyproject.toml` — `[web,orchestration,ui]` extras define what the deployed app needs.
- `.env.example` — the exact secret/config names (`EVDS_API_KEY`, `MIA_API_KEY`, `MIA_BASE_URL`,
  `MIA_MODEL`, `MIA_SELECTION_MODE`, plus Emre's new `WEB_SEARCH_BACKEND`/`WEB_URL_ENABLED`/etc.
  from `b9a388d`).
- `src/peanottsmor/ui/app.py` — the Streamlit entry point.
- `src/peanottsmor/web/isolation.py` — spawns a `python -m peanottsmor.web.worker` subprocess;
  any hosting path must keep this importable (same package, not a separate process boundary).
- `Dockerfile`, `.dockerignore` — written for the Render/HF Docker path; kept as the Render
  Starter fallback path even while trying Streamlit Community Cloud, which does not use them.

## Implementation contract
1. Add a `requirements.txt` at the repo root so Streamlit Community Cloud's dependency-file
   lookup (which prioritizes `requirements.txt` over `pyproject.toml`, and only parses the latter
   as Poetry) does not need to understand this project's setuptools-based `pyproject.toml`.
2. Connect the GitHub repo to Streamlit Community Cloud, deploy, and configure `MIA_API_KEY`/
   `EVDS_API_KEY` via its Secrets UI.
3. Confirm empirically whether configured secrets reach `os.environ` (this project's
   `Settings.from_env()` reads `os.getenv`, not `st.secrets`). If they do not, add a small
   startup shim that copies known keys from `st.secrets` into `os.environ` before `Settings` is
   constructed — do not change `Settings` itself to read `st.secrets` directly, to keep it
   portable across hosting platforms.
4. Run the outbound-HTTPS smoke test (curl or a tiny script) confirming the deployed app can
   reach `MIA_BASE_URL`, the EVDS base URL, and the BDDK endpoint. Record the result in
   `docs/analysis/` in the format of `W3_Q09_ACTIVATION.md`.
5. If steps 1-4 hit a blocker that is not resolved quickly, stop and switch to the Render Starter
   fallback (`Dockerfile` already written) rather than searching for another free platform.
6. Document the cold-start sequence in the project `README.md` in a few copy-pasteable steps.
7. Send the resulting URL to the team.

## Deliverables
- `requirements.txt`
- `docs/analysis/T13_DEPLOYMENT_SMOKE.md` (outbound-access record, `W3_Q09_ACTIVATION.md` format)
- Updated project `README.md` deploy section
- A live public URL, sent to the team

## Acceptance criteria
- The public URL loads the Streamlit UI without any manual step beyond the documented commands.
- `git grep` for the real `MIA_API_KEY`/`EVDS_API_KEY` values returns nothing in the repo history
  touched by this ticket.
- The smoke-test record shows a successful outbound call to each of MIA, EVDS, and BDDK from the
  deployed app, not from a local machine.
- Q01 and Q02 answer correctly against the deployed URL (same as the existing local behavior).
- The existing test suite is unaffected (no application code changed by this ticket beyond the
  optional `st.secrets` bridge in step 3, which is additive and does not alter `Settings`).

## Scientific validation
Not applicable — operational ticket, no analytical claims produced.

## Risks and edge cases
- Streamlit Community Cloud's free tier sleeps after 12 hours with no visitors; T13-D004 accepts
  this risk given active use through 20 Sept, with Render Starter as the named fallback.
- If outbound egress from the chosen platform to any of the three required hosts is blocked,
  this ticket does not silently retry through a proxy or relax a security control — it reopens
  T13-D004 toward the Render fallback.
- Two platform false starts already happened (Hugging Face's mid-session paywall, and earlier
  Kloudeks/Fly.io/Railway dead ends) — do not spend further time evaluating new free platforms
  beyond the Render Starter fallback once one is reached.

## Review instructions
From a machine with no prior setup: follow the README's deploy section verbatim, load the
resulting URL, and confirm Q01 answers correctly and the T13 smoke-test record exists and is
dated after the deploy.

## Traceability
`docs/deployment_decisions.md` T13-D001–D004; `Temporary Work Split Folder/CAN.md` task T13;
`Temporary Work Split Folder/STATUS_AND_WORK_SPLIT.md` T13 row (owner UI-deploy, risk High).

## Blockers / open questions

**Blocked on Emre, 2026-09-18.** Streamlit Community Cloud's "Deploy an app" screen refused
`EmreTutal/Project-Peanottsmor` with `You do not have admin permissions on GitHub for this
repository.` Diagnosed step by step:

1. Streamlit's OAuth grant already had `Full control of private repositories` — ruled out as an
   OAuth-scope problem.
2. Can confirmed `github.com/EmreTutal/Project-Peanottsmor` loads and is readable while logged
   in as `canyuzbey` — ruled out as a missing-collaborator problem.
3. The "Paste GitHub URL" retry surfaced the real error: Streamlit requires **Admin** role on the
   GitHub repo (needed to install its auto-redeploy webhook), not just write/collaborator access.

**Requested of Emre, 2026-09-18:** promote `canyuzbey` to Admin under
`Settings -> Collaborators and teams` on the GitHub repo, or deploy the app himself since repo
owners already have admin rights. Resume this ticket once either happens.
