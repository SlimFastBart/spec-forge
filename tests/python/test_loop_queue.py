"""The loop writes the job's QUEUE row: running while it works, then done or failed with the verdict (DECISIONS 115)."""

import os
from datetime import datetime
from pathlib import Path
from typing import Any

from spec_forge.loop import WatcherSettings, run_loop

NOW = datetime(2026, 12, 4, 14, 0, 0)
HEADER = "| Task | File | Status | Verdict | Note |\n|---|---|---|---|---|\n"


def make(tmp_path: Path, row: str = "") -> tuple[WatcherSettings, Path]:
    tasks = tmp_path / "tasks"
    tasks.mkdir()
    (tasks / "012-thing.md").write_text("Status: todo\n", encoding="utf-8")
    (tasks / "QUEUE.md").write_text(HEADER + row, encoding="utf-8")
    inbox = tmp_path / "inbox"
    inbox.mkdir()
    (inbox / "012.run").write_text("", encoding="utf-8")
    settings = WatcherSettings(
        inbox=inbox,
        lane="builder",
        status_file=tmp_path / "status.txt",
        queue_order=[],
        priority={},
        max_five=90,
        max_week=90,
        tasks_dir=tasks,
        queue_log=tmp_path / "queue.log",
    )
    return settings, tasks / "QUEUE.md"


def go(settings: WatcherSettings, outcome: str, seen: list[str] | None = None, queue: Path | None = None) -> None:
    def job(_: str) -> int:
        if seen is not None and queue is not None:
            seen.append(queue.read_text(encoding="utf-8"))
        return 0

    run_loop(settings, lambda: None, lambda: NOW, job, lambda _: None, 1, 0, outcome_of=lambda _: outcome)


def test_the_row_says_running_during_the_job_and_done_green_after(tmp_path: Path) -> None:
    settings, queue = make(tmp_path)
    seen: list[str] = []
    go(settings, "green", seen, queue)
    assert "| 012 | 012-thing.md | running |" in seen[0]
    assert "| 012 | 012-thing.md | done | GREEN |" in queue.read_text(encoding="utf-8")


def test_red_is_failed_and_needs_eyes_is_done(tmp_path: Path) -> None:
    settings, queue = make(tmp_path)
    go(settings, "red")
    assert "| 012 | 012-thing.md | failed | RED |" in queue.read_text(encoding="utf-8")
    (tmp_path / "b").mkdir()
    settings, queue = make(tmp_path / "b")
    go(settings, "needs-eyes")
    assert "| 012 | 012-thing.md | done | NEEDS-EYES |" in queue.read_text(encoding="utf-8")


def test_missing_report_is_failed_without_a_verdict_and_the_old_row_is_replaced(tmp_path: Path) -> None:
    settings, queue = make(tmp_path, "| 012 | 012-thing.md | todo |  |  |\n")
    go(settings, "missing")
    text = queue.read_text(encoding="utf-8")
    assert text.count("| 012 |") == 1
    assert "| 012 | 012-thing.md | failed |" in text and "no report" in text


def test_a_job_without_a_spec_file_runs_and_leaves_the_queue_alone(tmp_path: Path) -> None:
    settings, queue = make(tmp_path)
    (settings.inbox / "012.run").rename(settings.inbox / "099.run")
    before = queue.read_text(encoding="utf-8")
    go(settings, "green")
    assert queue.read_text(encoding="utf-8") == before


def test_watch_cli_writes_the_row_when_the_project_has_a_queue(tmp_path: Path) -> None:
    import sys

    from spec_forge.watch_cli import main

    tasks = tmp_path / "Docs" / "Tasks"
    tasks.mkdir(parents=True)
    (tasks / "007-x.md").write_text("Status: todo\n", encoding="utf-8")
    (tasks / "QUEUE.md").write_text(HEADER, encoding="utf-8")
    inbox = tmp_path / ".spec-forge" / "inbox"
    inbox.mkdir(parents=True)
    (inbox / "007.run").write_text("", encoding="utf-8")
    code = main(
        ["--project", str(tmp_path), "--command", f"{sys.executable} -c pass", "--ticks", "1", "--interval", "0"]
    )
    assert code == 0
    assert "| 007 | 007-x.md | failed |" in (tasks / "QUEUE.md").read_text(encoding="utf-8")


def test_a_job_left_running_by_a_dead_agent_is_marked_failed_and_not_started_again(tmp_path: Path) -> None:
    settings, queue = make(tmp_path, "| 012 | 012-thing.md | running |  |  |\n")
    settings.status_file.write_text("2026-12-04T13:00:00 RUNNING 012\n", encoding="utf-8")
    age_run_file(settings, "012", "2026-12-04T12:59:00")
    started: list[str] = []

    def job(name: str) -> int:
        started.append(name)
        return 0

    run_loop(settings, lambda: None, lambda: NOW, job, lambda _: None, 1, 0, outcome_of=lambda _: "green")
    assert started == []
    assert "| 012 | 012-thing.md | failed | | interrupted: agent stopped while running |" in queue.read_text(
        encoding="utf-8"
    )
    assert not (settings.inbox / "012.run").exists()
    assert list((settings.inbox / "done").glob("012-*.interrupted"))


def age_run_file(settings: Any, job: str, stamp: str) -> None:
    """Make the run file older than a status line written at `stamp` (a request from before the crash)."""
    when = datetime.fromisoformat(stamp).timestamp()
    os.utime(settings.inbox / f"{job}.run", (when, when))


def test_a_run_file_queued_after_the_crash_is_started_not_discarded(tmp_path: Path) -> None:
    settings, queue = make(tmp_path, "| 012 | 012-thing.md | running |  |  |\n")
    settings.status_file.write_text("2026-12-04T13:00:00 RUNNING 012\n", encoding="utf-8")
    when = datetime.fromisoformat("2026-12-04T13:05:00").timestamp()
    os.utime(settings.inbox / "012.run", (when, when))
    started: list[str] = []

    def job(name: str) -> int:
        started.append(name)
        return 0

    run_loop(settings, lambda: None, lambda: NOW, job, lambda _: None, 1, 0, outcome_of=lambda _: "green")
    assert started == ["012"]
    assert not list((settings.inbox / "done").glob("012-*.interrupted"))


def test_a_finished_status_line_triggers_no_recovery(tmp_path: Path) -> None:
    settings, queue = make(tmp_path)
    settings.status_file.write_text("2026-12-04T13:00:00 DONE 012 green (exit 0)\n", encoding="utf-8")
    go(settings, "green")
    assert "| 012 | 012-thing.md | done | GREEN |" in queue.read_text(encoding="utf-8")
