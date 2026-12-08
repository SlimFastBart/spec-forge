"""The watch command (DECISIONS 102): the Python watcher runs on one project with its own state folder."""

import json
import subprocess
import sys
import time
from pathlib import Path

import pytest

from spec_forge.watch_cli import main

JOB_SCRIPT = "import os, pathlib; pathlib.Path('ran-' + os.environ['SPEC_FORGE_JOB'] + '.txt').write_text('ok')"


def run_watch(project: Path, *extra: str) -> int:
    command = f'"{sys.executable}" -c "{JOB_SCRIPT}"'
    return main(["--project", str(project), "--ticks", "1", "--interval", "0", "--command", command, *extra])


def test_a_job_runs_in_its_own_inbox_and_status_file(tmp_path: Path) -> None:
    inbox = tmp_path / ".spec-forge" / "inbox"
    inbox.mkdir(parents=True)
    (inbox / "001.run").write_text("")
    assert run_watch(tmp_path) == 0
    assert (tmp_path / "ran-001.txt").read_text() == "ok"
    assert not (inbox / "001.run").exists() and len(list((inbox / "done").glob("001-*.consumed"))) == 1
    status = (tmp_path / ".spec-forge" / "agent_status.txt").read_text()
    assert "DONE 001" in status


def test_only_its_own_inbox_is_read(tmp_path: Path) -> None:
    other = tmp_path / "Docs" / "Tasks" / "inbox"
    other.mkdir(parents=True)
    (other / "002.run").write_text("")
    assert run_watch(tmp_path) == 0
    assert (other / "002.run").exists() and not (tmp_path / "ran-002.txt").exists()


def test_it_needs_a_command_and_an_existing_project(tmp_path: Path) -> None:
    assert main(["--project", str(tmp_path), "--ticks", "1", "--interval", "0"]) == 2
    assert run_watch(tmp_path / "missing") == 2


def test_a_second_runner_on_the_same_project_is_refused_and_starts_no_job(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import spec_forge.runner_lock as runner_lock

    inbox = tmp_path / ".spec-forge" / "inbox"
    inbox.mkdir(parents=True)
    (inbox / "001.run").write_text("")
    (tmp_path / ".spec-forge" / "runner.lock").write_text("424242\n", encoding="utf-8")
    monkeypatch.setattr(runner_lock, "pid_alive", lambda pid: True)
    assert run_watch(tmp_path) == 3
    assert (inbox / "001.run").exists() and not (tmp_path / "ran-001.txt").exists()


def test_the_runner_lock_is_removed_when_the_runner_ends(tmp_path: Path) -> None:
    (tmp_path / ".spec-forge" / "inbox").mkdir(parents=True)
    assert run_watch(tmp_path) == 0
    assert not (tmp_path / ".spec-forge" / "runner.lock").exists()


STUB = """
import json, pathlib, re, sys
args = sys.argv[1:]
prompt = args[args.index("-p") + 1]
root = pathlib.Path.cwd()
if "reviewer of task" in prompt:
    reply = "Review: PASS\\n- fine\\n"
elif "verifier of task" in prompt:
    reply = "<<<FILE Docs/Reports/verify-001.md>>>\\n- C1 (visible): Proof: visual\\n<<<END>>>\\n"
else:
    reply = "done"
    (root / "src").mkdir(exist_ok=True)
    (root / "src/dmg.py").write_text("def hit(x, armor=0):\\n    return x - armor\\n")
    (root / "Docs/Reports").mkdir(parents=True, exist_ok=True)
    (root / "Docs/Reports/001.md").write_text(
        "# Report 001\\nStatus: GREEN\\n\\n| 1 | damage is reduced by armor | done |\\n\\nStats: 1 turn\\n"
    )
print(json.dumps({"type": "result", "result": reply}))
"""
SETTINGS_JSON = {
    "review": {},
    "verifier": {"command": "run-it"},
    "fileMarkers": {"open": "<<<FILE {path}>>>", "end": "<<<END>>>"},
}


def git(root: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, check=True).stdout.strip()


def test_the_builder_mode_runs_builder_review_and_verifier_on_a_task_branch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for key, value in (("NAME", "t"), ("EMAIL", "t@t")):
        monkeypatch.setenv(f"GIT_AUTHOR_{key}", value)
        monkeypatch.setenv(f"GIT_COMMITTER_{key}", value)
    stub = tmp_path / "claude_stub.py"
    stub.write_text(STUB)
    settings = tmp_path / "settings.json"
    settings.write_text(json.dumps(SETTINGS_JSON))
    project = tmp_path / "proj"
    (project / "Docs/Tasks").mkdir(parents=True)
    (project / "Docs/Tasks/001-damage.md").write_text(
        "# Task 001\n\n## Scope\nsrc/dmg.py\n\n## Acceptance criteria\n1. damage is reduced by armor\n"
    )
    git(project, "init", "-q", "-b", "main")
    git(project, "add", "-A")
    git(project, "commit", "-q", "-m", "base")
    inbox = project / ".spec-forge" / "inbox"
    inbox.mkdir(parents=True)
    (inbox / "001.run").write_text("")
    code = main(
        [
            "--project", str(project), "--ticks", "1", "--interval", "0", "--git",
            "--builder-cmd", f'"{sys.executable}" "{stub}"', "--settings", str(settings),
        ]
    )  # fmt: skip
    assert code == 0
    assert (project / ".spec-forge" / "agent_status.txt").read_text().rstrip().endswith("DONE 001 green (exit 0)")
    assert (project / "Docs/Reports/review-001.md").read_text().startswith("Review: PASS")
    assert (project / "Docs/Reports/verify-001.md").is_file()
    report = (project / "Docs/Reports/001.md").read_text()
    assert "Verdict: GREEN" in report and "## Review" in report and "## Verifier" in report
    assert "task/001" in git(project, "branch", "--list")
    assert ".spec-forge" not in git(project, "ls-files")


def test_a_profile_supplies_the_builder_settings_branches_and_verify(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for key, value in (("NAME", "t"), ("EMAIL", "t@t")):
        monkeypatch.setenv(f"GIT_AUTHOR_{key}", value)
        monkeypatch.setenv(f"GIT_COMMITTER_{key}", value)
    stub = tmp_path / "claude_stub.py"
    stub.write_text(STUB)
    project = tmp_path / "proj"
    (project / "Docs/Tasks").mkdir(parents=True)
    (project / "Docs/Tasks/001-damage.md").write_text(
        "# Task 001\n\n## Scope\nsrc/dmg.py\n\n## Acceptance criteria\n1. damage is reduced by armor\n"
    )
    (project / "session.json").write_text(json.dumps(SETTINGS_JSON))
    (project / "spec-forge.json").write_text(
        json.dumps(
            {
                "builder": f'"{sys.executable}" "{stub}"',
                "settings": "session.json",
                "git": True,
                "verify": f'"{sys.executable}" -c "print(1)"',
            }
        )
    )
    git(project, "init", "-q", "-b", "main")
    git(project, "add", "-A")
    git(project, "commit", "-q", "-m", "base")
    inbox = project / ".spec-forge" / "inbox"
    inbox.mkdir(parents=True)
    (inbox / "001.run").write_text("")
    assert main(["--project", str(project), "--ticks", "1", "--interval", "0"]) == 0
    assert (project / ".spec-forge" / "agent_status.txt").read_text().rstrip().endswith("DONE 001 green (exit 0)")
    assert "task/001" in git(project, "branch", "--list")


def test_a_broken_profile_stops_the_command(tmp_path: Path) -> None:
    (tmp_path / "spec-forge.json").write_text("{nope")
    assert main(["--project", str(tmp_path), "--ticks", "1", "--interval", "0", "--command", "x"]) == 2


def test_a_hot_limit_sample_in_the_run_logs_keeps_the_job_waiting(tmp_path: Path) -> None:
    inbox = tmp_path / ".spec-forge" / "inbox"
    inbox.mkdir(parents=True)
    (inbox / "001.run").write_text("")
    reports = tmp_path / "Docs" / "Reports"
    reports.mkdir(parents=True)
    soon = int(time.time()) + 3600
    hot = {"type": "rate_limit_event", "rate_limit_info": {"five_hour": {"utilization": 0.95, "resetsAt": soon}}}
    (reports / "run-000.log").write_text(json.dumps(hot, separators=(",", ":")) + "\n")
    assert run_watch(tmp_path) == 0
    assert (inbox / "001.run").exists() and not (tmp_path / "ran-001.txt").exists()
    assert "limit 5h 95%" in (tmp_path / ".spec-forge" / "agent_status.txt").read_text()
