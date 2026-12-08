"""Dashboard slice 1 (DECISIONS 118): state from files, escaped HTML, a loopback server that only reads."""

import json
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from spec_forge.dashboard import read_state, render_board, serve

HEADER = "| Task | File | Status | Verdict | Note |\n|---|---|---|---|---|\n"


def project(tmp_path: Path) -> Path:
    tasks = tmp_path / "Docs" / "Tasks"
    tasks.mkdir(parents=True)
    (tasks / "001-a.md").write_text("x\n", encoding="utf-8")
    (tasks / "002-b.md").write_text("x\n", encoding="utf-8")
    rows = "| 001 | 001-a.md | done | GREEN | fine |\n| 002 | 002-b.md | failed | RED | <b>bad</b> |\n"
    (tasks / "QUEUE.md").write_text(HEADER + rows, encoding="utf-8")
    inbox = tmp_path / ".spec-forge" / "inbox"
    inbox.mkdir(parents=True)
    (inbox / "003.run").write_text("", encoding="utf-8")
    (tmp_path / ".spec-forge" / "agent_status.txt").write_text("RUNNING 002\n", encoding="utf-8")
    return tmp_path


def test_state_comes_from_the_files(tmp_path: Path) -> None:
    state = read_state(project(tmp_path))
    assert state.status == "RUNNING 002" and state.waiting == ["003"]
    assert [(r.num, r.status, r.verdict) for r in state.rows] == [("001", "done", "GREEN"), ("002", "failed", "RED")]


def test_an_empty_project_is_a_state_not_an_error(tmp_path: Path) -> None:
    state = read_state(tmp_path)
    assert state.status == "no status" and state.waiting == [] and state.rows == []


def test_the_page_escapes_what_it_shows(tmp_path: Path) -> None:
    page = render_board(read_state(project(tmp_path)))
    assert "&lt;b&gt;bad&lt;/b&gt;" in page and "<b>bad</b>" not in page
    assert "RUNNING 002" in page and 'class="failed"' in page


def test_the_server_serves_board_and_json_and_404(tmp_path: Path) -> None:
    server = serve(project(tmp_path), 0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base = f"http://127.0.0.1:{server.server_address[1]}"
        assert "RUNNING 002" in urllib.request.urlopen(base + "/board", timeout=5).read().decode()  # noqa: S310
        data = json.loads(urllib.request.urlopen(base + "/api/state", timeout=5).read())  # noqa: S310
        assert data["waiting"] == ["003"] and data["rows"][0]["verdict"] == "GREEN"
        with pytest.raises(urllib.error.HTTPError) as caught:
            urllib.request.urlopen(base + "/nope", timeout=5)  # noqa: S310
        assert caught.value.code == 404
    finally:
        server.shutdown()
        server.server_close()


def test_the_limit_line_comes_from_the_run_logs(tmp_path: Path) -> None:
    root = project(tmp_path)
    assert read_state(root).limit == "no limit sample"
    reports = root / "Docs" / "Reports"
    reports.mkdir(parents=True)
    event = {"type": "rate_limit_event", "five_hour": {"utilization": 0.4, "resetsAt": 4_000_000_000}}
    event["seven_day"] = {"utilization": 0.12, "resetsAt": 4_000_000_000}
    (reports / "run-001.log").write_text(json.dumps(event) + "\n", encoding="utf-8")
    state = read_state(root, now_unix=1_000)
    assert state.limit == "5h 40%, week 12%"
    assert "5h 40%, week 12%" in render_board(state)
