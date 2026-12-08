"""Task branches: each job works on task/<job>, and its changes are committed only there (DECISIONS 034).

The tests use a real temporary git repository.
"""

import subprocess
from pathlib import Path

import pytest

from spec_forge.branch import BranchError, commit_job_changes, start_task_branch, task_branch


def git(repo: Path, *args: str) -> str:
    result = subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, check=True)
    return result.stdout.strip()


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    path = tmp_path / "project"
    path.mkdir()
    git(path, "init", "-q", "-b", "main")
    git(path, "config", "user.name", "spec-forge test")
    git(path, "config", "user.email", "test@example.invalid")
    (path / "README.md").write_text("base\n", encoding="utf-8")
    git(path, "add", "README.md")
    git(path, "commit", "-q", "-m", "base")
    return path


def test_the_branch_name_is_task_and_the_job(tmp_path: Path) -> None:
    assert task_branch("012") == "task/012"


@pytest.mark.parametrize("job", ["", "a b", "../x", "a/b", "x:y"])
def test_a_job_name_that_is_not_a_plain_word_is_refused(job: str) -> None:
    with pytest.raises(BranchError):
        task_branch(job)


def test_start_creates_the_branch_from_base_and_switches_to_it(repo: Path) -> None:
    assert start_task_branch(repo, "012", base="main") == "task/012"
    assert git(repo, "branch", "--show-current") == "task/012"


def test_start_again_keeps_the_work_already_on_the_branch(repo: Path) -> None:
    start_task_branch(repo, "012", base="main")
    (repo / "feature.txt").write_text("work\n", encoding="utf-8")
    commit_job_changes(repo, "012", "Add the feature")
    git(repo, "switch", "main")
    start_task_branch(repo, "012", base="main")
    assert "Add the feature" in git(repo, "log", "--format=%s", "-1")


def test_commit_does_nothing_when_nothing_changed(repo: Path) -> None:
    start_task_branch(repo, "012", base="main")
    assert commit_job_changes(repo, "012", "Nothing to add") is False
    assert git(repo, "log", "--format=%s", "-1") == "base"


def test_commit_records_the_changes_on_the_task_branch(repo: Path) -> None:
    start_task_branch(repo, "012", base="main")
    (repo / "feature.txt").write_text("work\n", encoding="utf-8")
    assert commit_job_changes(repo, "012", "Add the feature") is True
    assert git(repo, "log", "--format=%s", "-1") == "Add the feature"
    assert git(repo, "branch", "--show-current") == "task/012"


def test_commit_refuses_when_the_checked_out_branch_is_not_the_job_branch(repo: Path) -> None:
    (repo / "feature.txt").write_text("work\n", encoding="utf-8")
    with pytest.raises(BranchError):
        commit_job_changes(repo, "012", "Add the feature")
    assert git(repo, "log", "--format=%s", "-1") == "base"


def test_excluded_paths_are_not_committed_and_do_not_count_as_changes(repo: Path) -> None:
    git(repo, "checkout", "-q", "-b", "task/9")
    (repo / "uv.lock").write_text("generated\n", encoding="utf-8")
    assert commit_job_changes(repo, "9", "Job 9", exclude=("uv.lock",)) is False
    (repo / "code.py").write_text("x = 1\n", encoding="utf-8")
    assert commit_job_changes(repo, "9", "Job 9", exclude=("uv.lock", "*.log")) is True
    assert git(repo, "show", "--name-only", "--format=", "HEAD") == "code.py"


def test_an_excluded_path_that_is_also_gitignored_does_not_break_the_commit(repo: Path) -> None:
    git(repo, "checkout", "-q", "-b", "task/10")
    (repo / ".gitignore").write_text("uv.lock\n", encoding="utf-8")
    (repo / "uv.lock").write_text("generated\n", encoding="utf-8")
    (repo / "code.py").write_text("x = 1\n", encoding="utf-8")
    assert commit_job_changes(repo, "10", "Job 10", exclude=("uv.lock",)) is True
    assert git(repo, "show", "--name-only", "--format=", "HEAD").split() == [".gitignore", "code.py"]


def test_build_junk_is_never_committed_even_without_a_gitignore(repo: Path) -> None:
    git(repo, "checkout", "-q", "-b", "task/11")
    (repo / "pkg" / "__pycache__").mkdir(parents=True)
    (repo / "pkg" / "__pycache__" / "mod.cpython-312.pyc").write_bytes(b"\x00")
    (repo / "stray.pyc").write_bytes(b"\x00")
    (repo / "Docs" / "Reports").mkdir(parents=True)
    (repo / "Docs" / "Reports" / "011-builder.log").write_text("log\n", encoding="utf-8")
    (repo / "Docs" / "Reports" / "011.md").write_text("report\n", encoding="utf-8")
    (repo / ".spec-forge").mkdir()
    (repo / ".spec-forge" / "agent_status.txt").write_text("idle\n", encoding="utf-8")
    (repo / "code.py").write_text("x = 1\n", encoding="utf-8")
    assert commit_job_changes(repo, "11", "Job 11") is True
    assert git(repo, "show", "--name-only", "--format=", "HEAD").split() == ["Docs/Reports/011.md", "code.py"]
