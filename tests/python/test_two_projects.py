"""Phase 2 exit test (DECISIONS 123): two projects finish one task each through the coordinator, builder pipeline
with a stub claude, each on its own task branch, no lock left behind."""

import json
import sys
from pathlib import Path

import pytest
from test_watch_cli import SETTINGS_JSON, STUB, git

from spec_forge.coordinator_cli import main


def make_project(root: Path, name: str) -> Path:
    project = root / name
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
    return project


def test_two_projects_each_finish_one_task(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for key, value in (("NAME", "t"), ("EMAIL", "t@t")):
        monkeypatch.setenv(f"GIT_AUTHOR_{key}", value)
        monkeypatch.setenv(f"GIT_COMMITTER_{key}", value)
    stub = tmp_path / "claude_stub.py"
    stub.write_text(STUB)
    settings = tmp_path / "settings.json"
    settings.write_text(json.dumps(SETTINGS_JSON))
    projects = [make_project(tmp_path, "alpha"), make_project(tmp_path, "beta")]
    config = tmp_path / "projects.json"
    entry = {"builderCmd": f'"{sys.executable}" "{stub}"', "settings": str(settings), "git": True}
    config.write_text(json.dumps({"slots": 2, "projects": [{"path": str(p), **entry} for p in projects]}))
    code = main(["--config", str(config), "--ticks", "1", "--interval", "0", "--locks", str(tmp_path / "locks")])
    assert code == 0
    for project in projects:
        assert "DONE 001 green" in (project / ".spec-forge" / "agent_status.txt").read_text()
        assert "task/001" in git(project, "branch", "--list")
        assert (project / "Docs/Reports/review-001.md").read_text().startswith("Review: PASS")
    assert not list((tmp_path / "locks").glob("*.lock"))
