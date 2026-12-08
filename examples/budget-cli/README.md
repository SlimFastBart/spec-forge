# budget-cli: a five-task chain

A small personal budget tool that the agent builds from five specs, one after another:

| Task | Spec | Adds |
|---|---|---|
| 001 | `specs/001-transactions.md` | `Transaction` and `parse_csv` |
| 002 | `specs/002-categories.md` | keyword rules and `categorize` |
| 003 | `specs/003-summary.md` | `monthly_summary` |
| 004 | `specs/004-report.md` | text and JSON rendering |
| 005 | `specs/005-cli.md` | `python -m budget report ...` (the verifier drives it) |

`project/` is the starting point (an empty package, a sample CSV and rules). `tools/run_chain.py` copies it to a work
folder, runs each spec through one watcher tick, merges every green task into `main` and stops at the first task
that is not green.

    uv run python tools/run_chain.py --seed examples/budget-cli/project --specs examples/budget-cli/specs \
        --sessions examples/budget-cli/sessions --name budget --work chain-work --builder-cmd "claude"

Needs `git`, `uv` and a signed-in `claude`; costs about USD 2 to 3. Start it from a script file or directly, not
through `Start-Process -ArgumentList` (it would split `--builder-cmd`, see docs/FIRST-RUN.md run 7).
