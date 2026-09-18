# CAN — Payload P4: Ship and show

Before doing anything: read every file in this folder, especially `STATUS_AND_WORK_SPLIT.md`, then compare it with the current state of the repository and with what you have already done. Something listed here may already be solved, partly solved, or solved differently; say which before you start, and update this file as items close.

Owner profile: UI-deploy + docs-demo. Effort budget: about 10 points (Easy 1, Medium 3). Work in the order given. Feature work stops 18 Sept 18:00; freeze 19 Sept; submission 20 Sept 20:00.

## Problems to solve

### 1. There is no deployment of any kind (task T13, Medium) — start today, it has the longest external wait
- Problem: the app runs only as `streamlit run` on a laptop. The repository has no container definition, no server configuration, no secrets handling beyond `.env.example`, no public URL, and nobody has checked that a server can reach the MIA endpoint, BDDK and EVDS over HTTPS. The slides expect a live deployed solution; the spoken Q&A relaxed it to "KKB can install and run it", which still needs a reproducible way to run it somewhere other than one laptop.
- Solved when: the app is reachable at a public URL, secrets come from the environment and not from the repository, outbound HTTPS to the MIA endpoint and to the two data sources is confirmed from that server, a cold start from the repository to a running page is documented in a few commands, and the URL has been sent to the team.
- Where it lives: new container and server configuration files, `.streamlit/`, README.
- Hands off to: EMIR verifies the new questions on this URL; item 4 rehearses on it.

### 2. The UI cannot draw the analytics results (task T12, Medium)
- Problem: the answer page charts only two hardcoded columns, housing credit and the loan rate, keyed by `month_start`. Tables from the Lakehouse tool are keyed by `period` and any other numeric column, including the regime, anomaly flag and anomaly score columns the analytics tools add, appears only inside the data grid. On stage a break or an outlier has to be visible as a picture.
- Solved when: any numeric column of the active table can be charted against its month key whichever name it has, regime changes and flagged months are visible on the chart, the `inconclusive` case keeps showing the table, and the existing Q01 and Q02 screens look the same as before.
- Where it lives: `src/peanottsmor/ui/app.py`.

### 3. A clean install has not been proven since the dependencies changed (task T14, Easy)
- Problem: `ruptures`, `statsmodels` and `scipy` moved into core dependencies, the `web` extra was added, and statsmodels 0.15 removed an argument that broke 38 tests once already. Nobody has installed from a fresh clone on a fresh environment with `[ui,orchestration,web]` and run the full suite since.
- Solved when: a fresh clone on a machine that has never had the project installs with one command from the README, the full suite passes with the counts written into the status documents, and the narrow evaluation runs.
- Where it lives: README, `pyproject.toml`.

### 4. There is no demo script and the demo has never been rehearsed (task T15, Medium)
- Problem: the demo is seven turns across four tools with a live model; each turn has an exact expected sentence, a table version and an evidence file to point at, and two of the turns (Q03 and Q09) do not exist yet. Without a written script and two rehearsals on the deployed URL, the live demo is the single largest risk in the plan.
- Solved when: `docs/DEMO_SCRIPT.md` lists every turn with the exact question text, the expected answer sentence, the artifact version and the screen element to point at, plus a fallback for each turn if the model or the network fails; the script has been run twice on the deployed URL, once on 18 Sept and once on 19 Sept, and every deviation found was either fixed or written into the script as the fallback.
- Depends on: item 1; KADIR's recipes for the Q03 and Q09 turns; EMRE's answer on venue internet.
- **Status as of 2026-09-17:** T17 is still formally open in `docs/YOL_HARITASI.md`. Working assumption in `Reports/2026-09-17_w4-live-activation.md` is outbound HTTPS at the venue, with recorded `W4_*` runs as fallback. That is not a mentor answer.

## Not yours
- Weekly support for Q11 and Q12 is cut.
- Multi-step plans in the orchestrator are cut; the demo uses two- and three-turn conversations instead.

## Deadlines
- 16 Sept: item 1 started, hosting slot requested.
- 17 Sept: item 1 reachable; item 2 merged.
- 18 Sept: item 3 passed; first rehearsal done.
- 19 Sept: second rehearsal on the frozen commit; script final.
- 20 Sept morning: URL and outbound access re-checked before submission.
