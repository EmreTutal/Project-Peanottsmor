# Repository Guidelines

## Project Structure & Module Organization

This Python 3.11+ project uses a `src` layout. In `src/peanottsmor/`, `agent/` owns the plan-execute-observe loop; `tools/` is the model-facing, validated tool boundary; `catalog/` resolves natural-language series references against the reviewed catalog (matching, query expansion, embedding candidates); `lakehouse/` materializes catalog-backed series into safely queryable tables; `analytics/` contains deterministic operators; and `verification/` independently checks publishable results. `ingestion/`, `normalization/`, and `curation/` build the data layers; `web/` provides safe retrieval and document extraction; `evidence/` persists traceable artifacts; `contracts/` defines typed boundaries; `policy/`, `validation/`, and `llm/` hold small cross-cutting support (frequency policy, dataset validation, JSON-repair/circuit-breaker helpers around the model call); and `ui/app.py` is the Streamlit entry point. Configuration lives under `config/`; repeatable operational utilities are under `scripts/`.

Keep tests in the matching `tests/<area>/` directory and reviewed fixtures in `tests/fixtures/`. Treat `data/` and `runtime/` as generated state except for the explicitly allowlisted catalog, reference data, and handoff artifacts in `.gitignore`. Do not edit generated `__pycache__/`, `*.egg-info/`, local virtualenv, database, log, or runtime artifacts.

## Product Behavior

Follow `Goal.md` as the behavioral source of truth; `docs/Vision/Goal_Uygulama_Plani.md` supplies supporting implementation context. Qwen must not calculate an answer independently. For every data or analytical question, the agent first plans the necessary data, tools, and order; executes those tools; evaluates independently verified outputs; revises the plan when necessary; and only then answers. Preserve this plan-execute-observe-replan-answer lifecycle across planner, tool, verification, evidence, and UI changes.

Only non-analytical small talk (for example, greetings, thanks, identity, or capability questions) may bypass planning. When classification is uncertain, use the planned path; the bypass must never make a calculation or numerical claim. Keep public tools registered through `src/peanottsmor/tools/registry.py`, preserve typed contracts and tool budgets, and never expose an unverified or incomplete run as a successful answer.

## Documentation Rules

Do not create new Markdown reports, tickets, status snapshots, acceptance logs, or handoff notes unless the user explicitly asks for one. Runtime behavior and tests must depend on code or machine-readable files under `config/`, never on Markdown. Update an existing plan or contract only when a material design decision changes. Keep secrets in environment variables or local ignored files; never commit `.env`, credentials, downloaded raw data, local databases, logs, or regenerated runtime artifacts.

## Build, Test, and Development Commands

```bash
python -m pip install -e ".[dev,web,ui]"
cp .env.example .env
streamlit run src/peanottsmor/ui/app.py
python -m pytest -q -p no:cacheprovider
python -m pytest tests/agent/test_agent_planner.py -q -p no:cacheprovider
```

The editable install includes test, web/OCR, and UI dependencies. The UI needs `MIA_API_KEY`; live EVDS ingestion additionally needs `EVDS_API_KEY`. Search is disabled unless `WEB_SEARCH_BACKEND=searxng` and `SEARXNG_BASE_URL` are configured. Use `python scripts/data_bundle.py fetch` only when the full non-versioned data package is needed.

Run the full pytest command before submitting changes; use the focused form while iterating. Tests are offline by default. Do not enable `PEANOTTSMOR_LIVE_SEARCH` or `PEANOTTSMOR_LIVE_MODEL`, or run scripts that fetch, publish, or mutate shared data, unless the task explicitly requires it. Validation and data-package commands are documented in `scripts/README.md`.

## Coding Style & Naming Conventions

Use four-space indentation, type annotations on public boundaries, concise docstrings, and grouped imports. Use `snake_case` for modules, functions, variables, and tests; `PascalCase` for classes; and `UPPER_SNAKE_CASE` for constants. Prefer typed contracts and explicit validation over unstructured dictionaries. No formatter or linter is configured, so match nearby code.

## Testing Guidelines

Tests use pytest and the `test_<behavior>.py` / `test_<expected_result>()` naming pattern. Add regression tests beside the affected boundary and reuse `tests/support/` helpers or checked-in fixtures. Cover success, refusal, and failure paths relevant to the change; for agent changes, also cover planning, verification/completion gating, and any replan path affected. Tests must be deterministic and offline by default. Live search checks require `PEANOTTSMOR_LIVE_SEARCH=1`; live-model evaluation requires `PEANOTTSMOR_LIVE_MODEL=1` plus its credentials. There is no numeric coverage gate.

## Commit & Pull Request Guidelines

Recent history favors imperative summaries and scoped Conventional Commit prefixes where useful, such as `feat(agent): ...` and `fix(agent): ...`. Keep each commit focused. Pull requests should explain the user-visible effect, list verification commands, link the relevant issue, and call out schema, catalog, or configuration changes. Include screenshots for Streamlit UI changes and never commit `.env`, credentials, local databases, logs, or regenerated runtime artifacts.
