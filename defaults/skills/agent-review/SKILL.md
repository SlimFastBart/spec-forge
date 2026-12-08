---
name: agent-review
description: Use when asked to review a finished task or branch against its spec; read-only, first line PASS or FAIL.
---
# agent-review

1. Read-only: never modify, commit or run anything that writes files.
2. Read the spec {{tasks}}/<number>-*.md and the report {{reports}}/<number>.md.
3. Read the diff of the task branch against its base (`git diff <base>...task/<number>-<name>`).
4. Check every acceptance criterion has a test that really asserts it; a changed criterion or test is a FAIL.
5. Check the diff stays inside the spec's Scope and deletes nothing it should keep.
6. Answer with the review: first line `PASS` or `FAIL`, then one bullet per finding (file:line, what, why).
