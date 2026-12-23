# Decisions

Newest at the bottom. Each entry: context, decision, consequence. Add a new entry rather than editing an old one; mark an old one "superseded by NNN".

## 001: Separate repository, extracted from the original PowerShell agent

Context: the agent was built inside the a game project project and is useful for other projects too.
Decision: copy the agent into a new private repo (`SlimFastBart/spec-forge`). The original PowerShell agent stays as it is and keeps running that project.
Consequence: two copies diverge. original changes are not synced automatically. Improvements can be ported by hand with a note in this file.

## 002: Remove branding and history tags from code, keep behaviour

Context: names like "original" and comments like "task 621" only make sense in the old project.
Decision: rename runtime labels and file names, remove the dead dashboard launcher, strip history tags from comment lines. No logic change.
Consequence: about 800 "task NNN" references remain in strings and docs. They are removed as the code is touched, not in one sweep.

## 003: Documentation in the repo is the memory

Context: chat history does not survive a `/clear` or a week's break.
Decision: rules in `CLAUDE.md`, design in `ARCHITECTURE.md`, decisions here, plan in `ROADMAP.md`, learning notes in `LEARNING.md`. A session starts by reading them.
Consequence: every decision costs one entry. This is slower and keeps the work readable.

## 004: Windows-only until the coordination model is settled

Context: the watcher uses PowerShell and Win32 APIs. A web project may run on Linux.
Decision: keep PowerShell for now. Do not port until the coordination design (ROADMAP phase 2) is written down.
Consequence: a port to Node or Python is a separate phase, and some design choices must be made with it in mind (file state, no global state).

## 005: Several projects in parallel need a coordinator (proposed)

Context: one usage limit covers the whole account. Each watcher reads limit samples on its own.
Decision (proposed, not implemented): one coordinator process owns the limit view and hands out job slots. Each project keeps its own watcher and worktree.
Consequence: a new component and a lock protocol. Phase 2 of the roadmap covers it.

## 006: Tests run on Windows PowerShell 5.1, not PowerShell 7

Context: the agent runs on Windows PowerShell 5.1 (`powershell.exe`). A test runner that needs PowerShell 7 would test a different runtime than the one in use.
Decision: Pester 5 on `powershell.exe`. Code must avoid PowerShell 7-only syntax (ternary, `??`, `&&`/`||` chains).
Consequence: CI and local runs use the same shell. Revisit if the coordinator moves to Node or Python (DECISIONS 004).

## 007: Test pure helpers by loading them from the AST

Context: the QUEUE row helpers live in `core/progress_lib.ps1`, a large file with top-level code. Dot-sourcing it in a test would run the whole library.
Decision: parse the file with the PowerShell AST and define only the named functions in the test's scope. No change to `core/` for this step. The characterization tests describe current behaviour (they passed without any code change).
Consequence: tests stay coupled to function names; a rename breaks them loudly, which is the intended effect. Moving pure helpers into their own files is a later step in phase 1.

## 008: The end-to-end self-test is run by a Pester wrapper, not rewritten

Context: `core/pipeline_selftest.ps1` already drives the real watcher through 12 cases on a throw-away git repo (about 30 s). Rewriting it as Pester would mean rebuilding timing-sensitive steps in a new form, with no proof that the new form checks the same things.
Decision: `tests/pipeline_selftest.Tests.ps1` runs the script and checks its result: all 12 cases PASS and exit 0; with `-Break c` exactly case c FAILs and the exit code is 1. The test is tagged `Slow`; `Invoke-Pester tests -ExcludeTag Slow` skips it. No change to `core/`.
Consequence: the wrapper is only as good as the script's own cases. Splitting the cases into separate Pester tests is a later step, when a case needs a finer check than PASS or FAIL. The `-Break c` run is the proof that the wrapper would notice a real break.

## 009: Port the agent to Python (Maintainer choice, 2026-12-03)

Context: DECISIONS 004 kept PowerShell until the coordination design was written. the maintainer wants the project to build AI engineering experience, and Python is the working language of that field (SDKs, agent frameworks, evals, job postings). PowerShell runs only on Windows and is rarely used by AI teams.
Decision: the spec-forge core moves to Python, starting in phase 2. Pure modules move first, one at a time (model policy, queue rows, verdicts, limit guard), each with a pytest test that passes against the same cases as its Pester test. Adapters (unreal, godot, web) stay separate. The original PowerShell agent in the original agent is not touched.
Consequence: Pester tests stay as the reference until each module is ported; they are removed only after the pytest twin passes. DECISIONS 004 stays as history; this entry replaces its blocker. Phase 2 can start with the coordinator once the first pure module is ported.

## 010: Python toolchain for the port

Context: DECISIONS 009 moves the agent core to Python. the maintainer chose the toolchain from a comparison of the options.
Decision: uv (Python, venv, pyproject.toml, uv.lock); pytest for tests; ruff for lint and format; mypy for types; dataclasses for data models; filelock for file locks (from phase 2); argparse for the CLI and http.server for the dashboard at first. Add pydantic, typer or FastAPI only when a module needs them and a decision entry says why.
Consequence: a small dependency set. Each module starts as a dataclass with type hints, passes mypy and ruff, and has a pytest file. The Pester tests stay until their Python twin passes.

## 011: First Python module is model policy; layout and how it is tested

Context: DECISIONS 009 and 010 set the port and the toolchain. The first pure module is the model policy (`Select-Model`, the ceiling, the escalation ladder, the builder setting).
Decision: the package is `src/spec_forge/`, tests are `tests/python/` (pytest collects only there, so the Pester files in `tests/` do not clash). `model_policy.py` ports the functions the Pester tests cover (21 pytest cases against the real `defaults/model_policy.json`). The rule predicates are named functions in a dict, not lambdas, so they can be read and tested. `select_builder_model` takes only the setting: the PowerShell version kept two unused parameters "for callers", and the port does not carry them. The Pester files stay until this port has run for a while; then they are removed in one commit.
Consequence: `uv run pytest`, `uv run mypy` (strict) and `uv run ruff check` must pass before a commit. A mutation (`o >= s` to `o > s`) fails one test, so the port is checked the same way as the PowerShell code.

## 012: Queue row helpers ported; Test-QueueRow is renamed is_queue_row_valid

Context: the QUEUE row helpers (Get-QueueCells, Format-QueueRow, Repair-QueueRow, Test-QueueRow) are the next pure module after the model policy (DECISIONS 011).
Decision: `src/spec_forge/queue_rows.py` ports them with 11 pytest cases (the same as tests/queue_rows.Tests.ps1). `Test-QueueRow` becomes `is_queue_row_valid`, because pytest collects any function named test_*. Case rules follow PowerShell: regexes ignore case where -match did, and equality checks stay exact where -ceq did.
Consequence: a rename is a line in the port's docstring; the Pester file keeps the old name until it is removed (DECISIONS 011). Mutation checks (RED status, pipe handling, status list) each fail a test.

## 013: Limit guard ported as check_limit_guard; Pester twins stay until removed

Context: Test-LimitGuard is the last pure function in the Phase 1 list. Like Test-QueueRow (DECISIONS 012), its PowerShell name starts with Test-, which pytest would collect in the module if it were named test_*.
Decision: `src/spec_forge/limit_guard.py` exposes `check_limit_guard` and `format_reset_time`, with 12 pytest cases (the 11 Pester cases plus one for the reset-time format). Sample and clock behave as in PowerShell: a missing reset is unknown and counts as still ahead; "until" is the later reset; a stale sample is probed once.
Consequence: the Phase 1 pure modules (model policy, queue rows, verdicts, limit guard) now have a Python port with 57 passing tests. The Pester files are removed in one commit after the Python side has run in the real watcher, not in the same change.

## 014: Read-only command line for the ported core; parity with PowerShell checked on the original queue

Context: the four ported modules (DECISIONS 011 to 013) had only unit tests. The question is whether they agree with the PowerShell code on real files.
Decision: `src/spec_forge/cli.py` gives four read-only commands: `queue` (check each row of a QUEUE file), `verdict` (one report), `limit` (would the guard block) and `builder` (the model for a setting). None of them writes a file; a test checks the queue file's hash before and after. Run as `PYTHONPATH=src python -m spec_forge.cli ...`.
Parity check (one-off, read-only, original game repo's Docs/Tasks/QUEUE.md with 734 lines): the Python `queue` command and the PowerShell Test-QueueRow / Repair-QueueRow give the same counts: 712 valid, 0 repairable, 13 invalid.
Finding (not fixed here, port keeps the behaviour): the 13 invalid rows have the verdict `ARCHIVED` (old backlog cleanup), which QUEUE_VERDICTS does not list, so both versions reject them. A decision is needed: accept `ARCHIVED` as a verdict, or treat archived rows as done. Changing it is a behaviour change and goes in its own entry.
Consequence: 64 Python tests now pass. The CLI is the way to compare the port with the PowerShell code on real files without running the watcher.

## 015: Local model via Ollama for free experiments (no paid API yet)

Context: the planned Q&A and eval project needs a language model. the maintainer does not want to spend money yet. Claude subscription tokens are not API access and share the usage limit the agent guards. The machine: RTX 3080 with 10 GB VRAM, 64 GB RAM.
Decision: Ollama 0.40.19 (installed with winget) on E:\Programs\Ollama, models in E:\Ollama\models (user environment variable OLLAMA_MODELS). Model qwen2.5:7b (Q4, 4.36 GB), which runs 100% on the GPU and gives about 80 tokens/s for short answers in steady state (about 8 tokens/s on the first call, which includes loading). Polish answers are correct. The project talks to the model through a provider interface, so a paid API can be added later without changing the code.
Consequence: nothing on C: except Ollama's log folder (0.1 MB). The embedding model and the 14B comparison are not pulled yet; each download needs the maintainer's confirmation.

## 016: Roadmap page reads the planning files; no second copy of the plan

Context: the maintainer wants to see the plan as a page. docs/ROADMAP.md and the state file already hold the plan and the state, and CLAUDE.md says the answer to "what did we do and what is queued" must come from files and git.
Decision: tools/build_roadmap.py reads docs/ROADMAP.md (phases, checkboxes, exit criteria), the state file (last session, queue, open questions) and the last 15 commits from git log, then writes docs/roadmap.html from tools/roadmap_template.html. It is standard library only; the output is self-contained; text goes in with textContent, and "</" is escaped in the embedded JSON.
Consequence: to change the page, edit ROADMAP.md and the state file and run the script. The checkbox syntax ("- [x]", "- [~]", "- [ ]" under a "## " heading, and "Exit criterion:" lines) is now a contract the parser relies on. The test tests/python/test_roadmap_page.py covers parsing, escaping and the real files. It was written with the builder, not before it; the builder does not change agent behaviour, so the fail-first rule does not apply to it.
## 017: Lock protocol: one JSON lock file per project, O_EXCL, stale after a timeout

Context: DECISIONS 010 planned filelock for phase 2. The phase needs one lock per project with a stale timeout, and the lock must be readable by a human.
Decision: `src/spec_forge/locks.py` writes one JSON file per project (project, pid, start time). Creation uses O_CREAT | O_EXCL, so two writers cannot both create the file. A lock older than the timeout, or one that cannot be read, is taken over. A lock is released only by the maintainer that holds it. No new dependency, so filelock is not added.
Consequence: a known race exists: two processes that find the same stale lock at the same moment can both remove it. The coordinator is the only process that takes these locks in this design, so the race does not occur; if a second taker appears, fix it first (for example by renaming the stale file before removing it). Tests (tests/python/test_locks.py) were written before the module and failed on import; they pass now.
## 018: Coordinator grants slots per tick from one limit sample; running jobs are not stopped yet

Context: the roadmap asks for one coordinator that owns the limit view and grants job slots, and for the coordinator to stop running jobs when a sample blocks. Stopping a job means process control in the watcher, which is still PowerShell (phase 3 and the watcher port come later).
Decision: `src/spec_forge/coordinator.py` `grant_slots` takes the projects in request order and one limit sample. It asks the existing limit guard once. If the guard blocks or wants a probe, nothing is granted. Otherwise a project with a fresh lock gets "already running", a full slot count gets "no free slot", and a free slot is taken with a lock. Tests: tests/python/test_coordinator.py (written first; failed on import before the module existed).
Consequence: the roadmap item for the coordinator stays partly open. Still missing: the loop that runs ticks, and stopping running jobs when a sample blocks (exit criterion of phase 2). The item "two projects finish one task each" needs the watcher per project, so it is not done here either.
## 019: The whole core moves to Python, in standard tooling

Context: the maintainer wants spec-forge written the way AI engineering teams write it, so the work carries over to a job. The PowerShell core in `core/` is about 20 000 lines in roughly 60 files; the watcher alone (`core/agent.ps1`) is 1025 lines.
Decision: all of the core moves to Python 3.11+, under `src/spec_forge/`, with uv, pyproject.toml, pytest, ruff, mypy (strict) and a CLI, as in DECISIONS 010. The PowerShell files stay in place until their Python twin passes its tests and has run in a real watcher; then they are removed in one commit. Adapters (engine commands such as `adapters/unreal/ue.ps1`) are not ported: they are called as external commands and may stay in any language.
Consequence: the port is large. It is split into slices in ROADMAP.md (Phase 2b), each with tests that fail before the change. Until a slice is done, the PowerShell watcher remains the one that runs jobs.
## 020: All PowerShell goes; removal is the last phase, adapters are ported too

Context: the maintainer decided that no PowerShell stays in the project, so that the work reads as standard Python work. DECISIONS 019 said adapters may stay in any language and that PowerShell is removed after each slice runs; that is changed here.
Decision: every PowerShell file in the repo (core/, bin/, tools/, adapters/unreal/ue.ps1) is replaced by Python, in the phases listed in ROADMAP.md (Phase 2b). The PowerShell files are removed in the last phase, not per slice, because the running watcher is PowerShell until the Python watcher has run real jobs. Adapter commands become Python calls to the engine's own command line; where an engine needs a Windows script, that script is called as a plain executable from Python and is not PowerShell.
Consequence: at the end of Phase 2b the repo has no `.ps1` or `.bat` files. Until then both exist side by side and the PowerShell one is the one that runs jobs.
## 021: Watcher slice 1: limit-hit detection and status line ported

Context: phase 2b-1 (DECISIONS 020) is the watcher and job runner. Its smallest parts are the limit-hit check on a run log (Test-LimitHit) and the status line (Write-Status).
Decision: `src/spec_forge/watcher.py` ports both, with the same patterns: the last 15 lines, the error result with a limit message, and a plain line that is not JSON. The status file holds one ISO 8601 line with seconds, as Get-Date -Format 's' wrote it. Tests (tests/python/test_watcher.py) were written first and failed on import before the module existed.
Consequence: the watcher loop, job pick, pause and hold checks are still PowerShell. Phase 2b-1 is not done; this slice is its first part.
## 022: Late-week rule: weekly threshold rises to 99 near the reset (off by default)

Context: the weekly window resets on a fixed time, so unused quota near the reset is lost anyway. the maintainer asked to use it up in the last hours before the reset. The guard blocks at 95% weekly, so the last few percent would stay unused.
Decision: `week_limit_for_tick` in `limit_guard.py` raises the weekly threshold to 99 only when all of these hold: the rule is enabled (default off), the weekly reset is 0 to 12 hours away, the five-hour window is below its threshold, and both reset times are known. Above 99 the guard still blocks. `grant_slots` takes `late_week_reset` and passes the raised threshold to the guard. Tests (tests/python/test_limit_policy.py) were written first and failed on import before the function existed.
Consequence: the maintainer's own Claude use shares this account, so near 99% it is blocked until the reset too. Reset times come from the sample; a wrong reset time makes the rule run for the wrong window. The rule does not force a job past the limit and does not stop a running job. The PowerShell watcher still has its own 95% rule until it is ported.
## 023: Late-week rule in the PowerShell watcher (temporary, until phase 2b-1)

Context: DECISIONS 022 is in Python, but the job runs in the PowerShell watcher, which keeps its 95% weekly threshold. the maintainer wants the last hours before the weekly reset used.
Decision: `Get-WeekLimitNow` in `core/progress_lib.ps1` gives the weekly threshold for a tick: 99 when the weekly reset is 0 to 12 hours away and the five-hour window is below 90, else 95. Both call sites in `core/agent.ps1` (the start of a job and the check before it) use it. Test: tests/limit_week.Tests.ps1, written first; before the change it failed 5 of 5. Full Pester suite: 63 passed.
Consequence: the running watcher loaded the old code; the change takes effect when the watcher is restarted (`bin\start_agent.bat`). Restarting while a job runs can interrupt that job, so restart it when the queue is idle. This patch is removed with the PowerShell core (phase 2b-7); the Python rule (DECISIONS 022) stays.
## 024: Watcher slice 2: lanes and job order ported

Context: the watcher picks job files by lane and by order (Test-LaneJob, Get-JobOrder, Get-QueueRunOrder in core/dispatch_lib.ps1). Phase 2b-1 needs them before the loop can pick a job.
Decision: `src/spec_forge/jobs.py` ports them: `lane_of`, `queue_run_order` (queue order file first, then lowest number), and `run_order` (numbered jobs first, then batch and others, then analyses by priority, missing = 2). Tests (tests/python/test_job_order.py) were written first; they failed on import before the module existed.
Consequence: the watcher loop, the inbox read, the pause and hold checks, and the job runner are still PowerShell. Phase 2b-1 stays partly open. The original PowerShell agent (`original-souls`) was not started or touched in this slice.
## 025: Watcher slice 3: inbox, pause files, FORCE and the next job

Context: phase 2b-1 needs the inbox checks before the loop can start a job: PAUSE and PAUSE-DRAFTS, FORCE, the *.run listing per lane, and the rejected names (core/agent.ps1).
Decision: `src/spec_forge/inbox.py` ports them: `is_paused` (PAUSE stops every lane, PAUSE-DRAFTS only the drafts lane), `force_requested`, `list_jobs` and `rejected_jobs` (only files directly in the inbox, so done/ and held/ are ignored), and `next_job` (uses the order from slice 2). Tests: tests/python/test_inbox.py, written first; they failed before the module existed (the first run had the wrong import module, fixed before any code ran).
Consequence: the watcher loop, the tracker priority read, the job runner and the hold check are still PowerShell. Phase 2b-1 stays partly open.
## 026: Watcher slice 4: one tick decides pause, idle, limit or run

Context: phase 2b-1 needs the decision of one watcher tick. core/agent.ps1 checks pause first, then the next job, then FORCE, then the limit guard.
Decision: `src/spec_forge/tick.py` `decide_tick` returns one of paused, idle, limit or run, in that order. It uses slices 2 and 3 and the limit guard with the late-week rule (DECISIONS 022). Tests (tests/python/test_tick.py) were written first and failed on import before the module existed.
Consequence: not yet ported: the hold check, the drafts-lane exception for the week limit, reading the tracker priority, and the job runner. The PowerShell watcher still runs jobs.
## 027: Watcher slice 5: builder command, turn count and log-writing run

Context: the runner of phase 2b-1 calls the builder (core/agent.ps1, claude -p with stream-json) and counts turns for the brief (core/brief_lib.ps1).
Decision: `src/spec_forge/runner.py` has `builder_args` (the same flags in the same order, --max-turns when given), `count_turns` (one distinct message id = one turn, a line without id = one turn) and `run_to_log` (runs argv without a shell and copies stdout and stderr to the log line by line). Tests (tests/python/test_runner.py) were written first and failed before the module existed. The run test uses a plain Python process, not Claude.
Consequence: the message id path event["message"]["id"] follows the stream-json format as I understand it; it has to be checked against a real run log before the turn count is trusted. The job brief, the post-job steps, the hold check and the loop that calls these are still PowerShell.
## 028: Watcher slice 6: the loop (one tick per call, injected clock, start and sleep)

Context: phase 2b-1 needs the loop that ties the slices together: tick decision, status line, job start, and moving the run file.
Decision: `src/spec_forge/loop.py` `run_loop` runs a given number of ticks. Each tick calls `decide_tick`, writes the status line (RUNNING <job> or the action with its reason), calls `start_job`, moves the run file to `inbox/done/<job>-<stamp>.consumed`, and sleeps. The clock, the sample reader, job start and sleep are passed in. Tests (tests/python/test_loop.py) were written first and failed before the module existed.
Consequence: the exit code from start_job is returned but not acted on yet. Not ported: a real start_job (the runner call with the brief), the post-job steps, the hold check and the drafts-lane week exception. The PowerShell watcher still runs the real jobs.
## 029: Watcher slice 7: start_job builds the builder call and runs it with a log

Context: run_loop (DECISIONS 028) needs a real start_job.
Decision: `src/spec_forge/start.py` `builder_call` finds the spec `Docs/Tasks/<job>-*.md`, builds the argv (builder command, then the flags from runner.py) and the log path `run-<job>.log`. `make_start_job` returns a start_job that runs it in the project folder and returns the exit code. The builder command is passed in: `["claude"]` in production, a fake script in tests. Tests (tests/python/test_start.py) were written first and failed before the module existed.
Consequence: the prompt is a one-line placeholder; the PowerShell brief (core/brief_lib.ps1, 889 lines) is not ported, so the real builder would get less context than now. Nothing real was run: no job was started on any project in this slice, and the original PowerShell agent was not touched. Starting the Python watcher on a real project is a separate decision, after the brief is ported and the turn count has been checked against a real log.
## 030: Correction to 023: the game's agent is not a copy of spec-forge

Context: DECISIONS 023 said the late-week patch takes effect when the game's watcher restarts. That was wrong. The game's `agent/` folder is a git subtree of the shared repository the original agent (`the original agent`, GitHub SlimFastBart/the original agent), and its files differ from spec-forge's core (checked: same names, different content).
Decision: the late-week patch in core/ of this repo does not reach the game. To use it there, the change must be made in the original agent (shared by every project that uses it) and pulled into the game by subtree, which is a separate decision. spec-forge does not write to the original agent (CLAUDE.md).
Consequence: DECISIONS 023 stays as history with this correction. Open decision for the maintainer: whether spec-forge replaces the original agent in the game, or both stay in use.
## 031: spec-forge brief is generic; the game's brief parts stay out of this package

Context: core/brief_lib.ps1 (889 lines, about 60 functions) builds the brief for the game: screens, page shots, index lookups, code maps, task branches for the game. CLAUDE.md says project-specific names stay out of core, and no features for future projects are added.
Decision: spec-forge's brief is generic. First slice: turn budget (`src/spec_forge/brief.py`): profiles quick 45, standard 70, long 90, full 120 (the same numbers as the game's brief under generic names), spec `Turns:` in 20 to 150 overrides, haiku 60 percent rounded down, `Profile:` from the spec header, default quick. Tests (tests/python/test_brief_budget.py) were written first and failed before the module existed. The game-specific parts are not ported; the game keeps the original agent.
Consequence: spec-forge's brief will not produce the same text as the game's brief. Next slices: a generic brief (spec, rules, the reporting block), then post-job steps.
## 032: Generic brief for each job; start_job uses it

Context: the roadmap (phase 2b-2) needs the brief before a job can run. Until now start_job sent a one-line prompt.
Decision: `build_brief` in `src/spec_forge/brief.py` gives the builder: the job and spec name, the turn budget, the report it must write to Docs/Reports/<job>.md (status GREEN, NEEDS-EYES or RED, changed files, test result, what is left), and the spec text unchanged. `start_job` uses it; the turn budget comes from the spec header unless max_turns is given (DECISIONS 031). Tests (tests/python/test_brief.py) were written first and failed before build_brief existed.
Consequence: the brief is shorter than the game's (no screens, page shots, index lookups). The report path Docs/Reports is a default, not yet configurable per project. Next in phase 2b-2: post-job steps (read the report, update status, move the run file to done).
## 033: Post-job: outcome from the report, written to the status line

Context: the roadmap's post-job steps (phase 2b-2) start with reading what the builder reported.
Decision: `src/spec_forge/post_job.py` `job_outcome` reads Docs/Reports/<job>.md and returns green, needs-eyes or red from its "Status:" line; unknown when there is no status line; missing when there is no report. `run_loop` takes an optional report_path and writes "DONE <job> <outcome> (exit <code>)" after the job. Without report_path the outcome is unknown. Tests (tests/python/test_post_job.py) were written first and failed before the module existed. The existing loop test now expects the DONE line.
Consequence: the task branch, queue switch and dispatch are still open in phase 2b-2. The outcome does not yet change the queue or start a review.
## 034: Task branch per job (task/<job>), committed only on that branch

Context: the roadmap's phase 2b-2 needs each job's changes to land on their own branch, so the maintainer can review or undo them with git revert (CLAUDE.md).
Decision: `src/spec_forge/branch.py` has task_branch(job) (task/<job>; refuses names that are not plain words), start_task_branch(repo, job, base) (switches to the branch, creating it from base only if it does not exist, so existing work is never reset), and commit_job_changes(repo, job, message) (commits everything on the branch; returns False when nothing changed; refuses when another branch is checked out). Git runs as a subprocess. Nothing is pushed, reset or rebased. Tests (tests/python/test_branch.py, 11 tests on a temporary git repository) were written first and failed before the module existed.
Consequence: the functions are not yet called by the loop; wiring them into run_loop (start the branch before the job, commit after it) is the next slice and changes behaviour, so it gets its own decision. The queue switch and dispatch are still open in phase 2b-2. No job ran on any project.

## 035: The loop runs each job on task/<job> and commits its changes there

Context: DECISIONS 034 added the branch functions but nothing called them. Each job's changes must land on its own branch (CLAUDE.md, roadmap 2b-2).
Decision: WatcherSettings gets repo (optional) and base_branch (default main). With a repo, run_loop switches to task/<job> before start_job (creating it from base only if missing), and after the job commits everything there with the message "Job <job>: <outcome> (exit <code>)", then writes the DONE line. Without a repo the loop behaves as before. Test (tests/python/test_loop_branch.py) uses a real temporary git repository and failed before the change (unknown keyword argument repo).
Consequence: if the branch cannot be started, the error stops the loop and no job runs; the watcher does not catch it yet. Inbox and status files are written in the project folder when inbox lives inside the repo, so they would be committed too; the watcher must keep the inbox outside the repo or ignore it (to decide when the watcher runs on a real project).

## 036: Hold and release a job by moving its run file

Context: the maintainer switches a job between todo and hold in the dashboard (Set-QueueRowStatus, core/queue_switch.ps1). The file part is small and testable on its own.
Decision: `src/spec_forge/hold.py` `set_job_status(inbox, job, to, running)`: hold moves inbox/<job>.run to inbox/held/, release moves it back, and the running job is refused. Job numbers must be three digits and the target todo or hold. Tests (tests/python/test_hold.py, 9 cases) failed before the module existed. Held jobs are not listed for the lane, because list_jobs reads only the inbox folder.
Consequence: not ported yet: the QUEUE.md row update, the spec's Status line, the queue order change (Set-QueueOrderAfterMove), creating a run file when a job is released without one, and the dependency warning. Until those are ported, the PowerShell agent still has to do them. Dispatch (dispatch_lib.ps1) is still open.

## 037: Queue switch in Python: QUEUE.md row, spec Status line, queue order and run file

Context: DECISIONS 036 moved only the run file. the maintainer's switch (Set-QueueRowStatus, core/queue_switch.ps1; order in core/board_lib.ps1) also changes the QUEUE.md row, the spec's Status line and the queue order.
Decision: `src/spec_forge/queue_switch.py` `switch_job(queue, tasks, inbox, order, job, to, running, before)`. It refuses a bad job number or target, a job that is not a todo or hold row (conflict: <status> or RED), the running job, and an unknown job (not found). Switching to the status the row already has changes nothing. Otherwise it moves the run file (hold.py), rewrites the row with format_queue_row (line endings kept), updates the first four lines of the spec, and rewrites the order: hold takes the job out, release appends it or inserts it before a given job. Files are read as bytes so CRLF is kept. Tests (tests/python/test_queue_switch.py, 9 cases) failed before the module existed.
Consequence: the PowerShell state lock (Invoke-NumberLocked) is not ported; the Python switch assumes no other writer runs at the same time, so it must not be used next to the PowerShell agent on the same project yet. Dispatch (dispatch_lib.ps1) is still open.

## 038: The queue switch takes the state lock

Context: DECISIONS 037 left the switch without the state lock that the PowerShell side takes (Invoke-NumberLocked), so two writers could change QUEUE.md at once.
Decision: switch_job takes the lock file of DECISIONS 017 (locks.acquire with Maintainer queue-switch, stale after 120 s) and releases it in a finally block. A fresh lock held by someone else raises "busy" and nothing is changed. A stale lock is taken over. Tests (tests/python/test_queue_switch_lock.py, 4 cases) failed before the change (lock argument missing).
Consequence: the switch now needs a lock path from the caller. The PowerShell agent does not use this lock file yet, so the two do not exclude each other until that side is ported; the Python switch must not be used on the same project as the PowerShell agent until then.

## 039: Dependency hold check as pure functions

Context: the builder must not start a job whose Depends on numbers are not finished (Get-DepBlock, core/progress_lib.ps1). This is the hold check of phase 2b-1.
Decision: `src/spec_forge/deps.py`: spec_deps(lines) reads Depends on from the first six lines of the spec; dep_block(deps, rows, redo) returns the unsatisfied ones with the reason: not in queue, redo, RED (verdict RED or status RED/failed), or the row's status. A done dependency with any verdict except RED, and not asked to redo, is satisfied; NEEDS-EYES does not wait for the maintainer. Tests (tests/python/test_deps.py, 8 cases) failed before the module existed.
Consequence: the watcher does not call the check yet. Wiring it into decide_tick needs the full QUEUE.md reader (rows and the maintainer's redo list), which is not ported. Until then a job with unfinished dependencies would still start in the Python watcher, so the Python watcher must not run on a real project.

## 040: Readers for QUEUE.md rows and the maintainer's verdicts

Context: the dependency check (DECISIONS 039) needs each row's status and verdict, and the maintainer's REDO list.
Decision: `src/spec_forge/queue_file.py`: read_queue_states(queue) gives status and verdict by number (rows with five cells only; CRLF and LF both work); read_redo(verdicts) gives the numbers whose last Maintainer verdict is REDO (CLEAR removes an earlier one, OK never redoes). Missing files give empty results. Tests (tests/python/test_queue_file.py, 4 cases) failed before the module existed.
Consequence: only the parts the hold check needs are read; the rest of Read-QueueRows (repairs, bad-row report) is not ported.

## 041: The watcher skips a job whose dependencies are not finished

Context: DECISIONS 039 gave the check as functions, not yet used. Without it, a job with unfinished dependencies would start.
Decision: decide_tick takes an optional blocked check. With it, the tick takes the first job in run order whose dependencies are all finished, and reports "held" with the reasons when none is ready. The loop builds the check each tick from the spec header, QUEUE.md and the verdict file, so the data is fresh. Without the paths the watcher behaves as before. Tests (tests/python/test_dependency_wait.py, 4 cases) failed before the change.
Consequence: a job with an unknown spec file has no dependencies and runs, as in the PowerShell agent. The reasons are written on the status line (held (...)). The PowerShell agent does not use this check yet, so the two must not run on the same project.

## 042: Task numbers, numbering checks and the job file in Python

Context: dispatch (core/dispatch_lib.ps1) hands out the next task number, checks that every spec has one queue row and one number, and creates the job file for a spec.
Decision: `src/spec_forge/numbering.py`: next_task_number(tasks, reports, queue) returns one more than the highest three-digit prefix among the task folder, the reports, the inbox (recursively) and QUEUE.md; numbering_problems(tasks, queue) reports spec files without a queue row and two specs with one number (superseded and cancelled specs are skipped); create_job_file(inbox, name) creates inbox/<name>.run if missing and leaves an existing one alone. Tests (tests/python/test_numbering.py, 7 cases) failed before the module existed.
Consequence: the numbering lock (Invoke-NumberLocked) is not taken here; the caller must hold the lock (DECISIONS 038 for the switch). Only top-level specs are checked, as in the PowerShell version's cached heads for the default folder.

## 043: Draft parsing and the flow of an idea in Python

Context: the drafts lane (analysis, approval, queue) reads each draft's sections, its proposed spec, its questions and its estimate, and moves the item through a flow (idea, analysing, ready, queued, running, review, done).
Decision: `src/spec_forge/drafts.py` holds the pure parts, ported from core/dispatch_lib.ps1: slug, draft_flow (front matter), draft_section (fences respected, tolerant re-read), draft_spec_result (one spec block, longest fence wins; error text as in PowerShell), draft_questions (default, why, options, Pick any), draft_estimate, auto_allowed (P2/P3 fix or docs, no questions, haiku), next_flow (transition table; an empty flow counts as idea) and flow_event_for_verdict. Tests (tests/python/test_drafts.py, 36 cases incl. parametrized) failed before the module existed.
Consequence: no file is read or written here; the analysis job, approval and queue steps that use these functions are not ported yet. The PowerShell draft parser stays the reference until then.

## 044: Send to analysis and approve, without the tracker file

Context: Send-ToAnalysis and Request-Approve (core/dispatch_lib.ps1) pick items, order them and write one job file per item. They also read and write Tracker.json, which is not ported.
Decision: `src/spec_forge/send.py`. plan_send_to_analysis(items, ids) checks the request in the PowerShell order (no ids, more than 50, bad id, not found, not open, flow does not allow send) and returns the ids sorted by priority, order and id; it raises SendError and changes nothing. request_approve(inbox, id, flow, refusal, run) requires a ready or review flow, returns the draft's refusal without writing anything, removes cancel-<id>.marker, and writes approve-<id>.run (or queue-<id>.run). Tests (tests/python/test_send_approve.py, 11 cases) failed before the module existed.
Consequence: the tracker writes (flow analysing, analysed cleared, flow ready) and the draft check (Get-ApproveRefusal) are the caller's job until Tracker.json is ported. The numbering lock is still not taken here.

## 045: Tracker.json read and validated update in Python

Context: send to analysis and approve (DECISIONS 044) change items in Tracker.json, and the maintainer's board does the same. The PowerShell code (Read-Tracker, Test-TrackerFields, Get-DoneStamp, Update-TrackerItem) is the reference.
Decision: `src/spec_forge/tracker.py`. read_tracker gives {version, items}; update_item(path, id, fields, lock, now) validates the fields (kind, status, priority, queue, flow, area, title, note, link, tested, order; lengths; unknown fields refused), takes the state lock of DECISIONS 017 and 038, applies the rules (a flow of done sets status done; a redo of a done item to flow ready sets it back to todo; doneAt set on done and cleared on todo; a finished item in Do now goes to backlog) and writes the file atomically. Other keys in the file are kept. Tests (tests/python/test_tracker.py, 20 cases) failed before the module existed.
Consequence: Tracker.log lines are not written; the fields images, analysis, analysed, branch and question_count are refused until they are ported. The file is written as indented JSON, not in the PowerShell layout; both are read the same way.

## 046: Tracker.log lines for every changed field

Context: DECISIONS 045 left the Tracker.log lines out. Docs/Tracker.log records every change (Format-TrackerLogLine, Add-TrackerLog in core/progress_lib.ps1).
Decision: tracker.py format_log_line(time, id, field, old, new) gives the same tab-separated line (seconds, tabs and line breaks turned into spaces, values cut at 1000). update_item appends one line per changed field and one for a Do now item leaving for backlog, to Tracker.log next to Tracker.json. An update that changes nothing writes nothing. Tests (tests/python/test_tracker_log.py, 5 cases) failed before the change.
Consequence: the log is appended after the JSON is written; if the process stops between the two, the log misses a line. The PowerShell side appends the same way, so this is no worse than before.

## 047: Analysis prompt and the flow an analysis ends in

Context: an analysis job (analyze-<id>.run) asks the analyst to write one draft and then sets the item's flow. The prompt (Get-AnalyzePrompt) and the decision (Complete-Analysis) are the parts that do not need a model run to test.
Decision: `src/spec_forge/analysis.py`. analysis_prompt(item_id, tasks_rel) gives the instructions: follow the analyze command, write only its own draft, no questions in chat, no code or QUEUE.md changes, a short spec. analysis_flow(draft, answer_rounds, max_rounds) gives ready, needs-answers or idea (no flow in the draft), and ready once the answer rounds reach the limit. Tests (tests/python/test_analysis.py, 5 cases) failed before the module existed.
Consequence: not ported: the model policy lines in the prompt, the screenshot and attachment notes, the small-card rule, the check of paths and changed files, the auto-approval and the failure note. The analysis job is not run from Python yet.

## 048: One analysis run: command, draft check and tracker update

Context: an analysis job runs the analyst once and then sets the item from its draft (Invoke-Analyze and Complete-Analysis, core/agent.ps1 and core/dispatch_lib.ps1).
Decision: `src/spec_forge/analysis_run.py`. analysis_argv builds the builder command with the analysis prompt, the model, tools that may read and write only under the drafts folder, no Bash, and stream-json output. finish_analysis reads the draft: no flow gives idea with the failure note; otherwise it sets flow, analysis path and question count through update_item. run_analysis runs the command into a log and then finishes, so a failed model run still gets the draft check. The tracker accepts the analysis and question_count fields now (validated). Tests (tests/python/test_analysis_run.py, 5 cases) failed before the module existed. One test runs a fake model that writes a draft.
Consequence: not ported: the model policy (the model is passed in), the tree or changed-files check, the path check of the draft, the timing line, the auto-approval and the small-card rule. The numbering lock is still not taken. Nothing is started by the watcher yet.

## 049: The analyst may write only its own draft; anything else stops the analysis

Context: the drafts lane cannot diff the tree (a builder edits code at the same time), so the PowerShell agent reads the analyst's own Write and Edit calls from the log (Get-AnalystWrites) and stops the analysis when one names a file other than its draft or questions file (Get-DisallowedAnalystWrites, Format-AnalysisStopNote).
Decision: `src/spec_forge/analyst_writes.py`: analyst_writes(lines) gives the paths of Write, Edit, MultiEdit and NotebookEdit calls in a stream-json log (other lines skipped); disallowed_writes(paths, id) allows only drafts/<id>-analysis.md and drafts/<id>.questions*, with either separator; stop_note(bad) gives the PowerShell text, cut at 900 characters. run_analysis checks the log after the run: a disallowed write sets the item to idea with the stop note and returns idea. Tests (tests/python/test_analyst_writes.py, 5 cases; the stop case runs a fake model that writes outside drafts) failed before the module existed.
Consequence: the check reads tool calls from the log only, as the PowerShell drafts lane does. Writes made through a shell command would not be seen, but the analyst has no Bash (DECISIONS 048). The path-problem check, the timing line and auto-approval are still not ported.

## 050: Draft checks and auto-approval

Context: after an analysis the PowerShell agent checks the paths the draft names (Get-DraftPathProblems), counts the files in the spec (Get-DraftSpecFileCount), and approves some drafts without the maintainer: the small-card setting (Test-AutoApproveSmall, up to 3 files, simple, fix/art/docs, no blockers) and the auto mode (Test-AutoAllowed, DECISIONS 043).
Decision: `src/spec_forge/draft_checks.py`: draft_front, draft_path_refs and draft_path_problems (missing file, line past the end; a line that says new or create is skipped), text_files, draft_spec_file_count, small_card_ok. `src/spec_forge/send.py`: auto_approve_small and auto_approve_mode, which write approve-<id>.run only when the rule passes and the setting is on, and return 'auto-approved'. Tests (tests/python/test_draft_checks.py, 9 cases; tests/python/test_auto_approve.py, 5 cases) failed before the modules existed.
Consequence: the extension list is generic (py, cs, ps1, json, md, js, ts, html, png, txt, toml, yml, yaml, sh, bat); the game's extras (tscn, tres, gdshader) and the screen-name check (Get-KnownScreens) are left to the game's adapter. The approve note ('auto-approved') is written by the caller on the tracker, as the PowerShell side does. Settings are passed in as booleans; reading the settings file is not ported.

## 051: One state lock with a wait, shared by every writer

Context: the PowerShell side takes one lock file, Docs/Tasks/.numbering.lock, for numbers, QUEUE.md, Tracker.json and Tracker.log. It waits up to 15 s, takes over a lock older than 30 s, and then gives up with an error (Invoke-NumberLocked, core/dispatch_lib.ps1). The Python side had a fail-fast version in two places, with a different stale time.
Decision: `locks.state_lock(path, owner_name, timeout, stale_after, sleep, clock)` is a context manager: it waits in steps of 0.2 s until the lock is free or the timeout passes (then StateLockTimeout), and always releases. The queue switch and the tracker update use it; their busy errors stay the same, and they take a lock_timeout argument (tests pass 0). `numbering.numbering_lock(tasks)` is the shared file Docs/Tasks/.numbering.lock. Tests (tests/python/test_state_lock.py, 5 cases) failed before the change; the busy tests were updated for the wait.
Consequence: the caller of the switch and of the numbering functions must pass the same lock path (the numbering lock) so that all writers exclude each other; nothing enforces it yet. Stale time is now 30 s for every writer, as in PowerShell.

## 052: Agent settings reader for the keys the Python watcher uses

Context: the auto-approval flags, the analyzer count and the analyst model come from the agent's settings file (Read-AgentSettings, core/progress_lib.ps1). Until now the Python side took them as arguments.
Decision: `src/spec_forge/settings.py` reads a JSON file given by the caller: auto_approve_small (true only when a boolean true), analyzers (1 to 4), analyze_model (haiku, sonnet or opus, with analyze_set telling whether the file set it), merge_mode (on-complete or immediate) and base_branch (plain branch characters, otherwise ''). Missing file, broken JSON or a non-object gives the defaults. The policy default for the analyst model is a parameter (opus). Tests (tests/python/test_settings.py, 4 cases) failed before the module existed.
Consequence: the settings file location is not decided here; the caller passes it (the PowerShell side finds it from its config). Other keys (ceiling, limit guard, merge target, release branch, planner paths) are not read yet.

## 053: Analysis jobs go to the analyst; drafts jobs make no task branch

Context: the watcher starts every job with the builder. An analyze-<id> job must run the analyst (DECISIONS 048), and a task branch is for builder jobs only (DECISIONS 035).
Decision: `start.py` gets make_start_analysis (runs run_analysis for a tracker item, with the answer-round limit 2 from DECISIONS 043 and zero answer rounds until answers are ported) and make_dispatch (analyze-<id> goes to the analyst, every other job to the builder). The loop starts and commits the task branch only in the builder lane. Tests (tests/python/test_analysis_dispatch.py, 3 cases) failed before the change; the branch test was checked to fail when the lane rule is removed.
Consequence: the analysis job's outcome in the status line is 'unknown' (no report is read for analyze jobs yet). Answer rounds are always 0, so an analysis never turns open questions into ready on its own; this changes once answers are ported. Nothing is started on a real project.

## 054: Maintainer answers: rounds, saving a round, and the settings file location

Context: when a draft has open questions, the maintainer answers them. Each round goes to drafts/<id>.answers.md, the flow goes back to analysing and the analysis runs again. The round count decides when open questions become ready with their defaults (DECISIONS 047). The settings file location was unknown to the maintainer; core/paths.ps1 says Docs/Reports/agent_settings.json (DataMap settings).
Decision: `src/spec_forge/answers.py`: answer_rounds counts '## Round N' headings; save_answers checks the id, 1 to 20 answers of up to 500 characters, and that the item is waiting for answers (nothing is written on refusal), appends the round (answers joined onto one line each), sets the flow to analysing through update_item, and creates analyze-<id>.run. `settings.settings_path(project_root)` gives Docs/Reports/agent_settings.json. The analysis start now takes its answer rounds from the answers file. Tests (tests/python/test_answers.py, 7 cases; one more in test_analysis_dispatch.py; one in test_settings.py) failed before the changes.
Consequence: the free-text comment (Add-DraftComment) is not ported, so the answers route does not take one yet. The settings file is read from the project folder only; the PowerShell AGENT_SETTINGS override for tests is not read.

## 055: Free-text Maintainer comments on a draft

Context: the maintainer can add a free-text comment to a draft (Add-DraftComment, core/dispatch_lib.ps1). Each comment is appended to drafts/<id>.comments.md under a '## <time>' heading; the count of comments is the revision count, and the last one is shown to the agent. Lines starting with '#' are escaped so a comment cannot fake a heading.
Decision: `src/spec_forge/comments.py`: add_draft_comment (checks the id, refuses an empty comment or one over 4000 characters with nothing written, normalises line endings, escapes lines starting with '#', appends), comment_entries (reads the entries back, oldest first, unescapes), revision_count and last_comment. Tests (tests/python/test_comments.py, 9 cases) failed before the module existed.
Consequence: Revise-Draft (the revision limit of 4, flow back to analysing) and the note join are not ported yet; they need this module and the tracker update. The comment is written without the state lock here, so the caller that adds the analysis job must hold the lock (DECISIONS 051).

## 056: Maintainer revision of a draft

Context: the maintainer revises a draft with a comment (Revise-Draft, core/dispatch_lib.ps1). The comment is kept, the item goes back to analysing and analyze-<id> is queued again. A draft takes at most 4 revisions; after that only approve or reject is left.
Decision: `src/spec_forge/revise.py`: revise_draft checks the item exists and its flow is ready or needs-answers (no draft, nothing written), checks the revision count (4 max), adds the comment (DECISIONS 055), sets the flow to analysing through update_item and creates analyze-<id>.run. Tests (tests/python/test_revise.py, 8 cases) failed before the module existed.
Consequence: the checks and the comment are not under one lock: update_item takes the state lock itself and the lock is not reentrant, so the same shape as save_answers (DECISIONS 054). A revision racing another writer can, in theory, pass the count check twice; the maintainer is the only writer of comments, so this is accepted for now.

## 057: Approve a draft into a numbered task

Context: approving a ready or reviewed draft (Approve-DraftUnlocked, core/dispatch_lib.ps1) makes the next numbered spec from the draft's proposed spec, adds its QUEUE row, sets the item to queued and queues the run.
Decision: `src/spec_forge/approve.py`: spec_placeholders (Maintainer decides, TBD, ???, NNN; NNN in the title line does not count), build_spec (title line, Status todo, Depends on the last done row, Tracker id, Model from the draft's front matter or its estimate), and approve_draft. approve_draft refuses, with nothing written, when the item is not ready or review, the draft is missing or has no single spec, the spec has open values, or the file name is taken. It writes the spec, the QUEUE row (replaces the row with that number or appends one, keeping line endings) and the job file under the numbering lock, then sets the flow to queued. Tests (tests/python/test_approve.py, 10 cases) failed before the module existed.
Consequence: not ported yet: the branch words and screenshots lines, the spec lint (Test-SpecLint, a hard refusal in PowerShell) and the queue order move (Set-QueueOrderAfterMove). A spec that PowerShell would refuse on lint is written by Python for now, so the lint port is the next step before a real job runs on this path. The tracker update is outside the numbering lock (the same lock is not reentrant, DECISIONS 054); if it fails after the spec is written, the draft stays ready and a second approve would refuse with 'exists', so the maintainer sees the error.

## 058: Spec lint before an approve writes anything

Context: Test-SpecLint (core/dispatch_lib.ps1) checks a spec's header, acceptance criteria, fences and number. Hard hits refuse an approve and a job start; soft hits only warn. Approve did not run it yet, so a bad spec could be written to the queue.
Decision: `src/spec_forge/lint.py`: spec_lint returns LintHit(hard, line, msg) in the PowerShell order: Skills (only when a list is given), Review yes or no, the header keys Depends on, Model, Profile, Model value, Turns 20 to 150, the acceptance criteria section, open values in criteria (soft), code fences, the number clash with other files. format_spec_lint gives 'spec lint: line N: msg; ...'. approve_draft lints the built spec and raises before writing when a hard hit is found. Tests: tests/python/test_spec_lint.py (13 cases, failed before the module existed); tests/python/test_approve.py (one more case for the refusal; its fixture spec now passes the lint).
Consequence: the approve's Model comes from the draft, as in PowerShell, so a bad Model in the spec itself is replaced before the lint runs; the lint still refuses bad Turns, a missing criteria section, unclosed fences and number clashes. The Skills check needs the skill folder list from the caller (None skips it); the game adapter provides it later.

## 059: Queue order file in its own module, and the move after an approve

Context: the queue order (Docs/queue-order.json, a JSON list of numbers) is read and written by the PowerShell side in Read-QueueOrder and Write-QueueOrder. Set-QueueOrderAfterMove puts a task at the end of the order, or before another one, and takes a held task out of it. Approve did not do this, so a new task would not be placed in the order. The queue switch had its own private copy of the reader and writer.
Decision: `src/spec_forge/queue_order.py`: read_order (missing, broken or non-list file gives []), write_order (a JSON list and a newline), move_in_order (builds the todo list from the QUEUE rows, leaving out the task and the running one, keeps the saved order via queue_run_order, inserts before the given task or appends for todo, and drops the task for any other target). The switch now uses this module; its private copies are removed. approve_draft takes the order path and calls move_in_order under the numbering lock after the queue row is written. Tests: tests/python/test_queue_order.py (7 cases, failed before the module existed); test_approve.py asserts the order file after an approve.
Consequence: the write is not atomic (PowerShell writes a temp file and renames it); a crash mid-write could leave a broken file, which read_order then treats as no order. The PowerShell side's temp-and-rename is a follow-up if this path runs on a real project.

## 060: Branch words and the screenshots line in a new spec

Context: an approve puts the item's branch choice (trial or base:<name>) into the Status line of the spec, and the item's pictures (named <id>-N.png) into a Screenshots line under it (Set-SpecBranchWords, Add-ScreenshotsLine, core/branch_lib.ps1 and core/dispatch_lib.ps1). Approve did not do either.
Decision: `src/spec_forge/spec_text.py`: set_branch_words (removes an old Base and Trial word, adds the new ones, keeps CRLF), item_branch (trial, base:<name> or nothing), add_screenshots_line (under the Status line, unless there are no pictures or the line exists), item_image_paths (the item's own picture names, as paths under tasks_rel). approve_draft applies them after the header rewrite and before the lint, and takes tasks_rel (default Docs/Tasks). Tests: tests/python/test_spec_text.py (8 cases, failed before the module existed); test_approve.py has one case for a trial item with a picture.
Consequence: the tracker's images field is read as a comma list of names, as in PowerShell. The picture files themselves are not copied here (the Create page in PowerShell does that on upload); the Create page is not ported yet.

## 061: Tracker fields images, branch and analysed

Context: the PowerShell tracker keeps three more item fields: images (the names of the item's pictures), branch (trial or base:<name>, DECISIONS 060) and analysed (the kept draft path and date after a rejected analysis). The Python update refused them as unknown.
Decision: UPDATABLE gets images, branch and analysed. validate_fields checks them: images is a blank or up to six names of the form <id>-N.(png|jpg|webp|gif) in lower case; branch is blank, trial or base:<name> (1 to 100 characters of letters, digits, dot, underscore, slash, dash); analysed is blank or 'a path, a space, a date' (YYYY-MM-DD). Tests: tests/python/test_tracker_fields.py (16 cases, failed before the change); the old refusal case for images in test_tracker.py now expects 'bad images'.
Consequence: checks are strict where PowerShell's -match is case-insensitive: an upper-case picture name (A10-1.png) is refused here, where PowerShell would accept it at the field check. The analysed check is looser than PowerShell's (it does not require the drafts path). Both are noted for the port of the Create page and the reject flow, which set these fields.

## 062: Drafts lane: a Haiku analysis runs through the weekly limit block

Context: in the PowerShell watcher the drafts lane ignores the soft week block for cheap Haiku analyses (Test-WeekBlockIgnorable, core/agent.ps1 and dispatch_lib.ps1): only when the block reason is the week, never the 5 h window, and only the Haiku analyze jobs run; other drafts jobs wait.
Decision: decide_tick takes an optional haiku_analysis predicate. When the lane is drafts, the guard blocks with a reason starting 'limit week', and the predicate is given, the first waiting job that the predicate accepts (run order, not held) runs, with the reason 'week limit: only a haiku analysis runs'. Without the predicate, with another lane, or when the 5 h window blocks, the tick returns 'limit' as before. Tests: tests/python/test_week_exception.py (5 cases; four failed before the change, the fifth checks that nothing changes without the predicate).
Consequence: the caller must supply the predicate (the analyst model of a draft: tracker item, settings and policy); it is not wired into the loop yet. The probe case (stale sample) is unchanged.

## 063: Priority ranks from the tracker

Context: the tick orders analyses by priority through an id-to-rank map (DECISIONS 024); nothing built that map from Tracker.json.
Decision: `tracker.priority_ranks(path)` returns id to rank (P0 0 to P3 3; missing or unknown is 2). Tests: tests/python/test_tracker_priority.py (3 cases, failed before the function existed).
Consequence: the loop does not call it yet; wiring it with the Haiku predicate (DECISIONS 062) is the next step of 2b-1.

## 064: The loop reads priorities fresh and passes the Haiku predicate

Context: DECISIONS 062 and 063 added the Haiku week exception and the tracker priority ranks, but the loop used a fixed priority map and no predicate.
Decision: WatcherSettings gets two optional fields: read_priority (a callable called every tick, overrides the fixed map) and haiku_analysis (passed to decide_tick). Tests: tests/python/test_loop_wiring.py (2 cases, both failed before the change).
Consequence: phase 2b-1 is closed on the Python side apart from the real callers (the production start script passes priority_ranks and a predicate built from the analyst model, which is part of the 2b-7 bin port). The builder-model choice for a draft (Get-AnalyzeModel) is not ported; the predicate is supplied by the caller.

## 065: The Haiku predicate comes from the settings file

Context: the loop's Haiku predicate (DECISIONS 064) needs the analyst model. PowerShell's Get-AnalyzeModel reads it from the agent settings (Get-AnalyzePick); it does not look at the item.
Decision: `settings.haiku_analysis_check(path)` returns a predicate: true for an analyze-<id> job when the settings file says analyze_model haiku, read on every call. Tests: tests/python/test_haiku_predicate.py (3 cases, failed before the function existed).
Consequence: the model-ceiling rule (Get-CappedModel, Get-JobCeiling) is not ported, so a ceiling that caps the model below haiku is not considered; it matters only when the ceiling is below haiku, which cannot happen. Phase 2b-1 has no open items left on the Python side.

## 066: Review settings, reviewer model and review state

Context: phase 2b-3 ports the review step (core/review_lib.ps1, 549 lines) in slices. The first slice is the pure start: what the settings file says, which model reviews, and whether a review runs after a job.
Decision: `src/spec_forge/review.py`: ReviewSettings and read_review_settings (the 'review' object of the session file Docs/agent_session.json; no file, broken JSON or no object gives enabled False with the defaults: turns 25, 5 h limit 85, skill review, new-file folders Scripts/ Scenes/ Tests/ agent/core/ Docs/), review_model (the setting wins, else the builder's) and review_state (off, none, skip, run, as Get-ReviewState). Tests: tests/python/test_review_settings.py (5 cases, failed before the module existed).
Consequence: the default new-file folders are the game's; they belong to the project's adapter or session file, and are a candidate to empty before 2b-7 (CLAUDE.md: no project names in core). They are kept for now so behaviour matches PowerShell. Not ported yet: scope checks, the criteria audit, the reviewer brief, the verifier and its outcome, the report update.

## 067: Review scope checks and the criteria audit rows

Context: the scripted audit before the reviewer session checks that changed files are in the spec's scope and that each acceptance criterion has a test or evidence (core/review_lib.ps1).
Decision: in `src/spec_forge/review.py`: spec_paths, in_scope, scope_allows_related, scope_reason (in scope by spec token or allowed prefix; a new file under a new-path folder; a file next to a named one when the Scope section allows related files; a test of an in-scope file; otherwise the PowerShell reason text), criteria_audit_rows (Maintainer criteria are OPEN, .png and .html criteria check the file under the root, others need a test or evidence row in the report) and bookkeeping_path. AuditRow(level, kind, text). Tests: tests/python/test_review_scope.py (9 cases, failed before the code existed).
Consequence: globs and path comparisons are case-sensitive here; PowerShell's -like and -eq ignore case, which matters only on Windows with differently cased paths. Backslashes are not normalised: callers pass git's forward-slash paths. The full audit (Get-ReviewAudit: changed test lines, report claims, project words, scenario rows) is still open.

## 068: The scripted review audit and the scenario rows

Context: Get-ReviewAudit (core/review_lib.ps1) gathers the hard and soft facts the reviewer session starts from: scope, bookkeeping, a GREEN report with a failed Verify, criteria, deleted test lines, report claims, project words under agent/, and the scenario rows.
Decision: in `src/spec_forge/review.py`: review_audit (same rule order as PowerShell), scenario_required, scenario_audit_rows and red_first. The planner and watcher data paths (tracker, queue, drafts, reports, index) are a parameter planner_paths, so the module holds no project path; the caller builds them from its data map. runs is a mapping from scenario id to history lines. Tests: tests/python/test_review_audit.py (10 cases, failed before the code existed).
Consequence: the audit takes already-read inputs (diff text, file lists, catalogue text); running git for them (Get-JobReviewInput, Get-JobAuditText) and building the scenario history (Get-ScenarioRuns, Merge-RunLines) are not ported yet. The 'Tests documented' check keeps the PowerShell '*Tests.cs' pattern, which is a C# convention and belongs in the adapter before 2b-7.

## 069: Scenario history, the review brief, prompt and arguments

Context: the reviewer session reads a brief built from the audit, the scenario runs, the spec and the report (New-ReviewBrief and its helpers in core/review_lib.ps1).
Decision: in `src/spec_forge/review.py`: merge_run_lines, select_history_since, format_scenario_runs (ScenarioRun(id, lines, pngs)), format_review_audit, new_review_brief, review_prompt and review_args. AuditRow gets two fields, why (the scope reason, shown in the audit table) and files (the bookkeeping files for the brief); review_audit fills them. The reports folder is a parameter (reports_rel), not a constant. Tests: tests/python/test_review_brief.py (8 cases, failed before the code existed).
Consequence: history times without an offset count as UTC; PowerShell treats the watcher's lines as local time (AssumeLocal), so a runs-file line without an offset can differ by the machine's UTC offset until the caller writes offsets (the Python watcher should). Reading the files (Get-ScenarioRuns, Get-JobReviewInput) is not ported yet.

## 070: The review result, the outcome rule and the report section

Context: after the reviewer's session the watcher turns its final message and the audit into the verdict and writes the review into the report (core/review_lib.ps1: Get-ReviewResult, Get-ReviewOutcome, Add-ReviewToReport and friends).
Decision: in `src/spec_forge/review.py`: review_result, review_first_issue, review_outcome (ReviewOutcome(verdict, review, note, issues); GREEN stays GREEN only with no hard row and Review: PASS, otherwise REVIEW-FAIL; NEEDS-EYES and RED are kept; off, skipped and missing never fail; state 'none' never fails), add_review_to_report (before Stats or the usage block, replaces an old section), review_chip, final_result_text (last result event of a stream-json log), review_text_from_final (first non-empty line must be Review: PASS or FAIL, bold removed) and save_review_capture (writes review-<num>.md or nothing). Tests: tests/python/test_review_outcome.py (12 cases, failed before the code existed).
Consequence: the QUEUE note text still begins with 'Reports/' as in PowerShell, which is a fixed path in the note and not the reports folder setting; the board reads it, so it stays. Not ported yet in 2b-3: job base file and merge-base (Save-JobBase, Get-JobBase), git inputs (Get-JobReviewInput), reading scenario runs from files (Get-ScenarioRuns), the verifier (lines 327 to 443), the test author and the scenario runner.

## 071: The verifier step as its own module

Context: the verifier runs a program as a user would and returns an evidence report; its pure rules sit in core/review_lib.ps1 (lines 327 to 443).
Decision: `src/spec_forge/verifier.py`: VerifierSettings and read_verifier_settings (the 'verifier' object of the session file; disabled without it), verifier_path, verifier_model (setting, else builder, else sonnet), verifier_args (Bash only in the one configured command form), verifier_prompt, verifier_brief, verifier_must_check, verifier_outcome (a visible criterion without visual or user proof, or 'not checked' on a must-check one, turns GREEN into RED; unavailable or no report is soft), verifier_mode (gate, evidence, skip), build_passed, verifier_mode_outcome (evidence keeps the verdict) and set_verifier_section. Tests: tests/python/test_verifier.py (11 cases, failed before the module existed).
Consequence: reading and writing the verifier's file block (Read-FileBlocks, Write-FileBlocks, Format-FileBlockHelp, Get-FileBlockPath), the maintainer's attachment lines and the file-marker settings are other libraries and are not ported: the brief takes block_help and attachment_lines as text, and the settings have no markers field. Save-VerifierReport waits for those. The module is separate from review.py because the verifier can run without the reviewer.

## 072: File blocks in a session's reply, and the verifier report save

Context: the verifier and the test author have no write tool; they return each file as a block in their final reply and the watcher writes it (core/testauthor_lib.ps1). Save-VerifierReport (core/review_lib.ps1) uses the same blocks.
Decision: `src/spec_forge/file_blocks.py`: FileMarkers and read_file_markers (fileMarkers of the session file), read_file_blocks (markers count only at the line start, an unterminated block is dropped and reported), block_path (repo-relative, no '..', an absolute path only under the root), write_allowed (globs with {id}; * never crosses a folder), block_problems (outside its files, duplicate, empty), write_file_blocks (LF, no BOM, bad paths skipped), block_help. `verifier.save_verifier_report` writes the block whose path is the settings report path, else 'Verifier: unavailable (no report block in the reply)'. Tests: tests/python/test_file_blocks.py (11 cases, failed before the code existed).
Consequence: the path prefix comparison under the root is case-insensitive, as in PowerShell. The author reply check and retry (Get-AuthorReplyCheck, Receive-AuthorReply) wait for the test author settings (next slice).

## 073: Scenario documents: validation and file text

Context: scenario files (Tests/Scenarios/<id>.json) are checked against the step catalogue the adapter's test run writes, and the test author's quality rules reuse the parameter checker (core/scenario_lib.ps1).
Decision: `src/spec_forge/scenarios.py`: scenario_id_ok, param_error (int, number, bool, enum, int list, any, text; a bool is never a number or an int), scenario_doc_problems (id, title, tracker, tags, 1 to 200 steps, unknown steps and parameters, parameter types) and format_scenario_json (header keys, one step per line, parameters in catalogue order, LF). Tests: tests/python/test_scenarios.py (30 cases; the module did not exist before them).
Consequence: values are written as compact JSON with non-ASCII kept (ensure_ascii False); PowerShell's ConvertTo-Json -Compress may escape some characters (such as <, > and '), so a scenario file written by PowerShell can differ in those characters from one written here. The dashboard's list, detail, save and run-request functions of scenario_lib.ps1 belong to 2b-6.

## 074: The test author's quality rules for a scenario

Context: before the red gate the watcher checks what the test author wrote (Test-ScenarioQuality and helpers, core/testauthor_lib.ps1): parse, id, known steps, parameters against the catalogue, state paths and events, expects on the new state, and a screenshot after each visible change.
Decision: `src/spec_forge/scenario_quality.py`: spec_interface_items, spec_interface, spec_named_paths, spec_interface_problems, closest_name (Levenshtein), format_step_table, step_param_problems (unknown parameter with the closest name, wrong type, missing required, a wait over 30 s) and scenario_quality (same rule order and messages as PowerShell; Interface items count as known steps, state paths and events; a path the spec names in backticks counts as a new state path). Tests: tests/python/test_scenario_quality.py (10 cases; the module did not exist before them).
Consequence: wait seconds are printed with :g (31, not 31.0), matching PowerShell's number text for whole values. The Interface and bare-name rules, the 30 s wait cap and the file kinds are generic; the game-specific part is the catalogue the adapter generates. Not ported yet in the test author: settings, reply check and retry, red gate, lock, revisions, briefs and the plan checks.

## 075: The red gate: plan checks, reading a scenario run, retry, feasibility, decision

Context: after the test author writes a scenario the watcher must know whether it is a real red test: the run result has to be read from the run tool's output, a crash retried once, an unreachable precondition found, and the gate has to accept, send the author back or stop (core/testauthor_lib.ps1: Get-PlanVisible, Get-SpecCriteria, Get-PlanProblems, Get-AuthorFailLine, Get-ScenarioRunResult, Invoke-ScenarioRunWithRetry, Get-BaseRunLine, Get-FailStep, Get-ScenarioFeasibility, Get-RedGateDecision).
Decision: `src/spec_forge/red_gate.py`: plan_visible, spec_criteria, plan_problems, author_fail_line, scenario_run_result (PASS, FAIL, or BROKEN with kind base, author, watchdog, timeout, crash, nooutput or broken; crash and nooutput set retry), run_with_retry (one retry, both outputs kept, 'also on the retry' when the kind repeats; the runner is a function passed in), base_run_line, fail_step, scenario_feasibility (identical failing step and event hash before and after the feature, or a count threshold on a name the spec never mentions) and red_gate_decision (accept, retry or stop; a red base or a down run stops; a pass at base retries, then stops; a pass on the task tip may pass). Tests: tests/python/test_red_gate.py (15 cases; the module did not exist before them).
Consequence: the run itself (starting the game, the watchdog, reading the runs file from disk) is an adapter concern and stays out; the module only reads text. Patterns are case-insensitive as -match is in PowerShell. Not ported yet in the test author: settings, reply check and retry (Get-AuthorReplyCheck, Receive-AuthorReply), lock entries and revisions, briefs, Move-TestAuthorFiles.

## 076: Test author settings, start arguments and the reply check

Context: the test author has no write tool; its scenario files and plan come back as file blocks in the final reply and the watcher checks them against the author's write globs before writing (core/testauthor_lib.ps1: Read-TestAuthorSettings, Get-TestAuthorPath, Get-TestAuthorArgs, Get-AuthorReplyCheck, Receive-AuthorReply, Get-ProbeResult).
Decision: `src/spec_forge/test_author.py`: AuthorSettings and read_test_author_settings (the 'testAuthor' object of the session file; none means disabled; empty model means the builder, else opus; revisions 0 is kept, turns and attempts 0 are ignored; the file markers are read either way), author_path, author_args (Read, Grep, Glob, Skill only), author_reply_check ('no file block in the reply' first, then unterminated, outside its files, duplicate, empty), receive_author_reply (retry before the last run, stop with 'test author failed: <first>' on it, else write the files) and probe_result. Tests: tests/python/test_author_reply.py (10 cases; the module did not exist before them).
Consequence: file blocks are checked and written by the existing file_blocks module, so the checks stay the same for the verifier and the author. Not ported yet in the test author: Move-TestAuthorFiles, lock entries and revisions (Save-TestLock, Get-Lock*), objection regex and the briefs.

## 077: The test author's lock file, objection rules and watcher outcomes

Context: after the author's scenarios pass the red gate they are locked (sha256 per file); the builder may not change them, may object once, and the watcher decides the verdict from the locked runs (core/testauthor_lib.ps1 lines 476 to 600).
Decision: in `src/spec_forge/test_author.py`: file_sha256, save_test_lock (one '<sha256><TAB><path>' line per file; a revision appends 'revision N' and the new hashes), lock_entries, lock_revision, lock_changed, lock_paths, lock_audit_rows (hard row for a changed or deleted locked file), objection_regex, format_objection_line, locked_objection (first objection naming a locked id; case-sensitive as [regex]::Matches is), objection_step (none, revise, cap), locked_verdict_lines, author_reason, revision_outcome (RevisionResult to rerun, verdict, QUEUE note and report section), add_revision_note, evidence_audit_rows (hard when a visible criterion is proven by data only; soft without a Checks not done list), author_audit_rows (only with Scenario: required) and locked_run_outcome. Tests: tests/python/test_author_lock.py (13 cases; none of these existed before them).
Consequence: author_audit_rows is not called test_author_audit_rows because pytest would collect a name that starts with test_. author_reason joins the text outside blocks with single line breaks, so a blank line between pieces only survives when the reply had one. Not ported yet: Move-TestAuthorFiles, Invoke-ScenarioRevision, the briefs (New-TestAuthorBrief, Get-LockedBriefBlock, Format-TestAuthorReview), job base and the lock hand-off in the loop.

## 078: The test author's briefs, review section, file listing and move

Context: the builder's brief lists the locked scenarios, the reviewer's brief shows the plan and lock status, and the author gets its own brief, prompt and (after an objection) a revision section; on failure the author's files are moved out of the repo (core/testauthor_lib.ps1 lines 600 to 737).
Decision: in `src/spec_forge/test_author.py`: locked_brief_block, format_author_review and author_review_text (plan, lock, run lines from the job's files), format_revision_brief and RevisionInfo, author_brief (rules, allowed paths, step table from a catalogue passed in, revision, sent-back feedback with the need-file line, spec), author_prompt, author_run_args, author_files (.json write globs, sorted), move_author_files (scenario files go to <reports>/testauthor-stopped-<num>/; the scenarios' top folder and the reports folder are parameters) and set_report_section. Tests: tests/python/test_author_briefs.py (10 cases; none of these existed before them).
Consequence: the PowerShell code reads the scenarios' top folder and the reports folder from the data paths; here the caller passes them, so core has no game paths. File patterns use case-sensitive name matching (as recorded for the other glob ports). author_prompt keeps 'Docs/Reports' as a default argument. Not ported yet: Invoke-ScenarioRevision (needs the session runner), job base and the lock hand-off in the loop.

## 079: The review inputs of a finished job: job base, scenario runs, git diff

Context: the audit and the reviewer brief need the job's spec, report, changed files, diff, scenario history since the job started and the job base commit (core/review_lib.ps1: Save-JobBase, Get-JobBase, Get-ScenarioRuns, Get-JobReviewInput, Get-JobAuditText).
Decision: `src/spec_forge/job_review.py`: save_job_base (jobbase-<num>.txt, nothing without a sha), job_base (the record when it holds a 7 to 40 digit hex sha, else the merge-base with the batch branch and a note), scenario_runs (history lines since the job base file's modification time, the watcher's own run lines merged in, PNGs newer than that time; None without the scenarioHistory setting), job_review_input (spec by Docs/Tasks/<num>-*.md, report, changed and added files, diff and stat between base...head, tests doc) and job_audit_text. Git only reads, runs as a subprocess in the project folder and gives no lines when it fails (as 2>$null did). Tests: tests/python/test_job_review.py (8 cases, with a real temporary git repository; the module did not exist before them).
Consequence: the tasks and reports folders are arguments (defaults Docs/Tasks and Docs/Reports), so core holds no game paths. PNG and history matching use case-sensitive globs, as in the other ports. Time comparison uses the file's modification time in UTC. Not ported yet in 2b-3: Invoke-ScenarioRevision (needs the session runner), the scenario dashboard parts (2b-6) and the verdict wiring in the loop.

## 080: The scenario revision after a builder objection

Context: when the builder objects to a locked scenario the test author gets one revision; the watcher checks it like a first run and either locks it again, keeps the old files or stops (core/testauthor_lib.ps1: Invoke-ScenarioRevision).
Decision: `test_author.scenario_revision(root, num, settings, spec, objection, report, author, check)`: the author session is a function (brief, try) returning the final reply and the check is a function (files) returning red gate items, so the module runs no session itself. Up to two tries; file blocks are checked and written, an unchanged locked set means 'same' (the author kept it), the red gate decision (with the plan check) retries once with the feedback and then stops, accept writes the lock again as revision N+1 and returns the changed paths (locked files whose hash changed, then new files). A stop puts the original locked files back. Tests: tests/python/test_scenario_revision.py (7 cases; the function did not exist before them).
Consequence: as in PowerShell the red proof of a revised file is the first lock's base FAIL, not a new base run; the check runs on the task tip and its items are marked tip so a PASS is accepted. With this the test author's pure and file-level parts are ported; what remains of 2b-3 is running the author, reviewer and verifier sessions in the loop and the scenario dashboard (2b-6).

## 081: The dashboard watchdog

Context: a hung dashboard (three failed /api/health checks in a row) must be stopped and started again with no human step, and stale test servers must not pile up (core/watchdog_lib.ps1).
Decision: `src/spec_forge/watchdog.py`: watchdog_action (none for DASHBOARD_OFF, startup grace 60 s, fewer than 3 failures; restart; give-up at 3 restarts in one hour with the fixed give-up text), select_dashboard_process (marker in the command line and -Port, default 8765), format_log_line, write_watchdog_log (never raises), attention_lines, dashboard_health (GET /api/health, 200 only, no proxy), select_stale_test_server and cleanup_test_servers (test_servers.log: pid, port, root, started; kills stale servers, rewrites the log with the live ones), watchdog_restart, watchdog_loop and stop_dashboard_on_port. Process listing, kill, start and probe are one WatchdogSys of functions; the clock and sleep are arguments. Tests: tests/python/test_watchdog.py (14 cases, including a loop run with a fake clock: three restarts, give-up, clear when healthy).
Consequence: not ported: Select-OrphanTestProcess (no caller in PowerShell either), New-WatchdogSys (the real process listing, kill and start are platform and dashboard specifics for the adapter step 2b-7) and the intervention counter Add-Intervention, which is passed in as a record function until stage times (2b-4) are ported. The attention file is written as UTF-8 with LF and no BOM (Set-Content wrote PowerShell's UTF-8 with CRLF). The dashboard marker (progress.ps1) is a parameter with that default until the Python dashboard replaces it.

## 082: Stage times, part 1: interventions, durations, verify times, job file names

Context: the stage report shows where a task spends its minutes from files already on disk; the first part of core/stage_times_lib.ps1 holds the pieces that need nothing else: interventions log, durations, verify step times, done job file names, the verify line that never reached the run log, the end of setup and the usage minutes.
Decision: `src/spec_forge/stage_times.py`: add_intervention (kinds approve, continue, redo, ok, queue-repair, dashboard-restart; never raises), read_interventions (malformed lines skipped), intervention_counts, get_secs, format_dur (minutes keep counting past 60), verify_times (only real starts: line start, unescaped quote or JSON newline; each start time once; since filter), done_run_name and parse_done_run_name (millisecond names and the old whole-second ones), missing_verify_line and add_missing_verify_times (the appended line is compact JSON), setup_end and usage_minutes. Tests: tests/python/test_stage_times.py (8 cases; the module did not exist before them).
Consequence: add_intervention takes the reports folder and an optional time instead of reading data paths, so the watchdog passes it as its record function. The missing-verify line is JSON with non-ASCII kept (as recorded in 073). Not ported yet (next slices): stage rows, top stages and averages, the stage report and refused-commands report, the stage facts read from disk. The facts need the run-log job statistics (Get-JobStats in brief_lib.ps1), the turn audit and the notes coverage, which are agent-efficiency metrics of the game agent; they are ported with those libraries, and the stage report keeps only the generic columns until then.

## 083: Stage times, part 2: rows, top stages, averages, tool minutes, read back

Context: after the per-job facts the report needs one row per job (stage seconds, slowest stage, stages over their limit), the stages that cost most and the averages (core/stage_times_lib.ps1: Get-StageRow, Get-StageRows, Get-StageTop, Get-VerifyRunsAvg, Get-RowAvg, Get-ToolMinutes, ConvertFrom-StageSpan, Read-StageRows; Get-MdTable of core/progress_lib.ps1).
Decision: `src/spec_forge/stage_times.py`: StageFacts and StageRow (the generic stage fields plus the run-log efficiency fields, carried through), STAGE_LIMITS (queue 120, model 720, verify 240, post 90 s) and STAGE_KINDS, stage_row(facts, prev_end) (model = usage minutes minus verify, n/a when 0 or negative; queue counts only the idle part after the previous job's end; wait and queue never negative; total ends at the last post-job line, else the merge, else the model end), stage_rows (start order, gap to the next job's start), stage_top, verify_runs_avg, row_avg, tool_minutes (wall, api and tool minutes from the result lines), stage_span and read_stage_rows (the first table of stage-times.md). New module `md_table.py` (md_cells, md_table). Tests: tests/python/test_stage_rows.py (11 cases; none of it existed before them).
Consequence: stage_row takes the previous end as an argument, so the facts are not changed while the rows are built (PowerShell wrote prevEnd into them). Get-ToolsPerTurnAvg, Get-ToolMinutesAvg and Get-VerifyRunsAvg's siblings are row_avg calls. Not ported yet: the stage facts read from disk, the markdown stage report, the refused-commands report and Write-StageTimes (next slice).

## 084: Stage times, part 3: facts from disk, the stage report, the refused-commands report

Context: the last part of core/stage_times_lib.ps1 reads the facts of each finished job from the files on disk and writes stage-times.md and refused-commands.md (Get-StageFacts, Format-StageReport, Format-PostStepTable, Format-RefusedReport, Write-StageTimes).
Decision: in `src/spec_forge/stage_times.py`: stage_facts (done job files give queued and start, the latest start per job; brief, run log, report, git reflog, housekeeping.log, owner_verdicts.txt, interventions.log and QUEUE.md give the rest; post-job lines count from the model end to 10 minutes later and before the next job's end; the intervention log overrides the inferred count; last above 0 reads the newest last+2 jobs), format_stage_report (one row per job, top slow stages, verify runs, brief bytes, tool minutes, Maintainer interventions, post-job step table), format_post_step_table, format_refused_report (shapes by count then name, jobs with x-counts) and write_stage_times. DeniedShape and the denied_shapes field carry refused commands for the refused report. Tests: tests/python/test_stage_report.py (8 cases; none of it existed before them).
Consequence: the report keeps only the generic columns (queue, setup, model, verify, post-job, merge, total, slowest, over limit, tool minutes). The PowerShell columns and lines for tools per turn, index first and misses, greps, edits, single-call turns, serial pairs, turn classes, edit-only runs and notes coverage need Get-JobStats and the turn audit; they are added when those are ported, and the facts already have the fields. The check that the brief did the index lookup (idx_first) is not read. The run log creation time comes from st_birthtime where the platform has it (Windows, macOS), else the setup end falls back to the brief time. Times are naive local, as in PowerShell. Phase 2b-4 left: merge, branch, housekeeping libraries.

## 085: Housekeeping, part 1: whitelist, scratch moves, merge attention, planner file guard, retention

Context: the watcher keeps the tree tidy with strictly whitelisted, non-destructive actions (core/housekeeping_lib.ps1). The rules and file-level pieces come first; the git workflow that uses them follows.
Decision: `src/spec_forge/housekeeping.py`: hk_glob_regex and build_whitelist (planner, data, draft, verdict and bot-metric files plus the adapter's .uid ignore globs and a project `extra` list; no game paths inside), HK_JUNK, format_top_dirs, scratch_moves (folder and permanent list are arguments), recently_written (drafts lane only) and planner_retry_wait, merge_attention_lines and update_merge_attention (on-complete mode never raises an attention line), write_hk_log (dry run writes nothing, never raises), dirty_planner_files, save_planner_files and restore_planner_files (an older copy that came back is restored, a line-ending-only change silently, a file that differs from HEAD is an outside writer's and is kept and logged), per_job_number, retention_moves, log_rotation_needed (5 MB for run-batch.log and run-scout.log, 20 MB for other logs), archive_dir, report_folder_stats and report_retention (untracked files only, nothing moved when git ls-files fails, files under 2 minutes old and the running job's files stay, a rotated log goes whole to the archive and its tail stays). Tests: tests/python/test_housekeeping_rules.py (20 cases; the module did not exist before them, some use real temporary git repos).
Consequence: git is called as a subprocess with errors logged, never raised. Not ported yet (next slice): invoke_housekeeping, the switch, merge and commit workflow. Times are naive local, as Get-Date was.

## 086: Housekeeping, part 2: the git workflow of one pass

Context: after a job the watcher leaves the task branch, commits the pipeline's data files and tidies scratch files (Invoke-Housekeeping with Switch-ToBatch, Get-Tree, CommitPlanner, LogFail and the attention file in core/housekeeping_lib.ps1).
Decision: `src/spec_forge/housekeeping.py`: invoke_housekeeping(root, config, deps, dry, branch_only, git) returns HousekeepingResult(skipped, message, dirty). Steps as in PowerShell: skip on a git error or a merge/rebase in progress; from task/NNN-* go back to the batch branch (RED or unknown verdict is left unless branch_only, on-complete mode switches without merging, no auto ancestor is left), data files committed on the task branch first, other changes stashed if the switch fails (data and log files never), ff-only merge else a merge commit, a conflict is aborted; then Docs scratch deletion, junk unstaging, one-time untrack of the config folder, scratch script moves, the whitelist commit with one retry. Failures are logged once per reason and then only counted in housekeeping_repeat.txt; needs_attention.txt keeps merge lines. Project data is HousekeepingConfig (folders, whitelist, permanent tools, scratch and config folder); functions from libraries not ported yet are HousekeepingDeps (base_branch, is_batch_branch, merge_mode, set_queue_note, restore_task_data_files, sleep, now). make_git is the real runner with a record hook. Tests: tests/python/test_housekeeping_run.py (23 cases on real temporary git repos, including that no destructive git command runs; the function did not exist before them).
Consequence: the "file held open" check of CommitPlanner uses a plain read open; Windows share modes are not reproduced, so a writer's lock is detected only where the OS refuses the open. Deps stay injected until the branch and merge libraries are ported (next). The default config folder is .claude with a generic .gitignore note instead of the game agent's text.

## 087: Branch plan of a task (branch library, part 1: pure and read-only)

Context: every task chooses its branch (spec words `Base:` and `Trial: yes`), and the housekeeping pass needs the base branch, the batch-branch test and the merge mode (core/branch_lib.ps1, Get-MergeMode of core/merge_lib.ps1). Housekeeping took them as injected functions (086).
Decision: new `src/spec_forge/branch_plan.py`: get_spec_branch (Status: line in the first 8 lines), branch_pill, base_branch (setting, else the checked-out auto/ branch, else the newest auto/ branch), is_batch_branch (setting, else any auto/ branch), worktree_of, check_base_branch_name (named so pytest never collects it), base_branch_choices, task_branch_plan (BranchPlan base, lands, trial, own), format_branch_brief_line, spec_deps_text, task_spec_text, any_spec_text (worktree, else the task or trial branch), base_conflict (stacked tasks need the same base), job_start_point (the dependency lookup is an argument until the merge library is ported), merge_mode_of and merge_mode (`Merge: now` in the spec header or the immediate setting). The setting values come from read_agent_settings. Tests: tests/python/test_branch_plan.py (14 cases, git cases on real temporary repos with a second worktree; the module did not exist before them).
Consequence: set_branch_words and item_branch stay in spec_text.py (060). Not ported yet (branch library part 2, write operations): merge_into_branch, complete_trial_task, land trial, set_task_branch_choice, make master the base, set_base_branch_setting; they need the merge library's Complete-TaskMerge, Add-CompletedMark and Switch-WithCarry.

## 088: Merge library, part 1: path kinds, commit selection, queue and union text, merge state

Context: core/merge_lib.ps1 (904 lines) decides which dirty files a job commits, how bookkeeping files merge and which task branches are still unmerged. Its pure rules and read-only git and file parts come first; the Mark completed flows, conflict cards, carry files and the merge agent follow.
Decision: `src/spec_forge/merge_rules.py` (pure): DataRels (tasks, reports, index, tracker, tracker log, knowledge folders; Docs/ layout by default), like (PowerShell -like: wildcard without case), default_path_kinds, read_path_kinds (any of the four keys overridden by the `path_kinds` setting), path_kind_of (union, ephemeral, generated, data), merge_data_paths (`data_paths` setting), merge_path_kind (queue, task, data, code), merge_queue_text, add_missing_queue_rows, merge_union_text (.tsv sorted union, completed.txt appended, test rows inserted after their nearest earlier line), select_commit_paths (watcher, dashboard, ephemeral, another task's new test file, planner path unless the spec names it, untouched dirty-at-start file), select_narrow_files. `src/spec_forge/merge_state.py` (git read-only and files): dirty_paths, path_hash (upper-case SHA1, as the snapshot files already hold), save and read dirty-at-start, planner_paths, commit_plan, narrow_changed_files, set and read merge refusal, task_branch_name (only a real checkout counts), branch_merged, unmerged_task_nums, merge_state, stack_base. Tests: tests/python/test_merge_rules.py (16 cases) and tests/python/test_merge_state.py (9 cases, real temporary repos); none of it existed before them.
Consequence: names are compared without case as PowerShell did (-like, -eq); a hashtable key lookup of the start snapshot is exact because both sides come from git output. The .tsv sort is by code point, PowerShell's ordinal sort by UTF-16 unit; they differ only for characters above U+FFFF. Not ported yet: report and branch file reads (Get-TaskReportSource, Read-BranchFile, diff page), Complete-TaskMerge and its worktree variant, release follow, merge target, conflict resolution and cards, Resolve-TaskMerge, carry files and Switch-WithCarry, Restore-TaskDataFiles, Move-RejectedTask. Dirty-path reading uses the same subprocess helper style as housekeeping (Python 3.13, UTF-8).

## 089: Merge library, part 2: reading a task's files from its branch

Context: the report page and Mark completed read the report, shots and diff of a task that is not merged yet, straight from its branch (core/merge_lib.ps1: Get-TaskBranch, Test-ReportStub, Invoke-GitBytes, Read-BranchFile, Get-TaskReportSource, Read-TaskReportText, Get-TaskBranchDiff, Get-TaskDiffPageHtml, Get-BranchShotLinks).
Decision: new `src/spec_forge/branch_reads.py`: any_task_branch (task, trial or rejected branch of a number, newest commit first; named so it does not clash with branch.task_branch), is_report_stub (no Verdict line, or under 600 characters with the turn-budget placeholder), git_bytes (binary output, 15 s timeout), read_branch_file (name checks, `git cat-file` without a checkout, size cap 8 MB, clear errors), task_report_source and read_task_report_text (the tree wins unless missing or a stub and the branch has a real one), task_branch_diff (`git diff HEAD...branch`, cut at 400000 characters), task_diff_page_html (everything escaped) and branch_shot_links (shots folder plus scenario paths named in the report, at most 12). Tests: tests/python/test_branch_reads.py (11 cases on real temporary repos; the module did not exist before them).
Consequence: the file cache of Read-BranchFile was a script-level hashtable; it is now an optional dictionary argument owned by the caller (no hidden global state), keyed by branch tip, path and cap, and emptied at 64 entries as before. The report text from the tree is read with BOM handling like ReadAllText; branch bytes are decoded as UTF-8 with replacement. HTML encoding matches WebUtility.HtmlEncode (single quote as &#39;). Not ported yet: Complete-TaskMerge and its worktree variant, release follow, merge target, conflict resolution and cards, Resolve-TaskMerge, carry files, Restore-TaskDataFiles, Move-RejectedTask.

## 090: Merge library, part 3: release and the merge target

Context: after Mark completed the release branch (master by default) follows the batch tip, and the dashboard shows and moves the target (core/merge_lib.ps1: Move-ReleaseBranch, Invoke-ReleaseFollow, Test-MergeTargetBranch, Move-TargetToBatch, Get-MergeTargetInfo, Read-ReleaseState; the release keys of Read-AgentSettings and Get-ReleaseBranchOf in core/model_policy_lib.ps1).
Decision: `settings.py` reads the release keys: release_branch, push_after_complete, merge_agent, merge_target (batch, master or branch) and target_branch, with the migration of an old release_branch ('' = batch, master = master, other = branch) and release_branch_of (batch '', branch = target_branch, else master). New `src/spec_forge/release.py`: move_release_branch (update-ref by fast-forward only, worktree untouched; its old commit tagged '<branch>-before-release' once and never moved; a plain push with push_after_complete, a failure is the state text), invoke_release_follow (writes release-NNN.txt, adds the batch-only note when the target is off), read_release_state, check_merge_target, move_target_to_batch and merge_target_info (the restart banner text is an argument). Tests: tests/python/test_release.py (12 cases on real temporary repos with a local bare remote as the push target; none of it existed before them).
Consequence: ceiling and limitGuard stay with model_policy; writing settings (Save-AgentSettings) is not ported yet. A bad target_branch keeps the empty default, as in PowerShell. Not ported yet: conflict resolution and merge cards, Resolve-TaskMerge, merge record, carry files and untracked copies, Restore-TaskDataFiles, Complete-TaskMerge and its worktree variant, Move-RejectedTask.

## 091: Merge library, part 4: carry files, untracked copies, task data files

Context: bookkeeping files (generated, ephemeral, union, data) must never block a merge or a branch switch, and the files an unmerged task commit holds must come back into the tree (core/merge_lib.ps1: Split-GitOutput, Save-CarryFiles, Restore-CarryFiles, Switch-WithCarry, Restore-BranchFile, Get-DataRels, Restore-TaskDataFiles, Hide-UntrackedCopies, Show-UntrackedCopies, Write-PathBytes).
Decision: new `src/spec_forge/merge_carry.py`: split_git_output (warnings such as the CRLF/LF notes versus real errors), write_path_bytes, save_carry_files (the dirty paths the ref changes: a known kind is carried, bytes saved, a tracked file restored from HEAD, an untracked one moved aside; an Maintainer file goes to blocked), restore_carry_files (the bytes back when git did not change the file, else line union for union files, the carried QUEUE.md with the merging task's row from the new version and any rows only the new one has, the rest keeps the new version; returns the dropped paths), switch_with_carry (one retry with the carry, blocking Maintainer files named), restore_branch_file (exact bytes, the index untouched), restore_task_data_files, hide_untracked_copies and show_untracked_copies (identical untracked copies are taken out before a merge and put back unless the merge brought the file). Tests: tests/python/test_merge_carry.py (13 cases on real temporary repos; none of it existed before them).
Consequence: restore_carry_files reads the new text with BOM handling and writes UTF-8 without BOM, as PowerShell did. switch_with_carry takes the path kinds as an argument (the caller reads them with read_path_kinds). Not ported yet: conflict resolution and merge cards, Resolve-TaskMerge, the merge record, Complete-TaskMerge and its worktree variant, Move-RejectedTask.

## 092: Merge library, part 5: conflict resolution, the resolver card, the merge record

Context: when a task branch conflicts with the batch branch the bookkeeping files are resolved by rule and the maintainer decides the code files on a card (core/merge_lib.ps1: Resolve-MergeConflicts, Get-ConflictHunks, New-MergeCard, Save/Read-MergeConflict, Get-MergeKindWords, Format-MergeRefusal, Add-MergeRecord, Clear-MergeConflict, Get-MergeRawText; Get-MergeWorktreePath and Remove-MergeWorktree of core/merge_agent_lib.ps1; Get-PostJobChild).
Decision: new `src/spec_forge/merge_conflicts.py`: resolve_merge_conflicts (QUEUE rows, line union for union files, the task's side for the task's own files, the batch side for other data; a code path follows the maintainer's choice task or keep, else it is left; a side that deleted the file removes it), conflict_hunks (diff3 sides), merge_card (hunks of each code file with each side cut at 40 lines, the rule-resolved files, branch names, QUEUE numbers, time), save, read (None when missing or broken) and clear the card (merge-NNN.json), merge_kind_words, format_merge_refusal (code files first), add_merge_record (merge-NNN.md, one line per decision), merge_raw_text (only a path the card lists, exact case), merge_worktree_path (<temp>/agent-merge-<8 hex of the lower-case root hash>/merge-NNN), remove_merge_worktree (also a stray folder) and post_job_child (the FINISHING guard on command lines: post-job step, scout refresh, housekeeping). Tests: tests/python/test_merge_conflicts.py (11 cases; the conflicts are made by real git merges; none of it existed before them).
Consequence: the card JSON is written with 2-space indent and non-ASCII kept (PowerShell's ConvertTo-Json wrote 4 spaces and \u escapes for some characters); both are plain JSON for the readers. The caller passes the union patterns (read_path_kinds) instead of a default read inside. Get-GuardInput, which lists live processes, is not ported: the caller supplies the command lines. Not ported yet: Resolve-TaskMerge, Request-MergeAgent (needs the merge agent state), Complete-TaskMerge and its worktree variant, Move-RejectedTask, the merge agent library.

## 093: Completed marks

Context: the maintainer's Mark completed / Back to Done clicks are kept as lines in reports/completed.txt (core/board_lib.ps1: Get-CompletedMarks, Format-CompletedLine, Add-CompletedMark). The merge flows need Add-CompletedMark as an injected step.
Decision: new `src/spec_forge/completed_marks.py`: get_completed_marks (latest state per number, bad lines ignored), format_completed_line (ValueError on a bad number or state), add_completed_mark(reports_dir, num, state, now) (appends one line, returns '' when the latest line already has this state, reads the file fresh). Tests: tests/python/test_completed_marks.py (8 cases, failed at collection before the module existed).
Consequence: the reports folder is a parameter, not read from settings; the time comes from the caller. The cached reader (Read-CompletedMarks) is not ported: callers read the file and call get_completed_marks.

## 094: Merge a task with the maintainer's choices (resolve_task_merge)

Context: the resolver card of a stopped merge is answered with one choice per code file; Resolve-TaskMerge (core/merge_lib.ps1) then merges in a temp worktree and fast-forwards the batch branch.
Decision: new `src/spec_forge/task_merge.py`: resolve_task_merge(root, num, choices, rels, settings_file, running, now, procs, status, temp_dir) -> MergeOutcome(ok, code, msg, release). Order of refusals (all 409, nothing changed): no open card, a job running, a post-job step still FINISHING, task already merged, checkout not on the batch branch, a code file without a valid choice (task or keep), new conflicts since the card, the merge commit failed, Maintainer files that would be overwritten (carry blocked), fast-forward failed. On success: the temp worktree is removed, the merge record and completed mark are written, the card and the refusal file are removed, the release branch follows. Tests: tests/python/test_task_merge.py (12 cases on real repos; failed at collection before the module existed).
Consequence: add_completed_mark needs no injection (it is Python now); the process list and status text come from the caller. Settings are read from the settings file passed in, not from a global. The remaining merge flows (Complete-TaskMerge with its worktree variant, Move-RejectedTask, Request-MergeAgent) are still open.

## 095: Branch library, part 2 (write operations)

Context: the Branch block, trials and "make master the base" write specs, refs and settings (core/branch_lib.ps1: Set-SpecBranchWords, Merge-IntoBranch, Complete-TrialTask, Set-TaskBranchChoice, Set-MasterAsBase, Set-BaseBranchSetting). Complete-TaskMerge needs the first three.
Decision: new `src/spec_forge/branch_write.py`: set_spec_branch_words (Base:/Trial: words of the Status line in the first 8 lines, CRLF kept), merge_into_branch (fast-forward = ref move with compare-and-swap; else a merge commit in a temp worktree that is always removed; a conflict is aborted and names the files), complete_trial_task (mark, task/ renamed trial/, nothing merged), set_base_branch_setting (every other settings key kept, temp file then replace), set_master_as_base, set_task_branch_choice (400 unknown choice, 409 running or bad base, 404 no spec), and the shared `CompleteResult`. Tests: tests/python/test_branch_write.py (23 cases on real repos; failed at collection before the module existed).
Consequence: settings JSON is written compact with non-ASCII kept (like ConvertTo-Json -Compress, without \u escapes). Invoke-LandTrial follows with Complete-TaskMerge, because it calls it. Paths (tasks folder, settings file, path kinds) are arguments instead of Get-DataPath lookups.

## 096: Mark completed (complete_task_merge, worktree variant, land trial)

Context: the maintainer's Mark completed click merges a finished task into its batch branch (core/merge_lib.ps1: Complete-TaskMerge, Complete-TaskMergeInWorktree, Get-MarkWorktreePath, Clear-MarkMergeWorktrees; core/branch_lib.ps1: Invoke-LandTrial).
Decision: `src/spec_forge/task_merge.py` gets complete_task_merge (a trial is only marked; a task with its own Base: lands there by ref or temp worktree; a job running on another branch gets the merge in a temp worktree; otherwise fast-forward, else a merge with bookkeeping conflicts resolved by rule and code conflicts leaving a resolver card; Maintainer files that would be overwritten block; unmerged dependencies, the FINISHING guard, a running job and a checkout off the batch branch refuse; every refusal writes refusal-NNN.txt except the plain running and dependency ones, as before), complete_task_merge_in_worktree (compare-and-swap on the batch ref, the shared QUEUE row and completed mark in the merge commit, release follows, a restart note when the watcher code folder changed), mark_worktree_path, clear_mark_merge_worktrees and invoke_land_trial. Tests: tests/python/test_complete_task_merge.py (24 cases on real repos; the module did not exist before them).
Consequence: the dependency numbers come from the spec header in the tasks folder (the PowerShell queue read the same header); the watcher code folder is the parameter `code_dir` (default "agent", as in PowerShell), not a name in logic; process list, status text and temp folder come from the caller. Still open: Move-RejectedTask, Add-StackedPlannerFiles, Request-MergeAgent and the merge agent library.

## 097: QUEUE.md row reader and the one row writer

Context: Move-RejectedTask and other flows write QUEUE rows through Set-QueueRow and Update-QueueText (core/progress_lib.ps1); the planner writes QUEUE.md without the state lock, so a write must never overwrite a file that changed after it was read.
Decision: new `src/spec_forge/queue_write.py`: read_queue_rows (valid rows; repairable rows returned repaired and listed; bad rows listed), update_queue_text (read, apply the change, re-read just before replacing, retry up to 20 times when the file changed, wait up to 10 s for a file open elsewhere, log `QUEUE hash a -> b` or the retry line to housekeeping.log, write by temp file and replace), repair_queue_file, set_queue_row (ValueError 'invalid row: ...', replace by number or append) and short_hash. Tests: tests/python/test_queue_write.py (8 cases, including an outside writer between read and write).
Consequence: PowerShell compared bytes under an exclusive file handle; Python re-reads and replaces atomically (a tiny window remains between the compare and the replace, as the planner is a single occasional writer; recorded in the review notes). Time, sleep and clock are arguments, so the tests need no real waiting.

## 098: Redo of an unmerged task and stacked planner files

Context: Reject sends a task back (core/merge_lib.ps1: Move-RejectedTask) and a stacked task branch needs its spec and row from the batch (Add-StackedPlannerFiles).
Decision: new `src/spec_forge/rejected.py`: move_rejected_task (the branch is renamed rejected/NNN-..., a second one gets a time suffix; the spec is restored from the branch first; rows of task branches that contain its tip go to todo with 'rebuild: NNN was redone'; a merged task changes nothing; a failed rename raises) and add_stacked_planner_files (spec files and the QUEUE row missing on the stacked branch come from the batch in one commit 'chore: planner files (NNN spec and row, stacked)'). Tests: tests/python/test_rejected.py (6 cases on real repos).
Consequence: the time for the suffix and the queue writes comes from the caller. Still open in the merge area: Request-MergeAgent and the merge agent library.

## 099: The merge agent library

Context: a refused Mark completed with real code conflicts can be handed to the merge agent (job merge-NNN) that resolves them in a temp worktree, proves the result with verify and leaves a branch for the maintainer's Accept (core/merge_agent_lib.ps1 and Request-MergeAgent of core/merge_lib.ps1).
Decision: new `src/spec_forge/merge_agent.py`: merge_agent_on, state file (merge-NNN-agent.json: queued, running, ready, needs you), new_merge_worktree, merge_agent_input, format_merge_agent_brief and prompt, merge_report_sections and check_merge_report (STOP reason, missing sections), invoke_merge_agent_claude (one headless claude call in the worktree, stream to a log), invoke_merge_agent_job (at most 2 attempts; a result counts only without markers, with a complete report and a verify pass; ready = commit in the worktree plus branch merge/NNN-<slug>; otherwise 'needs you' and the findings appended to merge-NNN.md; the worktree is always removed), approve_merge_agent (fast-forward only while the batch tip is still the agent's base, carry rules of Mark completed, completed mark, release follows), clear_merge_agent and request_merge_agent (job file, run file, queued state, merge record). The agent and the verify run are callables. Tests: tests/python/test_merge_agent.py (23 cases on real repos with stub agents; the module did not exist before them).
Consequence: with this the merge library of core/merge_lib.ps1 and core/merge_agent_lib.ps1 is ported, except Get-GuardInput (live process listing, the caller passes the command lines) and the HTML of the resolver card (part of the dashboard). After Accept the checkout shows merge-NNN.md modified, because the record line is appended after the fast-forward (same as PowerShell). The claude call test uses a stub script with a Python shebang, so it runs on POSIX only for now.

## 100: Scout, part 1: the plain lookup

Context: the scout answers "where is X" from the project's own knowledge files without a model (core/scout_lib.ps1, first half): keywords and aliases of the question are scored against table lines and code map lines, and an answer is served only while its file and symbol still exist.
Decision: new `src/spec_forge/scout.py`: get_scout_aliases, get_scout_keywords (identifiers weigh 3, plain words 1, stop words dropped, alias terms by prefix), get_scout_score, get_scout_candidates (table lines and code map lines, junk or a stale comment marks an entry), get_scout_symbol_parts, find_scout_symbol, get_scout_near_idents, check_scout_symbol_near (+-40 lines) and invoke_scout_lookup (threshold min(3, question weight), two distinct keywords or one rare one, verified in code, groups written together come along, at most 5 unless several tie, junk-marked entries only as 'stale:' labels when nothing live matches). Tests: tests/python/test_scout_lookup.py (12 cases on a temporary project).
Consequence: the three knowledge locations are `ScoutPaths` arguments (no fixed Docs/ names in logic) and the per-lookup file cache is an argument, not a script variable. The PowerShell function Test-ScoutSymbolNear is named check_scout_symbol_near (a non-test function never starts with test_). Part 2 (stale sweep, write-back, answer parsing, unstale, section index, stale report) follows.

## 101: Scout, part 2: knowledge upkeep

Context: the second half of core/scout_lib.ps1 keeps the knowledge files true: it parses model answer lines, writes them back as groups, marks entries whose symbol is gone, repairs false markers, keeps the section index of big docs and reports stale references.
Decision: new `src/spec_forge/scout_knowledge.py`: convert_scout_answer_line (bullets, table rows, bold, backticks, path:12 / :12-30 / #L12 / :12:5; reasons no location, junk word, file missing), resolve_scout_path, scout_tracked_files (git ls-files, cached by the caller), scout_answer_has_file, add_scout_knowledge (one group id per answer, same question never twice, rejects into scout.log), set_scout_stale, invoke_scout_stale_sweep (once a day by the stamp file; counts every dead entry, marks it once), invoke_scout_unstale, repair_scout_knowledge, get_section_indexed, update_section_indexes, get_scout_stale_refs, write_scout_stale_report, write_refresh_slow, get_scout_call_chunks. Tests: tests/python/test_scout_knowledge.py (25 cases). `ScoutPaths` gained `reports` and `index` folders (defaults Docs/Reports, Docs/Index).
Consequence: ported 1:1 except three text changes that only touch generated files: the scout.md header, the section-index marker text and the stale report title no longer name agent/core/scout.ps1. Section-index files keep the same `<!-- section-index` prefix, so either side rebuilds the other's block. The slow-refresh seconds are rounded like PowerShell's [int] cast (126, not 125, for 125.7). The scout command (scout.ps1) and its eval, coverage and self-test scripts are the next slice.

## 102: The watcher runs separately (watch command)

Context: the maintainer said the original PowerShell agent keeps running by itself and the Python agent must run separately. Until now the loop (run_loop) was only a library; nothing started it.
Decision: new `src/spec_forge/watch_cli.py` (`python -m spec_forge.watch_cli --project DIR --command CMD`). State lives in DIR/.spec-forge (own inbox and agent_status.txt), so the PowerShell agent's inbox, status and reports are never read or written. It refuses to start (exit 2) while the PowerShell agent's Docs/Reports/agent_status.txt says RUNNING, and without --command or an existing project. No repo is passed to the loop, so no branches are touched. Tests: tests/python/test_watch_cli.py (4 cases) and a demo run on a temporary folder.
Consequence: the Python watcher can run on a real project next to the PowerShell agent without sharing files, but jobs start only from its own inbox. It is not a replacement yet: no limit sampling, no branch handling, no review loop (2b-3). The job command line is split with shlex (POSIX mode off on Windows); a Windows run needs a check before real use.

## 103: spec-forge is not for the original game; the PowerShell-agent guard is gone

Context: the maintainer said spec-forge will never run on the original game; it is for other work. The original PowerShell agent stays what it is and is not replaced.
Decision: the watch command no longer checks the PowerShell agent's Docs/Reports/agent_status.txt (DECISIONS 102 guard removed, its two tests replaced by one that checks only the own inbox is read). The open question "does spec-forge replace the original agent" is answered: no. The PowerShell code stays the reference for the port, nothing more.
Consequence: no code in the repo needs to share a folder or a status file with the original PowerShell agent. original-shaped defaults that were ported (Docs/Knowledge, Docs/Reports and similar) stay as overridable arguments or defaults; a later cleanup may rename them when a first real project fixes the layout.

## 104: Review step wired (run_review)

Context: the review library (audit, brief, verdict rule, report section) existed as separate functions; nothing ran them in order after a job. the maintainer wants a runnable agent with working loops (STATE queue item 3).
Decision: new `src/spec_forge/review_run.py`: `run_review(root, num, settings, author, run_agent, five=...)` reads spec, report and the diff against the recorded job base, runs the scripted audit, writes review-brief-<num>.md, starts the reviewer through an injected `run_agent(argv, log)` (argv without the executable), saves review-<num>.md from the final message, applies review_outcome and writes the '## Review' section into the report. No review (state off or none) and a skipped review (5 h usage at or above max_five) never start the agent; a reply without a `Review: PASS|FAIL` first line leaves the review missing and the verdict unchanged. Tests: tests/python/test_review_run.py (4 cases on a real temporary git repo with a fake reviewer).
Consequence: the next slices wire the same way: verifier step, test author with the red gate before the builder, then a pipeline start_job that chains builder, verify, review and verifier inside run_loop and updates the QUEUE row from the final verdict. The reviewer model is the review setting, else the builder's model passed in. Not yet verified against a real `claude` stream (DECISIONS 027 applies to the result event too).

## 105: Verifier step wired (run_verifier)

Context: second loop-wiring slice, after the review step (DECISIONS 104).
Decision: new `src/spec_forge/verifier_run.py`: `run_verifier(root, num, settings, markers, run_agent, verify_text=, pngs=)` picks the mode (gate for GREEN or NEEDS-EYES, evidence for RED with `BUILD: PASS` in the verify text, else skipped), writes verify-brief-<num>.md (the builder report is included in evidence mode), starts the verifier through an injected `run_agent(argv, log)`, saves its report from the file block of the final reply, applies verifier_mode_outcome and writes the '## Verifier' section. Off and skipped never start the agent; no report block means 'unavailable' (soft, the verdict stays). Tests: tests/python/test_verifier_run.py (5 cases).
Consequence: the settings' program-stop arguments (stop_args) are not run yet; the verifier brief tells the session to stop the program itself. The verify text (BUILD line) and the scenario PNG list are arguments: the pipeline slice supplies them from the adapter's verify step.

## 106: Scheduled progress check every 10 minutes

Context: the maintainer asked for a recurring check of the state that then carries on with the queue, so the work continues while he is away.
Decision: a send_later reminder every 10 minutes (each firing re-schedules the next one) that runs the tests, reads the state file, does the next queue step, commits and pushes, and reports one line. It stops when the maintainer says stop or the queue is empty.
Consequence: reminders only arrive between turns of this session; if the session is stopped they stop too.

## 107: Job pipeline and the loop's outcome hook

Context: after the review (104) and verifier (105) steps the loop still started only the builder, and the loop read the outcome from the report's Status line, while the review library reads a Verdict line.
Decision: new `src/spec_forge/pipeline.py`: `Pipeline(build, PipelineConfig)` with `start(job)` (a start_job for run_loop) and `outcome(job)`. Order: builder, a Status line is copied into a Verdict line when the report has none, the adapter's verify step (text with the BUILD line), the commit hook, run_review, run_verifier (not after a REVIEW-FAIL), one outcome word (green, needs-eyes, red; REVIEW-FAIL and NEEDS-ATTENTION are red; no report = missing). The builder's exit code is returned unchanged. `run_loop` gained `outcome_of`, which wins over the report-based outcome. Tests: tests/python/test_pipeline.py (7) and one in test_loop.py.
Consequence: the commit hook runs before the review because the review diffs the job base against HEAD; run_loop's own commit_job_changes afterwards finds nothing new. A job report must carry a table row `| N | ... |` per spec criterion or the audit fails the review (hard row), which the spec-forge brief must tell the builder; check this against the generic brief. The test author with the red gate before the builder is the next slice; the watch command does not use the pipeline yet.

## 108: The watch command runs the pipeline (builder mode)

Context: the pipeline (DECISIONS 107) existed but nothing started it; the watch command only ran a plain job command.
Decision: `watch_cli` gained a builder mode: `--builder-cmd claude [--settings FILE] [--git] [--model M] [--permission-mode P] [--verify-command CMD] [--base-branch B]`. One claude command runs the builder (make_start_job), the reviewer and the verifier (run_to_log with the review and verifier argv). Review, verifier and file markers come from the session file (the `review`, `verifier` and `fileMarkers` objects); no file means no review and no verifier. With `--git` the loop works on task/<job>, the job base is recorded before the builder, the job's changes are committed before the review, and `.spec-forge/` is added to .git/info/exclude so state files are never committed. `--command` keeps the plain mode. Test: an end-to-end run with a stub claude on a real temporary git repo (builder, review PASS, verifier proof, branch, report sections, GREEN status).
Consequence: this is the first runnable end-to-end loop. Not verified against a real `claude` stream yet (DECISIONS 027): the stub emits the `result` event shape the library reads. The test author and its red gate are not in the chain yet (AuthorSettings() is disabled). The stop arguments of the verifier and a real limit sample are still missing.

## 109: Project profile and generic verify step

Context: the watch command took every setting as a flag, and the verifier mode needs a `BUILD: PASS` line that only a stack-specific script produced.
Decision: new `src/spec_forge/profile.py`: `read_profile(project)` reads `spec-forge.json` (name, verify, builder, settings, git, baseBranch, model, permissionMode; all optional, a broken file or a wrong type raises ProfileError naming the file) and `run_verify(command, cwd)` runs the project's own command and appends `BUILD: PASS` or `BUILD: FAIL` from the exit code. The watch command takes its defaults from the profile; a flag wins over it; a broken profile stops the command with exit 2. `adapters/web/` holds an example profile (`npm test`) and a README. Tests: tests/python/test_profile.py (5) and two in test_watch_cli.py.
Consequence: a web project needs only a profile and, for review and verifier, a session file. The run command and the adapter name from the roadmap line are left out until a project needs them. The `git` flag can only be turned on by a flag or the profile, not off by a flag when the profile sets it.

## 110: The verifier's program is stopped after its session

Context: DECISIONS 105 left the settings' stop arguments unused; a program the verifier started and never stopped would keep running between jobs.
Decision: `run_verifier` takes `stop_program` and calls it with `[tool, *stop_args]` after the verifier session, in a `finally` (also when the session raised), only when the step really ran (not off, not skipped) and both `tool` and `stop_args` are set. An error from the stop call is swallowed so the report is never lost. The watch command passes a subprocess call (60 s timeout) in the project folder; the pipeline config carries it. Tests: two in test_verifier_run.py.
Consequence: a stop that fails or hangs is silent; a log line for it can be added when a real run shows it matters.

## 111: Test author step before the builder (session, reply check, lock)

Context: the test author library (briefs, reply checks, lock) was not run by anything; the pipeline started the builder first.
Decision: new `src/spec_forge/author_run.py`: `run_author(root, num, settings, run_agent)` writes testauthor-brief-<num>.md, runs the author session (read-only tools, the author's own model), takes the scenario files from the file blocks of the final reply, checks them against the write globs, writes them, retries once with the problem lines as feedback, and on a second bad reply stops with `test author failed: <first problem>`; written files are locked by sha256 (save_test_lock). Disabled settings do nothing. The pipeline runs it before the builder: a stop skips the builder, gives exit code 1, outcome red and a note in `Pipeline.notes`. The watch command reads the author settings from the session file (`testAuthor` object, builder model as the default).
Tests: tests/python/test_author_run.py (4) and one in test_pipeline.py.
Consequence: the scenario quality rules (scenario_quality.py) and the red gate on the base commit (red_gate.py) are not run yet: they need a scenario runner tool of the project (the settings' run_tool, base_args and tip_args). That is the next slice. Until then a locked scenario is not proven to fail on the unchanged program.

## 112: Red gate of the test author step

Context: DECISIONS 111 wired the author session and lock but a locked scenario was not proven to fail on the unchanged program.
Decision: new `src/spec_forge/author_gate.py`: `make_red_check(root, num, settings, spec_text, catalogue, run_base, plan_text)` returns the `check(files)` of the red gate: per scenario file the quality problems (scenario_quality, only when a step catalogue is known), the result of `run_base(file)` with one automatic retry for a crash-like run (run_with_retry), and an unreachable-precondition problem from scenario_feasibility. `run_author` takes `check`: red_gate_decision decides (accept; retry once with the line as feedback; stop). A stop moves the written scenario files out of the repo into <reports>/testauthor-stopped-<num>/ and writes no lock; an accept writes the lock. A red base ('base not green') stops without asking the author again. The pipeline config carries `red_check`; the watch command builds it when the session file's test author has `enabled` and a `runTool`: base runs call `runTool` with `baseArgs` ({sid} = scenario id) in the project, and the step catalogue is the settings' `steps` file when it is JSON. Tests: tests/python/test_author_gate.py (5).
Consequence: adapter contract: the project's scenario tool must print `SCENARIO PASS <id>` or `SCENARIO FAIL <id> events <hash> steps N/M` (and `SCENARIO: FAIL` / `BUILD: FAIL` lines for a broken base). The author runs before the builder, so the working tree is the base. No tip run (tipArgs) yet: it belongs to revisions after a builder objection, which are not wired into the pipeline. Plan checks (`plan` setting) run when a plan path is set.

## 113: First check against a real claude stream; error results are not replies

Context: DECISIONS 027 left the turn count unverified against a real builder log. A `claude` CLI (2.1.336) is installed in the build sandbox but is not signed in, so only an authentication-error run was possible.
Decision: the recorded log (assistant and result events, ids stripped) is a fixture, tests/python/fixtures/real_stream_auth_error.jsonl, with tests/python/test_real_stream.py. It confirms: an `assistant` event carries `message.id` (count_turns reads it), and the final event is `{"type": "result", "subtype": "success", "is_error": true, "result": "<text>", "num_turns": 1, ...}`; `subtype` stays `success` even for an error, only `is_error` tells. `final_result_text` now returns '' for a result with `is_error: true`, so an API error is never taken as the reviewer's, verifier's or author's reply. docs/QUICKSTART.md added.
Consequence: DECISIONS 027 is half closed: the id path exists in a real log, but a full builder log with several tool turns (same message id across content blocks) is still unchecked. The result event also carries `num_turns`; count_turns could be cross-checked against it on the first real run. A real end-to-end run needs a signed-in `claude`, which only the maintainer's machine has.

## 114: Limit samples from the run logs feed the limit guard

Context: the watch command passed no limit sample, so the limit guard never blocked a job. The PowerShell agent reads real `rate_limit_event` lines from its run logs (core/progress_lib.ps1) and never guesses.
Decision: new `src/spec_forge/limit_samples.py` (port of Get-LimitSamples, Get-LogLatestLimit, Get-LatestLimit): an event line holds `five_hour` and `seven_day` objects with `utilization` (a fraction, becomes percent points, rounded) and `resetsAt` (unix seconds); the newest value of each window wins; a window whose reset has passed is dropped; no event anywhere means no sample. It looks at the 12 newest `*run-*.log` files of Docs/Reports, which covers the builder log (`run-<job>.log`) and the review, verifier and author logs, so every session of the pipeline feeds the sample. The watch command passes it to the loop as read_sample. Regexes tolerate spaces. Tests: tests/python/test_limit_samples.py (5) and one in test_watch_cli.py (a 95 % sample keeps the job waiting, status `limit 5h 95%`).
Consequence: the guard blocks at the loop's `--max-five` and `--max-week` (90 and 95). With no earlier log there is no sample, so the first job always starts; the stale-sample probe of the PowerShell agent (a tiny haiku call) is not ported, so a sample older than its reset is simply dropped. The event shape (`rate_limit_info` nesting) was not seen in a real log here (the sandbox `claude` is not signed in); the regexes do not depend on the nesting.

## 115: The loop writes the job's QUEUE row

Context: the Python watcher ran jobs but never touched Docs/Tasks/QUEUE.md, so the queue showed `todo` after a finished job.
Decision: `run_loop` calls `write_job_row` (loop.py) around each job: `running` before the job starts, then after it `done GREEN`, `done NEEDS-EYES`, `failed RED`, or `failed` with no verdict and the note `no report` / `outcome unknown`. It uses `set_queue_row` (validated, replaces the row with that number or appends). New setting `queue_log` (WatcherSettings); with `tasks_dir` unset, `queue_log` unset, or no `<job>-*.md` spec file, nothing is written. A bad row or an I/O error never stops the loop. The watch command sets `tasks_dir`/`queue_log` when `Docs/Tasks/QUEUE.md` exists in the project (log in `.spec-forge/queue.log`); `tasks_dir` alone does not enable the dependency hold (that also needs queue_file and verdicts_file).
Tests: tests/python/test_loop_queue.py (5), new; they failed before the change (no `queue_log`).
Consequence: spec `Status:` lines and the queue order file are not touched by the loop (the queue switch library does that); the merge flow is not wired. Row writing does not take the state lock yet, the watcher is the only writer in this lane.

## 116: The scout command in Python

Context: the scout library (lookup, knowledge upkeep) had no command; only core/scout.ps1 could answer a question or refresh the knowledge base.
Decision: new `src/spec_forge/scout_cli.py` (`python -m spec_forge.scout_cli --root DIR -q "<question>" | --refresh "a,b" | --show PATH | --section-index | --stale-report [--dry-run]`). A question is answered from the knowledge base first (no model call, `kb` row in Docs/Reports/scout_calls.tsv); only a miss runs haiku (`scout_command`: read-only tools, writes only under the knowledge folder, Bash denied, hooks off, 20 turns for a question and 14 for a refresh), then the answer is written back with `add_scout_knowledge`; an answer without a `file:line | symbol | meaning` line is a failed call (exit 1), the turn limit is a partial answer (exit 0). The model run is injected (`run_agent(argv, log)`), the stream goes to Docs/Reports/run-scout.log. Stale entries found by the lookup are marked and handed to the model.
Tests: tests/python/test_scout_cli.py (7), new.
Consequence: not ported yet: the knowledge-base lock between concurrent scouts (scout.lock), the model-allowed guard (Assert-ModelAllowed), the refresh-slow log line wiring, `--repair`, `--unstale`, `--read-share`. Also scout_eval, scout_coverage and scout_selftest (they need a project's scout cases file and cost model calls). Paths use the default Docs/ layout; a profile does not set them yet. The watch pipeline does not call a scout refresh after a job yet.

## 117: Scout lock between concurrent scouts

Context: DECISIONS 116 left out the knowledge-base lock; two scouts could write scout.md together.
Decision: `run_scout` holds `state_lock` (locks.py, DECISIONS 051) on `<reports>/scout.lock` around the whole call (lookup marking, model run, write-back). It waits up to 60 s (`lock_wait`), then prints `scout: knowledge base is locked by another scout for over 60 s` and returns 1 without a model run. A lock left by a dead scout is taken over after 900 s. The lock is released in every case.
Tests: two new in tests/python/test_scout_cli.py (busy lock stops the call; lock released after a call); they failed before (no `lock_wait`).
Consequence: a plain knowledge-base hit also waits for the lock (the PowerShell scout only locked to mark stale entries). Cheap, since hits are fast; revisit if scouts queue up.

## 118: Dashboard slice 1: a read-only board

Context: the PowerShell dashboard (progress.ps1, progress_lib.ps1, progress_ui.ps1, board_lib.ps1, about 6300 lines) shows state, the queue and design boards. Nothing of it existed in Python, so a Python run had no live view.
Decision: new `src/spec_forge/dashboard.py`: `read_state(project)` (agent_status.txt, waiting inbox jobs, QUEUE.md rows through `read_queue_rows`), `render_board(state)` (one HTML page, every value escaped, refreshes every 10 s), `serve(project, port)` on loopback with `/board`, `/api/state` (JSON), 404 otherwise. Run it with `python -m spec_forge.dashboard --project DIR [--port 8765]`. It only reads; no buttons and no writes.
Tests: tests/python/test_dashboard.py (4), new.
Consequence: not ported: the progress bars and usage charts, run log tailing, limit display, the maintainer actions (approve, reject, merge, queue switch), the design board and page shots, add_note. Those need the maintainer's decision on what the new dashboard shows. The page has no authentication; it binds to 127.0.0.1 only.

## 119: Scout refresh after a job

Context: the knowledge base only changed when someone ran the scout by hand; the PowerShell pipeline refreshes it after each task.
Decision: `refresh_after_job(root, job, run_agent)` in scout_cli.py runs a scout refresh for the files the job changed (`git diff --name-only <job base> HEAD`, knowledge and report files left out). The watch command calls it right after the job commit when `--git` is on, and commits the knowledge changes as `Job <job>: knowledge refresh`. It does nothing without a `Docs/Knowledge` folder (the project has not opted in), without a job base record, or with no changed files. It never fails the job: errors return False.
Tests: two new in tests/python/test_scout_cli.py; the watch builder test still passes (no Knowledge folder there).
Consequence: the refresh uses the same claude command as the builder (haiku and its read-only tools come from `scout_command`); it runs after the commit and before the review, so a slow scout delays the review. The review sees the knowledge commit in the diff. If that is unwanted, move the refresh after the verifier.

## 120: The board shows the limit sample

Context: the dashboard (DECISIONS 118) did not show how close the five-hour and week limits are, though the limit guard (114) reads them from the run logs.
Decision: `BoardState.limit` holds one line, `5h 40%, week 12%` or `no limit sample`, built by `limit_text(latest_limit(...))` from Docs/Reports; the board page shows it under the waiting jobs and /api/state carries it. `read_state` takes an optional `now_unix` for tests.
Tests: one new in tests/python/test_dashboard.py (a sample from a run log reaches the state and the page).
Consequence: the number is the last sample a run log holds, not a live reading; it is as old as the newest log with a limit event, and a window past its reset is left out.

## 121: The coordinator loop

Context: DECISIONS 018 had `grant_slots` but nothing ran ticks over several projects, so "two projects at once, one limit sample" was untested.
Decision: new `src/spec_forge/coordinator_loop.py`. `run_coordinator(projects, lock_dir, read_sample, clock, sleep, ticks, interval, slots=, max_five=, max_week=)` per tick: reads the sample once, asks `grant_slots` only for projects whose `has_work()` is true (an idle project takes no slot), runs one watcher tick per granted project in parallel threads (`ProjectRun.run_tick` returns the jobs it started), waits for all, frees every lock in a `finally`, and returns `(project, job)` pairs. A hot sample starts nothing. An exception in one project goes to `on_error(name, error)` and does not stop the others.
Tests: tests/python/test_coordinator_loop.py (5): two projects run together (a two-party barrier only passes if they overlap), one slot gives one project per tick, hot sample starts nothing, idle project takes no slot, a crashing project frees its lock and the other still runs. Written first, failed on import.
Consequence: not done: a command that builds `ProjectRun`s from several project folders (each needs its own `watch_cli` settings, branch and worktree), and stopping a job that already runs when a sample turns hot (a job runs to its end; the coordinator only stops starting new ones). Phase 2 stays open for those two and the two-real-projects test.

## 122: The coordinator command and its projects file

Context: the coordinator loop (121) needed a way to list several projects. the maintainer was away, so I chose the smallest format; change it if it does not fit.
Decision: new `src/spec_forge/coordinator_cli.py`: `python -m spec_forge.coordinator_cli --config projects.json [--ticks N] [--interval S] [--locks DIR]`. The file holds `slots` (2), `maxFive` (90), `maxWeek` (95) and `projects`: entries with `path` and optional `command`, `builderCmd`, `settings`, `verifyCommand`, `baseBranch`, `model`, `permissionMode`, `git`, which become watch flags; what an entry leaves out comes from the project's own spec-forge.json. Each project's tick is `watch_cli.run_project(...)` with `--ticks 1` (new function: `main` now returns its exit code; `run_project` returns the code and the jobs started). A project has work when its `.spec-forge/inbox` holds a `*.run` file. The shared limit sample is the highest value of each window over the projects' run logs (`combined_sample`); locks live in `.spec-forge-locks` beside the config. A bad or missing file, or no project, exits 2. A tick whose watch exits non-zero is reported on stderr and frees its lock.
Tests: tests/python/test_coordinator_cli.py (5), new; the existing watch tests pass unchanged.
Consequence: a project's own watch still applies its limit guard to its own logs. Not done: worktree per project, killing a running job at a hot sample, running two real projects (needs a signed-in claude), the same checkout used by two entries (the lock is per project name, the folder name; two folders with one name would share a lock).

## 123: Phase 2 exit test: two projects through the coordinator

Context: the phase 2 exit criterion asks for two projects finishing one task each without interfering.
Decision: tests/python/test_two_projects.py runs `coordinator_cli` over two throwaway git projects with the builder pipeline (stub claude: builder, reviewer, verifier), `--git`, and a projects file with two slots. Both reach `DONE 001 green`, each on its own `task/001` branch with its review file, and no lock is left. Each project is its own folder and repository, so "its own watcher, queue and worktree" holds by construction; no extra worktree layer was added (not needed by the roadmap phase).
Tests: the one test above (it passes with DECISIONS 121 and 122; it is the integration check of both).
Consequence: still open for phase 2: stopping a running job at a hot sample (needs the maintainer's choice, see the review notes 121), and a run with a real signed-in claude.

## 124: Command lines are split the way the platform does

Context: the first run on the maintainer's Windows machine (full test suite, then a real job) showed that `shlex.split(posix=False)` keeps the quote characters in every token, so `"C:\Program Files\...\python.exe" -c ...` could not start (WinError 2). It hit `--command`, `--builder-cmd` and the profile's verify command; nine tests failed on Windows for this and for two test-only reasons.
Decision: new `src/spec_forge/commandline.py` `split_command(line, windows=None)`: shell rules on POSIX; on Windows a double-quoted token loses its quotes and backslashes stay. profile.run_verify and watch_cli use it. Two tests were fixed for Windows only: a worktree path compared as a `Path` (git prints forward slashes), and the stub-claude test that needs a `#!` script is skipped on win32.
Tests: tests/python/test_commandline.py (4, `windows=True` is testable on Linux).
Consequence: still an approximation of the Windows rules (no `\"` escapes inside quotes). Run the suite on Windows once more after this commit; CI now does it on every push.

## 125: One installed command and a CI workflow

Context: `uv run python -m spec_forge.watch_cli` failed on the maintainer's machine with "No module named spec_forge": the project was configured `package = false`, so the package was never installed (the tests only worked through `pythonpath`).
Decision: pyproject builds the package (`uv_build`, src layout) and installs the command `spec-forge`. `spec_forge.cli` keeps its four read-only checks (queue, verdict, limit, builder) and adds `watch`, `coordinate`, `scout`, `dashboard`, which hand the rest of the arguments to the tool's own `main`. `.github/workflows/ci.yml` runs ruff, ruff format check, mypy and pytest on Ubuntu and Windows for every push and pull request.
Tests: tests/python/test_cli_tools.py (3).
Consequence: `python -m spec_forge.watch_cli` still works. The workflow has not run on GitHub yet; if the push of a workflow file is refused the file stays local until the token allows it.

## 126: The first real run: builder tools, report format, optional reviewer skill

Context: first job on a real project (notes-qa-demo, real signed-in claude 2.1.336): the builder wrote correct code and tests but could not run them. Under `acceptEdits` a headless claude refuses every shell command that is not allowed, so `uv run ... pytest` was refused and the report said NEEDS-EYES. The report had no `| N | criterion | test |` rows, so the review audit raised four hard findings although the reviewer passed the code. The reviewer tried to load a skill called `review` that does not exist in a foreign project.
Decision: (1) the profile may list `allowedTools`; without it the builder gets the verify command (`Bash(<verify>:*)`) and read-only git (`status`, `diff`, `log`). They go to claude as `--allowedTools`. (2) The builder brief states the report format: a `Status: GREEN` line and one `| N | criterion | test |` row per acceptance criterion. (3) A blank `skill` in the review settings leaves the "load the skill" sentence out.
Tests: test_runner (allowed tools flag), test_profile (list, default, bad type), test_start (builder call), test_brief (report format), test_review_brief (blank skill).
Consequence: the default skill stays `review` for existing settings; a project without that skill sets `"skill": ""`. Verify commands with other flags than the profile's still match through the `:*` prefix, a different command does not. Generated files such as `uv.lock` and the run logs get committed on the task branch; a project should ignore them.

## 127: First real run is green; Windows suite is green

Context: DECISIONS 124 to 126 fixed what the first real run found. The same job (001 of notes-qa-demo) was run again with a signed-in claude, and the full suite was run on Windows.
Decision: no change of behaviour; the result is recorded in docs/FIRST-RUN.md (both runs, turns, cost, findings). The CLI usage text now names the tool subcommands.
Tests: Windows 11, `uv run pytest -q`: 964 passed, 1 skipped (the `#!` stub test, DECISIONS 124); Linux: 965 passed.
Consequence: the builder, audit and review steps are proven on one real project with a real model. Not proven: verifier and test author (need a project run tool), the RED path with a real model, several real projects at once, long tasks.

## 128: Tests do not depend on the machine's git identity

Context: the first CI run (GitHub Actions, Ubuntu and Windows) failed in tests/python/test_housekeeping_run.py with "Author identity unknown": the tests commit in temporary repositories and only worked where a global git identity exists (the maintainer's machine, mine).
Decision: an autouse fixture `git_identity` in tests/python/conftest.py sets GIT_AUTHOR_* and GIT_COMMITTER_* for every test. Checked with an empty HOME and no global git config: 965 passed.
Tests: the whole suite under an empty git config (before: the 9 failures seen in CI; after: none).
Consequence: any new test that commits may rely on the fixture. Production code is untouched: the agent still uses the project's own git identity.

## 129: Eval suite: reference tasks with an expected outcome

Context: after the first real runs (DECISIONS 127) there was no way to tell whether a change to a prompt or a default made the agent better or worse. BACKLOG item 1.
Decision: `spec-forge eval --cases cases.json --work DIR [watch options]` (src/spec_forge/eval_run.py). Each case names a project template, a spec, a job number and the expected outcome (green, needs-eyes, red). A case is copied to `work/<id>` (the template is never changed), committed, queued with a run file and run through one watcher tick (`run_project --ticks 1`); the outcome is read from `agent_status.txt`. Turns and cost are summed from the last `result` event of every claude log of the job (builder, review). A crash in one case is the outcome `error` and does not stop the others. Output: a table, `work/eval-results.json`, exit code 1 when any outcome differs, 2 when the cases file is unreadable. The job runner is injected, so tests need no claude. The example `examples/notes-qa-demo` has the two reference cases (green and red).
Tests: tests/python/test_eval_run.py (copy leaves the template untouched, metrics from logs, crash becomes error, table and exit codes, example cases load); each fails without the module.
Consequence: a prompt change can be judged by running the cases (about USD 0.30 to 0.50 for the two). Run for real on 2026-12-04: both cases matched, USD 0.32 (FIRST-RUN run 4).

## 130: Start-up recovery of a job left RUNNING

Context: a killed agent (power off, crash) leaves `RUNNING <job>` in the status file, a `running` QUEUE row and the job's run file in the inbox; the next start would silently run the job again on a half-done branch. BACKLOG "Start-up recovery".
Decision: `recover_interrupted` runs once when `run_loop` starts. If the status file ends with `RUNNING <job>`, the QUEUE row becomes `failed` with the note "interrupted: agent stopped while running", the run file moves to `inbox/done/<job>-<stamp>.interrupted` (so it is not started again by itself) and the status line says `INTERRUPTED <job>`. the maintainer re-queues the job when he wants it. State locks already expire (DECISIONS 051), so they need no repair.
Tests: tests/python/test_loop_queue.py (a dead agent's job is marked and not restarted; a DONE status triggers nothing); the first failed before the change.
Consequence: no job is repeated without the maintainer knowing. Open for the maintainer (the review notes): whether an interrupted job should be retried automatically instead.

## 131: Generated files can be kept off the task branch

Context: the first real run committed `uv.lock` and run logs on task/001 (DECISIONS 126, the review notes). The demo worked around it with a .gitignore; the tool had no option.
Decision: `spec-forge.json` takes `commitIgnore`, a list of glob patterns (default empty, so nothing changes without it). `commit_job_changes` stages everything except those paths (git exclude pathspecs) and reports "nothing to commit" when only excluded files changed. The watcher passes the profile's list through `WatcherSettings.commit_exclude`. A project .gitignore still works as before.
Tests: tests/python/test_branch.py (excluded file not committed, not counted as a change), tests/python/test_profile.py (list read, wrong type refused); both failed before.
Consequence: excluded files stay untracked in the working tree. Not covered: a file that is already tracked is still committed when it changes.

## 132: Unknown keys in spec-forge.json and projects.json are errors

Context: a typo such as `alowedTools` was silently ignored, so the builder ran with the default tools and nobody saw why. BACKLOG "strict config schema".
Decision: `read_profile` raises ProfileError and `read_projects_file` raises ValueError when a file has a key it does not know; the message names the key (profile also lists the known ones). Value types were already checked. The shipped examples (adapters/web, examples/notes-qa-demo) use only known keys.
Tests: tests/python/test_profile.py and tests/python/test_coordinator_cli.py (typo in a profile, in the top level and in a project entry); they failed before.
Consequence: a config with a key from a newer version stops older code with a clear message instead of being half-applied. Existing configs with extra keys must remove them.

## 133: Time limit per claude session

Context: BACKLOG "budget per task". A session has a turn budget (DECISIONS 026) but nothing stopped one that hangs or crawls.
Decision: `timeoutMinutes` in spec-forge.json (whole number, 0 = no limit, the default) or `--timeout-minutes` on `watch`. `run_to_log(..., timeout=seconds)` kills the process at the limit, appends "spec-forge: stopped after N seconds (time limit)" to the log and returns exit code 124. It applies to every claude session of a job (builder, review, verifier, author) because they share `run_agent`. A killed builder leaves its work uncommitted-as-is; the normal audit then decides the outcome (usually `missing` or `red`).
Tests: tests/python/test_runner.py (over the limit: killed, code 124, log line; inside the limit: untouched), tests/python/test_profile.py (value checks); all failed before.
Consequence: not a token or cost budget.
Correction (same day): a real claude run on Windows with a 25 s limit returned code 124 on time and did not hang, but its child (`ping`) kept running. `run_to_log` now stops the whole tree: `taskkill /T /F` on Windows, a process group and `killpg` elsewhere. Test: tests/python/test_runner.py (a child that would write a file after the limit does not).

## 134: Job events as JSON lines

Context: BACKLOG "structured logs with a job id". Until now the only trace of a run was the one-line status file (overwritten each tick) and the claude logs.
Decision: `src/spec_forge/events.py` has `append_event(path, now, event, **fields)`, one JSON object per line with `time`, `event` and the fields. The loop writes `job_started` (job), `job_finished` (job, outcome, exit) and `job_interrupted` (job, DECISIONS 130) to `WatcherSettings.events_file`; `watch` sets it to `<project>/.spec-forge/events.jsonl`. A None path does nothing and a write error is ignored, so logging never stops a job. The file only grows; nothing reads it yet (the board and eval could).
Tests: tests/python/test_loop_events.py (format, no path, start and finish with outcome and exit code, interrupted); the file failed to import before the module existed.
Consequence: one place answers "what ran, when, with what outcome". Not covered: tick decisions (hold, wait) and limit samples are not logged, and the file is not rotated.

## 135: Default time limit of 45 minutes per claude session; MIT license

Context: the maintainer accepted the recommendations in docs/the open questions (2026-12-05). A hung session is the one way to lose time and money unattended (DECISIONS 133).
Decision: (1) `timeoutMinutes` now defaults to 45 (before: off). 0 in the profile or `--timeout-minutes 0` turns it off; the flag wins over the profile (`effective_timeout_minutes`). The default applies to every builder pipeline, not only `git: true` projects, because the session kill is the same everywhere. (2) The repo is MIT licensed: `LICENSE` and `license` in pyproject.toml; the copyright line uses the GitHub name SlimFastBart. (3) Unchanged by the same answers: no automatic retry of interrupted jobs (130), no cost limit yet, the hot account limit only holds back new jobs, the dashboard stays read-only, the .ps1 and .bat files stay until the two-project test, no ARCHIVED verdict.
Tests: tests/python/test_profile.py (default 45, 0 = off), tests/python/test_cli_tools.py (flag over profile); both failed before.
Consequence: a session over 45 minutes is killed (exit 124, log line) and the audit decides the outcome. Open for the maintainer: the copyright holder name in LICENSE.

## 136: The verifier needs no skill

Context: Maintainer choice 7A (2026-12-05): run the verifier on a real project. The verifier prompt and brief always said "load the verify skill", and an empty `skill` in the session file was ignored (same trap as the reviewer, DECISIONS 126), so a project without that skill could not use the step.
Decision: `"skill": ""` in the `verifier` object is kept as an empty skill and then the prompt and the brief do not mention a skill. Default (key absent) stays `verify`.
Tests: tests/python/test_verifier.py (blank skill: settings, prompt, brief; default unchanged); it failed before.
Consequence: the verifier can run on a plain project. The prompt still talks about screenshots (an engine-oriented wording from the port); to be reworded when the real run shows whether it matters.

## 137: The builder gets the test command, an English brief, and the time limit

Context: the first real run of the `cli-verified` case (7A) ended `needs-eyes` after 35 s: the builder tried `python -m pytest -q` instead of the allowed verify command, the headless session refused it, so the tests never ran (report: "not run"). The brief did not name the command. The brief was also still in Polish (a original leftover), so the report came back in Polish. Reading the code for this showed a bug: the builder session was started by `make_start_job` with a plain `run_to_log`, so the 45-minute limit of DECISIONS 133 and 135 never applied to the builder, only to review and verifier sessions.
Decision: (1) `build_brief` is English and, when the project has a verify command, adds "Run the tests with exactly: `<command>`. Other shell commands are refused in this session; if the tests cannot run, say so in the report and use NEEDS-EYES." (2) `make_start_job` takes `verify_command` and `timeout` and `watch` passes both. (3) The report table header is `| N | criterion | test |` (the audit reads the `| N |` rows, not the header).
Tests: tests/python/test_brief.py (English, command line present only with a command), tests/python/test_start.py (builder killed at the limit, code 124); all failed before.
Consequence: the 45-minute limit now covers every claude session of a job. Briefs written by older versions are not affected (they are built per run).

## 138: An empty review skill is kept

Context: found while checking why the real `cli-verified` run showed no review or verifier output. `read_review_settings` ignored `"skill": ""` (the same trap as the verifier, DECISIONS 136), so every project that wanted no review skill still got "load the review skill" in the prompt, although DECISIONS 126 meant to allow a blank one at the brief level only.
Decision: an empty text for `review.skill` is kept; the default stays `review` when the key is absent.
Tests: tests/python/test_review_settings.py; it failed before.
Consequence: the demo projects' reviewer is no longer told to load a skill that does not exist.

## 139: The PowerShell core is removed

Context: Maintainer answers 4A and 7B (2026-12-05): keep the PowerShell files until two real projects had run in parallel through the Python agent (FIRST-RUN run 8, done), then remove them.
Decision: `core/*.ps1`, `bin/` (start scripts, autostart, verify wrapper), `tools/*.ps1` (installer, portable package, sync), `tests/*.Tests.ps1` (Pester) and `core/scout_cases.json` are removed. Kept: `adapters/unreal/ue.ps1` (an engine adapter, not the core), `defaults/`, `tools/build_roadmap.py`. The last state with the PowerShell core is the branch `archive/powershell-core` (commit dd8c1c8; pushing a tag was refused by the network, so a branch is used). The original PowerShell agent (`the original agent`) is a separate system and was not touched. README.md and docs/ARCHITECTURE.md are rewritten for the Python implementation; AGENT.md, ModelPolicy.md and notes/reading-the-tests.md got a banner (they describe the original); CLAUDE.md layout is updated. Python docstrings that say "Port of core/x.ps1" stay and now point to the archive branch.
Tests: the Python suite is unchanged and passes (991); nothing in `src` or `tests/python` read the removed files (checked with grep).
Consequence: one implementation. The old start scripts are gone, `spec-forge watch` replaces them; the installer that copied `agent/` into a project is not replaced (QUICKSTART describes the manual setup). Undo: `git checkout archive/powershell-core -- core bin`.

## 140. commitIgnore unstages after `git add -A`
Context: a path in `commitIgnore` that is also in `.gitignore` (uv.lock) made `git add -A -- . :(exclude)uv.lock` fail with "paths are ignored", found by the budget-cli smoke run.
Decision: `commit_job_changes` runs `git add -A`, then `git reset -- :(glob)pattern` for each pattern.
Consequence: both mechanisms can name the same file. Test: `test_an_excluded_path_that_is_also_gitignored_does_not_break_the_commit`.

## 141. prepare names the first commit; run_chain uses "Initial commit"
Context: a project built by a chain is published as its own repository, and its history started with "Eval start".
Decision: `prepare(case, work, message="Eval start")`; `tools/run_chain.py` passes "Initial commit". Test: `test_prepare_can_name_the_first_commit`.
Consequence: eval runs are unchanged; chain-built projects start with a normal first commit.

## 142. The finish of a job is stamped with the time it ended
Context: `events.jsonl` showed `job_started` and `job_finished` at the same second for jobs that ran for minutes, and the status line `DONE` carried the start time. The loop reused the tick's `now`. A panel that shows job durations would have shown zero.
Decision: `run_loop` reads the clock again when the job returns and uses that time for the final job row, the `job_finished` event and the `DONE` status.
Consequence: durations can be computed from the events file. Test: `test_the_finish_event_and_status_carry_the_time_the_job_ended`.

## 143. Command output is read as UTF-8 with replacement, not in the system code page
Context: the review of specdesk task 030 crashed with `AttributeError: 'NoneType' object has no attribute 'splitlines'`. `subprocess.run(..., text=True)` decodes in the system code page (cp1250 on the maintainer's Windows PC); a character in the diff that the page cannot decode kills the reader thread and leaves `stdout` empty, and the review took the empty value for text. The same failure appears on Linux for a diff with a byte that is not valid UTF-8.
Decision: every `subprocess` call in `src/spec_forge` that reads text passes `encoding="utf-8", errors="replace"` (15 calls changed; calls that already named an encoding are unchanged).
Consequence: odd bytes show as replacement characters instead of crashing a job, and the stream of `claude` is read as UTF-8 on Windows. Test: `test_git_lines_survive_bytes_that_are_not_text`.

## 144. A run file queued after a crash is a new request, not leftover
Context: after a crashed run the status file still says `RUNNING <job>`. At the next start `recover_interrupted` moved the job's `.run` file to `inbox/done` as `.interrupted`, also when the maintainer had queued the job again after the crash. The fresh request vanished and nothing ran.
Decision: the run file is discarded only when it is not newer than the status line. A newer run file stays in the inbox and is started by the loop; the QUEUE row is still marked interrupted first, then set to running again.
Consequence: re-queueing after a crash works without cleaning `.spec-forge` by hand. Tests: `test_a_run_file_queued_after_the_crash_is_started_not_discarded`; the two recovery tests now age the run file.

## 145. One runner per project: `.spec-forge/runner.lock`
Context: a `spec-forge watch` left polling and a chain that started its own watcher ran two builders on the same files (specdesk task 034).
Decision: `spec-forge watch` takes `.spec-forge/runner.lock` (pid) before the loop and removes it at the end. A lock held by another live pid refuses the start with exit code 3 and a message; a dead pid or an unreadable file is taken over. The same pid may take it again (the coordinator runs several ticks in one process). New module `runner_lock.py`, `pid_alive` uses `OpenProcess` on Windows, `os.kill(pid, 0)` elsewhere.
Consequence: the second runner stops instead of corrupting the first one's work. A killed runner leaves a lock that the next start takes over. Tests: `tests/python/test_runner_lock.py`, two in `test_watch_cli.py`.

## 146. Build junk and agent state are never committed by a job
Context: harness-kit task 002 committed `.pyc` files and raw logs (one with a personal email) because the target project had no `.gitignore` and `commitIgnore` was empty.
Decision: `commit_job_changes` always excludes `**/__pycache__/**`, `*.pyc`, `.spec-forge/**`, `Docs/Reports/*.log` and `Docs/Reports/jobbase-*.txt`, in addition to the profile's `commitIgnore`. Reports (`Docs/Reports/*.md`) are still committed.
Consequence: a project without `.gitignore` stays clean. Test: `test_build_junk_is_never_committed_even_without_a_gitignore`.

## 147. Reports carry per-stage times: a `Timing:` line and, when missing, a `Stats:` line
Context: reports had no durations, so bottlenecks could not be measured, and the review flagged every report without a `Stats:` line (nothing in the agent wrote one).
Decision: `Pipeline` times the build, verify, review and verifier stages with an injectable clock and writes `Timing: build 312s, verify 40s, review 55s, verifier 120s` under the verdict line (rewritten after each stage). When the report has no `Stats:` line, the same figures are appended as one. The line sits at the top so the review and verifier sections, which end at the `Stats:` tail, do not swallow it.
Consequence: slow stages show up in every report. Cost in USD is not included yet (the `claude` result events hold it; open). Tests: `test_the_report_carries_the_time_of_every_stage`, `test_a_report_without_stats_gets_a_stats_line_with_the_times`.

## 148. A criterion that names a fixture file is not a missing artifact
Context: the review treated every `.png` or `.html` named in a criterion as an artifact to be found at the project root and failed the job (hard) when `page.html` lived in `tests/fixtures/`.
Decision: a bare file name counts as present when a file of that name exists anywhere below the root (not in `.git`, `node_modules`, `.venv`, `__pycache__`). A path with a folder, or a name that exists nowhere, is still a missing artifact.
Consequence: fewer false red verdicts for criteria that mention input files. Tests: `test_a_criterion_naming_an_existing_fixture_file_is_not_a_missing_artifact` and its counterpart.

## 149. A dot file named in a spec is in scope
Context: job 002 of merge-jury ended red because the scope audit did not read `.gitignore` as a path, though the spec asked for a line in it. The model review passed and called it a false alarm.
Decision: `spec_paths` also takes a bare name that starts with a dot and a letter.
Consequence: a spec that names a dot file allows a change to it. Test: `test_a_dot_file_named_in_the_spec_is_in_scope`.

## 150. One sentence before the verdict does not lose the review
Context: the review of merge-jury task 004 (0.35 USD) began with a sentence before `Review: PASS`. It was dropped as missing, the job stayed green, and its six notes, all of them right, were only in the log.
Decision: when the first line is not a verdict, the review starts at the one later line that is nothing but a verdict. No such line, or two of them, is still a missing review.
Consequence: a missing review still does not fail a job; that rule is unchanged. Test: `test_review_text_from_the_final_message`.

## 151. The findings of the review go back to the author, one round
Context: reviews pass real defects as notes that nobody acts on (merge-jury measurement 2: 5 of 17 known defects). In merge-jury the loop was measured on 21 changes: one round removed 10 of 15 defects (9 of 10 planted on purpose, 1 of 5 real) and broke no tests; the misses are what the review does not see.
Decision: with an `answers` object in the session file (`"answers": {"turns": 40}`) and git on, the review must end with a list of findings as JSON. The author, with the builder's model and permissions, answers each one with fixed, rejected or blocked (right, but a person has to decide). His work is a commit of its own; the verify command runs, and only when it fails there is one more author session. Then a second review of the whole change, in `review-NNN-2.md`. `answer_round.py` holds the round, `pipeline.py` calls it between the review and the verifier.
Verdict: the second review replaces the first, so a FAIL can be repaired. Broken tests are RED. A blocked or unanswered finding, a blocking finding of the second review or an unreadable list turns GREEN into NEEDS-EYES. These points stand at the top of the report; notes of the second review stand there too but keep GREEN. A missing review is no longer green when the round is on.
Consequence: off by default, nothing changes for other projects. A job costs one author session and one review more: 0.28 USD and 231 seconds in the first real job (merge-jury 007, one note, fixed and closed). The scope audit skips the files that the round itself writes. A plain function and no LangGraph: four steps and one repeat need no library. Tests: `tests/python/test_answer_round.py`.
