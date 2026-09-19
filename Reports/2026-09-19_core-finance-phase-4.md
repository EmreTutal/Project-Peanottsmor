# Core / finance Phase 4 separation

**Date:** 2026-09-19   **Owner:** Kadir   **Status:** done

## What it does now

The runtime has one declarative contract for every selectable recipe and no longer decides claim rendering, verified-value extraction or plan wiring through central recipe-id branches. Finance recipes, verifier implementations and column semantics are physically owned by `domains/finance/`; the generic core still runs the synthetic energy domain without finance data or imports. KFE, Q21 and the generic catalog append preserve the same outputs through one shared append primitive.

## How it works

1. Each of the 23 selectable recipes enters the registry as a complete `RecipeDefinition` containing execution, planning, verification and publication metadata.
2. The engine projects its one-step plan templates from those registered definitions instead of maintaining a second hand-written plan dictionary.
3. Verification calls the definition's verified-value extractor and claim publication calls its renderer, caveat provider, verifier selector and allowed result statuses.
4. Registry capability categories generate the useful part of an unsupported-question refusal without exposing script identifiers or a hard-coded finance menu.
5. Finance column semantics load from `config/domains/finance/column_semantics.json` through the domain-neutral resolver.
6. Fifteen finance recipe modules and twelve finance verifier modules live under `domains/finance/`; historical import paths alias the same module objects for compatibility.
7. The generic catalog append, KFE and Q21 call one keyed append primitive that refuses overwrite and missing cells while preserving every parent value and row order.
8. An import-graph canary and the existing non-finance energy chain prevent the generic core from acquiring a reverse dependency on finance.

## How we know it works

- Definition tests reject duplicate identities, schema drift, missing handlers/extractors/renderers/caveats/categories/statuses and prove every plan template matches its registered definition.
- Claim and verification tests prove publication still depends only on independently verified values and that the two former central functions contain no recipe-id switch.
- Q03, Q21 and append tests pin parent-cell preservation, source equality, summary values and overwrite/gap refusals.
- The energy canary runs table creation, catalog append, percentage change and anomaly detection in a temporary repository containing no finance dataset.
- Full suite before the final test-only alias canary: **1513 passed, 6 skipped, 363 subtests passed**; the final domain-canary file then passed **5/5**.
- Rerun with `.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --basetemp .pytest-tmp-faz4-final`.

## What it does not do

- Historical finance import paths are retained as module aliases; removing them is a later breaking cleanup, not part of this phase.
- Finance recipe publication contracts are collected in the finance domain's `definitions.py`; adding a finance recipe still requires registering that domain contract.
- This phase does not add a new product domain or broaden the selector's supported questions.
- The six skipped tests require optional live/external conditions and are not treated as successful executions.

## How to show it

Run `tests/test_domain_canary.py`, then point to the temporary energy-only repository completing the real generic chain. Open `domains/finance/` beside `analytics/primitives/append_series.py`, then run `tests/test_recipe_definitions.py` to show that plan, verifier and claim metadata all come from the same recipe records.

## Decisions worth knowing

- Compatibility files alias the canonical module object, rather than copying exports, so existing monkeypatches and private test imports keep working.
- `INCONCLUSIVE` publication permission is recipe metadata, not an analytics script-id exception in the claim layer.
- Composition roots may import finance; reusable core modules may not, and an AST canary enforces that direction.
- The append primitive owns preservation and completeness only; source resolution and domain-specific error wording stay with the caller.

## Files

- Contract and registry: `src/peanottsmor/scripts/spec.py`, `src/peanottsmor/scripts/registry.py`
- Core projection/publication: `src/peanottsmor/orchestration/engine.py`, `src/peanottsmor/verification/registry.py`, `src/peanottsmor/evidence/claims.py`
- Finance domain: `src/peanottsmor/domains/finance/`, `config/domains/finance/column_semantics.json`
- Shared append: `src/peanottsmor/analytics/primitives/append_series.py`
- Gates: `tests/test_recipe_definitions.py`, `tests/test_domain_canary.py`, `tests/test_append_series_primitive.py`
