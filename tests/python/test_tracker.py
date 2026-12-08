"""Tracker.json: read, validated update, finished items leave Do now, redo reopens (DECISIONS 045).

Port of Read-Tracker, Test-TrackerFields (subset), Get-DoneStamp and Update-TrackerItem (core/progress_lib.ps1).
The Tracker.log lines are not written yet.
"""

import json
import time
from datetime import datetime
from pathlib import Path

import pytest

from spec_forge.locks import Owner, acquire
from spec_forge.tracker import TrackerError, read_tracker, update_item

NOW = datetime(2026, 12, 3, 23, 30, 0)


def tracker_file(tmp_path: Path, items: list[dict[str, object]]) -> Path:
    path = tmp_path / "Tracker.json"
    path.write_text(json.dumps({"version": 1, "keep": "me", "items": items}), encoding="utf-8")
    return path


def item(**fields: object) -> dict[str, object]:
    base: dict[str, object] = {"id": "a10", "kind": "fix", "area": "ui", "title": "Fix it", "status": "todo"}
    base.update(fields)
    return base


def upd(
    path: Path, tmp_path: Path, id_: str, fields: dict[str, object], lock_timeout: float = 15.0
) -> dict[str, object]:
    return update_item(path, id_, fields, lock=tmp_path / "state.lock", now=NOW, lock_timeout=lock_timeout)


def test_a_missing_tracker_reads_as_empty(tmp_path: Path) -> None:
    assert read_tracker(tmp_path / "Tracker.json") == {"version": 1, "items": []}


def test_an_update_changes_only_the_given_fields_and_keeps_other_keys(tmp_path: Path) -> None:
    path = tracker_file(tmp_path, [item(priority="P2")])
    result = upd(path, tmp_path, "a10", {"priority": "P0"})
    assert result["priority"] == "P0" and result["title"] == "Fix it"
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert saved["keep"] == "me" and saved["items"][0]["priority"] == "P0"


def test_flow_done_marks_the_item_done_with_a_stamp(tmp_path: Path) -> None:
    path = tracker_file(tmp_path, [item(flow="running")])
    result = upd(path, tmp_path, "a10", {"flow": "done"})
    assert result["status"] == "done"
    assert result["doneAt"] == "2026-12-03T23:30:00"


def test_a_redo_of_a_done_item_reopens_it(tmp_path: Path) -> None:
    path = tracker_file(tmp_path, [item(status="done", flow="review", doneAt="2026-12-01T10:00:00")])
    result = upd(path, tmp_path, "a10", {"flow": "ready"})
    assert result["status"] == "todo"
    assert "doneAt" not in result or result["doneAt"] == ""


def test_a_finished_item_leaves_do_now(tmp_path: Path) -> None:
    path = tracker_file(tmp_path, [item(status="done", queue="now", flow="done")])
    result = upd(path, tmp_path, "a10", {"title": "Renamed"})
    assert result["queue"] == "backlog"


@pytest.mark.parametrize(
    ("fields", "message"),
    [
        ({"priority": "P9"}, "bad priority"),
        ({"kind": "chore"}, "bad kind"),
        ({"flow": "stuck"}, "bad flow"),
        ({"area": "  "}, "area required"),
        ({"title": "x" * 201}, "title too long"),
        ({"tested": "yes"}, "bad tested"),
        ({"order": -1}, "bad order"),
        ({"link": "bad link!"}, "bad link"),
        ({"images": "a1.png"}, "bad images"),
    ],
)
def test_bad_fields_are_refused(tmp_path: Path, fields: dict[str, object], message: str) -> None:
    path = tracker_file(tmp_path, [item()])
    before = path.read_text(encoding="utf-8")
    with pytest.raises(TrackerError, match=message):
        upd(path, tmp_path, "a10", fields)
    assert path.read_text(encoding="utf-8") == before


def test_an_unknown_item_and_a_bad_id_are_refused(tmp_path: Path) -> None:
    path = tracker_file(tmp_path, [item()])
    with pytest.raises(TrackerError, match="not found"):
        upd(path, tmp_path, "b11", {"priority": "P0"})
    with pytest.raises(TrackerError, match="bad id"):
        upd(path, tmp_path, "A10", {"priority": "P0"})


def test_a_busy_lock_stops_the_update(tmp_path: Path) -> None:
    path = tracker_file(tmp_path, [item()])
    now = time.time()
    owner = Owner(project="other", pid=1, started=now)
    assert acquire(tmp_path / "state.lock", owner, stale_after=120.0, now=now)
    with pytest.raises(TrackerError, match="busy"):
        upd(path, tmp_path, "a10", {"priority": "P0"}, lock_timeout=0)
