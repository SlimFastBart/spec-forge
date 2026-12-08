"""Dashboard slice 1: the project state as plain data, an HTML board and a small read-only HTTP server.

Reads only files: .spec-forge/agent_status.txt, the inbox and Docs/Tasks/QUEUE.md (DECISIONS 118).
`python -m spec_forge.dashboard --project DIR [--port 8765]` serves /board (HTML) and
/api/state (JSON). Nothing is written.
"""

from __future__ import annotations

import argparse
import html
import json
import sys
import time
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from spec_forge.limit_samples import latest_limit
from spec_forge.queue_write import read_queue_rows

STATE_DIR = ".spec-forge"


@dataclass(frozen=True)
class Row:
    num: str
    file: str
    status: str
    verdict: str
    note: str


@dataclass(frozen=True)
class BoardState:
    project: str
    status: str
    waiting: list[str]
    rows: list[Row]
    bad_rows: list[str]
    limit: str = "no limit sample"


def limit_text(sample: dict[str, object] | None) -> str:
    """One line for the limit sample of the run logs: '5h 40%, week 12%' (a window without a value is left out)."""
    if sample is None:
        return "no limit sample"
    parts = [
        f"{label} {sample[key]}%" for key, label in (("five", "5h"), ("seven", "week")) if sample.get(key) is not None
    ]
    return ", ".join(parts) or "no limit sample"


def read_state(project: Path, now_unix: int | None = None) -> BoardState:
    """The state of one project from its files; a missing file means an empty value, never an error."""
    state = project / STATE_DIR
    status_file = state / "agent_status.txt"
    status = status_file.read_text(encoding="utf-8", errors="replace").strip() if status_file.exists() else "no status"
    inbox = state / "inbox"
    waiting = sorted(path.stem for path in inbox.glob("*.run")) if inbox.exists() else []
    found = read_queue_rows(project / "Docs" / "Tasks")
    return BoardState(
        project=project.name,
        status=status,
        waiting=waiting,
        rows=[Row(*row) for row in found.rows],
        bad_rows=[fix.line for fix in found.bad],
        limit=limit_text(
            latest_limit(project / "Docs" / "Reports", int(time.time()) if now_unix is None else now_unix)
        ),
    )


def render_board(state: BoardState) -> str:
    """One self-contained HTML page (all values escaped); refreshes itself every 10 seconds."""
    esc = html.escape
    lines = "".join(
        f'<tr class="{esc(r.status)}"><td>{esc(r.num)}</td><td>{esc(r.file)}</td><td>{esc(r.status)}</td>'
        f"<td>{esc(r.verdict)}</td><td>{esc(r.note)}</td></tr>"
        for r in state.rows
    )
    bad = "".join(f"<li>{esc(line)}</li>" for line in state.bad_rows)
    waiting = ", ".join(esc(w) for w in state.waiting) or "nothing"
    return (
        '<!doctype html><html><head><meta charset="utf-8"><meta http-equiv="refresh" content="10">'
        f"<title>spec-forge: {esc(state.project)}</title>"
        "<style>body{font:14px sans-serif;margin:2em}td,th{padding:2px 10px;text-align:left}"
        "tr.running{background:#fff3c4}tr.failed{background:#fdd}tr.done{background:#e3f6e3}</style></head><body>"
        f"<h1>{esc(state.project)}</h1><p><b>Status:</b> {esc(state.status)}</p><p><b>Waiting:</b> {waiting}</p>"
        f"<p><b>Limit:</b> {esc(state.limit)}</p>"
        "<table><tr><th>Task</th><th>File</th><th>Status</th><th>Verdict</th><th>Note</th></tr>"
        f"{lines}</table>" + (f"<h3>Bad queue rows</h3><ul>{bad}</ul>" if bad else "") + "</body></html>"
    )


def make_handler(project: Path) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802 (http.server API)
            path = self.path.split("?")[0]
            if path in ("/", "/board"):
                body, kind = render_board(read_state(project)).encode(), "text/html; charset=utf-8"
            elif path == "/api/state":
                body, kind = json.dumps(asdict(read_state(project))).encode(), "application/json"
            else:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: object) -> None:  # noqa: A002
            return

    return Handler


def serve(project: Path, port: int, host: str = "127.0.0.1") -> ThreadingHTTPServer:
    """A server bound to host (loopback by default); the caller runs serve_forever()."""
    return ThreadingHTTPServer((host, port), make_handler(project))


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="spec_forge.dashboard")
    parser.add_argument("--project", required=True)
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args(argv)
    server = serve(Path(args.project).resolve(), args.port)
    print(f"dashboard: http://127.0.0.1:{server.server_address[1]}/board")
    server.serve_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main())
