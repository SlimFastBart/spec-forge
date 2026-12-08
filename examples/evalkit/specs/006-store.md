# Task 006: saving runs

Status: todo   Model: sonnet   Turns: 45

## Goal
Keep the result of a run on disk so runs can be compared later. Tasks 001 to 005 exist and are merged (the result type is `CaseResult` in `evalkit/runner.py`).

## Scope
- `evalkit/store.py` (new): frozen dataclass `Run(run_id: str, model: str, started: str, results: tuple[CaseResult, ...], meta: dict[str, str])`;
  `new_run_id(now: datetime, model: str) -> str`; `save_run(run: Run, directory: Path) -> Path`; `load_run(path: Path) -> Run`
- `tests/test_store.py` (new)

## Do not touch
- the modules of tasks 001 to 005 and their tests

## Acceptance criteria
1. `new_run_id` is `YYYYMMDD-HHMMSS-<slug>` where the slug is the model name lower-cased with every run of characters outside `a-z0-9` replaced by one `-` and trimmed of `-`.
2. `save_run` writes `<directory>/<run_id>.json` (creating the directory), pretty-printed with 2-space indent and a final newline, and returns the path.
3. The file has a top-level integer `"schema": 1` next to `run_id`, `model`, `started`, `meta` and `results`.
4. `load_run(save_run(run, d)) == run` for a run with passed, failed and errored results, including checks details.
5. `load_run` of a file with another `schema` number raises `ValueError` saying which schema it found.
6. `load_run` of a file that is not valid JSON or lacks a field raises `ValueError` naming the file.
7. `save_run` never overwrites: if the file exists it raises `FileExistsError`.

## Tests
Each criterion has its own test in `tests/test_store.py`, using `tmp_path`.
