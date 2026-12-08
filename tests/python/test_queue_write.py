"""The QUEUE.md row reader and the one row writer (DECISIONS 097): Read-QueueRows, Repair-QueueFile, Set-QueueRow,
Update-QueueText and Get-ShortHash of core/progress_lib.ps1."""

import hashlib
from datetime import datetime
from pathlib import Path

import pytest

from spec_forge.queue_write import (
    read_queue_rows,
    repair_queue_file,
    set_queue_row,
    short_hash,
    update_queue_text,
)

NOW = datetime(2026, 3, 5, 12, 0, 0)
HEAD = "| Task | File | Status | Verdict | Note |\n|---|---|---|---|---|\n"


def make_tasks(tmp_path: Path, queue: str, specs: tuple[str, ...] = ("041-a.md", "042-b.md", "043-c.md")) -> Path:
    tasks = tmp_path / "Docs" / "Tasks"
    tasks.mkdir(parents=True)
    for name in specs:
        (tasks / name).write_text("spec\n")
    (tasks / "QUEUE.md").write_bytes(queue.encode())
    (tmp_path / "Docs" / "Reports").mkdir()
    return tasks


def log_text(tmp_path: Path) -> str:
    log = tmp_path / "Docs" / "Reports" / "housekeeping.log"
    return log.read_text() if log.exists() else ""


def test_short_hash_is_the_first_eight_sha1_digits() -> None:
    assert short_hash(b"abc") == hashlib.sha1(b"abc").hexdigest()[:8] == "a9993e36"


def test_rows_are_read_and_bad_and_repairable_rows_are_told_apart(tmp_path: Path) -> None:
    queue = (
        HEAD
        + "| 041 | 041-a.md | done | GREEN | ok |\n"
        + "| 042 | 042-b.md | todo |  |  |\n"
        + "| 043 | 043-c.md | GREEN | Docs/Reports/043.md | fine |\n"  # old shape, repairable
        + "| 044 | 044-missing.md | todo |  |  |\n"  # no spec file: bad
        + "not a row\n"
    )
    tasks = make_tasks(tmp_path, queue)
    result = read_queue_rows(tasks)
    assert [(r.num, r.status, r.verdict) for r in result.rows] == [
        ("041", "done", "GREEN"),
        ("042", "todo", ""),
        ("043", "done", "GREEN"),
    ]
    assert [(f.num, f.line_no) for f in result.repaired] == [("043", 5)]
    assert result.repaired[0].line == "| 043 | 043-c.md | done | GREEN | Docs/Reports/043.md (fine) |"
    assert [(f.num, f.line_no) for f in result.bad] == [("044", 6)]
    assert read_queue_rows(tmp_path / "none").rows == []


def test_repairing_the_file_rewrites_only_the_still_matching_lines_and_logs(tmp_path: Path) -> None:
    queue = HEAD + "| 043 | 043-c.md | GREEN | Docs/Reports/043.md | fine |\n| 042 | 042-b.md | todo |  |  |\n"
    tasks = make_tasks(tmp_path, queue)
    log = tmp_path / "Docs/Reports/housekeeping.log"
    assert repair_queue_file(tasks, log, NOW) == ["043"]
    text = (tasks / "QUEUE.md").read_text()
    assert (
        "| 043 | 043-c.md | done | GREEN | Docs/Reports/043.md (fine) |" in text and "| 042 | 042-b.md | todo |" in text
    )
    assert "2026-03-05T12:00:00 repaired row 043" in log.read_text()
    assert repair_queue_file(tasks, log, NOW) == []


def test_set_row_replaces_an_existing_row_and_appends_a_new_one(tmp_path: Path) -> None:
    tasks = make_tasks(tmp_path, HEAD + "| 041 | 041-a.md | done | GREEN | ok |\n| 042 | 042-b.md | todo |  |  |\n")
    log = tmp_path / "Docs/Reports/housekeeping.log"
    row = set_queue_row(tasks, log, NOW, "042", "042-b.md", "todo", "", "rebuild: 041 was redone")
    assert row == "| 042 | 042-b.md | todo | | rebuild: 041 was redone |"
    assert set_queue_row(tasks, log, NOW, "043", "043-c.md", "hold") == "| 043 | 043-c.md | hold | | |"
    lines = (tasks / "QUEUE.md").read_text().splitlines()
    assert lines[2:] == [
        "| 041 | 041-a.md | done | GREEN | ok |",
        "| 042 | 042-b.md | todo | | rebuild: 041 was redone |",
        "| 043 | 043-c.md | hold | | |",
    ]
    assert log_text(tmp_path).count("QUEUE hash ") == 2


def test_an_invalid_row_is_not_written(tmp_path: Path) -> None:
    tasks = make_tasks(tmp_path, HEAD + "| 041 | 041-a.md | done | GREEN | ok |\n")
    before = (tasks / "QUEUE.md").read_bytes()
    with pytest.raises(ValueError, match="invalid row: | 099 | 099-x.md | todo"):
        set_queue_row(tasks, tmp_path / "Docs/Reports/housekeeping.log", NOW, "099", "099-x.md", "todo")
    assert (tasks / "QUEUE.md").read_bytes() == before


def test_a_bom_is_dropped_before_the_change(tmp_path: Path) -> None:
    tasks = make_tasks(tmp_path, "﻿" + HEAD)
    log = tmp_path / "Docs/Reports/housekeeping.log"
    update_queue_text(tasks / "QUEUE.md", log, lambda text: text + "x\n", NOW)
    assert (tasks / "QUEUE.md").read_bytes().startswith(b"| Task")


def test_an_outside_writer_between_read_and_write_is_kept_and_the_change_redone(tmp_path: Path) -> None:
    tasks = make_tasks(tmp_path, HEAD + "| 041 | 041-a.md | done | GREEN | ok |\n")
    queue = tasks / "QUEUE.md"
    log = tmp_path / "Docs/Reports/housekeeping.log"
    calls: list[int] = []

    def outside() -> None:
        calls.append(1)
        if len(calls) == 1:
            queue.write_bytes(queue.read_bytes() + b"| 099 | 099-x.md | todo |  |  |\n")

    update_queue_text(
        queue, log, lambda text: text.rstrip("\n") + "\n| 042 | 042-b.md | todo |  |  |\n", NOW, race_hook=outside
    )
    text = queue.read_text()
    assert "| 099 |" in text and "| 042 |" in text and text.count("| 042 |") == 1
    lines = log.read_text().splitlines()
    stamp = "2026-03-05T12:00:00"
    assert (
        lines[0] == f"{stamp} QUEUE changed by an outside writer between read and write (try 1): re-read, its rows kept"
    )
    assert lines[1].startswith("2026-03-05T12:00:00 QUEUE hash ") and " -> " in lines[1]


def test_a_queue_that_keeps_changing_or_stays_unreadable_raises(tmp_path: Path) -> None:
    tasks = make_tasks(tmp_path, HEAD)
    queue = tasks / "QUEUE.md"
    log = tmp_path / "Docs/Reports/housekeeping.log"
    counter = [0]

    def always_outside() -> None:
        counter[0] += 1
        queue.write_bytes(queue.read_bytes() + f"| 0{counter[0] % 90 + 10} |\n".encode())

    with pytest.raises(RuntimeError, match="kept changing for 20 tries"):
        update_queue_text(queue, log, lambda text: text + "x\n", NOW, race_hook=always_outside)
    assert log.read_text().count("outside writer") == 20
    blocked = tmp_path / "blocked"
    blocked.mkdir()
    with pytest.raises(RuntimeError, match="stayed open by another handle for 0 s"):
        update_queue_text(blocked, log, lambda text: text, NOW, wait_seconds=0)
