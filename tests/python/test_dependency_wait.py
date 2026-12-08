"""The watcher skips a job whose Depends on numbers are not finished, and takes the next ready one (DECISIONS 041)."""

from datetime import datetime
from pathlib import Path

from spec_forge.loop import WatcherSettings, run_loop
from spec_forge.tick import decide_tick

NOW = datetime(2026, 12, 3, 23, 30, 0)


def jobs_inbox(tmp_path: Path, *jobs: str) -> Path:
    inbox = tmp_path / "inbox"
    inbox.mkdir()
    for job in jobs:
        (inbox / f"{job}.run").write_text("", encoding="utf-8")
    return inbox


def test_a_blocked_job_is_skipped_for_the_next_ready_one(tmp_path: Path) -> None:
    inbox = jobs_inbox(tmp_path, "012", "013")
    blocked = {"012": ["011 (todo)"], "013": []}
    decision = decide_tick(inbox, "builder", [], {}, None, NOW, 90, 95, blocked=lambda job: blocked[job])
    assert decision.action == "run"
    assert decision.job == "013"


def test_when_every_job_is_blocked_the_tick_says_held(tmp_path: Path) -> None:
    inbox = jobs_inbox(tmp_path, "012")
    decision = decide_tick(inbox, "builder", [], {}, None, NOW, 90, 95, blocked=lambda job: ["011 (todo)"])
    assert decision.action == "held"
    assert decision.job is None
    assert "011 (todo)" in decision.reason


def test_without_a_check_the_first_job_runs_as_before(tmp_path: Path) -> None:
    inbox = jobs_inbox(tmp_path, "012")
    decision = decide_tick(inbox, "builder", [], {}, None, NOW, 90, 95)
    assert (decision.action, decision.job) == ("run", "012")


def test_the_loop_does_not_start_a_job_waiting_for_an_unfinished_dependency(tmp_path: Path) -> None:
    tasks = tmp_path / "Tasks"
    tasks.mkdir()
    (tasks / "QUEUE.md").write_text(
        "| Num | File | Status | Verdict | Note |\n"
        "|-----|------|--------|---------|------|\n"
        "| 011 | 011-base.md | todo |  |  |\n"
        "| 012 | 012-wait.md | todo |  |  |\n"
        "| 013 | 013-free.md | todo |  |  |\n",
        encoding="utf-8",
    )
    (tasks / "012-wait.md").write_text("Status: todo   Depends on: 011\n# 012\n", encoding="utf-8")
    (tasks / "013-free.md").write_text("Status: todo\n# 013\n", encoding="utf-8")
    inbox = jobs_inbox(tmp_path, "012", "013")
    started: list[str] = []
    settings = WatcherSettings(
        inbox=inbox,
        lane="builder",
        status_file=tmp_path / "status.txt",
        queue_order=[],
        priority={},
        max_five=90,
        max_week=95,
        tasks_dir=tasks,
        queue_file=tasks / "QUEUE.md",
        verdicts_file=tmp_path / "owner_verdicts.txt",
    )

    def fake_job(job: str) -> int:
        started.append(job)
        return 0

    run_loop(settings, lambda: None, lambda: NOW, fake_job, lambda s: None, 1, 30)
    assert started == ["013"]
    assert (tmp_path / "status.txt").read_text(encoding="utf-8").endswith("DONE 013 unknown (exit 0)\n")
