# Task 007: comparing two runs

Status: todo   Model: sonnet   Turns: 45

## Goal
Show what changed between two runs of the same suite, so a prompt or model change can be judged. Tasks 001 to 006 exist and are merged (`Run` is in `evalkit/store.py`).

## Scope
- `evalkit/compare.py` (new): frozen dataclass `Comparison` with `baseline: str`, `candidate: str`, `regressions`, `fixes`, `unchanged_pass`, `unchanged_fail` (each a tuple of case ids), `only_in_baseline`, `only_in_candidate`, `baseline_rate: float`, `candidate_rate: float`;
  `compare_runs(baseline: Run, candidate: Run) -> Comparison`
- `tests/test_compare.py` (new)

## Do not touch
- the modules of tasks 001 to 006 and their tests

## Acceptance criteria
1. A case's outcome in a run is "pass" when all its attempts passed, otherwise "fail" (use `CaseResult.passed`).
2. A regression is pass in the baseline and fail in the candidate; a fix is the reverse; the other two groups are unchanged.
3. Case ids present in only one run go to `only_in_baseline` or `only_in_candidate` and take no part in the other groups or in the rates.
4. The rates are the share of passing cases among the cases both runs have (0.0 when there are none).
5. Every group keeps the case order of the candidate run (baseline order for `only_in_baseline`).
6. `compare_runs` of a run with itself has no regressions and no fixes.

## Tests
Each criterion has its own test in `tests/test_compare.py`.
