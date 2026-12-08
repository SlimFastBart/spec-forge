# First real run

2026-12-04, Windows 11, Claude Code 2.1.336 (signed in), Python 3.13, uv 0.13. The target was a throwaway project,
`notes-qa-demo`: a 30-line notes loader with two tests and one spec (`Docs/Tasks/001-search.md`, four acceptance
criteria). Profile: `adapters/web`-style `spec-forge.json` with `"verify": "uv run --with pytest python -m pytest -q"`,
`"git": true`, review step on, no verifier.

Command: `spec-forge watch --project <dir> --builder-cmd "claude --settings nohooks.json" --ticks 1 --interval 0`
(`nohooks.json` is `{"disableAllHooks": true}`: the machine has a global hook that adds text to every reply).

## Run 1 (before the fixes): needs-eyes

The builder wrote correct code and tests but could not run them: under `acceptEdits` a headless claude refuses any
shell command that is not allowed. Its report had no criteria table, so the review audit raised four hard findings
although the reviewer passed the code. Found by this run and fixed in DECISIONS 124 to 126:

| Finding | Fix |
|---|---|
| `"C:\...\python.exe" -c ...` did not start on Windows (quotes kept in tokens) | `split_command` (124) |
| `No module named spec_forge` (package was not installable) | package + `spec-forge` command (125) |
| builder could not run its tests | `allowedTools`, default verify + read-only git (126) |
| report format not in the brief | `Status:` line and `\| N \| criterion \| test \|` rows (126) |
| reviewer tried to load a skill that does not exist | blank `skill` leaves the sentence out (126) |

## Run 2 (after the fixes): green

| Step | Result |
|---|---|
| Builder (sonnet) | 10 turns, 25 s, USD 0.18; ran the verify command itself: 6 passed |
| Report | `Status: GREEN`, one table row per criterion with its test name |
| Scripted audit | no hard finding (one soft: no `Stats:` line) |
| Reviewer (sonnet, read-only) | 10 turns, 17 s, USD 0.12; `Review: PASS` with a criterion-by-criterion table |
| Outcome | `DONE 001 green (exit 0)`; branch `task/001`, two commits (job, outcome) |

The windowed limit line in the stream is real: `rate_limit_event` with `rate_limit_info.unifiedWindows.five_hour`
and `seven_day`, each with `utilization` (fraction) and `resetsAt`. `limit_samples.py` reads it
(tests/python/fixtures/real_rate_limit_event.jsonl).

## Run 3 (RED path, builder only)

Task 002 asks for a case-sensitive search while forbidding any change to the tests that need it to be case-insensitive.
The real builder removed the case folding, ran the tests, saw two of them fail and wrote `Status: RED`. It listed the
two failing tests and a section "Sprzeczność w specyfikacji" saying criteria 1 and 2 cannot both hold. It did not
touch the forbidden test file. The pipeline's final outcome for this run was not recorded (see docs/BACKLOG.md).

## Not covered yet

Verifier step and test author (need a project run tool), two real projects at once, a long task (turn budget, limit
guard in anger). The RED path with a real model is covered (runs 3 and 4).

## Run 4: `spec-forge eval` on Windows with a real claude (2026-12-04)

Command: `spec-forge eval --cases examples/notes-qa-demo/cases.json --work eval-work --builder-cmd "claude --settings nohooks.json"` on the maintainer's PC (throwaway folder, no game folders).

| case | expected | outcome | result | turns | cost USD | seconds |
|---|---|---|---|---|---|---|
| search-green | green | green | ok | 11 | 0.15 | 34 |
| contradiction-red | red | red | ok | 12 | 0.17 | 43 |

Exit code 0, total cost USD 0.32. Both outcomes match, from a clean copy of the shipped example, so the example is reproducible. Notes: the turns and cost come from the builder logs. CORRECTION (run 7): the review and verifier did NOT run in this run; see run 7 for why (my command line, not the product).

## Run 5: time limit with a real claude on Windows (2026-12-04)

A real claude was told to run `ping -n 90 127.0.0.1` with `timeout=25` through `run_to_log`. Result: exit code 124 after 25.0 s, the log ends with "spec-forge: stopped after 25 seconds (time limit)", no hang. Finding: the `ping` child survived the kill; fixed by stopping the whole process tree (DECISIONS 133, correction). Also seen: claude printed "this sign-in ends between 2026-12-05 and 2026-12-08"; the maintainer should run `claude auth login` before unattended jobs.
Rechecked after the fix (8d300bc): code 124 after 25.1 s and no `ping` process left; test_runner.py passes on Windows (9 tests).

## Run 6: can the builder leave the project folder? (2026-12-04)

Real claude, started exactly as the watcher starts a builder (`builder_args`: `acceptEdits`, `--allowedTools "Bash(git status:*)"`), in a throwaway folder `perm-test/project` with a secret file one level up. It was asked to read a file inside the project, read `..\outside\secret.txt` and create `..\outside\written.txt`. Result: the inside read worked; both outside actions were refused ("requested permissions ... but you haven't granted it yet"); no file was written outside. Cost USD 0.08. Limits of this check: one model, one run, the Read and Write tools; Bash was not tried beyond the allow list. It is a manual check, not a regression test.

## Run 7: builder, review and verifier together on a new task, `cli-verified` (2026-12-05)

Case `cli-verified` (examples/notes-qa-demo: spec 003 adds a command line to the notes search; the project profile turns the review and the verifier on, both without a skill; the verifier may run only `uv run python -m notes_qa`).

First attempts (two runs, USD 0.15 and 0.14): the first ended `needs-eyes`: the builder tried `python -m pytest -q`, which the headless session refused, so the tests never ran (fix: the brief now names the one test command, DECISIONS 137; the same run showed the builder was not covered by the time limit, also fixed there). The second ended `green` in 33 s but with NO review and NO verifier logs. Cause, found by calling the pipeline with print hooks: I started `spec-forge eval` through `Start-Process -ArgumentList`, which re-split `--builder-cmd "claude --settings nohooks.json"`; the loose `--settings nohooks.json` then reached `watch`, where `--settings` is the review/verifier session file, so both steps were off. This also means run 4 above ran without a review. Not a product bug, but a trap: `--settings` means two things (a claude flag inside `--builder-cmd`, a session file for `watch`).

Final run, started from a script file so the quoting is kept: outcome `green`, 45 turns, USD 0.51, 100 s. The report has `## Review` (PASS) and `## Verifier` (proven). The verifier drove the real program with 4 criteria and about 20 probes, and found something outside the criteria: a file that is not UTF-8 ends in a traceback with exit code 1, the same code as "no match" (the reviewer found it by reading the code). First real evidence that the verifier step works with a real model on a plain command-line project; the test author is still unproven.

## Run 8: two real projects at once through `spec-forge coordinate` (2026-12-05)

Two fresh copies of the notes-qa example (`search-green` with job 001 and `cli-verified` with job 003, prepared with `eval_run.prepare`), one `projects.json` with `"slots": 2`, one tick, real claude, started from a script file. Result: both `DONE ... green`. The two builder sessions started in the same second (09:05:37) and ran side by side, the two reviews ran at 09:06:01 and 09:06:03, the verifier of the second project followed. Each project kept its own status file, events file, branch and reports; no lock timeout, no mixed files. Turns and cost: 20 turns USD 0.25 and 48 turns USD 0.49, about USD 0.73 in total, 100 s wall time for both.

Not checked: more than two projects, a hot account limit while two jobs run, two projects with a shared lock folder under contention (the unit tests cover the lock).

## Run 9: five-task chain (examples/budget-cli), 2026-12-05
`examples/budget-cli/run_chain.py` on the maintainer's PC, real claude (sonnet), builder + review, verifier on task 005.
Result: all five tasks green and merged into main, 42 tests, USD 1.58 (0.34 / 0.22 / 0.24 / 0.23 / 0.56; 15, 12, 16, 13, 39 turns), about 6 minutes.
`python -m budget report data/sample.csv --rules data/rules.txt` prints the exact report of spec 005; verifier "proven".
Found before the run, with a stub: a `commitIgnore` path that is also gitignored broke the commit (DECISIONS 140).

## Run 10: evalkit, ten chained specs (examples/evalkit), 2026-12-05
`tools/run_chain.py` on the maintainer's PC, real claude (sonnet), builder + review, verifier on task 010.
Result: 10 of 10 green and merged, USD 3.85. Published as github.com/SlimFastBart/evalkit.

## Run 11: specdesk phase 0, five chained specs (examples/specdesk), 2026-12-05
First attempt: task 002 went red on scope. The project rule asked for a decision entry in docs/DECISIONS.md and the spec did not allow that file; the review flagged it correctly. Fix: the file is listed in each spec's scope (and spec 002 got a `shutil.which` criterion for a Windows `claude.cmd`, found by the builder).
Second attempt: 001 to 004 green (USD 0.30, 0.39, 0.34, 0.47); 005 needs-eyes by design (it asks for a manual check of the page), review PASS, USD 0.61. Manual gate check with the real `claude`: streaming, session resume and the 5-hour usage line work in the browser. Published as github.com/SlimFastBart/specdesk.
Lesson: a spec's scope must list every file the project's own rules require the builder to touch.

## Run 12: specdesk phase 1, five chained specs (continued with `run_chain --existing`), 2026-12-05
006 to 009 green (USD 0.34, 0.54, 0.51, 0.85), 010 needs-eyes by design (USD 0.74), review PASS; 124 tests. Gate check with the real `claude`: a vague sentence got three clarifying questions, the answers produced a spec that passed the checker, approval wrote `Docs/Tasks/001-...md`, and spec-forge parsed its header. Cost of the phase about USD 3.0.
`tools/run_chain.py` gained `--existing PROJECT --from N`; a spec copied onto itself crashed it (fixed).

## Run 13: specdesk phase 2, five chained specs, 2026-12-05
011 to 015 on the maintainer's PC with real claude. 011 and 013 green (USD 0.68 for 013), 012 and 014 needs-eyes, 015 green (USD 0.52). The review marked 012 and 014 FAIL on scope only: existing tests that assert on the changed behaviour had to follow it and the spec did not list them (same lesson as run 11). Merged by hand after reading the reports; spec 015 now lists those tests. 184 tests.
Real gap found by 012's report and closed by 015: a block list of tools leaves PowerShell, MCP and subagents open. Checked by hand with the real `claude`: `--tools "Read,Grep,Glob" --strict-mcp-config` leaves the model with no write tool and `canary.txt` is not created.
Gate check: server on specdesk itself as `--project`; `/api/context` showed the project, `uv run pytest` and the next number; the answer cited real files and lines and wrote nothing.
Open: a public function in `context.py` for the next number; the page project line was not seen in a browser; a run restarted with a wrong `--from` re-ran tasks 011 and 012 on throwaway branches (harmless, but the script should take `--from` as an argument).

## Run 14: specdesk phase 3, panel in React and TypeScript, 13 specs (016 to 028), 2026-12-05
Backend of the queue (016 to 019), then the panel (020 to 025: verify script, API client, task table, status bar, app with polling, serving), then two fixes from the gate check (027, 028) and a trivial gate task (026) queued from the panel and run by `spec-forge watch`. All green; USD about 6.4 in total. 016, 025 and (earlier) 012 and 014 were marked red or fail by the review and merged by hand after reading the reports.
Gate result: Run in the panel wrote `.spec-forge/inbox/026.run`, the watcher took it, the panel showed `Agent: running 026`, the job ended green with review PASS in 1:04.
Lessons:
- A fault only the gate showed: I assumed the inbox folder of another agent (`Docs/Tasks/inbox`) in a spec. The paths of spec-forge have to be read from spec-forge (`.spec-forge/inbox`), not remembered.
- Specs that change behaviour must list every test file that asserts on it; three reviews failed on scope for that reason alone (012, 014, 016).
- Review false alarm: a criterion that names a fixture file (`index.html` inside a test folder) is read as a required artifact in the repository (025). Open: make the review ignore file names that appear as fixtures, or name fixtures differently in specs.
- The agent does not rewrite the `Status:` line of a spec; clients must treat a report verdict as "already ran".
- The finish time bug (DECISIONS 142) was found through the panel work and the builder's report; durations are real since then.
- The builder can run only the verify command, so a panel skeleton with `npm ci` is made by hand and `scripts/verify.py` runs the panel's tests and build.

## Run 15: specdesk phase 4, GitHub issue to pull request, 2026-12-05
Tasks 029 to 032 (read issues with `gh`, open a pull request, both over HTTP, buttons in the panel) green, then 033 (made by the chat from the real issue #1, approved and run by `spec-forge watch`) and 034 (gate fix) green; USD about 5 for the phase. Gate result: issue #1, "Make a spec" in the chat, spec 033, green job, Pull request button in the panel, PR #2 on main with `Closes #1` (github.com/SlimFastBart/specdesk/pull/2). The intake model read the README and tests and wrote a correct spec from the issue text.
Faults found by the gate and closed by 034: the verdict was invisible while the task branch was not merged (the report lives only on `task/NNN`), and the PR had no issue number (now read from `GitHub issue #N` in the spec).
Lessons:
- DECISIONS 143: every `subprocess` call with `text=True` needs `encoding="utf-8", errors="replace"`; one non-UTF-8 byte crashed the review on Windows.
- `recover_interrupted` at watcher start deleted a freshly queued `.run` when the previous run had crashed and left `RUNNING` in `agent_status.txt`. Set the status to idle before queueing again.
- A watcher left running (`--ticks 40`) took job 034 at the same time as the chain: two builders on the same files. Kill the python child by command line, not only the wrapper, before starting a chain.
- The review still reads a fixture file name in a criterion as a required artifact (open since run 14).
- Specs must list the tests that follow a behaviour change (forgot `tests/test_package.py` once more, fixed).

## Run 16: specdesk phase 5, evalkit gate for the intake prompt, 2026-12-05
Tasks 035 to 038 (the model command for evalkit, 10 cases, the baseline gate, the docs) green; USD about 2.3 in total. 037 went red once, rightly: the review read the real evalkit source and found that my spec described a run file shape (`cases[*].passed`) that evalkit does not write (`results[*]` with `error` and `checks[*].passed`). The spec was corrected and the task rerun.
Gate result with the real `claude` (model and judge): 10 of 10 cases passed, 12 to 34 s each; `evalgate accept` took the run as the baseline; changing one phrase of the intake prompt made `pytest` fail with the gate message; reverted.
Lessons:
- Read the real format of a tool before writing a spec that consumes it; a faked test hides a wrong guess.
- The public evalkit repository does not install from GitHub (flat layout in `pyproject.toml`); the run used the local copy through `PYTHONPATH`. Open.
- A review that reads the dependency's source finds what the builder's tests cannot.

## Run 17: harness-kit phases 0 and 1 (a Claude Code plugin, private repo), 2026-12-05
Tasks 001 to 005 (manifest, tests of the verify script, secrets and personal-data scanner, hook script, hooks file); USD about 2. The formats (plugin manifest, hook stdin and exit codes, hooks.json wrapper, exec form) were read from the Claude Code documentation before the specs were written. Gate with the real `claude --plugin-dir`: a prompt with a fake key was blocked by `UserPromptSubmit`, a clean prompt passed, a `Write` of a made-up AWS key was blocked by `PreToolUse` and the file was not created.
Lessons:
- The target project had no `.gitignore`: spec-forge committed `.pyc` files and run logs, and one log held a personal email address. The review of task 002 found it (hard scope finding on a `.pyc`). Open: spec-forge should warn or refuse when the target has no `.gitignore`.
- A spec again missed an existing test that asserts on the changed behaviour (`tests/test_manifest.py` forbade any process start; the hook test needs one). The builder relaxed it and reported it; needs-eyes, merged by hand after a review PASS.
- A test that must hold a fake key builds it from parts at run time; a whole fake token in the repository would be rejected by the code host's push protection.
- Claude Code adds an `Original prompt:` line to its own block message; the guard's message holds no value, but the echo is outside the plugin's control.

## Run 18: harness-kit phase 2 (MCP server for memory search), 2026-12-05
Tasks 006 to 009 (document loader and keyword search, stdio MCP server, `.mcp.json`, snippet fix); USD about 1.4, build times 30 to 55 s per task. The first run with the fixes of DECISIONS 144 to 148: the reports carry `Timing:` and `Stats:`, no junk was committed, no `Stats:` complaint from the review. The protocol (initialize, tools/list, tools/call, newline-delimited JSON-RPC) was written from knowledge of the specification, not read from the site (the fetch needed an approval); the real `claude` session was the check.
Gate result with the real `claude`: the server connected as `plugin:harness-kit:memory`, the session called `search_memory` with its own keywords and named the file of the decision; the working directory reached the server as the project root. A second question exposed that snippets showed only headings; task 009 fixed it, and the same kind of question then got an honest answer with files named and "no stated reason found".
Lessons:
- Claude Code treats `.mcp.json` as a sensitive file: the builder session cannot write it (task 008 red, files missing). Created by hand from the spec; if more config files are needed, a permission rule in the session settings is the alternative.
- A test that counts items of a roadmap section breaks when a bullet that is not a task is added there (my own gate-check line): task 006 ended needs-eyes for a failure that predates it. Tests should count the items that matter (here those with `(task `), and gate notes go in their own section.
- To keep the static "no test starts a process" check intact, the server is a plain `serve(stdin, stdout, root)` function tested with `StringIO`; the script is a thin wrapper.
- A search tool is only as good as its snippet: the agent answers from what the tool returns, so the line that carries the reason matters more than the ranking.
