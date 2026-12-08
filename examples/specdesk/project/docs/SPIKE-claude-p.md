# Spike: chat through `claude -p` (2026-12-05)

Question: can a web backend hold a conversation through the `claude` command line tool, stream the answer and read the usage window?

Command (prompt on stdin):

    claude -p --output-format stream-json --verbose --include-partial-messages [--resume SESSION_ID]

Findings:

- Output is one JSON object per line. `{"type":"system","subtype":"init","session_id":...}` opens the run.
- Text arrives incrementally as `{"type":"stream_event","event":{"type":"content_block_delta","delta":{"type":"text_delta","text":"..."}}}`.
- `{"type":"rate_limit_event","rate_limit_info":{"unifiedWindows":{"five_hour":{"utilization":0.34,"resetsAt":...},"seven_day":{...}}}}` carries the usage of the 5-hour and 7-day windows (utilization 0 to 1, reset time as epoch seconds).
- The last line is `{"type":"result",...}` with `session_id`, `total_cost_usd` and `usage`.
- Resuming works: a second call with `--resume SESSION_ID` answered "four times three" correctly after a first call about 2+2.
- Session start hooks of the user's configuration run as well and add noise lines (`hook_started`, `hook_response`); the runner must ignore unknown events.
- A trivial turn cost about USD 0.07 of reported cost, mostly cache creation for the system prompt.

Conclusion: the phase 0 gate is feasible; the rest is plumbing, tested with a fake `claude`.
