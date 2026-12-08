---
name: agent-scout
description: Use when you need to know where something lives in the code, or to check or extend the scout.
---
# agent-scout

1. Ask first: `powershell -NoProfile -ExecutionPolicy Bypass -File agent/core/scout.ps1 -Q "where is <thing>"`; it answers `file:line-range | symbol | meaning` from {{knowledge}}/*.md and searches only on a miss.
2. Read only the returned ranges with offset/limit; search the repo yourself only when the answer is empty or wrong.
3. A wrong or missing answer: note it in the report; the post-job refresh (`scout.ps1 -Refresh "<files>"`) updates {{knowledge}} after each task, never edit it by hand in a task.
4. Check the scout: `agent/core/scout_selftest.ps1 -SkipRefresh` (real model calls, costs money; its calls are logged in {{reports}}/scout_calls.tsv).
5. Extend it: add cases `{q, file, symbol}` to the JSON file named by `adapter.scoutCases` in agent.config.json and run `agent/core/scout_eval.ps1` (no cases file = exit 2, no model call); results land in {{reports}}/scout_eval_last.json.
