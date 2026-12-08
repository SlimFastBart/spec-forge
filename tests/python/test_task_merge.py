"""Resolve a task merge with the owner's choices (DECISIONS 094): Resolve-TaskMerge of core/merge_lib.ps1.
Real temporary repositories; the conflicts are made by real git merges."""

import subprocess
from collections.abc import Mapping
from datetime import datetime
from pathlib import Path

import pytest

from spec_forge.merge_conflicts import Resolution, merge_card, read_merge_conflict, save_merge_conflict
from spec_forge.merge_rules import DataRels, default_path_kinds, merge_data_paths
from spec_forge.task_merge import MergeOutcome, resolve_task_merge

RELS = DataRels()
NOW = datetime(2026, 3, 5, 12, 0, 0)
QUEUE = "Docs/Tasks/QUEUE.md"
CHOICES = {"src/a.cs": "task", "src/gone.cs": "keep"}


@pytest.fixture(autouse=True)
def identity(monkeypatch: pytest.MonkeyPatch) -> None:
    for key, value in (("NAME", "t"), ("EMAIL", "t@t")):
        monkeypatch.setenv(f"GIT_AUTHOR_{key}", value)
        monkeypatch.setenv(f"GIT_COMMITTER_{key}", value)


def git(root: Path, *args: str, check: bool = True) -> str:
    done = subprocess.run(["git", *args], cwd=root, check=check, capture_output=True, text=True)
    return done.stdout.strip()


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode())


def commit(root: Path, message: str) -> None:
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", message)


def make_repo(root: Path) -> Path:
    """auto/one has diverged from task/042-x in every kind of path; the repo is on auto/one with the card saved."""
    root.mkdir(parents=True, exist_ok=True)
    git(root, "init", "-q", "-b", "auto/one")
    files = {
        QUEUE: "| 041 | a | done |  |  |\n| 042 | b | todo |  |  |\n",
        "Docs/Reports/042.md": "Verdict: RED\n",
        "src/a.cs": "line1\nline2\nline3\n",
        "src/gone.cs": "to be deleted\n",
    }
    for rel, text in files.items():
        write(root / rel, text)
    commit(root, "base")
    git(root, "checkout", "-q", "-b", "task/042-x")
    write(root / QUEUE, "| 041 | a | done |  |  |\n| 042 | b | done | GREEN | merged |\n")
    write(root / "Docs/Reports/042.md", "Verdict: GREEN\n")
    write(root / "src/a.cs", "line1\nTASK\nline3\n")
    (root / "src/gone.cs").unlink()
    commit(root, "job")
    git(root, "checkout", "-q", "auto/one")
    write(root / QUEUE, "| 041 | a | done |  |  |\n| 042 | b | todo |  |  |\n| 044 | c | todo |  |  |\n")
    write(root / "Docs/Reports/042.md", "Verdict: NEEDS-EYES\n")
    write(root / "src/a.cs", "line1\nBATCH\nline3\n")
    write(root / "src/gone.cs", "batch edited it\n")
    commit(root, "batch")
    return root


def open_card(root: Path, skip: tuple[str, ...] = ()) -> None:
    """Make the card of the stopped merge (as the Mark completed click does), then undo the stopped merge."""
    from spec_forge.merge_conflicts import resolve_merge_conflicts

    git(root, "-c", "merge.conflictStyle=diff3", "merge", "--no-ff", "--no-commit", "task/042-x", check=False)
    patterns = merge_data_paths(Path("none.json"), RELS)
    res = resolve_merge_conflicts(root, "042", ["042"], patterns, None, default_path_kinds(RELS)["union"])
    left = [p for p in res.left if p not in skip]
    card = merge_card(root, "042", "task/042-x", "auto/one", ["042"], Resolution(left, res.done), NOW)
    git(root, "merge", "--abort")
    save_merge_conflict(root / RELS.reports, "042", card)


def resolve(
    root: Path,
    choices: Mapping[str, str] | None = None,
    running: str = "",
    procs: list[str] | None = None,
    status: str = "",
    temp_dir: Path | None = None,
) -> MergeOutcome:
    return resolve_task_merge(
        root,
        "042",
        CHOICES if choices is None else choices,
        RELS,
        root / "Docs" / "settings.json",
        running=running,
        now=NOW,
        procs=procs or [],
        status=status,
        temp_dir=temp_dir,
    )


def test_no_open_card_is_refused(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r")
    assert resolve(repo) == MergeOutcome(False, 409, "no open merge conflict for 042; press Mark completed")


def test_a_running_job_blocks(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r")
    open_card(repo)
    assert resolve(repo, running="job 043") == MergeOutcome(
        False, 409, "a job is running (job 043), try again after it"
    )


def test_a_finishing_post_job_step_blocks(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r")
    open_card(repo)
    procs = [f"powershell post_job.ps1 -Root {repo}"]
    out = resolve(repo, procs=procs, status="FINISHING 042: review (3 min)")
    assert not out.ok and out.code == 409
    assert (
        out.msg
        == "the last job's post-job step 'review' is still running (FINISHING); try again after it, nothing merged"
    )


def test_a_checkout_off_the_batch_branch_is_refused(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r")
    open_card(repo)
    git(repo, "checkout", "-q", "-b", "other")
    out = resolve(repo)
    assert not out.ok
    assert out.msg == "the checkout is on 'other', not on the batch branch (auto/...); nothing merged"


@pytest.mark.parametrize("choices", [{}, {"src/a.cs": "task"}, {"src/a.cs": "mine", "src/gone.cs": "keep"}])
def test_every_code_file_needs_a_valid_choice(tmp_path: Path, choices: dict[str, str]) -> None:
    repo = make_repo(tmp_path / "r")
    open_card(repo)
    head = git(repo, "rev-parse", "HEAD")
    out = resolve(repo, choices)
    assert not out.ok and out.code == 409
    assert out.msg.startswith("decide every code file first: src/")
    assert git(repo, "rev-parse", "HEAD") == head


def test_the_choices_are_merged_and_everything_is_cleaned_up(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r")
    open_card(repo)
    temp = tmp_path / "tmp"
    temp.mkdir()
    out = resolve(repo, temp_dir=temp)
    assert out.ok and out.code == 200
    assert out.msg.startswith("042 merged with your choices (")
    assert out.msg.endswith("042 COMPLETED 2026-03-05T12:00:00")
    assert (repo / "src/a.cs").read_text() == "line1\nTASK\nline3\n"
    assert (repo / "src/gone.cs").read_text() == "batch edited it\n"
    assert (repo / "Docs/Reports/042.md").read_text() == "Verdict: GREEN\n"
    queue = (repo / QUEUE).read_text()
    assert "| 042 | b | done | GREEN | merged |" in queue and "| 044 | c | todo |" in queue
    assert len(git(repo, "rev-list", "--parents", "-n", "1", "HEAD").split()) == 3  # a merge commit
    assert git(repo, "status", "--porcelain", "--untracked-files=no") == ""
    assert read_merge_conflict(repo / RELS.reports, "042") is None
    assert "042 COMPLETED" in (repo / "Docs/Reports/completed.txt").read_text()
    record = (repo / "Docs/Reports/merge-042.md").read_text()
    assert "src/a.cs: the task's version (by owner)" in record
    assert "src/gone.cs: the current (batch) version (by owner)" in record
    assert [line for line in git(repo, "worktree", "list").splitlines() if "merge-042" in line] == []
    assert list(temp.iterdir()) == []


def test_a_deleting_choice_removes_the_file(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r")
    open_card(repo)
    assert resolve(repo, {"src/a.cs": "keep", "src/gone.cs": "task"}).ok
    assert not (repo / "src/gone.cs").exists()
    assert (repo / "src/a.cs").read_text() == "line1\nBATCH\nline3\n"


def test_a_second_resolve_says_already_merged(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r")
    open_card(repo)
    assert resolve(repo).ok
    open_card_again = read_merge_conflict(repo / RELS.reports, "042")
    assert open_card_again is None
    save_merge_conflict(
        repo / RELS.reports,
        "042",
        {"num": "042", "branch": "task/042-x", "batch": "auto/one", "nums": ["042"], "at": "", "files": []},
    )
    assert resolve(repo) == MergeOutcome(False, 409, "042 is already merged")


def test_a_conflict_the_card_did_not_know_leaves_everything_unchanged(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r")
    open_card(repo, skip=("src/gone.cs",))
    head = git(repo, "rev-parse", "HEAD")
    out = resolve(repo, {"src/a.cs": "task"})
    assert out == MergeOutcome(
        False, 409, "new conflicts since the card was made: src/gone.cs; press Mark completed again. Nothing changed."
    )
    assert git(repo, "rev-parse", "HEAD") == head
    assert read_merge_conflict(repo / RELS.reports, "042") is not None
    assert not (repo / "Docs/Reports/merge-042.md").exists()


def test_own_uncommitted_changes_in_a_merged_file_block_without_loss(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r")
    open_card(repo)
    write(repo / "src/a.cs", "line1\nMY EDIT\nline3\n")
    head = git(repo, "rev-parse", "HEAD")
    out = resolve(repo)
    assert out == MergeOutcome(
        False,
        409,
        "your own uncommitted changes in src/a.cs would be overwritten; commit, stash or discard them first. "
        "Nothing changed.",
    )
    assert git(repo, "rev-parse", "HEAD") == head
    assert (repo / "src/a.cs").read_text() == "line1\nMY EDIT\nline3\n"
    assert read_merge_conflict(repo / RELS.reports, "042") is not None
