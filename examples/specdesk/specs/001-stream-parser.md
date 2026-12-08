# Task 001: parse the claude stream

Status: todo   Model: sonnet   Turns: 50

## Goal
`claude -p --output-format stream-json --verbose --include-partial-messages` prints one JSON object per line. Turn those lines into
small typed events the rest of specdesk can use. This is the first step of specdesk (see `docs/SPIKE-claude-p.md`).

## Scope
- `specdesk/stream.py` (new): frozen dataclass `StreamEvent(kind: str, text: str = "", session_id: str = "", cost_usd: float = 0.0, five_hour: float | None = None, seven_day: float | None = None, resets_at: int | None = None, is_error: bool = False)`
  and `parse_line(line: str) -> StreamEvent | None`
- `tests/test_stream.py` (new)
- `docs/DECISIONS.md`: append an entry when the task makes a design decision (project rule); no other change to existing docs

## Do not touch
- everything else

## Line formats (taken from the real tool)
- Start: `{"type":"system","subtype":"init","session_id":"abc","cwd":"..."}`
- Text: `{"type":"stream_event","event":{"type":"content_block_delta","index":0,"delta":{"type":"text_delta","text":"Cztery"}},"session_id":"abc"}`
- Usage: `{"type":"rate_limit_event","rate_limit_info":{"status":"allowed","unifiedWindows":{"five_hour":{"utilization":0.34,"resetsAt":1796473800,"status":"allowed"},"seven_day":{"utilization":0.14,"resetsAt":1796979600,"status":"allowed"}}}}`
- End: `{"type":"result","subtype":"success","is_error":false,"result":"Cztery","session_id":"abc","total_cost_usd":0.069}`
- Everything else (hook lines, `assistant`, `message_start`, `content_block_stop`, tool use) is noise.

## Acceptance criteria
1. A `system`/`init` line gives `kind == "session"` with its `session_id`.
2. A `text_delta` gives `kind == "text"` with the delta's `text` (also when the text is empty or contains non-ASCII characters).
3. A `rate_limit_event` gives `kind == "usage"` with `five_hour` and `seven_day` taken from `unifiedWindows.*.utilization` and `resets_at` from the five-hour window's `resetsAt`; a missing window leaves its field `None`.
4. A `result` line gives `kind == "result"` with `session_id`, `cost_usd` from `total_cost_usd` (0.0 when absent), `is_error`, and `text` from `result` (empty when absent).
5. Any other valid JSON object, a blank line, a line that is not valid JSON and a JSON value that is not an object all give `None` (never an exception).
6. Fields of the wrong type (a text that is not a string, a utilization that is not a number) are treated as absent, not as errors.

## Tests
Each criterion has its own test in `tests/test_stream.py`, using the line formats above.
