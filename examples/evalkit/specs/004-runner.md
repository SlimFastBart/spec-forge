# Task 004: running a suite

Status: todo   Model: sonnet   Turns: 45

## Goal
Run every case through a model and apply its checks. Tasks 001 to 003 (`cases`, `checks`, `models`) exist and are merged.

## Scope
- `evalkit/runner.py` (new): frozen dataclass `CaseResult(case_id: str, attempt: int, output: str | None, error: str | None, seconds: float, checks: tuple[CheckResult, ...])`
  with the property `passed` (no error, at least one check, and every check passed);
  `run_suite(cases: Sequence[Case], model: Model, *, repeats: int = 1, workers: int = 1) -> list[CaseResult]`
- `tests/test_runner.py` (new)

## Do not touch
- the modules of tasks 001 to 003 and their tests

## Acceptance criteria
1. For each case and each attempt (1..repeats) the model is called once with the case prompt, and each of the case's checks runs on the output.
2. Results are ordered by case order, then attempt, whatever the worker count.
3. With `workers > 1` the calls run in parallel threads (a test proves that two slow calls overlap), and the worker count never exceeds the number of jobs.
4. A `ModelError` becomes a result with `error` set to its message, `output` None and no checks; the suite goes on with the next case.
5. Any other exception from the model is not caught.
6. A case without checks has `passed == False` (nothing was verified) and its result `error` is None.
7. `repeats < 1` or `workers < 1` raises `ValueError`.
8. `seconds` is the completion's `seconds` (0.0 when there was an error).

## Tests
Each criterion has its own test in `tests/test_runner.py`, using `FakeModel`.
