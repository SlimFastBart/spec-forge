# Task 002: run one turn

Status: todo   Model: sonnet   Turns: 50

## Goal
Run one chat turn through the `claude` command line tool and yield the events as they arrive. Task 001 (`specdesk/stream.py`) exists and is merged.

## Scope
- `specdesk/runner.py` (new): `class ClaudeError(Exception)`;
  `build_argv(base: Sequence[str], resume: str | None) -> list[str]`;
  `run_turn(prompt: str, *, base: Sequence[str] = ("claude",), resume: str | None = None, cwd: Path | None = None, timeout: float = 300.0) -> Iterator[StreamEvent]`
- `tests/test_runner.py` (new). Tests use a small fake `claude` written to `tmp_path` and run with `[sys.executable, str(script)]` as `base`; never a real model.
- `docs/DECISIONS.md`: append an entry when the task makes a design decision (project rule); no other change to existing docs

## Do not touch
- `specdesk/stream.py` and its tests

## Acceptance criteria
1. `build_argv` returns `base` + `-p --output-format stream-json --verbose --include-partial-messages`, and `--resume ID` after them only when `resume` is given.
2. `run_turn` starts the process without a shell, writes the prompt to its stdin (UTF-8) and closes it, then yields the `StreamEvent` of every stdout line for which `parse_line` returns one, in order and as soon as each line arrives (a test proves the first event is yielded before the process exits).
3. The process runs in `cwd` when given.
4. An exit code other than 0 raises `ClaudeError` after the events were yielded; its message has the exit code and the last 200 characters of stderr.
5. When no `result` event was seen although the exit code is 0, `ClaudeError("no result from claude")` is raised.
6. A turn that runs longer than `timeout` seconds kills the process (and its children) and raises `ClaudeError` saying it timed out.
7. A command that does not exist raises `ClaudeError`, not `FileNotFoundError`.
8. Stderr is read without blocking the stdout loop (a fake that writes a lot to stderr before stdout still finishes).
9. `base[0]` is resolved with `shutil.which` before the process starts, so a Windows `claude.cmd` wrapper is found; a command `which` cannot find raises `ClaudeError` (same as criterion 7). A test puts a script named like the command on `PATH` (use `monkeypatch.setenv`) and runs it by bare name.

## Tests
Each criterion has its own test in `tests/test_runner.py`.
