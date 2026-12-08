# Task 003: models

Status: todo   Model: sonnet   Turns: 45

## Goal
Hide the model behind one small interface so tests use a fake and real runs use a command line tool such as `claude -p`.

## Scope
- `evalkit/models.py` (new): frozen dataclass `Completion(text: str, seconds: float)`; `class ModelError(Exception)`;
  `Protocol Model` with `name: str` and `complete(prompt: str) -> Completion`;
  `FakeModel(answers: dict[str, str], default: str | None = None, name: str = "fake")`;
  `CommandModel(argv: Sequence[str], timeout: float = 120.0, name: str | None = None)`
- `tests/test_models.py` (new)

## Do not touch
- `evalkit/cases.py`, `evalkit/checks.py` and their tests

## Acceptance criteria
1. `FakeModel.complete` returns the answer registered for the exact prompt; without one it returns `default`; with neither it raises `ModelError` naming the prompt.
2. `FakeModel` also accepts a callable in place of a string answer (called with the prompt) and records every prompt in a list `calls`.
3. `CommandModel` runs `argv` with the prompt on stdin (no shell) and returns its stdout with trailing whitespace stripped as the text; `seconds` is the measured wall time.
4. A non-zero exit raises `ModelError` whose message has the exit code and the first 200 characters of stderr.
5. A run longer than `timeout` seconds raises `ModelError` saying it timed out, and the process is killed.
6. A command that does not exist raises `ModelError` (not `FileNotFoundError`).
7. `CommandModel.name` defaults to the executable name of `argv[0]` without directory or extension.
Tests for `CommandModel` use small `python -c` commands through `sys.executable`, never a real model.

## Tests
Each criterion has its own test in `tests/test_models.py`.
