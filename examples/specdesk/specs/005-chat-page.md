# Task 005: the chat page and the start command

Status: todo   Model: sonnet   Turns: 60

## Goal
Make it usable: a plain web page that chats and streams, and a command that starts the server. Tasks 001 to 004 exist and are merged. This is the gate of phase 0 (docs/ROADMAP.md): a chat through `claude -p` with session resume streams into the browser.

## Scope
- `specdesk/static/index.html` (new): one self-contained file (no build step, no external scripts or fonts) with the chat UI
- `specdesk/__main__.py` (new): `main(argv: list[str] | None = None) -> int` that starts uvicorn; options `--host` (default `127.0.0.1`), `--port` (default 8000), `--db` (default `specdesk.db`), `--claude-cmd` (default `claude`, split with `shlex.split`), `--cwd` (default the current directory)
- `specdesk/api.py`: `GET /` serves the page
- `tests/test_page.py`, `tests/test_main.py` (new); update `README.md` with the run command; in `docs/ROADMAP.md` tick the last item of phase 0
- `docs/DECISIONS.md`: append an entry when the task makes a design decision (project rule); no other change to existing docs

## Do not touch
- `specdesk/stream.py`, `specdesk/runner.py`, `specdesk/store.py` and their tests

## Acceptance criteria
1. `GET /` returns the page with status 200 and `text/html`.
2. The page has a message box, a send button, a message list, a conversation list and a status line for usage; each has an `id` that a test finds in the HTML (`input`, `send`, `messages`, `conversations`, `usage`).
3. The page sends messages with `fetch` to `/api/conversations/{id}/messages` and reads the response body as a stream (`ReadableStream` reader), appending each `text` event to the open assistant message as it arrives; a test checks the HTML contains the fetch call and the reader loop.
4. The status line shows the 5-hour usage as a percentage and the total cost, taken from `usage` events and `GET /api/usage`; `error` events are shown in the message list.
5. The page escapes everything it inserts (it uses `textContent`, never `innerHTML` with model text); a test checks the HTML does not assign model text to `innerHTML`.
6. `main` builds the app with a real `Store` on `--db` and the real runner with `--claude-cmd` and `--cwd`, and starts uvicorn on `--host`/`--port`; tests call `main` with uvicorn replaced by a fake (inject it as a parameter) and check the values passed. `--host` other than `127.0.0.1` or `localhost` prints a warning on stderr that the app is for local single-user use.
7. `python -m specdesk --help` works and mentions that the app uses the signed-in `claude` and no API key.

## Tests
Each criterion has its own test; the page is only checked as text (no browser needed).
