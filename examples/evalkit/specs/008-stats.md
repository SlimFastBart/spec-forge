# Task 008: confidence and flakiness

Status: todo   Model: sonnet   Turns: 45

## Goal
A pass rate from a few cases is noisy. Add an honest interval and flag cases that sometimes pass and sometimes fail across repeated attempts. Tasks 001 to 007 exist and are merged.

## Scope
- `evalkit/stats.py` (new): `wilson_interval(passes: int, total: int, z: float = 1.96) -> tuple[float, float]`;
  `flaky_cases(run: Run) -> tuple[str, ...]`; `significant_change(comparison: Comparison, baseline_total: int, candidate_total: int) -> bool`
- `tests/test_stats.py` (new)

## Do not touch
- the modules of tasks 001 to 007 and their tests

## Acceptance criteria
1. `wilson_interval` implements the Wilson score interval; `wilson_interval(8, 10)` is about `(0.490, 0.943)` (test with `pytest.approx`, abs 0.001) and is clamped to `[0, 1]`.
2. `wilson_interval(0, 0)` returns `(0.0, 1.0)`; `passes > total` or negative values raise `ValueError`.
3. `flaky_cases` returns the ids of cases with at least two attempts where some attempts passed and some failed, in case order; a case whose attempts all fail, or all pass, is not flaky; an errored attempt counts as a failed one.
4. `significant_change` is true only when the Wilson intervals of the two pass rates (computed from the rate and the totals) do not overlap.
5. With a total of 0 on either side `significant_change` is False.

## Tests
Each criterion has its own test in `tests/test_stats.py`.
