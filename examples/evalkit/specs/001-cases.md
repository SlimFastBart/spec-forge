# Task 001: test cases

Status: todo   Model: sonnet   Turns: 45

## Goal
Define what an evaluation case is and read a suite of cases from a JSONL file. This is the first step of `evalkit`, a small
harness that runs prompts through a model and checks the answers.

## Scope
- `evalkit/cases.py` (new): frozen dataclass `Case(id: str, prompt: str, checks: tuple[dict[str, object], ...], tags: tuple[str, ...])`
  and `load_cases(text: str) -> list[Case]`
- `tests/test_cases.py` (new)

## Do not touch
- everything else

## Acceptance criteria
1. `load_cases` reads JSON Lines: one JSON object per non-blank line with `id` (string), `prompt` (string) and optional
   `checks` (list of objects, default empty) and `tags` (list of strings, default empty).
2. Cases come back in file order; blank lines are skipped.
3. A line that is not valid JSON, is not an object, or misses `id` or `prompt` raises `ValueError` whose message contains the line number.
4. A duplicate `id` raises `ValueError` naming the id and the line number of the second occurrence.
5. Every check must be an object with a string `type`; otherwise `ValueError` with the line number.
6. Unknown top-level keys raise `ValueError` naming the key (typos must not pass silently).

## Tests
Each criterion has its own test in `tests/test_cases.py`.
