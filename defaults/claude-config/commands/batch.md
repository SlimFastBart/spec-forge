---
description: Run the whole task queue ({{tasks}}/QUEUE.md) unattended, one task after another
argument-hint: [optional: first and last task number, e.g. 001-004]
---
Run the task queue from {{tasks}}/QUEUE.md ($ARGUMENTS limits the range when given) following Docs/Workflow.md, "Batch run".
1. Make sure the working tree is clean (git status). If it is not, stop and tell me.
2. Create the batch branch `auto/<yyyymmdd-hhmm>` from the current branch.
3. For every task with status todo, in queue order: do exactly what /task does. A RED task never stops the batch: note it, go back to the batch branch and continue with the next task. Skip tasks whose "Depends on" task is RED.
4. After each task: do not edit {{tasks}}/QUEUE.md; the watcher writes your row (task 092). If the spec header has `Tracker: <ids>` and the verdict is GREEN or NEEDS-EYES, also update those items in Docs/Tracker.json (status=done, doneAt=now as ISO time `yyyy-MM-ddTHH:mm:ss`, plus one `Docs/Tracker.log` line per changed field, link={{reports}}/NNN.md, tested=true only on GREEN with machine tests; see Docs/Workflow.md "Tracker").
5. After the LAST task run `powershell -NoProfile -ExecutionPolicy Bypass -File Tools/verify.ps1 -Profile full` once and put its result in the batch report. RED there blocks promotion of the batch branch, it does not change the verdicts of the finished tasks.
6. At the end write {{reports}}/BATCH-<yyyymmdd-hhmm>.md: a table of tasks with verdicts, then one combined "Check in game" list for all NEEDS-EYES tasks, then the list of RED tasks with the first error of each.
Every task starts by reading Docs/Automation.md; the brief carries the relevant CodeMap topics, open a Docs/CodeMap/ topic file only for another topic (Docs/CodeMap.md is the topic index) and do NOT grep for what is already listed. Every task ends by adding the facts it had to discover (new locations, hooks, gotchas) as new lines in the right Docs/CodeMap/ topic file in the same commit and fixing any line that was wrong. The report gets a short 'Learned' section.
To locate code, Grep `{{index}}/*.tsv` first (see {{index}}/README.md). Read a source file only for the lines you need. After code changes run verify; it regenerates the index.
Look up where things live in the brief's CodeMap topics and {{index}} first (Docs/CodeMap.md lists the topic files). If not listed, delegate the search to the `reader` subagent (Haiku) instead of grepping and reading files yourself; write code, tests and reports yourself. Do not read whole files over 200 lines, ask `reader` for the part you need.
Never push, never delete existing code or assets.
New files in Tools/: if a task adds a script that must stay in Tools/, add its name to `$script:PermanentTools` in agent/core/agent.ps1 in the same task (see Docs/Workflow.md "New files in Tools").
