# Architecture

## The loop in one picture

    spec file ──► queue row + run file ──► watcher ──► task branch + brief
                                                │
                                                ▼
                                        builder session (headless Claude Code)
                                                │
                       ┌────────────────────────┼────────────────────────┐
                       ▼                        ▼                        ▼
                 locked tests            verifier (read-only)     review (read-only)
                       └────────────────────────┬────────────────────────┘
                                                ▼
                                    verdict: GREEN / NEEDS-EYES / RED
                                                │
                              RED + capability cause ──► one escalation (bigger model)
                                                │
                                                ▼
                                    report, queue row, merge to batch branch

Every arrow is a file write or a process exit. That is what makes the loop restartable.

## State

| Kind | Where (inside the target project) | Written by |
|------|-----------------------------------|-----------|
| Task spec | `Docs/Tasks/NNN-name.md` | the planner or the maintainer |
| Queue rows | `Docs/Tasks/QUEUE.md` (status, verdict, note) | the loop |
| Job request | `.spec-forge/inbox/NNN.run`, moved to `inbox/done/` when taken (`.consumed`, or `.interrupted` after a crash) | the planner; the loop |
| Live status | `.spec-forge/agent_status.txt` (`RUNNING 001`, `DONE 001 green (exit 0)`) | the loop |
| Events | `.spec-forge/events.jsonl` (`job_started`, `job_finished`, `job_interrupted`) | the loop |
| Run logs | `Docs/Reports/run-NNN.log`, `review-run-NNN.log`, `verify-run-NNN.log` (stream-json) | the claude sessions |
| Report | `Docs/Reports/NNN.md` with `## Review` and `## Verifier` sections | builder, completed by the pipeline |
| Project profile | `spec-forge.json` (verify command, builder, limits, `commitIgnore`, `timeoutMinutes`) | the maintainer |
| Session file | the profile's `settings` file: review, verifier, test author, file markers | the maintainer |

Unknown keys in `spec-forge.json` and `projects.json` are errors (DECISIONS 132).

## Components (`src/spec_forge/`)

The loop and what it calls, in the order a job meets them:

- **Entry points**: `cli.py` (the `spec-forge` command), `watch_cli.py` (one project), `coordinator_cli.py` and
  `coordinator_loop.py` (several projects, slots and a combined limit sample), `dashboard.py`, `scout_cli.py`,
  `eval_run.py`.
- **Loop** (`loop.py`, `tick.py`, `inbox.py`): per tick, decide whether to start a job (limit guard, queue order,
  dependencies, hold), write the status line and QUEUE row, recover a job a dead agent left `RUNNING`
  (`recover_interrupted`), append events.
- **Limit guard** (`limit_guard.py`, `limit_samples.py`): reads `rate_limit_event` samples from the run logs;
  never starts a job near the five-hour or weekly limit.
- **Model policy** (`model_policy.py`): weighted rules pick the model; one escalation for capability failures.
- **Pipeline** (`pipeline.py`): test author (optional), builder, verify command, commit, review, verifier, one
  outcome word. `start.py` builds the builder call (`brief.py` writes the prompt, `runner.py` runs claude and kills
  the whole process tree at the time limit).
- **Review and verifier** (`review.py`, `review_run.py`, `verifier.py`, `verifier_run.py`, `job_review.py`): scripted
  audit of the report against the spec's criteria plus a read-only claude session each. A RED report skips the review.
- **Answers to the review** (`answer_round.py`, optional): the author fixes or answers every finding once, the verify
  command runs, a second review follows; what a person has to decide goes to the top of the report.
- **Test author and red gate** (`test_author.py`, `author_run.py`, `author_gate.py`, `red_gate.py`, `scenarios.py`,
  `scenario_quality.py`): scenario files written before the builder, locked by sha256. Written for the game
  project; not yet run live on a plain project.
- **Git** (`branch.py` and friends, `merge_*.py`, `task_merge.py`, `housekeeping.py`): task branches, commits
  (minus `commitIgnore`), the merge agent's library. Nothing here pushes, resets or rebases.
- **Scout** (`scout.py`, `scout_knowledge.py`, `scout_cli.py`): answers "where is X" from a knowledge cache.
- **Files and parsing** (`queue_*.py`, `verdicts.py`, `lint.py`, `file_blocks.py`, `md_table.py`, `locks.py`,
  `events.py`, `profile.py`, `commandline.py`): small pure modules with their own tests.

## Design choices that matter

- **Dependency injection.** The loop takes the clock, sleep, the job runner and the limit sample as arguments;
  tests run the real pipeline against a stub `claude` and temporary git repositories.
- **Bounded builder.** Allowed tools default to the verify command and read-only git; a headless session refuses
  everything else. The brief names the one test command.
- **Failure is visible.** A killed session leaves a log line and exit code 124; an interrupted job is marked failed
  and not restarted by itself; a bad config key stops the start with a message.
- **Account-wide limit.** The coordinator combines the samples of all projects (highest value per window) and
  grants slots, so two projects cannot both start at the edge of the limit.

## Known constraints

- The test-author step is unproven on a plain project.
- One verifier prompt still talks about screenshots (an engine-oriented wording from the port).
- The dashboard is read-only; queue actions are done with files and commands.
- The verify step is whatever the project's command is; the adapters (`adapters/`) only hold examples.

## Tests

`uv run pytest -q` (991 tests, about 70 s), `uv run ruff check src tests`, `uv run mypy` (also
`uv run mypy --platform win32`). CI runs them on Ubuntu and Windows. Tests that commit use a fixed git identity
(DECISIONS 128). Real-model runs are recorded by hand in `docs/FIRST-RUN.md` and by `spec-forge eval`.

Comments in the code that say "Port of core/x.ps1" refer to the PowerShell original, kept on the branch
`archive/powershell-core`.
