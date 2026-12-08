# Roadmap

Status markers: [ ] open, [~] in progress, [x] done.

## Phase 0: extraction (done)

- [x] Copy the agent into this repo
- [x] Remove branding and dead code, strip history tags from comments
- [x] Rewrite README
- [x] Working rules, architecture, decisions, learning notes

## Phase 1: make it testable

- [x] Pick one test runner for the PowerShell code (Pester 5.9.1) and document it in `docs/ARCHITECTURE.md`
- [x] Turn `core/pipeline_selftest.ps1` into runnable tests (wrapper, DECISIONS 008)
- [x] Unit tests for pure functions: queue row parsing [x], verdict rules [x], limit guard [x], model policy [x], Select-Model weighted rules [x], escalation decision [x]
- [x] One end-to-end test: a fake spec, a stub builder, a GREEN verdict (pipeline self-test case a; run through tests/pipeline_selftest.Tests.ps1)

Exit criterion: `powershell.exe -NoProfile -Command Invoke-Pester` (Windows PowerShell 5.1) passes on a clean checkout. See DECISIONS 006.

## Phase 2: coordination for parallel projects

- [x] Write the lock protocol (one file per project, atomic create, stale-lock timeout)
- [~] Single coordinator that owns the limit view and grants job slots (slot grant done, DECISIONS 018; the loop that runs ticks is done, DECISIONS 121; stopping running jobs is open)
- [~] Each project gets its own watcher, queue and git worktree (coordinator command runs a watcher tick per project, DECISIONS 122; worktrees open)
- [x] Test: two projects running at once, one limit sample, no double start (DECISIONS 123)

Exit criterion: two projects finish one task each without interfering, and the coordinator stops both when a limit sample blocks.

## Phase 3: project profile and adapters

- [x] `spec-forge.json` per project: name, verify command, builder, session file, branches, model (run command and adapter name left out until a project needs them, DECISIONS 109)
- [ ] Adapter contract written down (verify, scenario run, index, warm build)
- [~] Adapter for a web project: profile example and README in adapters/web (DECISIONS 109); not run on a real web project yet
- [ ] Keep `adapters/unreal` and add adapters for other engines when a project needs them

Exit criterion: the same watcher runs a task on a web project without code changes.

## Phase 4: memory and skills for projects

- [ ] Template `CLAUDE.md` and `docs/` scaffold that the agent creates in a new project
- [ ] Planner skill: reads queue, last reports and decisions, then proposes the next spec
- [ ] Knowledge file for the scout that gets updated after each task

Exit criterion: a fresh session in a new project starts work correctly with no context from earlier chats.

## Phase 5: several agents, several projects

- [ ] Dashboard shows all projects and the coordinator state
- [ ] Run five projects at once for one day and record what broke

## Phase 2b: core to Python, PowerShell removed (DECISIONS 019, 020)

Each phase is a slice with tests written before the code. The PowerShell file it replaces is listed; it is removed in phase 2b-7, after the Python watcher has run real jobs.

- [x] 2b-1 (limit-hit check, status line, lanes, job order, inbox, pause, tick decision, builder command, run log, loop and start_job done, DECISIONS 021, 024 to 029; brief still PowerShell) Watcher and job runner: pick job from inbox, limit guard, status file, pause and hold checks, headless builder run, stream-json log (`core/agent.ps1` 1025 lines, `core/progress_lib.ps1` parts, `core/headless_rules.ps1`)
- [~] 2b-2 (turn budget, generic brief, outcome from the report, task branch in the loop, queue switch with row, spec, order, run file and state lock; dependency hold check in the watcher; task numbers, numbering checks and job file; draft parsing and flow; send to analysis and approve as plans; Tracker.json update with its log; analysis prompt, flow and run with its tracker update; check that the analyst wrote only its draft; draft path checks and auto-approval; one state lock with wait shared by the writers; settings reader for the keys in use; analysis jobs dispatched to the analyst; Maintainer answers and rounds; settings file location; free-text comment on answers; revision of a draft; approve into a numbered task and spec lint before it writes; DECISIONS 031 to 061; open: the Create page's picture upload, the reject flow that sets analysed, screen-name check in the game adapter) Brief, task branch, turn budget, post-job steps, queue switch, dispatch (`core/brief_lib.ps1` 889, `core/post_job_lib.ps1`, `core/post_job.ps1`, `core/dispatch_lib.ps1` 1486, `core/queue_switch.ps1` 352)
- [ ] 2b-3 Review, verdict, test author, scenarios (`core/review_lib.ps1` 500, `core/verdict_lib.ps1`, `core/testauthor_lib.ps1` 675, `core/scenario_lib.ps1` 171)
- [x] 2b-4 (ported: watchdog, stage times, housekeeping, branch plan and write operations, merge library with conflicts, carry files, release, Mark completed flows, completed marks, QUEUE row writer, merge agent; DECISIONS 081 to 099; the live process listing of Get-GuardInput and the HTML of the resolver card stay with the dashboard) Merge, branches, housekeeping, watchdog, stage times (`core/merge_lib.ps1` 904, `core/merge_agent_lib.ps1` 247, `core/branch_lib.ps1` 237, `core/housekeeping_lib.ps1` 469, `core/watchdog_lib.ps1` 167, `core/stage_times_lib.ps1` 437)
- [ ] 2b-5 Scout and its knowledge file (`core/scout_lib.ps1` 437, `core/scout.ps1`, `core/scout_eval.ps1`, `core/scout_coverage.ps1`)
- [~] 2b-6 (slice 1 done: read-only board, DECISIONS 118) Dashboard and board (`core/progress.ps1` 1096, `core/progress_lib.ps1` 1874, `core/progress_ui.ps1` 1801, `core/board_lib.ps1` 1300, `core/add_note.ps1`, `core/page_shot*.ps1`)
- [ ] 2b-7 Adapters, bin and tools in Python; remove every `.ps1` and `.bat` file in one commit (`adapters/unreal/ue.ps1`, `bin/*`, `tools/*.ps1`, `core/*.ps1` left over)

Exit criterion: `spec-forge` (the Python CLI) runs one spec through the whole loop on a web project, and `git ls-files | grep -E "\.(ps1|bat)$"` returns nothing.
## Parallel track: learning










