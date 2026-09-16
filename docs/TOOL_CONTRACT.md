# Tool contract: result envelope and table hand-off

Status: **decided** (13 Sept 2026). Sections 5b-5d were added on 14 Sept after the historical narrow-MVP W1-W5 plan shipped: they reconcile the contract with what was actually built, name the internal orchestrator actions, and settle what "plan steps" means. Sections 1-5 are unchanged. Read this before building or modifying any tool under `src/peanottsmor/`. Changes to this file go through a PR that pings the whole team.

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

## 5b. What actually shipped — reconciliation (14 Sept 2026)

Sections 1-5 were decided on 13 Sept, before the historical narrow-MVP W1-W5 stages were built. Most of it held: the
public/internal split, `inconclusive` as a non-failure, the 1 KB `summary` rule, the
causality verdict list and the "preserve" check all match what exists. Three things
diverged, and this section records the divergence rather than letting the contract
describe a system nobody wrote.

| Contract says | What was built | Status |
|---|---|---|
| `table.parquet` + `metadata.json` | `table.csv` + `result.json` + `evidence.json` + `selection.json` | CSV shipped; Parquet deferred until a table is large enough to need it |
| `ArtifactRef` carries `schema[]`, `preview[]`, `row_count` | carries `relative_path`, `media_type`, **`sha256`**, `parent` | `sha256` is an addition the contract lacked and should keep: it is what makes an artifact version identify its own bytes |
| `load_table` / `save_table` in `lakehouse/` | `evidence/artifacts.py` — `ArtifactStore.load` / `.publish` | same role, different home; atomic write through `runtime/tmp/` |
| `ToolResult` envelope | written ahead of the first tool — see section 5f | landing it with the first tool would have made envelope defects read as tool behaviour |

The `preview` field is worth keeping when it arrives. Five rows is a shape check, not a
dataset, and it answers "is this column empty or absurd" without handing the model a table.

Also built, and not anticipated here: `VerificationReport` with independently recomputed
property checks, and a renderer that composes the answer from `VerifiedValue` records rather
than passing recipe prose through. The "preserve request ... orchestrator checks this after
the tool runs" line in section 3 is exactly what those verifiers implement.

## 5c. Internal orchestrator actions (14 Sept 2026)

`ALLOWED_ACTIONS` in `orchestration/phases.py` lists eleven action names. Six are the public
tools of section 1. The other five are **internal orchestrator actions**: they are not
agent-visible capabilities, they carry no `ToolResult`, and they never appear in
`ToolResult.tool_name`.

| Action | Role | Status |
|---|---|---|
| `run_recipe` | dispatch one registered `ScriptRef` | built (registry + `orchestration/execution.py`) |
| `verify` | run the property verifiers bound by the plan | built (`verification/`) |
| `build_chart` | render a chart artifact | partial — the UI draws fixed charts |
| `inspect_artifact` | let the runtime read a produced table's shape before choosing the next step | built (`evidence/projection.py` + `orchestration/inspection.py`) |
| `resolve_series` | bind a phrase to an exact registered `series_id`, or refuse | built (`catalog/`) |

### `inspect_artifact`

Returns a projection, never rows: `artifact_id`, `version`, `parent_version`, `producer`,
`row_count`, `columns[] (name, dtype, null_count)`, `month_coverage (column, start, end, gaps[])`,
`table_sha256`, `dataset_sha256`, `projection_sha256`. Allowed in `method_grounding`,
`result_verification`, `evidence_binding`, `synthesis` — **not** in `recipe_execution`; a recipe
that reads its own output while computing leaves nothing independent for a verifier to recompute.

Two hashes, because they answer different questions. `table_sha256` is the published table's own
bytes, taken from the recorded `ArtifactRef`; `dataset_sha256` is the input dataset the run was
pinned to, copied from `evidence.json`. `projection_sha256` is the sha256 of the canonical JSON of
every other field, so the context manifest can pin exactly what a step was shown.

Shape inference is total and deterministic: `month`, `date`, `integer`, `decimal`, `text`, and
`empty` for a column with no value at all rather than a guess. The period is reported only when
exactly one date-shaped column exists — with two, choosing which one spans the table would be our
guess, not a fact.

Tests (`tests/test_artifact_projection.py`, 14): the same version projects to the same hash and a
continuation to a different one; no table value longer than six characters appears in the
serialised projection; lineage and the table hash come from the record rather than from which
version directories happen to exist; and the phase rule is refused in `recipe_execution` and
allowed in the four reasoning phases.

### `resolve_series`

Returns a `SeriesResolution`: a verdict plus candidates carrying `series_id`, name, source,
`unit`, `measure_type`, coverage, `score`, `why_matched` and `status`. The phrase itself is never
carried — only `phrase_sha256` — so a resolution can be logged without writing the user's question
anywhere.

**A series whose `status` is not `ready` may not be bound to a claim, and the model cannot
override that.** The registry already carries the reason this matters:
`evds.consumer_loans_and_cards.total` is marked `definition_mismatch` because it includes
credit-card balances. Answering a "consumer loans" question with it would produce a number that is
sourced and wrong — worse than no answer, because it survives review.

**Four verdicts, not three.** The design above said `exact | ambiguous | none`; implementing it
made a fourth necessary. `none` means nothing matched; `blocked` means the best match is
registered and a reviewer ruled it out, or it does not cover the requested months. Collapsing the
second into the first turns a reviewed refusal into a shrug — the user is told "no such series"
when the honest answer is "this series exists and here is why it may not answer you". `ambiguous`
still routes into the clarification machinery; `none` still ends as `unsupported_question`.

Matching is deterministic and consults no model, so a resolution replays from two CSV files.
`data/handoff/day1/series_registry.csv` stays owned by whoever reviews the data; the phrases a
question might use are ours and live in `data/catalog/series_aliases.csv`, stored pre-folded
(lowercase, Turkish diacritics removed — a test asserts every alias equals `fold(alias)`).
An alias must match in full: "ipotekli konut satisi" does not fire on "konut satisi", or the
narrower series could never beat the broader one. A name-overlap fallback scores half, and needs
two shared words, so one generic word ("konut") grounds nothing and yields `none`. Ties are never
broken in code — two equally good *usable* candidates produce `ambiguous`. A blocked sibling does
not create ambiguity, but it stays in `candidates` so the trace shows what was set aside.

`CatalogStatus` is deliberately not `TrustLevel`. Trust is about the source — EVDS is
authoritative whatever we do with it. Status is about fitness for our use, and the two come apart
exactly in the case above. An unrecognised status stops the load rather than defaulting to
usable.

The new verifier `common.series_binding` closes the gap `common.evidence_binding` leaves: every
series behind a published claim is registered, `ready`, and covers the months the table actually
spans. Absent `series_ids` is `NOT_TESTABLE`, never passed. It is now in both plan templates, so
Q01 runs 6 checks and Q02 runs 8.

Tests (`tests/test_series_resolution.py`, 26): the loader will not soften a reviewed status,
`blocked` stays distinct from `none`, ties are asked rather than broken, and the verifier goes red
on a rejected series, an unregistered id and a coverage shortfall.

## 5d. "Plan steps" means operator composition, not a query language (14 Sept 2026)

Section 6 lists the Lakehouse input as "catalog query or plan steps". That phrase is ambiguous
and the ambiguity matters, so it is settled here: **plan steps are a composition of named,
versioned operators. There is no expression language and no SQL from the model.**

The reason is not only the section 1 rule against accepting SQL. It is that a query language and
the verification layer are mutually exclusive. `verify_rate_counters` works by recomputing the
claim independently; an expression the model invented at run time has no reference oracle, so
nothing can check it. Accepting arbitrary queries silently drops the guarantee that every
published number was recomputed.

Lakehouse therefore takes `series_ids[]` (resolved, `ready`) plus `start_month` / `end_month`.
Frequency conversion comes from the registry's `aggregation_rule` — `last_observation`, `mean`,
`as_is` — and the model does not choose it. One new verifier,
`lakehouse.frequency_rule_applied`, checks that a weekly series was not quietly averaged when
the registry said last-observation.

What a query language would have given, and where it goes instead:

| Lost | Recovered by |
|---|---|
| column selection | `series_ids[]` |
| period filter | `start_month` / `end_month` |
| derived columns | named operators: `ratio`, `delta`, `pct_change`, `rebase_index`, `deflate` |
| conditional row filter | `filter_months(predicate_id, threshold)` — a named predicate, not an expression |
| grouping / aggregation | a recipe, written and verified like any other |

Composition restores most of the power without losing verification, because every step is
individually checkable:

```text
[ lakehouse(series_ids, period) -> ratio(mortgaged, total) -> delta(share) ]
```

The residual cost is real and should not be hidden: a question needing a grouping we have no
operator for is answered `unsupported_question`. Refusing out-of-scope work is the designed
behaviour, not a gap in it.

## 5e. Two row axes, not one (15 Sept 2026)

Section 3 says a time-series table is wide: one `period` column, one column per series,
`period` unique. That held while every reviewed file was a time series. The
`agent_questions_full_v1` package added five FinTurk files that are **province x quarter
panels**, where `period` is not unique and the wide rule cannot apply.

So `lakehouse/` produces two shapes, and the shape is carried in the dataset registry
rather than inferred at read time. `build_series_table` is section 3's table, unchanged.
`build_panel_table` returns `entity_column` + `period` + one column per series, and
`reduce_panel_to_series` is the only sanctioned route from a panel into a time-series
operator -- it takes an entity name, so the choice of province is recorded in the produced
table instead of being made implicitly by a sort order. Q13-Q16 are the questions that
need this; a panel series asked for in a wide table is refused with `panel_requires_entity`.

### The binding layer, and the refusal it added

`resolve_series` binds a phrase to an id. Nothing bound that id to a **column** -- which is
why `housing_loans_total_try_million` appeared hard-coded in three recipes. Three catalog
files now close that, generated by `scripts/build_catalog_bindings.py`:
`datasets.csv` (shape of each file), `series_bindings.csv` (`series_id` -> dataset+column)
and `series_registry_full_v1.csv` (registrations for the new package; the day1 registry
stays the data team's and is never written).

That produces a fifth refusal the four verdicts had no room for: **registered, `ready`,
covers the months, and still not readable, because no file here carries it.** It is not
`none` and not `blocked` -- the series is fine, our storage does not have it. Today the set
is empty and a test asserts so; the registry and the handoff packages grow on different
schedules, so the day a reviewer marks a series `ready` before the column exists, this is a
named refusal (`series_not_materialised`) rather than a `KeyError` three layers down.

Refusal order is deliberate: unregistered, then not-ready, then not-stored, then
out-of-range. Reporting "we do not store it" for a series a reviewer rejected would hide the
reviewed reason behind an accident of our storage.

### Registry trust is now two-valued

Rows loaded from the day1 registry are `authoritative`; rows from `series_registry_full_v1`
are `verified`, because their identity was established by reading that package's
`source_manifest.json`, not by a reviewer signing off each series. Both are usable; the
difference stays visible, and promoting a row later is a one-column change. An id present in
both registries stops the load -- silent precedence would make the answer depend on file
order with nothing downstream able to see it.

### Two BDDK housing-loan series, deliberately

The new package's `bddk_monthly.csv` comes from the **Aylik Bulten** (month end); day1's
came from the **Haftalik Bulten** aggregated last-observation (the last Friday). They
disagree in all 66 months -- mean 315 million TRY, max 5,067. The gap is monotone in days to
month end (0 days: +0.03%, 6 days: -0.26%; correlation of predicted to actual bias +0.771),
which is the alignment bias the 13 Sept data review predicted, now measured.

They are registered as two ids -- `bddk.housing_loans.total` and
`bddk.housing_loans.month_end` -- not reconciled into one. One is recomputable from a weekly
source in this repository and the other is the true month end; they answer different
questions. Collapsing them would make a published number depend on which file was read, and
would retroactively falsify every artefact built on the other.

### What did not change

Q01 and Q02 still read through `validation/dataset.py`. No recipe was migrated in this
change, deliberately: moving them is a separate step with its own verification. One test
pins the lakehouse and the Q01 gate to the same values month by month, so that migration can
be shown to preserve every number rather than asserted to. *(Q01 moved on 15
Sept; see section 5h.)*

Frequency conversion is still not performed here and still cannot be: the reviewed files
arrive already at their target grain. Mixed grains in one table are refused rather than
silently converted. `lakehouse.frequency_rule_applied` is now written -- see section 5g.

## 5f. The envelope boundary, before any tool (15 Sept 2026)

`tools/boundary.py` is where a raising library becomes a returned envelope. It ships
with no tool behind it on purpose: a defect in the translation from a raised
`LakehouseError` into a returned `invalid` would otherwise look, from the outside, like
the lakehouse refusing the wrong thing.

Section 2 says a tool returns rather than raises for expected failures. Every library
under `src/peanottsmor/` does the opposite, correctly -- a library that returned a status
object for each refusal would make its own callers write a status check around every
line. One module holds the translation so no adapter invents its own.

An exception is an **expected refusal** when it carries a non-empty string `error_code`;
the check is structural, so the boundary does not import every library that has one. An
exception carrying no code is a bug: `error` / `tool_crashed`, with only the exception
class name crossing into `summary`. Messages carry absolute paths and sometimes the
user's own question, and `summary` is the one field that enters model context.

### Which refusal is which status

`invalid` is the status the orchestrator may answer with one plan repair, so a refusal
belongs there only when a different, still honest request would have worked.

| Code | Status | Why |
|---|---|---|
| `arguments_invalid`, `series_not_registered`, `series_not_ready`, `panel_requires_entity`, `panel_entity_unknown`, `missing_context` | `invalid` | drop the unknown id, take the ready sibling, name the province |
| `data_out_of_range` | `invalid` | the covered window is knowable from the registry before the call, and narrowing it is a repair the planner can make. `inconclusive` would tell the narrator nothing could be established, for a question the data still answers over a shorter period |
| `series_not_materialised`, `data_precondition_failed`, `execution_failed` | `error`, `retryable=False` | ours, not the planner's: a ready series with no column behind it, a missing catalog file, two bindings for one id. No rephrasing fixes it and a retry reads the same bytes |

A code the table has never seen becomes `error` with a warning, never a defaulted
`invalid` — defaulting would hand the planner a repair attempt for a condition nobody
classified. `tests/test_tool_boundary.py` parses `lakehouse/` and `evidence/artifacts.py`
for the codes they actually raise and fails on any that is unclassified, because the
libraries and this table grow on different days.

### The summary budget is enforced, not advised

Section 2's "under roughly 1 KB" is exactly 1024 bytes of compact, key-sorted UTF-8 —
not `canonical_json`, which indents for a file someone reads and would charge the budget
for whitespace. An oversized summary is **dropped and replaced by its own key list**, and
the result goes to `error`. Truncating was rejected: a trimmed digest reads like a
complete one, so the model would see three of six months with no sign the rest existed.

A summary that cannot be serialised at all — a NaN mean, a stray date object — is refused
the same way rather than raised. NaN is an ordinary outcome here, and the layer that
promised never to raise is the worst place for a run to die.

### Combining children

`combine_script_results` folds child `ScriptResult` records into one `ToolResult` by
severity: `error` > `invalid` > `inconclusive` > `ok`. A call asked for something it could
not accept did not merely fail to establish a claim, so `invalid` outranks `inconclusive`.
Artifact, evidence and source ids merge order-preserving and deduped, so the same children
always fold to the same envelope. Child summaries are never merged in: each was written to
its own script's budget, and concatenating three is the fastest way to break the 1 KB rule.
The children stay in the run trace with their `script_ref` for replay.

## 5g. `lakehouse.frequency_rule_applied` (15 Sept 2026)

Section 5d promised this verifier: frequency conversion comes from the registry's
`aggregation_rule` and the model does not choose it, so something has to check that the
recorded rule is the rule that ran. The failure it closes is quiet by construction -- a
weekly stock averaged instead of taken at month end has the right shape, the right unit
and the right months, and is wrong in every one of them.

It is a **recomputation, not an inspection**. Reading `aggregation_rule` back out of the
catalog and reporting that it says `last_observation` would pass whatever the numbers
are. The check reads the weekly rows, applies the rule itself -- written out in
`verification/frequency.py` rather than imported from the lakehouse, like every other
verifier -- and compares exact decimals.

`series_bindings.csv` gained `recompute_dataset_id` and `recompute_column`: the
finer-grained pair a rule can be replayed from, empty when that source is not in this
repository. Guessing it from column names was available and rejected; the binding file
is the one place a series-to-bytes link is written down, and a second, inferred one would
be the harder to spot when it disagreed.

Two entries fill it, and that is the honest size: both BDDK series were aggregated
last-observation from the weekly bulletin day1 packaged. Measured, not assumed --
day1's published monthly value equals the month's last weekly observation in 66 of 66
months and the month's mean in 0 of 66, and a test pins both numbers, because a check
that passed under either rule would be decoration.

| Situation | Verdict |
|---|---|
| Converted series, finer source present, recomputation agrees | `PASSED` |
| Converted series, recomputation disagrees in any month | `FAILED` / `frequency_rule_violated` |
| Converted series, no finer source in the repository | `NOT_TESTABLE` / `frequency_source_unavailable` (blocking) |
| Every series on the table is `as_is` | `NOT_APPLICABLE` |
| No `series_ids` in evidence | `NOT_TESTABLE` (blocking) |

One unprovable series blocks even beside a provable one. Reporting a partial pass would
be exactly the assumption this check exists to remove. `evds.housing_loan_rate` is the
standing case: a `mean` of weekly rates whose weekly source was never packaged.

### It is registered but not yet in a plan

Q01 now reads through the lakehouse and still cannot take this check: its evidence
carries `evds.housing_loan_rate`, so binding it into that template would block every
Q01 run. The read path was never the obstacle -- the unpackaged weekly EVDS source is.
Q02 still reads through `validation/dataset.py` and Q02 carries only `as_is` series, where it could never do more than report
`NOT_APPLICABLE`, and a verifier that cannot fail makes a plan look more verified than it
is. So it sits in `PENDING_VERIFIERS` in `verification/registry.py` with that reason
written down, and the "no unreachable entries" test now reads *reachable from a plan, or
pending with a stated reason* rather than being deleted. It joins a template with the
recipe migration.

## 5h. Q01 reads through the lakehouse (15 Sept 2026)

The first recipe migration, and the smallest useful one. `analyze_housing_credit_rate`
used to name `housing_loans_total_try_million` itself. That is how one stored column came
to be written into three recipes: the id a reviewer approves and the column that holds it
were the same string by coincidence, and nothing broke until a second file used that name
for something else -- which `full_v1.bddk_weekly` now does. The recipe asks for
`bddk.housing_loans.total` and `evds.housing_loan_rate`, and the catalog resolves them.

**The reviewed gate stays.** `load_housing_dataset` verifies the package checksums, the
quality files and the registry entries; the lakehouse verifies dataset integrity and
nothing else. Dropping the gate would have bought a tidier read path with a weaker run, so
the gate keeps deciding which months exist -- it is the one that refuses a window with a
hole in it -- and the lakehouse supplies the numbers for those months. A month the gate
accepts and the lakehouse lacks is `data_precondition_failed`: the reviewed package and
the catalog's view of it disagree, which is not the same as missing data.

**Value preservation is shown, not asserted.** The published table is identical
row for row, and the only change anywhere in the payload is one added evidence key:

| | before | after |
|---|---|---|
| 65 rows, every cell | — | identical |
| summary, `answer_tr` | — | identical |
| `dataset_sha256` | `27af3b28…` | `27af3b28…` (the hash pinned in the day 2 gate and in Q03's plan) |
| `snapshot_ids` | absent | `["day1.p0_monthly@27af3b282d65"]` |

`snapshot_ids` is the addition: which stored bytes the numbers came through, now that a
catalog picks the file. It carries the same content as `dataset_sha256` today, and stops
doing so the moment a series is rebound -- which is exactly when a reader needs both.

Published column names did not change. Four verifiers, the claims renderer, the UI and
Q02's continuation all read `month_start` and `housing_loans_total_try_million`. Renaming
them is a migration of its own and has nothing to do with where the values were read.

A `LakehouseError` now becomes a `ScriptExecutionError` carrying the catalog's own code,
because `execute_recipe` catches that and not the other: an unconverted refusal would
crash the run rather than report `series_not_ready`.

Q02 still reads through `validation/dataset.py`. It continues from Q01's published table
rather than from a dataset, so moving it is a different move with a different proof.

## 5i. The Lakehouse tool (15 Sept 2026)

The first public tool, and the first caller to put real refusals through the envelope.
`tests/test_tool_boundary.py` proved the translation against synthetic handlers; this
proves it against the library that actually raises. Every refusal the lakehouse has --
`series_not_registered`, `series_not_ready`, `panel_requires_entity`,
`panel_entity_unknown`, `data_out_of_range`, `arguments_invalid` -- is provoked with
repository data and checked for the status and code the planner will route on. The case
that matters most: `evds.consumer_loans_and_cards.total` comes back `invalid` /
`series_not_ready` carrying the reviewed reason, instead of answering with a sourced
wrong number.

Input is section 5d's, unchanged: `series_ids[]` plus `start_month`/`end_month`, plus an
`entity` for panels. No query language.

### Two things it does not do, and why the second is a gap

**The table does not travel inside the result.** `summary` carries shape -- row count,
window, units, grain, snapshot ids -- and the table goes back to the orchestrator
in-process, exactly as `execute_recipe` hands back a `RecipePayload` held until
verification passes.

`summary` deliberately carries **no per-series detail**. Eleven ids with their units and
rules would exceed 1 KB, and the boundary would then drop the digest of a request that
was entirely legitimate. The ids are in the caller's own request and on the table; what
the model cannot get elsewhere is how much came back. A test pins an eleven-series call
under the limit.

**It publishes through `publish_table` when given a store** -- see section 5j -- and
without one it still hands the table back in-process, because the orchestrator sometimes
needs the table before it is willing to publish anything at all.

## 5j. A published table for a producer that is not a recipe (15 Sept 2026)

Section 4 called `save_table` "the first thing to implement; every tool depends on it",
and 5b recorded what was built instead: `ArtifactStore.publish`, which wants a
`RecipePayload` and an `ExecuteSelection`. A tool call has neither.

The choice was between bending a tool call into that record -- writing a `ScriptRef` for
a recipe that never ran -- and giving a published table its own description. The second,
because the first writes a false producer into the artifact record and every reader
downstream believes it. `publish_table` / `load_table` sit beside the recipe path rather
than replacing it, and `TableArtifactMetadata.producer_kind` (`tool` | `script`) is what
keeps the two namespaces from blurring.

`metadata.json` is now written, as section 3 asked: the table's `ArtifactRef` with its
sha256, the producer, the run, row count, period column and window, the resolved columns
with their units and aggregation rules, series ids, snapshot ids, and a five-row
`preview`.

**`preview` lives on the metadata, not on `ArtifactRef`.** Section 3 puts it on the ref,
but the built ref is also used for evidence files, where a preview means nothing, and it
is serialised into `result.json`, where an added field would change bytes other artifacts
already pin by hash.

Behaviour held to the recipe path, deliberately: same artifact id on a continuation,
version + 1, parent recorded, an existing version directory refused rather than
overwritten, the write atomic through `runtime/tmp`, and the table's sha256 checked on
the way back in. A `NULL` is written as an empty field and read back as `None` -- never
`0`, never the text `None`. These tables carry a period string and numbers, so an empty
field is unambiguous; a table that legitimately stored an empty string would need a
different encoding, and the reader refuses to guess one into existence.

The Lakehouse tool publishes inside its handler, so a store failure -- which declares an
`error_code` like any library refusal -- comes back through the same envelope as a
catalog refusal instead of escaping as an exception.

## 5k. Reading in two phases, writing in one (15 Sept 2026)

`ALLOWED_ACTIONS` has permitted `lakehouse` in `SERIES_GROUNDING` and
`RECIPE_EXECUTION` since W1, and nothing called it. Wiring it raised a question the
action table cannot express: both phases may **run** the tool, only one may **write**.

Grounding is exploration, and many of its honest answers are refusals -- not registered,
reviewer-rejected, outside coverage. A grounding call that published would leave a
version directory behind for every rejected idea, and leave an artifact id a later step
could cite as though it had been planned. Nothing would look wrong until someone asked
which step produced `v0001`.

So `orchestration/materialise.py` holds the rule, the way `inspection.py` holds
`inspect_artifact`'s: one place to read it, one place to attack it. `RECIPE_EXECUTION` is
`PUBLISHING_PHASE`; a store passed in any other phase is a `PhaseViolation`.

That violation **raises** rather than returning a refusal in the envelope, and the
distinction is the point. A catalog refusal is something the planner can repair by asking
differently. A write attempted in the wrong phase is our own protocol error, no rephrasing
fixes it, and the envelope is not the place to make it look routine.

A refused call in the publishing phase writes nothing: the table is built before it is
published, so a refusal never reaches the store.

## 5l. Web discovery and document boundary as built (16 Sept 2026)

`web_search` and `web_url` now use the same `ToolResult` boundary as Lakehouse; there is
no second agent runtime or dispatcher. Four public schemas were added:
`WebSearchArgs`, `WebUrlArgs`, `SearchCandidate`, and `SourceLocation`.
`ArtifactRef.kind` gained the backwards-compatible `document` value.

The phase split is strict: `web_search` is allowed only in `SERIES_GROUNDING`, and
`web_url` only in `RECIPE_EXECUTION`. Search returns at most five typed candidates and
sets neither `sources` nor `evidence_ids`; a candidate becomes a source only after a
full `web_url` fetch. An unconfigured live backend returns
`inconclusive/search_backend_unavailable`. The deterministic fixture backend is for
tests and does not make Web Search a released capability.

`SafeFetcher` permits public HTTPS GET only, uses no cookies or credentials, resolves
and rejects every non-global address, pins the inspected IP for TLS, and rechecks every
redirect. Its ceilings are two redirects, 15 seconds, 10 MiB transferred and 25 MiB
expanded; constructed limits may only lower these values. Local HTTP is possible only
for an exact URL with an injected test transport, so Q19's fixture cannot relax the
production policy. MIME disagreement and unsafe redirects are explicit refusals.

The parser registry covers static HTML/text, `.xlsx`/`.xls`, PDF and images. HTML
extracts visible text, tables and links without JavaScript. `.xlsx` is read with a
bounded ZIP/XML parser; formulas become null, and macros/external links are never run.
Old `.xls` and PDF readers are declared in the `web` optional dependency group. Images
are dimension-checked before OCR; MIA Unlimited-OCR receives a data URL made from the
validated bytes, never the remote URL. Deterministic parsing runs in a keyless,
socket-denied subprocess with CPU, memory, file-descriptor and wall-clock limits.

`web_url` atomically publishes the raw bytes as immutable `document.bin`, plus
`extraction.json` and `metadata.json`. The metadata binds URL, raw SHA-256, fetch time
and extraction method. Extracted Excel cells retain `sheet!cell`; PDF text retains page
markers. This document artifact is not itself a verified numeric claim and therefore
does not populate `evidence_ids`. Q17-Q19 still need their registered recipe/evidence
binding and live acceptance smoke before W4 can close.

The web verification helpers already pin three refusal rules: an end-of-period stock
cannot answer a new-lending flow request; OCR and lakehouse mismatches retain both
values; and values with different unit, currency or measure type cannot be compared.

## 6. Per-tool minimum I/O (v1)

| Tool | Input (beyond common fields) | Produces |
|---|---|---|
| Lakehouse | catalog query or plan steps, optional base `ArtifactRef` | table artifact |
| Web URL Agent | exactly one of `url`/`candidate_id`, expected content hint | immutable `document` artifact + parsed extraction; source URL/hash/location metadata |
| Web Search | query, optional date range/source policy, max results ≤ 5 | candidate metadata only; no artifact, source or evidence |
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
