"""Post-job slice: the outcome of a job from its report, and the loop writing it (DECISIONS 033)."""

from datetime import datetime
from pathlib import Path

from spec_forge.loop import WatcherSettings, run_loop
from spec_forge.post_job import job_outcome

NOW = datetime(2026, 12, 3, 22, 0, 0)


def report(folder: Path, text: str) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "012.md"
    path.write_text(text, encoding="utf-8")
    return path


def test_a_green_report_is_green(tmp_path: Path) -> None:
    assert job_outcome(report(tmp_path, "# 012\nStatus: GREEN\n")) == "green"


def test_needs_eyes_and_red_are_read_from_the_status_line(tmp_path: Path) -> None:
    assert job_outcome(report(tmp_path, "Status: NEEDS-EYES\n")) == "needs-eyes"
    assert job_outcome(report(tmp_path, "**Status:** RED\n")) == "red"


def test_a_report_without_a_status_line_is_unknown(tmp_path: Path) -> None:
    assert job_outcome(report(tmp_path, "GREEN is mentioned here, but not as a status\n")) == "unknown"


def test_a_missing_report_is_missing(tmp_path: Path) -> None:
    assert job_outcome(tmp_path / "012.md") == "missing"


def test_the_loop_writes_the_outcome_after_the_job(tmp_path: Path) -> None:
    inbox, status = tmp_path / "inbox", tmp_path / "status.txt"
    inbox.mkdir()
    (inbox / "012.run").write_text("", encoding="utf-8")
    reports = tmp_path / "reports"
    report(reports, "Status: RED\n")
    settings = WatcherSettings(
        inbox=inbox, lane="builder", status_file=status, queue_order=[], priority={}, max_five=90, max_week=95
    )
    run_loop(
        settings,
        lambda: None,
        lambda: NOW,
        lambda job: 0,
        lambda s: None,
        1,
        30,
        report_path=lambda job: reports / f"{job}.md",
    )
    assert status.read_text(encoding="utf-8").endswith("DONE 012 red (exit 0)\n")
