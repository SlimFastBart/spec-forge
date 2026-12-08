# Task 002: deterministic checks

Status: todo   Model: sonnet   Turns: 45

## Goal
Judge a model answer with simple rules. Task 001 (`evalkit/cases.py`) exists and is merged; a check is the dict found in `Case.checks`.

## Scope
- `evalkit/checks.py` (new): frozen dataclass `CheckResult(passed: bool, detail: str)` and
  `run_check(check: dict[str, object], output: str) -> CheckResult`
- `tests/test_checks.py` (new)

## Do not touch
- `evalkit/cases.py` and its tests

## Acceptance criteria
1. `{"type": "contains", "value": "x"}` passes when `x` occurs in the output; `"ignore_case": true` makes it case-insensitive.
2. `not_contains` is the opposite of `contains`, with the same `ignore_case` option.
3. `regex` passes when `re.search(value, output)` finds a match; an invalid pattern gives a failed result whose detail says so (no exception).
4. `max_chars` passes when `len(output) <= value`; `min_chars` when `len(output) >= value`.
5. `json_valid` passes when the output parses as JSON, after removing one surrounding Markdown code fence (a line starting with three backticks, optionally followed by `json`, and a closing line of three backticks).
6. `json_field` takes `path` (dot-separated, list indexes allowed: `items.0.name`) and `equals`; passes when the parsed JSON has that value there.
   Not valid JSON or a missing path gives a failed result with a clear detail.
7. An unknown `type` or a missing required key gives a failed result whose detail names the problem; `run_check` never raises.
8. A failed result's detail always says what was expected and what was found (shortened to at most 80 characters of the output).

## Tests
Each criterion has its own test in `tests/test_checks.py`.
