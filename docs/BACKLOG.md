# Backlog

Ideas and open work that are not in the current roadmap phase. Ordered by value; nothing here is started.

## Next (agreed with the maintainer, 2026-12-04)

1. **Eval suite.** DONE as code (DECISIONS 129, `examples/notes-qa-demo`); real run done 2026-12-04, both cases as expected, USD 0.32 (docs/FIRST-RUN.md run 4). Original wish: `spec-forge eval --cases cases.json`: a list of reference tasks (project template, spec, expected
   outcome green / needs-eyes / red). Each case runs on a temporary copy of the template; the result is a table and a
   JSON file with outcome, turns and cost per case, and the exit code is non-zero when an outcome differs from the
   expected one. Metrics come from the `result` event of the builder and reviewer logs (`num_turns`,
   `total_cost_usd`). The tool is injected, so tests need no claude. Start with the two notes-qa-demo cases below.
   Port the pure parts of `core/scout_eval.ps1` where they fit.
2. **RED path with a real model, full pipeline.** Case 002 of notes-qa-demo (`Docs/Tasks/002-case-sensitive.md`)
   contradicts task 001 on purpose. First result (builder only): the real builder reported `Status: RED` and named the
   contradiction between criteria 1 and 2 itself (see docs/FIRST-RUN.md). CONFIRMED 2026-12-04: the full pipeline ended with `DONE 002 red (exit 0)`; review is skipped for RED by design (`review_state` returns none).

## Later

- Verifier step and test author on a real project (need a project run tool, e.g. a headless app runner).
- Two real projects at once through `spec-forge coordinate`: DONE (FIRST-RUN run 8).
- A long task: turn budget, limit guard under real load.
- Strict keys for `spec-forge.json` and `projects.json`: DONE (DECISIONS 132). Structured job events: DONE (DECISIONS 134); still open: ticks and limit samples in the events, rotation.
- Budget per task: time limit DONE (DECISIONS 133); a token or cost limit is still open (needs the result event while running).
- Start-up recovery: DONE (DECISIONS 130); open question: automatic retry of an interrupted job.
- Allowed-tools check: done once by hand (docs/FIRST-RUN.md run 6: reads and writes outside the project refused). Still open: an automated version (an eval case needs a signed-in claude) and the Bash tool.
- Generated files on the task branch: DONE (DECISIONS 131, `commitIgnore` in spec-forge.json).
- Dashboard: the parts of the PowerShell dashboard the maintainer actually uses (charts, Maintainer actions).
- Remove the PowerShell core: DONE (DECISIONS 139); repo license (MIT, DECISIONS 135); ARCHIVED verdict.
