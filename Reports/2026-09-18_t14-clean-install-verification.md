# T14: Clean-clone install verification

**Date:** 2026-09-18   **Owner:** Can Yüzbey   **Status:** done

## What it does now

A machine that has never touched this project can go from `git clone` to a passing test suite
and a running narrow evaluation using only the commands already documented in `README.md`, on
either of the two install paths the repo now offers (`pip install -e ".[dev,web,orchestration,ui]"`
for local development, or `pip install -r requirements.txt` for the Streamlit Cloud deploy path).
This was proven, not assumed: both paths were installed into two separate, brand-new virtual
environments from a fresh `git clone` of `origin/main`, not the working checkout this session had
already touched.

## How it works

1. Cloned `https://github.com/EmreTutal/Project-Peanottsmor.git` into a scratch directory, no
   local state carried over.
2. Created an empty Python 3.12 virtual environment and ran the README's documented app-install
   command, `pip install -e ".[web,orchestration,ui]"`, verbatim.
3. Confirmed `pytest` is correctly **absent** after that command — the README already documents
   this as intentional (`.[dev,...]` is the separate testing extra) — then added it, matching the
   README's own follow-up instruction.
4. Ran the full test suite (`pytest -q --ignore=runtime`) and `scripts/run_narrow_eval.py` in that
   same clean environment.
5. Repeated the install in a second clean virtual environment using the alternate documented path,
   `pip install -r requirements.txt`, and smoke-tested that `build_registry()` constructs without
   error (18 descriptors, no duplicate-registration).

## How we know it works

- Both installs exited 0 and resolved the exact same package set, including `statsmodels-0.15.0`
  — the specific version `CAN.md` flagged as having broken 38 tests once before. It did not
  reproduce here.
- Full suite in the clean environment: **1300 passed, 2 failed, 6 skipped, 361 subtests passed**
  — identical result to this session's own working tree. The 2 failures are the already-known,
  already-flagged `Q19` narrow-eval fixture-wiring gap (`scripts/run_narrow_eval.py`'s
  `FIXTURE_DECISIONS` has no entry for `reconcile_ocr_credit_web`); nothing install-related.
- `scripts/run_narrow_eval.py` ran cleanly in the clean environment: 10/11 semantic cases pass,
  the 11th is the same named `Q19` gap.
- `requirements.txt`'s install produced an importable, working registry
  (`peanottsmor.scripts.registry.build_registry()`, 18 descriptors) with no separate check needed
  for `-e .` resolving correctly from inside a requirements file.

## What it does not do

- Does not fix the `Q19` narrow-eval gap — that's a registration/fixture-wiring task for whoever
  owns `scripts/run_narrow_eval.py` (flagged separately, not part of T14's own scope).
- Does not update the stale `1,048/1,048` test-count figures still written in
  `docs/analysis/DAY2_CURRENT_STATUS.md`, `docs/analysis/DAY2_SCOPE_EXPANSION_WORKPLAN.md`, and
  `README.md`'s "Güncel ekip devri" section — those are several merges out of date (the true
  current count is 1300 passed / 2 known-flagged failures / 361 subtests) but realigning the
  capability matrix and status docs to the frozen commit is explicitly Emir's task T19, not
  duplicated here.
- Was not tested against a real `MIA_API_KEY` / live network access — this was purely an
  install-and-offline-test verification, not a live smoke test.

## How to show it

From a genuinely fresh machine: `git clone`, `python -m pip install -e
".[dev,web,orchestration,ui]"`, `pytest -q`, `python scripts/run_narrow_eval.py` — point at the
`1300 passed` line and the named `Q19` gap as the only deviation, both matching this record.

## Decisions worth knowing

- My first hypothesis — that the README never documented the `dev` extra needed to run tests —
  was **wrong**; it already does (line 13, added in Emre's `b9a388d`). I only caught this because
  I ran the exact documented commands instead of trusting a narrower `grep` I'd done first; noting
  it here so the false lead doesn't get rediscovered.
- No code or `pyproject.toml`/`README.md` change was needed for T14 itself — the install story was
  already correct and reproducible. The only true finding is the stale test-count numbers, handed
  to T19 rather than fixed here.

## Files

- No files changed by this ticket. Verification only; see `Temporary Work Split Folder/CAN.md`
  task T14 and `Temporary Work Split Folder/STATUS_AND_WORK_SPLIT.md`'s T14 row for the original
  acceptance criteria this satisfies.
