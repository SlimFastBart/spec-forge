---
name: agent-verify
description: Use when you must build and test the project and report green or red.
---
# agent-verify

1. If {{verifyScript}} exists, run it once in the foreground: `powershell -NoProfile -ExecutionPolicy Bypass -File {{verifyScript}}`.
2. Otherwise run `adapter.testCmd` from agent.config.json in the project root; an empty testCmd means SKIPPED, say so.
3. The result is in {{reports}}/last_verify.txt (PASS, FAIL or SKIPPED, with the failing steps).
4. `VERIFY: BUSY` means another run holds the lock: wait, never start a second one.
5. Report green or red with the failing test names; do not fix anything here.
