"""Dispatch: analyze-<id> jobs go to the analyst, other jobs to the builder; an analysis makes no task branch
(DECISIONS 053)."""

import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from spec_forge.loop import WatcherSettings, run_loop
from spec_forge.start import make_dispatch, make_start_analysis

NOW = datetime(2026, 12, 4, 0, 30, 0)
READY = "---\nflow: ready\n---\n## Proposed spec\n```\n# t\n```\n"


def test_an_analyze_job_goes_to_the_analyst_and_a_number_to_the_builder() -> None:
    calls: list[tuple[str, str]] = []

    def builder(job: str) -> int:
        calls.append(("builder", job))
        return 0

    def analysis(item: str) -> int:
        calls.append(("analysis", item))
        return 0

    dispatch = make_dispatch(start_builder=builder, start_analysis=analysis)
    dispatch("analyze-a10")
    dispatch("012")
    dispatch("approve-a10")
    assert calls == [("analysis", "a10"), ("builder", "012"), ("builder", "approve-a10")]


def test_the_analysis_start_runs_the_model_and_updates_the_tracker(tmp_path: Path) -> None:
    tracker = tmp_path / "Tracker.json"
    tracker.write_text(
        json.dumps(
            {"version": 1, "items": [{"id": "a10", "kind": "fix", "area": "ui", "title": "Fix", "status": "todo"}]}
        ),
        encoding="utf-8",
    )
    draft = tmp_path / "Docs" / "Tasks" / "drafts" / "a10-analysis.md"
    writer = tmp_path / "fake_model.py"
    writer.write_text(
        f"import pathlib\npathlib.Path({str(draft)!r}).parent.mkdir(parents=True, exist_ok=True)\n"
        f"pathlib.Path({str(draft)!r}).write_text({READY!r}, encoding='utf-8')\n",
        encoding="utf-8",
    )
    start = make_start_analysis(
        tracker=tracker,
        lock=tmp_path / "state.lock",
        tasks_rel="Docs/Tasks",
        project_root=tmp_path,
        model="sonnet",
        builder_cmd=[sys.executable, str(writer)],
        log_dir=tmp_path / "logs",
        clock=lambda: NOW,
    )
    assert start("a10") == 0
    saved = json.loads(tracker.read_text(encoding="utf-8"))["items"][0]
    assert saved["flow"] == "ready"


def test_a_drafts_job_makes_no_task_branch_even_with_a_repo(tmp_path: Path) -> None:
    repo = tmp_path / "project"
    repo.mkdir()
    for args in (["init", "-q", "-b", "main"], ["config", "user.name", "t"], ["config", "user.email", "t@e.x"]):
        subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)
    (repo / "README.md").write_text("base\n", encoding="utf-8")
    subprocess.run(["git", "add", "README.md"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-q", "-m", "base"], cwd=repo, check=True, capture_output=True)
    inbox = tmp_path / "inbox"
    inbox.mkdir()
    (inbox / "analyze-a10.run").write_text("", encoding="utf-8")
    settings = WatcherSettings(
        inbox=inbox,
        lane="drafts",
        status_file=tmp_path / "status.txt",
        queue_order=[],
        priority={},
        max_five=90,
        max_week=95,
        repo=repo,
        base_branch="main",
    )
    started: list[str] = []

    def fake_start(job: str) -> int:
        started.append(job)
        return 0

    run_loop(settings, lambda: None, lambda: NOW, fake_start, lambda s: None, 1, 30)
    assert started == ["analyze-a10"]
    branch = subprocess.run(["git", "branch", "--show-current"], cwd=repo, capture_output=True, text=True, check=True)
    assert branch.stdout.strip() == "main"


def test_the_analysis_uses_the_answer_rounds_already_given(tmp_path: Path) -> None:
    tracker = tmp_path / "Tracker.json"
    tracker.write_text(
        json.dumps(
            {"version": 1, "items": [{"id": "a10", "kind": "fix", "area": "ui", "title": "Fix", "status": "analysing"}]}
        ),
        encoding="utf-8",
    )
    drafts = tmp_path / "Docs" / "Tasks" / "drafts"
    drafts.mkdir(parents=True)
    (drafts / "a10.answers.md").write_text("## Round 1\n1. A\n\n## Round 2\n1. B\n\n", encoding="utf-8")
    draft = drafts / "a10-analysis.md"
    writer = tmp_path / "fake_model.py"
    asks = "---\nflow: needs-answers\n---\n## Questions\n1. Which? (default: A)\n"
    writer.write_text(
        f"import pathlib\npathlib.Path({str(draft)!r}).write_text({asks!r}, encoding='utf-8')\n",
        encoding="utf-8",
    )
    start = make_start_analysis(
        tracker=tracker,
        lock=tmp_path / "state.lock",
        tasks_rel="Docs/Tasks",
        project_root=tmp_path,
        model="sonnet",
        builder_cmd=[sys.executable, str(writer)],
        log_dir=tmp_path / "logs",
        clock=lambda: NOW,
    )
    start("a10")
    saved = json.loads(tracker.read_text(encoding="utf-8"))["items"][0]
    assert saved["flow"] == "ready"
