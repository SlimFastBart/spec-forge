# notes-qa-demo: the eval example

A tiny Python project (a notes loader) and two reference tasks for `spec-forge eval`:

| case | project | spec | expected |
|---|---|---|---|
| `search-green` | `projects/base` | `specs/001-search.md`: add a keyword search | green |
| `contradiction-red` | `projects/with-search` | `specs/002-case-sensitive.md`: contradicts the tests it may not change | red |
| `cli-verified` | `projects/with-search-verifier` | `specs/003-cli.md`: add a command line; the verifier step drives it | green |

Run (needs a signed-in `claude`, `uv` and `git`; costs about USD 0.50 to 1):

    spec-forge eval --cases examples/notes-qa-demo/cases.json --work eval-work --builder-cmd "claude"

Each case runs on a fresh copy in `--work`; the templates are never changed. The result is a table and
`eval-work/eval-results.json` (outcome, turns, cost, seconds). The exit code is 1 when an outcome differs from the
expected one. If the machine has global claude hooks, add `--builder-cmd "claude --settings nohooks.json"` with a file
containing `{"disableAllHooks": true}`.
