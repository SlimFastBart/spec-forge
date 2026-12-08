"""Watcher slice 6: the loop. Starts waiting jobs, consumes their run files, writes the status (DECISIONS 028)."""

from datetime import datetime
from pathlib import Path
from typing import Any

from spec_forge.loop import WatcherSettings, run_loop

NOW = datetime(2026, 12, 3, 22, 0, 0)
HOT: dict[str, Any] = {"five": 95.0, "five_resets": int(NOW.timestamp()) + 3600, "seven": 20.0, "seven_resets": None}


def settings(inbox: Path, status: Path) -> WatcherSettings:
    return WatcherSettings(
        inbox=inbox, lane="builder", status_file=status, queue_order=[], priority={}, max_five=90, max_week=95
    )


def make_job(inbox: Path, name: str) -> None:
    inbox.mkdir(parents=True, exist_ok=True)
    (inbox / f"{name}.run").write_text("", encoding="utf-8")


def test_a_waiting_job_is_started_consumed_and_reported(tmp_path: Path) -> None:
    inbox, status = tmp_path / "inbox", tmp_path / "status.txt"
    make_job(inbox, "012")
    started = run_loop(settings(inbox, status), lambda: None, lambda: NOW, lambda job: 0, lambda s: None, 1, 30)
    assert started == ["012"]
    assert not (inbox / "012.run").exists()
    assert list((inbox / "done").glob("012-*.consumed"))
    assert status.read_text(encoding="utf-8").endswith("DONE 012 unknown (exit 0)\n")


def test_a_pause_is_reported_and_nothing_starts(tmp_path: Path) -> None:
    inbox, status = tmp_path / "inbox", tmp_path / "status.txt"
    make_job(inbox, "012")
    (inbox / "PAUSE").write_text("", encoding="utf-8")
    started = run_loop(settings(inbox, status), lambda: None, lambda: NOW, lambda job: 0, lambda s: None, 1, 30)
    assert started == []
    assert (inbox / "012.run").exists()
    assert "paused" in status.read_text(encoding="utf-8")


def test_a_limit_keeps_the_job_waiting(tmp_path: Path) -> None:
    inbox, status = tmp_path / "inbox", tmp_path / "status.txt"
    make_job(inbox, "012")
    started = run_loop(settings(inbox, status), lambda: HOT, lambda: NOW, lambda job: 0, lambda s: None, 1, 30)
    assert started == []
    assert (inbox / "012.run").exists()
    assert "limit" in status.read_text(encoding="utf-8")


def test_two_jobs_run_in_order_over_two_ticks(tmp_path: Path) -> None:
    inbox, status = tmp_path / "inbox", tmp_path / "status.txt"
    make_job(inbox, "013")
    make_job(inbox, "012")
    started = run_loop(settings(inbox, status), lambda: None, lambda: NOW, lambda job: 0, lambda s: None, 2, 30)
    assert started == ["012", "013"]


def test_each_tick_sleeps_for_the_interval(tmp_path: Path) -> None:
    sleeps: list[float] = []
    run_loop(
        settings(tmp_path / "inbox", tmp_path / "status.txt"),
        lambda: None,
        lambda: NOW,
        lambda job: 0,
        sleeps.append,
        3,
        30,
    )
    assert sleeps == [30, 30, 30]


def test_an_outcome_of_hook_decides_the_outcome(tmp_path: Path) -> None:
    inbox, status = tmp_path / "inbox", tmp_path / "status.txt"
    make_job(inbox, "012")
    report = tmp_path / "012.md"
    report.write_text("Status: GREEN\n", encoding="utf-8")
    run_loop(
        settings(inbox, status),
        lambda: None,
        lambda: NOW,
        lambda job: 0,
        lambda s: None,
        1,
        30,
        report_path=lambda job: report,
        outcome_of=lambda job: "red",
    )
    assert status.read_text(encoding="utf-8").endswith("DONE 012 red (exit 0)\n")
