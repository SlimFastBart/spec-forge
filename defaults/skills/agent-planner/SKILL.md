---
name: agent-planner
description: Use when you plan work for the task agent: write a task spec, queue and start it, then read its report and act on the verdict.
---
# agent-planner

1. Read agent/docs/AGENT.md once (spec format, queue, inbox, verdicts).
2. Pick the next free three-digit number from {{tasks}}/QUEUE.md.
3. Write {{tasks}}/<number>-<slug>.md from {{tasks}}/TEMPLATE.md (or the shape in AGENT.md): header line, Goal, Scope, Where in the code, Acceptance criteria a unit test can check.
4. No placeholders (`TBD`, `???`, `NNN`): pick a starting value and say so.
5. Add the row `| <number> | <file> | todo |  |  |` to {{tasks}}/QUEUE.md.
6. Start it: an empty file {{tasks}}/inbox/<number>.run (or approve the draft on the dashboard).
7. Wait for {{reports}}/<number>.md; progress is in {{reports}}/agent_status.txt.
8. GREEN: done. NEEDS-EYES: give the owner the "Check in game" list. RED: read "If RED", fix or split the spec, queue a new task.
