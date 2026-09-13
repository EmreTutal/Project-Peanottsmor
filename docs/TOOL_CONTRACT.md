# Tool contract: result envelope and table hand-off

Status: **decided** (13 Sept 2026). Read this before building or modifying any tool under `src/peanottsmor/`. Changes to this file go through a PR that pings the whole team.

This file fixes three things: (1) the public tool boundary, (2) the internal script boundary, (3) what a "table" is when it moves between executions. The Pydantic models live in `src/peanottsmor/contracts/`; this document is the human-readable source of truth for their meaning.

## 1. Public tool and internal script are different boundaries

A public tool is one of the six agent-visible capabilities from the brief: `lakehouse`, `web_search`, `web_url`, `anomaly`, `causality`, `change_detection`. `ToolName` is closed to those values. A public tool may execute several registered scripts.

An internal script is a versioned primitive, recipe or operator command such as `resample`, `deflate` or `lagged_association`. It is identified by an exact `ScriptRef(script_id, version)`. Internal script names never enter `ToolResult.tool_name`.

Both boundaries have Pydantic input and output models. They must be callable and testable without the agent, the LLM or any framework. Neither receives raw LLM text; the orchestrator parses and validates arguments before dispatch.

Rules that apply to every tool:

- Tools do not accept file paths, SQL, or Python code from the model. They accept identifiers (`artifact_id`, `series_id`, enum operation names) and typed parameters.
- Tools never modify an existing artifact version. A tool that changes a table writes a **new version**.
- Tools never return large data inline. Data goes to disk as an artifact; the result carries a reference plus a small preview.
- Tools raise nothing to the orchestrator for expected failures; they return `status="invalid"` or `"error"`. Uncaught exceptions are bugs.
- Every numeric finding a tool produces is linked to evidence (which series, which version, which transform, which method).

## 2. ToolResult and ScriptResult envelopes

The shared result fields live in `ExecutionResult`. Identity is added at the relevant boundary:

```python
class ExecutionResult(BaseModel):
    status: Literal["ok", "invalid", "inconclusive", "error"]
    artifact_ids: list[str] = []            # tables/charts/reports this call produced
    summary: dict = {}                      # small, LLM-readable; see size rule below
    evidence_ids: list[str] = []
    sources: list[str] = []
    warnings_tr: list[str] = []
    error_code: str | None = None           # machine-readable, only when status != ok
    retryable: bool = False

class ToolResult(ExecutionResult):
    tool_name: ToolName                     # only the six public names

class ScriptResult(ExecutionResult):
    script_ref: ScriptRef                   # exact script_id + semantic version
```

Public tool adapters combine child `ScriptResult` records into one `ToolResult`. Child results remain in the run trace for replay and evidence. A primitive or recipe never invents a public tool name for its result.

Status semantics:

| status | Meaning | Orchestrator behaviour |
|---|---|---|
| `ok` | Ran, produced a result | Continue plan |
| `invalid` | Input was wrong (unknown id, bad param, unsupported combination) | Give the structured error and warning summary back to planner; at most one plan-repair attempt |
| `inconclusive` | Ran correctly but cannot support a claim (too few points, assumption checks failed, ambiguous source) | Continue; narrator must say what could not be established. Never treated as failure |
| `error` | Unexpected failure (I/O, network, bug) | Retry only if `retryable=True` and retry budget remains; otherwise stop and report |

`summary` rule: it is the only part of the result that enters model context. Keep it under roughly 1 KB. Allowed content: row count, period range, column names with units, a handful of key numbers, method name and parameters. Not allowed: full tables, long lists of rows, raw document text.

`warnings_tr` is for things that are not errors but the user must see: gaps in data, weekly→monthly alignment applied, base month assumed, sample size small, source fetched from cache.

## 3. ArtifactRef and what a table is

A table between tools is **never a bare DataFrame**. It is a Parquet artifact on disk plus a metadata sidecar, identified by `(artifact_id, version)`.

```python
class ArtifactRef(BaseModel):
    artifact_id: str
    version: int                            # 1, 2, 3 ...
    kind: Literal["table", "chart", "report", "document"]
    path: str                               # relative to data root, e.g. artifacts/<analysis_id>/v0002/table.parquet
    schema: list[ColumnSpec]                # for tables
    row_count: int
    preview: list[dict]                     # first N rows (default N=5, max 10); values JSON-serialisable
    parent: tuple[str, int] | None = None   # (artifact_id, version) this was derived from
```

```python
class ColumnSpec(BaseModel):
    name: str
    dtype: str                              # "date" | "float" | "int" | "string"
    unit: str | None = None                 # "TRY million", "%", "index (2023=100)"
    frequency: str | None = None            # "M" | "W" | "D"
    semantics: str | None = None            # "stock" | "flow" | "rate" | "index"
    series_id: str | None = None            # catalog id this column came from, if any
    transform: str | None = None            # e.g. "deflate(base=2021-01, cpi=<series_id>)"
```

On disk (matches `docs/VERI_DOSYA_YAPISI.md`):

```text
data/artifacts/<analysis_id>/
  v0001/
    table.parquet
    metadata.json      # ArtifactRef minus preview, plus created_at, producer tool, input refs
    evidence.json      # optional, list of Evidence records
  v0002/
    ...
```

Table shape conventions:

- Time-series tables at the tool boundary are **wide**: one `period` column (first of period, `date` dtype) plus one column per series. Storage in the lakehouse may be long; the Lakehouse tool materialises wide for downstream tools.
- `period` is unique and sorted ascending. No duplicate periods.
- Missing observations are `NULL`, never `0`, never interpolated silently. If a tool fills or interpolates, it adds a `warning` and records the transform in `ColumnSpec.transform`.
- Column names are stable snake_case; display names live in `ColumnSpec`, not in the column name.

Versioning rules ("don't break the table"):

- A new version keeps the same `artifact_id`, increments `version`, sets `parent`.
- A "preserve" request means: same `period` values, same order, and every column not named in the request is byte-identical. The orchestrator checks this after the tool runs; tools should make it easy by copying the parent and only touching what they were asked to.
- Adding a column is a left join on `period`; missing rows are `NULL`, rows are never dropped.

## 4. Loading and saving — the one helper everyone uses

Tools do not open Parquet files themselves. They call the artifact store in `lakehouse/`:

```python
load_table(ref: ArtifactRef | tuple[str, int]) -> tuple[pandas.DataFrame, list[ColumnSpec]]
save_table(df, schema, *, analysis_id, parent: ArtifactRef | None, producer: str) -> ArtifactRef
```

`save_table` assigns the next version, writes `table.parquet` and `metadata.json`, builds the preview, and returns the ref. This is the first thing to implement; every tool depends on it.

## 5. Evidence

```python
class Evidence(BaseModel):
    evidence_id: str
    claim: str                              # short statement the evidence supports
    artifact: tuple[str, int] | None        # (artifact_id, version) where the number lives
    cells: list[dict] = []                  # e.g. [{"period": "2023-06-01", "column": "housing_loans"}]
    series_ids: list[str] = []
    snapshot_id: str | None = None          # lakehouse data snapshot used
    transforms: list[str] = []
    method: str | None = None               # e.g. "pelt(model=l2, pen=3)"
    source: dict | None = None              # for web/URL: {"url":..., "page":..., "cell":..., "fetched_at":...}
```

Tools and scripts append Evidence records to `evidence.json` in the artifact version they produce and list the ids in the relevant result envelope.

## 6. Per-tool minimum I/O (v1)

| Tool | Input (beyond common fields) | Produces |
|---|---|---|
| Lakehouse | catalog query or plan steps, optional base `ArtifactRef` | table artifact |
| Web URL Agent | `url`, expected content hint | `document` artifact + optional table artifact; `source` evidence with page/cell |
| Web Search | query, date range, max results | list of candidate sources in `summary`, `document` artifacts for fetched pages |
| Anomaly | `ArtifactRef`, column(s), method, params | new table version with flag columns, findings in `summary`, evidence per flagged period |
| Change Detection | `ArtifactRef`, column, method, min segment / penalty | breakpoints in `summary`, evidence per breakpoint |
| Causality | `ArtifactRef`, cause column, effect column, max lag, hypothesis text | verdict in `summary` restricted to `not_testable / inconclusive / weak_association / hypothesis_supported / causal_claim_not_identified`; assumption-check results in `warnings_tr` |

Analytics tools (Anomaly, Change Detection, Causality) call registered scripts that share one alignment helper in `analytics/`. The helper brings input columns to a common monthly axis using the `ColumnSpec.semantics` rule (stock/rate → end of period, flow → sum). Each script still validates its own input requirements; tools do not silently bypass them.

## 7. Checklist before opening a PR for a tool or script

- [ ] Public tool output is `ToolResult`; primitive, recipe and command output is `ScriptResult`.
- [ ] Internal plans and traces use exact `ScriptRef`, never an unversioned id.
- [ ] Runs from a plain Python test with a synthetic table, no LLM, no framework.
- [ ] Never mutates an existing artifact version.
- [ ] `summary` under ~1 KB; no rows dumped into it.
- [ ] `inconclusive` path exists and is tested.
- [ ] Every number in `summary` has an Evidence record.
- [ ] Missing data stays `NULL`; any fill is a warning + transform note.
- [ ] Catalog status, unit, measure type, frequency, aggregation rule, price basis and required lineage transforms are checked before execution.
