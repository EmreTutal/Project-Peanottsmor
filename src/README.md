# Application code

`peanottsmor/` is one modular Python application. The modules are logical boundaries, not
services. The rule behind the split: **the model decides which registered script to run; Python
executes and verifies.** Architecture, rules and decisions: [`docs/ARCHITECTURE.md`](../docs/ARCHITECTURE.md).

| Module | Responsibility |
|---|---|
| `contracts/` | Pydantic schema of every object that crosses a module boundary. Index: [`docs/SOZLESMELER.md`](../docs/SOZLESMELER.md) |
| `config/` | `Settings.from_env()` (reads a repo-root `.env`) and path resolution; no absolute path lives anywhere else |
| `ingestion/` | BDDK/EVDS fetch, immutable raw bytes, SHA-256 manifests (Bronze). CLI `peanottsmor-ingest` |
| `normalization/` | Source parsers (`parsers/`) and the Silver materializer (`materialize.py`; one series today) |
| `curation/` | Gold materializer `monthly.py` (`calendar_month_mean@1`; one series today) |
| `catalog/` | Loads both series registries and aliases; `resolve.py` binds a Turkish phrase to a series deterministically (`exact / ambiguous / blocked / none`) |
| `lakehouse/` | `series_id` -> dataset, column, snapshot; builds series and panel tables; `medallion.py` quotes the Gold/Silver manifests for the trace card. CSV only; DuckDB is out of scope |
| `analytics/recipes/` | Versioned recipes: question recipes, the three analytics recipes, the generic continuation/append/onboarding recipes |
| `analytics/operators/` | `delta`, `pct_change`, `rebase_index`, `ratio`, `deflate`, `filter_months`; `measures.py` holds the unit and measure-type rules |
| `analytics/primitives/` | Series transforms used by the analytics recipes |
| `analytics/column_semantics.py` | Stock/flow/rate/index/ratio/change meaning of a column: registry for catalog columns, name + lineage for derived ones, runtime semantics for external ones |
| `workflows/` | Code-owned multi-step workflows (`ratio_change_anomaly.py`) |
| `scripts/` | The script registry and its spec (`registry.py`, `spec.py`); exports `config/scripts/registry.v1.json` |
| `validation/` | `dataset.py`: the reviewed day-1 package gate (checksums, quality files, window) |
| `verification/` | Independent verifiers, one module per recipe family, and `registry.py` (verifier closure, `PENDING_VERIFIERS`). Imports nothing from the producers |
| `evidence/` | Artifact store (`artifacts.py`), claim renderers (`claims.py`, `analytics_claims.py`), table projections |
| `orchestration/` | Plan templates and decision core (`engine.py`), phase guard (`phases.py`), execution, LangGraph adapter (the only importer of LangGraph), SQLite state store, constraints, refusal wording, trace |
| `llm/` | MIA selector (`selector.py`) and its circuit breaker. There is no planner or narrator model |
| `tools/` | The six public tools and the result envelope boundary (`boundary.py`) |
| `web/` | Safe HTTPS fetch, TLS pinning, source policy, isolated parser worker, parsers, OCR adapter, search adapters, source-specific extractors |
| `ui/` | Streamlit screen (`app.py`) and trace presenter (`trace_view.py`). The UI computes nothing |
| `cli.py` | `peanottsmor ask --question "..."` |

## Invariants

1. The model produces no SQL, Python, file path or physical table name. It returns a selection
   (`execute` with a registered `script_id` and typed arguments, or `unsupported`).
2. A tool existing does not mean it may run now. Permission is enforced in
   `orchestration/phases.py`, not in the prompt.
3. The model cannot decide a run is finished; `completion_blockers()` must return an empty list.
4. Big tables never enter model context. The model sees column names and the window of the active
   table, never rows or artifact ids.
5. Every module stays unit-testable without the graph framework.
6. `tools/` never takes a file path. Web tools fetch public HTTPS only; HTML runs no JavaScript,
   Excel runs no formulas, macros or external links; the parser subprocess carries no key and opens
   no socket. PDF and legacy `.xls` readers are in the `web` extra; without it the tool returns
   `parser_unavailable` instead of a silently partial result.

Whether a question is supported is recorded only in
[`docs/analysis/CAPABILITY_MATRIX.json`](../docs/analysis/CAPABILITY_MATRIX.json); the presence of
code here is not a support claim.
