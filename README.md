# spec-forge

A task agent that turns a written spec into a tested, reviewed change on its own git branch, without anyone typing
the code. Python 3.11+, standard library only, driven by headless [Claude Code](https://claude.com/claude-code).

You write a spec (`Docs/Tasks/001-thing.md`: goal, scope, numbered acceptance criteria). A watcher picks it up, a
builder session implements it on a `task/001` branch and runs the project's tests, an independent read-only review
and a verifier check the result, and the job ends with one outcome: **green**, **needs-eyes** or **red**, plus a
report. Several projects can run in parallel under one account limit.

## What has been shown on real runs

Real `claude` runs on throwaway projects (details and costs in [docs/FIRST-RUN.md](docs/FIRST-RUN.md)):

| Run | Result |
|---|---|
| Spec with a clear goal | green; builder, review and verifier all ran, the verifier drove the real program and found a bug outside the criteria |
| Spec that contradicts its own tests | red: the builder named the contradiction instead of faking a pass |
| Reference tasks through `spec-forge eval` | outcome compared with the expected one, with turns and cost (USD 0.15 to 0.5 per task) |
| Two projects at once through `spec-forge coordinate` | both green, builders ran side by side |
| Session over its time limit | killed with its child processes, exit code 124 |
| Builder asked to read and write outside the project | both refused |

Not shown yet: the test-author step (it needs a scenario runner),
a long task, more than two projects.

## Try it

    uv sync
    uv run spec-forge eval --cases examples/notes-qa-demo/cases.json --work eval-work --builder-cmd "claude"

That runs the reference tasks of [examples/notes-qa-demo](examples/notes-qa-demo) on temporary copies and prints a
table of expected against actual outcome. It needs `git`, `uv` and a signed-in `claude`, and costs about USD 1.
To run it on your own project see [docs/QUICKSTART.md](docs/QUICKSTART.md).

A bigger demo builds a small budget tool from five chained specs, merging each green task into `main`
([examples/budget-cli](examples/budget-cli)): five of five green, 42 tests, about USD 1.60 (see
[docs/FIRST-RUN.md](docs/FIRST-RUN.md), run 9).

    uv run python tools/run_chain.py --seed examples/budget-cli/project --specs examples/budget-cli/specs \
        --sessions examples/budget-cli/sessions --name budget --work chain-work --builder-cmd "claude"

    uv run pytest -q          # 1005 tests, no claude needed (a stub stands in for it)
    uv run ruff check src tests && uv run mypy

CI runs the same on Ubuntu and Windows.

A third demo is a real repository, not a folder of fixtures: [site-demo](https://github.com/SlimFastBart/site-demo), a plain HTML and CSS site that spec-forge built through the specdesk chat from three conversations, one screenshot and three specs. The chats, specs, reports and the merge history of every `task/NNN` branch are kept there, including one red run and why it was red.

spec-forge is used by [specdesk](https://github.com/SlimFastBart/specdesk), a local web chat that turns a sentence into a spec and queues it for spec-forge; specdesk itself was built by spec-forge from written specs.

## Commands

| Command | What it does |
|---|---|
| `spec-forge watch --project DIR` | run one project: inbox, queue, builder, review, verifier, outcome |
| `spec-forge coordinate --config projects.json` | run several projects in parallel under one limit guard |
| `spec-forge dashboard --project DIR` | read-only board with status, queue rows and the limit sample |
| `spec-forge scout --root DIR -q "where is X"` | answer from a knowledge cache first, a cheap model second |
| `spec-forge eval --cases cases.json --work DIR` | reference tasks with expected outcomes |

## Design rules

- **State lives in files.** Queue, status, reports, events (`.spec-forge/events.jsonl`) are plain files, so a
  restarted watcher continues where it stopped. A job left running by a dead agent is marked failed, not repeated.
- **The builder never grades itself.** Review and verifier are separate sessions with read-only tools.
- **No destructive git.** The agent never pushes, resets or rebases; undo is `git revert`.
- **Limits are measured.** The limit guard reads real `rate_limit_event` samples from the run logs.
- **Everything is injected.** Clock, sleep, the claude runner and the limit sample are arguments, so the whole
  pipeline is tested with a stub and real temporary git repositories.
- **Bounded runs.** Turn budget and a default 45 minute time limit per claude session (kills the process tree);
  the builder may only run the project's test command and read-only git.

## Layout

| Path | Contents |
|---|---|
| `src/spec_forge/` | the agent (see [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)) |
| `tests/python/` | pytest suite |
| `examples/notes-qa-demo/` | a small project and three reference tasks (green, red, verified) |
| `examples/budget-cli/` | five chained specs that build a budget tool, run by `tools/run_chain.py` |
| `adapters/` | per-engine commands (`web`, `unreal`) |
| `defaults/` | prompts, skills and model policy copied into a project's `.claude/` |
| `docs/` | architecture, decisions, first runs, roadmap |

The agent was first written in PowerShell for one game project and ported to Python test-first; DECISIONS.md records every step.

## Status

Experimental. It has run on small projects (see the table above), not yet on a long task or more than two projects at once. Expect rough edges; issues and questions are welcome.

## License

MIT, see [LICENSE](LICENSE).
