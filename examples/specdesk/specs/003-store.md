# Task 003: conversations in SQLite

Status: todo   Model: sonnet   Turns: 50

## Goal
Keep conversations, messages and usage snapshots in a SQLite file. Tasks 001 and 002 exist and are merged.

## Scope
- `specdesk/store.py` (new): `class Store` with `Store(path: str | Path)` (use `":memory:"` in tests), and the methods
  `create_conversation(title: str = "") -> int`, `add_message(conversation_id: int, role: str, text: str) -> int`,
  `messages(conversation_id: int) -> list[Message]`, `set_session(conversation_id: int, session_id: str) -> None`,
  `session(conversation_id: int) -> str | None`, `conversations() -> list[ConversationInfo]`,
  `record_usage(five_hour: float | None, seven_day: float | None, resets_at: int | None, cost_usd: float) -> None`,
  `latest_usage() -> UsageInfo | None`, `total_cost() -> float`;
  frozen dataclasses `Message(id, role, text, created)`, `ConversationInfo(id, title, created, messages)`, `UsageInfo(five_hour, seven_day, resets_at, recorded)`
- `tests/test_store.py` (new)
- `docs/DECISIONS.md`: append an entry when the task makes a design decision (project rule); no other change to existing docs

## Do not touch
- `specdesk/stream.py`, `specdesk/runner.py` and their tests

## Acceptance criteria
1. The schema is created when the store is opened and opening an existing file keeps its data (a test reopens a file in `tmp_path`).
2. `create_conversation` returns increasing ids; `messages` returns that conversation's messages in insertion order; the role must be `user` or `assistant`, otherwise `ValueError`.
3. `add_message` to a conversation that does not exist raises `KeyError`.
4. `set_session` / `session`: `None` until set; setting again replaces it.
5. `conversations()` lists newest first with their message count; an empty title is shown as `Conversation <id>`.
6. `record_usage` appends a row with a UTC ISO timestamp; `latest_usage()` returns the newest one, or `None` when there is none; `total_cost()` sums every recorded `cost_usd` (0.0 when none).
7. A `Store` can be used from several threads (a test calls it from two) without "SQLite objects created in a thread" errors.
8. `close()` closes the connection; using the store afterwards raises.

## Tests
Each criterion has its own test in `tests/test_store.py`.
