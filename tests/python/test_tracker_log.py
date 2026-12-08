"""Every changed tracker field is appended to Tracker.log next to Tracker.json (DECISIONS 046).

Port of Format-TrackerLogLine and Add-TrackerLog (core/progress_lib.ps1)."""

import json
from datetime import datetime
from pathlib import Path

from spec_forge.tracker import format_log_line, update_item

NOW = datetime(2026, 12, 3, 23, 30, 0)


def tracker(tmp_path: Path, **item: object) -> Path:
    path = tmp_path / "Tracker.json"
    base: dict[str, object] = {"id": "a10", "kind": "fix", "area": "ui", "title": "Fix", "status": "todo"}
    base.update(item)
    path.write_text(json.dumps({"version": 1, "items": [base]}), encoding="utf-8")
    return path


def test_a_log_line_is_tab_separated_with_seconds() -> None:
    assert format_log_line(NOW, "a10", "priority", "P2", "P0") == "2026-12-03T23:30:00\ta10\tpriority\tP2\tP0"


def test_tabs_and_newlines_become_spaces_and_long_values_are_cut() -> None:
    line = format_log_line(NOW, "a10", "note", "x\ty\nz", "w" * 1500)
    fields = line.split("\t")
    assert fields[3] == "x y z"
    assert len(fields[4]) == 1000


def test_each_changed_field_gets_a_line(tmp_path: Path) -> None:
    path = tracker(tmp_path, priority="P2")
    update_item(path, "a10", {"priority": "P0", "title": "Fix"}, lock=tmp_path / "state.lock", now=NOW)
    lines = (tmp_path / "Tracker.log").read_text(encoding="utf-8").splitlines()
    assert lines == ["2026-12-03T23:30:00\ta10\tpriority\tP2\tP0"]


def test_an_update_that_changes_nothing_writes_no_log(tmp_path: Path) -> None:
    path = tracker(tmp_path)
    update_item(path, "a10", {"priority": "P2"}, lock=tmp_path / "state.lock", now=NOW)
    assert not (tmp_path / "Tracker.log").exists()


def test_leaving_do_now_is_logged_as_a_queue_change(tmp_path: Path) -> None:
    path = tracker(tmp_path, status="done", queue="now", flow="done")
    update_item(path, "a10", {"title": "Renamed"}, lock=tmp_path / "state.lock", now=NOW)
    text = (tmp_path / "Tracker.log").read_text(encoding="utf-8")
    assert "2026-12-03T23:30:00\ta10\tqueue\tnow\tbacklog" in text
