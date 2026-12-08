"""The loop puts each job on task/<job> and commits its changes there (DECISIONS 035).

Uses a real temporary git repository; the job is a fake that writes one file and a report.
"""

import subprocess
from datetime import datetime
from pathlib import Path

from spec_forge.loop import WatcherSettings, run_loop

NOW = datetime(2026, 12, 3, 23, 0, 0)


def git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, check=True).stdout.strip()


def make_repo(path: Path) -> Path:
    path.mkdir()
    git(path, "init", "-q", "-b", "main")
    git(path, "config", "user.name", "spec-forge test")
    git(path, "config", "user.email", "test@example.invalid")
    (path / "README.md").write_text("base\n", encoding="utf-8")
    git(path, "add", "README.md")
    git(path, "commit", "-q", "-m", "base")
    return path


def test_a_job_runs_on_its_branch_and_its_changes_are_committed_there(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "project")
    inbox = tmp_path / "inbox"
    inbox.mkdir()
    (inbox / "012.run").write_text("", encoding="utf-8")
    report = tmp_path / "012.md"
    report.write_text("Status: GREEN\n", encoding="utf-8")
    branches_seen: list[str] = []

    def fake_job(job: str) -> int:
        branches_seen.append(git(repo, "branch", "--show-current"))
        (repo / "feature.txt").write_text("work\n", encoding="utf-8")
        return 0

    settings = WatcherSettings(
        inbox=inbox,
        lane="builder",
        status_file=tmp_path / "status.txt",
        queue_order=[],
        priority={},
        max_five=90,
        max_week=95,
        repo=repo,
        base_branch="main",
    )
    run_loop(
        settings,
        lambda: None,
        lambda: NOW,
        fake_job,
        lambda s: None,
        1,
        30,
        report_path=lambda job: report,
    )
    assert branches_seen == ["task/012"]
    assert git(repo, "branch", "--show-current") == "task/012"
    assert git(repo, "log", "--format=%s", "-1") == "Job 012: green (exit 0)"
    assert git(repo, "show", "--name-only", "--format=", "HEAD") == "feature.txt"
    assert git(repo, "rev-parse", "main") != git(repo, "rev-parse", "HEAD")
