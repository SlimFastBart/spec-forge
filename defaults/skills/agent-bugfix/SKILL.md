---
name: agent-bugfix
description: Use when the task fixes a bug: reproduce first, smallest fix, a regression test, nothing else.
---
# agent-bugfix

1. Reproduce before you fix: write a failing test that names the bug.
2. Find the cause with {{knowledge}} and the index in {{index}}; read only the lines around it.
3. Fix the cause, not the symptom, with the smallest change inside the spec's Scope.
4. The failing test must pass after the fix and stays in the suite as the regression test.
5. Anything else you notice goes to the report's "Noticed, not changed"; do not fix it here.
6. Run {{verifyScript}} once at the end, then write {{reports}}/<number>.md.
