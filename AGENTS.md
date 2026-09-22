# Repository Guidelines

## Project Structure & Module Organization

This Python 3.11+ project uses a `src` layout. In `src/peanottsmor/`, `agent/` owns planning and execution, `tools/` exposes tool boundaries, `analytics/` contains operators and recipes, `lakehouse/` handles catalog-backed data, `web/` provides safe retrieval, and `ui/app.py` is the Streamlit entry point. Configuration lives under `config/`; utilities are under `scripts/`. Keep tests in `tests/` and reviewed fixtures in `tests/fixtures/`. Treat `data/` and `runtime/` as generated state except for artifacts explicitly allowlisted by `.gitignore`.

## Product Behavior

Follow `docs/Vision/Goal.md` as the behavioral source of truth. Qwen must not calculate an answer independently. For each question, the agent first plans the required data, tools, and order; executes those tools; evaluates their outputs; revises the plan when necessary; and only then answers. Preserve this plan-execute-observe-replan-answer lifecycle across planner, tool, verification, and UI changes.

## Documentation Rules

Do not create new Markdown reports, tickets, status snapshots, acceptance logs, or handoff notes unless the user explicitly asks for one. Runtime behavior and tests must depend on code or machine-readable files under `config/`, never on Markdown. Update an existing plan or contract only when a material design decision changes.

## Build, Test, and Development Commands

```bash
python -m pip install -e ".[dev,web,ui]"
cp .env.example .env
streamlit run src/peanottsmor/ui/app.py
python -m pytest -q -p no:cacheprovider
python -m pytest tests/agent/test_agent_planner.py -q -p no:cacheprovider
```

The editable install includes test, web/OCR, and UI dependencies. Run the full pytest command before submitting changes; use the final form for focused iteration. Validation scripts are documented in `scripts/README.md`.

## Coding Style & Naming Conventions

Use four-space indentation, type annotations on public boundaries, concise docstrings, and grouped imports. Use `snake_case` for modules, functions, variables, and tests; `PascalCase` for classes; and `UPPER_SNAKE_CASE` for constants. Prefer typed contracts and explicit validation over unstructured dictionaries. No formatter or linter is configured, so match nearby code.

## Testing Guidelines

Tests use pytest and the `test_<behavior>.py` / `test_<expected_result>()` naming pattern. Add regression tests beside the affected boundary and reuse `tests/support/` helpers or checked-in fixtures. Tests must be deterministic and offline by default. Live search/OCR checks require their documented `PEANOTTSMOR_LIVE_*` opt-in variables. There is no numeric coverage gate; cover success, refusal, and failure paths relevant to the change.

## Commit & Pull Request Guidelines

Recent history favors imperative summaries and scoped Conventional Commit prefixes where useful, such as `feat(agent): ...` and `fix(agent): ...`. Keep each commit focused. Pull requests should explain the user-visible effect, list verification commands, link the relevant issue, and call out schema, catalog, or configuration changes. Include screenshots for Streamlit UI changes and never commit `.env`, credentials, local databases, logs, or regenerated runtime artifacts.
