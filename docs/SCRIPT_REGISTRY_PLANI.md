# Script registry: as-built specification

State: 19 September 2026. This file was the registry *plan* of 13 September (Kadir, `208d81c`,
`7bb9cd7`, `46232e8`). About two thirds of that plan was never built; the text below states what
the code does. The old text is in git (`git show 4f8ed95:docs/SCRIPT_REGISTRY_PLANI.md`). Code:
`src/peanottsmor/scripts/spec.py`, `src/peanottsmor/scripts/registry.py`, `config/scripts/`.

## 1. Two namespaces

1. Public `ToolName` is closed to six values: `lakehouse`, `web_search`, `web_url`, `anomaly`,
   `causality`, `change_detection` (`contracts/tool.py`).
2. `script_id` is a separate, single namespace for every internal executable. A script id never
   appears in `ToolResult.tool_name`, and there are never two canonical names for one concept.

## 2. One registry

All internal executables register in one `ScriptRegistry` keyed by `(script_id, version)`. There
is no second registry. `kind` is `recipe | operator | workflow` and decides the handler shape
(`RegisteredScript`, `RegisteredOperator`, `RegisteredWorkflow`), because the handlers take
different arguments: a recipe takes an `ExecutionContext`, an operator takes a table, a workflow
returns plan steps.

- **Identity.** `ScriptRef`: id pattern `^[a-z][a-z0-9_]*$`, exact semver, no `latest`, no silent
  fallback to another version. A duplicate key raises `RegistryError` at startup.
- **Spec.** `ScriptSpec` is frozen with `extra="forbid"`. Today `lifecycle` is only `stable`,
  `audience` only `planner`, `allowed_phases` only `("recipe_execution",)`. `name_tr` needs at
  least 3 characters and `description_tr` at least 20. Every selectable entry also names one
  closed public tool, `core | finance` domain, input kind and non-empty capability categories.
  `requires_active_artifact` must agree with the input kind and is always false for operators.
- **Parameters.** `parameters_schema` is never hand-written. It is
  `Params.model_json_schema(mode="validation")`, and every Params model uses `extra="forbid"`.
- **Selector menu.** `registry.selectable()` returns recipes and workflows. Operators are never
  selectable; `descriptors()` defaults to recipes only. Operators are composed by pipeline recipes,
  by the workflow, or through the recipe `apply_operator_to_active_table`.
- **Candidate narrowing experiment.** `llm/routing.py` uses only high-confidence public-tool words
  and explicit active-table continuation wording. Conflicting or mixed-kind hints keep the full
  menu; an empty filter falls back to the full menu. Full/narrow probes still use exactly one model
  call. The first live gate did not pass, so production `registry.selectable()` remains unfiltered.
- **Lookup refuses the wrong kind.** `lookup()` refuses an operator and `lookup_operator()`
  refuses a recipe.
- **Workflows.** A workflow is selectable but runs only through its code-owned
  `build_steps(params)`, which returns `RecipePlanStep`s. It is never one composite handler.
- `require_mvp_composition()` fails startup if one of the Q01, Q02, Q03-KFE, Q05, Q13, Q14, Q15
  or Q21 recipes is missing.

## 3. Generated file

`config/scripts/registry.v1.json` is `{schema_version: "1.0", scripts: [...]}` and lists every
kind plus its routing metadata. Today: 30 entries (23 recipes, 6 operators, 1 workflow), all `1.0.0`. It is written with
`canonical_json` (sorted keys, `ensure_ascii=False`, indent 2, `allow_nan=False`, LF, one trailing
newline), atomically, with no `generated_at` and no absolute paths. `.gitattributes` pins
`config/scripts/*.json text eol=lf`.
`tests/test_mvp_recipes.py::test_registry_lists_every_selectable_recipe_and_exports_deterministically`
compares the committed file byte for byte and hard-codes the sorted list of recipe ids. There is no
CI; that test is the gate.

There is no CLI to regenerate it. From Python:

```python
from pathlib import Path
from peanottsmor.scripts.registry import build_registry, export_registry, export_registry_schema

export_registry(build_registry(), Path("config/scripts/registry.v1.json"))
export_registry_schema(Path("config/scripts/registry.v1.schema.json"))
```

## 4. Registering a new recipe

All of these go in one commit (script id, verifier closure and registry export together):

1. A module in `analytics/recipes/` with `SCRIPT_REF`, a Params model and a handler.
2. A `RegisteredScript` entry in `scripts/registry.py::build_registry()`.
3. An `orchestration/engine.py::PLAN_TEMPLATES[script_id]` entry with verifier and requirement ids.
4. The verifiers and their closure in `verification/registry.py`. A verifier restates the formula;
   it does not import the recipe. One that cannot fail yet goes to `PENDING_VERIFIERS` with a
   reason.
5. A branch in `evidence/claims.py::render_verified_payload`, or an entry in `ANALYTICS_RENDERERS`.
   Without it every orchestrated run ends in `verifier_not_registered` or
   `claim_rendering_blocked`.
6. Regenerate `registry.v1.json`; update the id list in `tests/test_mvp_recipes.py`.
7. Positive and near-miss cases in `tests/fixtures/mia_selector_variants.json` and
   `mia_selector_negative_variants.json` (or an `UNMEASURED_RECIPES` entry with a reason), then a
   live measurement. Registry growth itself costs routing accuracy
   (selector fixtures pin this), so prefer extending a generic recipe to adding one.

These central edit points are what the planned core/finance split (Faz 4) wants to replace with a
single `RecipeDefinition` registration; see [OPEN_WORK.md](OPEN_WORK.md).

## 5. Versioning

Nothing has moved off `1.0.0`. The rule: a description fix is a patch; an optional,
backward-compatible parameter is a minor; a removed or renamed parameter, or a change of type or
meaning, is a major. Published artifacts record the exact version that produced them.

## 6. Planned on 13 September and not built

`ToolSpec` with `entry_script_ref` (the public tools in `tools/*.py` are thin adapters with no
registry entry); `PrimitiveSpec` and `CommandSpec`; a typed `input_requirements` table
(preconditions live in recipes, `lakehouse/binding.py` and `validation/dataset.py`);
`experimental` / `deprecated` lifecycles; `timeout_seconds`, `tags`; deriving
`orchestration/phases.py::ALLOWED_ACTIONS` from the registry with an `ActionKey` and a
`phase_matrix` in the JSON (the table is hand-written and TOOL_CONTRACT §5c documents it); the file
layout `tools/registry.py`, `tools/export_schema.py`, `contracts/executable.py`; registered
primitives such as `resample`, `align`, `join_left`, `rank_provinces` (the project shipped
per-question recipes, six generic operators and the generic continuation recipes instead).
