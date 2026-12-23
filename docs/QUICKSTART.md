# Quickstart: spec-forge on a project

The Python agent runs one project: a spec goes in, a builder, an optional test author, a review and a verifier run,
a verdict comes out. State lives in files, so you can stop and restart it. It never pushes, resets or rebases; undo is
`git revert`.

## 1. Install

```
uv sync
```

The Claude Code CLI (`claude`) must be installed and signed in on the machine that runs the agent.

## 2. Add a profile to the project

`spec-forge.json` in the project root (every key is optional, see `adapters/web/spec-forge.json`):

```json
{
  "name": "my-project",
  "verify": "npm test",
  "builder": "claude",
  "settings": "spec-forge-session.json",
  "git": true,
  "baseBranch": "main",
  "model": "sonnet",
  "permissionMode": "acceptEdits"
}
```

`verify` is the project's own command. It must exit 0 when the project builds and its tests pass; the agent adds the
`BUILD: PASS` or `BUILD: FAIL` line itself.

## 3. Optional: review, verifier and test author

`spec-forge-session.json` turns the extra steps on. A missing object means that step is off.

```json
{
  "review": { "model": "sonnet", "turns": 25 },
  "answers": { "turns": 40 },
  "verifier": { "command": "my-run-tool", "tool": "my-run-tool", "stopArgs": ["stop"], "turns": 40 },
  "fileMarkers": { "open": "<<<FILE {path}>>>", "end": "<<<END>>>" },
  "testAuthor": {
    "runTool": "my-scenario-tool",
    "steps": "Docs/steps.json",
    "lock": "Docs/Reports/testlock-{id}.txt"
  }
}
```

`answers` sends every finding of the review back to the author once and reviews the change again (about 0.10 to 0.25 USD
more per job); points that need your decision stand at the top of the report. It needs the review and git.

The review needs a git project (`"git": true`) and a report that has a table row `| N | ... |` for each acceptance
criterion of the spec. The verifier and the test author return files as file blocks, so they need `fileMarkers`. The
test author's scenario tool must print `SCENARIO PASS <id>` or `SCENARIO FAIL <id> events <hash> steps N/M`.

## 4. Write a spec and start a job

```
Docs/Tasks/001-my-change.md        # header, Scope, Acceptance criteria (numbered)
.spec-forge/inbox/001.run          # an empty file starts job 001
```

```
python -m spec_forge.watch_cli --project /path/to/project
```

The first run on a new project: use a throwaway copy, because `git: true` creates `task/<job>` branches.

## 5. Read the result

| What | Where |
|------|-------|
| Live status | `.spec-forge/agent_status.txt` (`RUNNING 001`, `DONE 001 green (exit 0)`) |
| Report with `## Review` and `## Verifier` | `Docs/Reports/001.md` |
| Builder log (stream-json) | `Docs/Reports/run-001.log` |
| Review, verifier and author files | `Docs/Reports/review-001.md`, `verify-001.md`, `testauthor-brief-001.md` |
| Changes | branch `task/001`; merge it yourself or `git revert` it |

Outcome words: `green`, `needs-eyes`, `red` (also a failed review or a stopped test author), `missing` (no report),
`unknown`. Stop the agent with Ctrl+C; a job in progress is not resumed by itself.

## Not done yet

The stale-sample probe of the limit guard, the dashboard, the scout command, queue rows and the merge flow
from the loop. See `docs/ROADMAP.md`.

## Several projects at once

Write `projects.json`: `{"slots": 2, "projects": [{"path": "C:/work/a", "builderCmd": "claude", "git": true}, {"path": "C:/work/b", "command": "python run_job.py"}]}`, then `python -m spec_forge.coordinator_cli --config projects.json`. One limit view for all projects; a job already running is never cut off. Try it on throwaway copies first.
