# Repository Guidelines

## Project Structure & Module Organization

This Python 3.11+ project uses a `src` layout. The single product surface is
`src/peanottsmor/ui/app.py`.

- `agent/` owns the plan → execute → observe → revise → answer loop, its
  contracts, session context, deliverables, and completion gate.
- `tools/` is the public tool boundary. `agent/catalogue.py` declares the
  model-visible tool contracts and `agent/executor.py` dispatches them.
- `analytics/` implements deterministic operators; `verification/` must
  independently validate each result before it is published.
- `lakehouse/`, `catalog/`, `normalization/`, and `ingestion/` resolve,
  materialize, and maintain catalogue-backed datasets. The supported CLI is
  `peanottsmor-ingest`.
- `evidence/` writes and projects verified table and claim artifacts.
- `web/` contains source policy, safe retrieval, parsing, OCR, and candidate
  handling. Preserve its network and parser isolation boundaries.
- `contracts/` contains shared typed models; prefer extending these contracts
  over adding unvalidated dictionaries at module boundaries.

Machine-readable configuration lives under `config/`, including capabilities,
catalog sources, column semantics, and web source policy. Reviewed catalogue
data lives in `data/catalog/` and `data/handoff/`. Keep tests in `tests/` and
fixtures in `tests/fixtures/`. Treat `runtime/` and non-allowlisted files in
`data/` as generated state; do not commit local databases, artifacts, caches,
raw downloads, or credentials.

## Product Behavior

Follow `docs/Vision/Goal.md` as the behavioral source of truth. Qwen must not
calculate an answer independently. For every question it must plan the data,
tools, ordering, and required deliverables; execute the validated tools;
evaluate their observations; revise the plan when needed; and answer only
after the completion gate accepts the verified outputs.

Preserve these invariants across planner, executor, verifier, evidence, and UI
changes:

- Only registered, typed public tools may be called. Validate arguments,
  budgets, source policy, and outputs at their boundary.
- Publish only independently verified artifacts and bind rendered claims to
  those artifacts. A partial or failed run must remain `INCONCLUSIVE` or
  `ERROR`, never appear as a successful answer.
- Keep follow-up questions scoped to the session's active, verified table.
  A new analysis resets that context.
- Keep calculations in deterministic analytics or lakehouse code. The model
  plans, interprets verified results, and composes the answer; it does not
  perform the calculation itself.
- Preserve refusal and error codes when a request lacks supported data, a tool
  fails, or verification cannot establish a claim.

## Documentation Rules

Do not create Markdown reports, tickets, status snapshots, acceptance logs, or
handoff notes unless the user explicitly asks for them. Runtime behavior and
tests must depend on code or machine-readable files under `config/`, never on
Markdown. Update an existing plan or contract only when a material design
decision changes.

## Build, Test, and Development Commands

```bash
python -m pip install -e ".[dev,web,ui]"
cp .env.example .env
streamlit run src/peanottsmor/ui/app.py
peanottsmor-ingest --help
python -m pytest -q -p no:cacheprovider
python -m pytest tests/test_agent_planner.py -q -p no:cacheprovider
```

The editable install includes test, web/OCR, and UI dependencies. Run focused
tests for the changed boundary while iterating, then run the full pytest command
before submitting changes. Live search/OCR tests require their documented
`PEANOTTSMOR_LIVE_*` opt-ins; do not enable them in ordinary offline
validation. Data validation and rebuild scripts are documented in
`scripts/README.md`.

## Coding Style & Naming Conventions

Use four-space indentation, type annotations on public boundaries, concise
docstrings, and grouped imports. Use `snake_case` for modules, functions,
variables, and tests; `PascalCase` for classes; and `UPPER_SNAKE_CASE` for
constants. Prefer Pydantic or dataclass contracts and explicit validation over
unstructured dictionaries. No formatter or linter is configured, so match
nearby code.

## Testing Guidelines

Tests use pytest and the `test_<behavior>.py` / `test_<expected_result>()`
naming pattern. Add regression tests beside the affected boundary and reuse
`tests/support/` helpers or checked-in fixtures. Tests must be deterministic
and offline by default. Cover the relevant success, refusal, verification, and
failure paths; for agent-loop changes, cover the resulting terminal status and
artifact/claim gating.

## Commit & Pull Request Guidelines

Recent history favors imperative summaries and scoped Conventional Commit
prefixes where useful, such as `feat(agent): ...` and `fix(agent): ...`. Keep
each commit focused. Pull requests should explain the user-visible effect, list
verification commands, link the relevant issue, and call out schema, catalog,
configuration, or tool-contract changes. Include screenshots for Streamlit UI
changes and never commit `.env`, credentials, local databases, logs, or
regenerated runtime artifacts.
