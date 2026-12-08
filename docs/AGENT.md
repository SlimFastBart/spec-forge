> This manual describes the original PowerShell agent (branch `archive/powershell-core`). For the current Python agent see README.md, docs/QUICKSTART.md and docs/ARCHITECTURE.md.

# The task agent: manual for a Claude chat in this project

The agent turns task specs into finished, tested, committed work without anyone typing. You (a Claude chat, the planner) write specs and read reports; the agent runs a headless Claude Code builder for each spec.

Paths below are the installed defaults under `.agent/`. `agent.config.json` (`dataMap`, `docs`, `adapter`) can move them; the skills in `.claude/skills/agent-*` already have the real paths filled in.

## Parts
- **Watcher** (`agent/core/agent.ps1`): polls the inbox, runs one job at a time (`claude -p`), writes status and logs, refreshes `.claude/` from `agent/defaults/claude-config` and `agent/skills` before each job.
- **Dashboard** (`agent/core/progress.ps1`): http://127.0.0.1:8765. Tracker, drafts, board, queue, reports, settings.
- **Lanes**: the builder lane (task jobs, one at a time) and the drafts lane (analysis jobs that only write drafts).
- `agent/` is replaced on upgrade: never edit it in this project. Its state lives in `.agent/`, its settings in `agent.config.json`.

## Scout
- `agent/core/scout.ps1 -Q "where is X"`: a Haiku call that answers from `.agent/knowledge` first, searches only on a miss and writes the finding back (`file | symbol | meaning`). Ask it before a repo-wide search.
- `-Refresh "<files>"` updates entries, `-Show <file>` prints them. The post-job step refreshes the job's changed files (at most 8, 180 s cap) while the watcher is idle; a cut-off refresh is retried later.
- `scout_selftest.ps1` and `scout_eval.ps1` make real model calls (cost money, not part of verify); `scout_eval.ps1` needs `adapter.scoutCases` (a JSON list of `{q, file, symbol}`), none ship with the package.
- The skill `agent-scout` has the steps.

## Start and stop
- Start: double-click `agent\bin\start_agent.bat` (watcher + drafts lane; keeps the PC awake). Dashboard alone: `agent\bin\start_dashboard.bat`, restart it with `agent\bin\restart_dashboard.bat`.
- Stop: close the watcher console window (the drafts lane stops with it). A running job is cut off; the next start picks the queue up again.
- After an upgrade or a change to `agent/core`, restart the watcher: a running watcher keeps its old code.

## Write a task spec
File `.agent/tasks/<number>-<slug>.md`, number = three digits, next free one. Start from `.agent/tasks/TEMPLATE.md` when it exists. Shape:

```
# Task <number>: <short name>
Status: todo   Depends on: none   Model: sonnet   Tracker: <ids>   Profile: quick   Turns: 70

## Goal          one or two sentences: what changes for the user
## Scope         files that may change; nothing else is touched
## Where in the code   one line per region: `path:start-end  why` or `path  Symbol`
## Out of scope
## Design        decisions already made, starting values
## Acceptance criteria (the contract)   numbered, each checkable by a unit test
## Tests to write   per criterion: function, inputs, expected result, test file
## Check in game (only what a machine cannot judge)
## Notes for the builder
```

Header fields: `Status` (todo, hold, done), `Depends on` (numbers or none; a missing or RED dependency makes the task RED), `Model` (haiku for mechanical edits, sonnet otherwise), `Tracker` (card ids), `Profile` (which verify profile the builder runs at the end), optional `Turns: N`, `Screens:` (screenshots the builder looks at first), `Lane:`. No `TBD` or `???`: approve refuses them.

## Queue and inbox
- `.agent/tasks/QUEUE.md` holds one row per task: `| <number> | <file> | <status> | <verdict> | <report> |`. Add your row with status `todo`; the watcher writes status and verdict later.
- Start one task: create the empty file `.agent/tasks/inbox/<number>.run`. The whole queue: `.agent/tasks/inbox/batch.run`. Only these names (and `analyze-<id>`, `approve-<id>`, `queue-<id>`) are accepted. Finished job files move to `.agent/tasks/inbox/done/`.
- Progress: `.agent/reports/agent_status.txt` (idle, RUNNING, DONE with exit code), the event log `.agent/reports/run-<number>.log`, the result `.agent/reports/<number>.md`.
- Release files `.agent/reports/release-<number>.txt` and `merge-<number>.*` are dashboard state written by the merge step; read them, do not write them.

## Tracker flow
A tracker card (`.agent/tracker.json`) moves: todo -> analysing (Send to analysis; a read-only analyst writes `.agent/tasks/drafts/<id>-analysis.md`) -> draft (ready or needs-answers; answer the questions on the Drafts page) -> approved (Approve and queue writes the spec, the QUEUE row and the run file) -> done (GREEN, or the maintainer's OK on NEEDS-EYES). RED goes back to ready with a note.

## Dashboard POST routes (JSON body)
| Path | Body | Effect |
|------|------|--------|
| /api/dispatch/send | `{ids:[...]}` | send cards to analysis |
| /api/dispatch/send-all | `{}` | send every "now" todo card to analysis |
| /api/dispatch/answers | `{id, answers:[...], comment}` | save answers to a draft's questions |
| /api/dispatch/approve | `{id, run}` | approve a draft: spec + QUEUE row (+ run file unless run=false) |
| /api/dispatch/develop | `{id}` | send a card straight to development |
| /api/dispatch/cancel | `{id}` | undo an approve while its job file still waits |
| /api/dispatch/cancel-analysis | `{id}` | stop a running analysis |
| /api/dispatch/reject, /discard | `{id, reason}` | reject a draft (discard = hard delete of the draft) |
| /api/dispatch/revise | `{id, comment}` | send a draft back to the analyst |
| /api/dispatch/save-spec | `{id, spec}` | save an edited draft spec |
| /api/dispatch/model | `{id, model}` | set a draft's model |
| /api/dispatch/auto, /autosend | `{on}` | auto-approve / auto-send switches |
| /api/board/create | `{..., send}` | create a tracker card (optionally send it to analysis) |
| /api/queue/status | `{job, status}` | todo <-> hold for one row |
| /api/queue/bulk | `{status}` | the same for every row |
| /api/queue/order | `{order:[...]}` | reorder the queue |
| /api/queue/move | `{job, to, before}` | move a card between Queued and Backlog |
| /api/queue/ok-bulk | `{upTo}` | OK every NEEDS-EYES row up to a number |
| /api/queue/continue | `{job, retry}` | continue or retry a cut-off / RED task |
| /api/queue/redo | `{job, reason}` | send a done task back to work |
| /api/queue/abort | `{job, keep}` | abort a task (a running builder is stopped) |
| /api/task/branch | `{n, choice, base}` | branch choice of a task (trial or normal) |
| /api/task/land | `{n}` | land a trial task |
| /api/base/master | `{}` | make the main branch the base branch |
| /api/target/catchup | `{}` | fast-forward the merge target to the batch tip |
| /api/settings | settings JSON | model ceiling, limits, merge target |

## Verdicts
- **GREEN**: build clean, tests pass, every acceptance criterion has a passing test.
- **NEEDS-EYES**: machine checks green, but something is visual or about feel; the report's "Check in game" says what to look at.
- **RED**: still failing after 3 fix rounds; the report says what failed and ends with `Cause: capability|spec|dependency|environment`. A RED task never blocks the rest of a batch.
Read `.agent/reports/<number>.md` and act: GREEN = mark completed, NEEDS-EYES = ask the maintainer to check, RED = fix the spec or split it and queue a new task.

## Git rules
- Each task gets `task/<number>-<name>` from the batch branch; the builder commits there with `agent/core/commit_job.ps1` and switches back. the maintainer's Mark completed merges the task branch into the batch branch (fast-forward when possible); the merge target follows.
- A merge with real conflicts is resolved by the `/merge` command in a temp worktree.
- Never push, `git reset`, `git clean` or rebase. Never revert work you did not do. Undo a task with `git revert` of its commit.

## Common failures and fixes
- `VERIFY: BUSY`: another verify holds the lock. Wait for it, or stop it with the verify script's `-Kill`.
- Stale index: the INDEX step regenerated `.agent/index`; commit the regenerated files with the code.
- Generic adapter without `adapter.testCmd`: verify prints SKIPPED and passes; set `testCmd` in `agent.config.json` so tests really run.
- Job cut off by the turn budget: the watcher requeues it at most twice (bigger model, more turns); after that raise `Turns:` or split the spec.
- Watcher ignores a change in `agent/`: restart it.
- Spec refused on approve: it still has a placeholder (`TBD`, `???`, `NNN`).
