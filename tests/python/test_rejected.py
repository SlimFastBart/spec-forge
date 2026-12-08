"""Redo of an unmerged task and the planner files of a stacked branch (DECISIONS 098): Move-RejectedTask and
Add-StackedPlannerFiles of core/merge_lib.ps1. Real temporary repositories."""

import subprocess
from datetime import datetime
from pathlib import Path

import pytest

from spec_forge.merge_rules import DataRels
from spec_forge.rejected import add_stacked_planner_files, move_rejected_task

RELS = DataRels()
NOW = datetime(2026, 3, 5, 12, 0, 0)
QUEUE = "Docs/Tasks/QUEUE.md"
HEAD = "| Task | File | Status | Verdict | Note |\n|---|---|---|---|---|\n"


@pytest.fixture(autouse=True)
def identity(monkeypatch: pytest.MonkeyPatch) -> None:
    for key, value in (("NAME", "t"), ("EMAIL", "t@t")):
        monkeypatch.setenv(f"GIT_AUTHOR_{key}", value)
        monkeypatch.setenv(f"GIT_COMMITTER_{key}", value)


def git(root: Path, *args: str, check: bool = True) -> str:
    done = subprocess.run(["git", *args], cwd=root, check=check, capture_output=True, text=True)
    return done.stdout.strip()


def commit_file(root: Path, rel: str, text: str, message: str = "c") -> None:
    file = root / rel
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_bytes(text.encode())
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", message)


def make_repo(root: Path) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    git(root, "init", "-q", "-b", "auto/one")
    for num, name in (("042", "x"), ("043", "y"), ("044", "z")):
        commit_file(root, f"Docs/Tasks/{num}-{name}.md", f"Status: todo\n{num}\n", f"spec {num}")
    commit_file(
        root,
        QUEUE,
        HEAD + "| 042 | 042-x.md | done | GREEN | ok |\n| 043 | 043-y.md | done | GREEN | ok |\n"
        "| 044 | 044-z.md | done | GREEN | ok |\n",
        "queue",
    )
    return root


def stacked_branches(root: Path) -> None:
    """042 from the batch, 043 stacked on 042's tip, 044 independent."""
    git(root, "checkout", "-q", "-b", "task/042-x")
    commit_file(root, "src/x.cs", "x\n", "x")
    git(root, "checkout", "-q", "-b", "task/043-y")
    commit_file(root, "src/y.cs", "y\n", "y")
    git(root, "checkout", "-q", "auto/one")
    git(root, "checkout", "-q", "-b", "task/044-z")
    commit_file(root, "src/z.cs", "z\n", "z")
    git(root, "checkout", "-q", "auto/one")


def rows(root: Path) -> dict[str, str]:
    return {line.split("|")[1].strip(): line for line in (root / QUEUE).read_text().splitlines() if line[:3] == "| 0"}


def test_a_merged_or_missing_task_changes_nothing(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r")
    assert move_rejected_task(repo, "042", RELS, NOW) == ("", [])
    git(repo, "branch", "task/042-x")  # at the batch tip: already merged
    assert move_rejected_task(repo, "042", RELS, NOW) == ("", [])
    assert git(repo, "branch", "--list", "task/042-x") != ""


def test_an_unmerged_task_is_renamed_and_its_stacked_dependents_go_to_todo(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r")
    stacked_branches(repo)
    result = move_rejected_task(repo, "042", RELS, NOW)
    assert result == ("rejected/042-x", ["043"])
    assert git(repo, "branch", "--list", "task/042-x") == "" and git(repo, "branch", "--list", "rejected/042-x") != ""
    after = rows(repo)
    assert after["043"] == "| 043 | 043-y.md | todo | | rebuild: 042 was redone |"
    assert after["042"] == "| 042 | 042-x.md | done | GREEN | ok |" and after["044"].endswith("| ok |")


def test_a_second_rejection_gets_a_time_suffix(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r")
    git(repo, "branch", "rejected/042-x")
    git(repo, "checkout", "-q", "-b", "task/042-x")
    commit_file(repo, "src/x.cs", "x\n", "x")
    git(repo, "checkout", "-q", "auto/one")
    assert move_rejected_task(repo, "042", RELS, NOW)[0] == "rejected/042-x-20260305120000"


def test_the_spec_that_lives_only_on_the_branch_is_brought_back(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r")
    git(repo, "checkout", "-q", "-b", "task/045-w")
    commit_file(repo, "Docs/Tasks/045-w.md", "Status: todo\n", "spec 045")
    git(repo, "checkout", "-q", "auto/one")
    assert not (repo / "Docs/Tasks/045-w.md").exists()
    move_rejected_task(repo, "045", RELS, NOW, "Docs/Tasks/045-w.md")
    assert (repo / "Docs/Tasks/045-w.md").read_text() == "Status: todo\n"


def test_stacked_planner_files_are_taken_from_the_batch_in_one_commit(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r")
    git(repo, "branch", "dep")  # the stacked branch is made before the spec and the row of 050 exist
    commit_file(repo, "Docs/Tasks/050-new.md", "Status: todo\n", "spec 050 on the batch")
    commit_file(repo, QUEUE, (repo / QUEUE).read_text() + "| 050 | 050-new.md | todo | | |\n", "row 050")
    git(repo, "checkout", "-q", "dep")
    note = add_stacked_planner_files(repo, "050", "auto/one", RELS)
    assert note == f"stacked branch: planner files from auto/one: Docs/Tasks/050-new.md, {QUEUE}"
    assert git(repo, "log", "-1", "--format=%s") == "chore: planner files (050 spec and row, stacked)"
    assert "| 050 | 050-new.md | todo |" in (repo / QUEUE).read_text()
    assert git(repo, "status", "--porcelain") == ""
    assert add_stacked_planner_files(repo, "050", "auto/one", RELS) == ""  # nothing missing now


def test_nothing_is_committed_when_the_batch_has_nothing_for_the_task(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r")
    before = git(repo, "rev-parse", "HEAD")
    assert add_stacked_planner_files(repo, "099", "auto/one", RELS) == ""
    assert git(repo, "rev-parse", "HEAD") == before
