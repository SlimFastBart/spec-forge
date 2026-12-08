"""Mark completed: merge a finished task into the batch branch (DECISIONS 096): Complete-TaskMerge,
Complete-TaskMergeInWorktree and Clear-MarkMergeWorktrees of core/merge_lib.ps1. Real temporary repositories."""

import json
import subprocess
from datetime import datetime
from pathlib import Path

import pytest

from spec_forge.branch_write import CompleteResult
from spec_forge.merge_conflicts import read_merge_conflict
from spec_forge.merge_rules import DataRels
from spec_forge.task_merge import (
    clear_mark_merge_worktrees,
    complete_task_merge,
    invoke_land_trial,
    mark_worktree_path,
)

NOW = datetime(2026, 3, 5, 12, 0, 0)
RELS = DataRels()
QUEUE = "Docs/Tasks/QUEUE.md"
SPEC = "# Title\nStatus: todo   Depends on: {deps}   Model: opus{extra}\nBody\n"
LINE = "042 COMPLETED 2026-03-05T12:00:00"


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


def spec(deps: str = "", extra: str = "") -> str:
    return SPEC.format(deps=deps, extra=extra)


def make_repo(root: Path, extra: str = "", deps: str = "") -> Path:
    """master -> auto/one (checked out) with the spec, QUEUE and src/a.cs of task 042."""
    root.mkdir(parents=True, exist_ok=True)
    git(root, "init", "-q", "-b", "master")
    commit_file(root, "src/a.cs", "line1\nline2\nline3\n", "base")
    git(root, "checkout", "-q", "-b", "auto/one")
    commit_file(root, "Docs/Tasks/042-x.md", spec(deps, extra), "spec")
    commit_file(root, QUEUE, "| 041 | a | done |  |  |\n| 042 | b | todo |  |  |\n", "queue")
    return root


def add_task(root: Path, name: str, files: dict[str, str], back_to: str = "auto/one") -> None:
    git(root, "checkout", "-q", "-b", name)
    for rel, text in files.items():
        commit_file(root, rel, text, f"work {rel}")
    git(root, "checkout", "-q", back_to)


def complete(
    repo: Path,
    running: str = "",
    procs: list[str] | None = None,
    status: str = "",
    expect: str = "",
    temp: Path | None = None,
) -> CompleteResult:
    return complete_task_merge(
        repo,
        "042",
        RELS,
        repo / "agent_settings.json",
        running=running,
        now=NOW,
        procs=procs or [],
        status=status,
        temp_dir=temp,
        expect=expect,
    )


def test_a_bad_number_raises(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r")
    with pytest.raises(ValueError, match="bad mark '42' 'COMPLETED'"):
        complete_task_merge(repo, "42", RELS, repo / "s.json", now=NOW)


def test_a_task_without_a_branch_or_already_merged_only_gets_the_mark(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r")
    first = complete(repo)
    assert (first.ok, first.code, first.msg, first.merged) == (True, 200, LINE, False)
    assert complete(repo).msg == ""  # the second click writes nothing
    assert (repo / "Docs/Reports/completed.txt").read_text() == LINE + "\n"


def test_a_fast_forward_merge_moves_the_batch_and_the_release_branch(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r")
    add_task(repo, "task/042-x", {"src/t.cs": "task\n"})
    out = complete(repo)
    assert out.ok and out.merged and out.code == 200
    assert out.msg.startswith(f"{LINE}; ")
    assert (repo / "src/t.cs").read_text() == "task\n"
    assert git(repo, "rev-parse", "master") == git(repo, "rev-parse", "auto/one")
    assert out.release != ""


def test_a_diverged_clean_merge_makes_a_merge_commit(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r")
    add_task(repo, "task/042-x", {"src/t.cs": "task\n"})
    commit_file(repo, "src/b.cs", "batch\n", "batch")
    out = complete(repo)
    assert out.ok and out.merged
    assert len(git(repo, "rev-list", "--parents", "-n", "1", "HEAD").split()) == 3
    assert (repo / "src/t.cs").exists() and (repo / "src/b.cs").exists()


def test_a_bookkeeping_conflict_is_resolved_by_rule_and_recorded(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r")
    add_task(repo, "task/042-x", {QUEUE: "| 041 | a | done |  |  |\n| 042 | b | done | GREEN | merged |\n"})
    commit_file(repo, QUEUE, "| 041 | a | done |  |  |\n| 042 | b | todo |  |  |\n| 044 | c | todo |  |  |\n", "batch")
    out = complete(repo)
    assert out.ok and out.merged
    queue = (repo / QUEUE).read_text()
    assert "| 042 | b | done | GREEN | merged |" in queue and "| 044 | c | todo |" in queue
    record = (repo / "Docs/Reports/merge-042.md").read_text()
    assert f"{QUEUE}: batch file plus the task's QUEUE rows (by the watcher (bookkeeping rule))" in record
    assert git(repo, "status", "--porcelain", "--untracked-files=no") == ""


def test_a_code_conflict_leaves_a_card_and_changes_nothing(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r")
    add_task(repo, "task/042-x", {"src/a.cs": "line1\nTASK\nline3\n"})
    commit_file(repo, "src/a.cs", "line1\nBATCH\nline3\n", "batch")
    head = git(repo, "rev-parse", "HEAD")
    out = complete(repo)
    assert not out.ok and out.code == 409 and not out.merged
    assert out.msg == (
        "merge of task/042-x into auto/one refused, nothing changed: conflicts in: src/a.cs (code file, you decide). "
        "Pick a version per code file on the report page."
    )
    assert out.files == ["src/a.cs"] and out.card is not None
    assert git(repo, "rev-parse", "HEAD") == head
    assert git(repo, "status", "--porcelain", "--untracked-files=no") == ""
    assert read_merge_conflict(repo / "Docs/Reports", "042") is not None
    assert (repo / "Docs/Reports/refusal-042.txt").read_text() == out.msg
    assert not (repo / "Docs/Reports/completed.txt").exists()


def test_own_uncommitted_changes_block_and_stay(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r")
    add_task(repo, "task/042-x", {"src/a.cs": "line1\nTASK\nline3\n"})
    (repo / "src/a.cs").write_text("line1\nMY EDIT\nline3\n")
    out = complete(repo)
    assert not out.ok and out.files == ["src/a.cs"]
    assert out.msg == (
        "merge of task/042-x into auto/one refused, nothing changed: your own uncommitted changes in src/a.cs "
        "would be overwritten; commit, stash or discard them first"
    )
    assert (repo / "src/a.cs").read_text() == "line1\nMY EDIT\nline3\n"


@pytest.mark.parametrize(
    ("running", "text"),
    [
        ("job 043", "a job is running (job 043), try again after it"),
        ("042", "its own job is running (042), try again after it; nothing merged"),
    ],
)
def test_a_running_job_blocks_an_unmerged_task(tmp_path: Path, running: str, text: str) -> None:
    repo = make_repo(tmp_path / "r")
    add_task(repo, "task/042-x", {"src/t.cs": "task\n"})
    out = complete(repo, running=running)
    assert (out.ok, out.code, out.msg) == (False, 409, text)
    assert not (repo / "src/t.cs").exists()


def test_a_finishing_post_job_step_blocks(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r")
    add_task(repo, "task/042-x", {"src/t.cs": "task\n"})
    out = complete(repo, procs=[f"pwsh post_job.ps1 {repo}"], status="FINISHING 042: verify (1 min)")
    assert (
        out.msg
        == "the last job's post-job step 'verify' is still running (FINISHING); try again after it, nothing merged"
    )


def test_an_unmerged_dependency_must_land_first(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r", deps="041")
    add_task(repo, "task/041-z", {"src/z.cs": "z\n"})
    add_task(repo, "task/042-x", {"src/t.cs": "task\n"})
    out = complete(repo)
    assert (out.ok, out.msg) == (False, "complete 041 first")
    assert not (repo / "src/t.cs").exists()


def test_a_checkout_off_the_batch_branch_is_refused(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r")
    add_task(repo, "task/042-x", {"src/t.cs": "task\n"}, back_to="auto/one")
    git(repo, "checkout", "-q", "-b", "other")
    out = complete(repo)
    assert (out.ok, out.msg) == (
        False,
        "the checkout is on 'other', not on the batch branch (auto/one); nothing merged",
    )


def test_a_trial_is_marked_and_never_merged(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r", extra="   Trial: yes")
    add_task(repo, "task/042-x", {"src/t.cs": "task\n"})
    out = complete(repo)
    assert out.ok and out.trial and not out.merged
    assert out.msg.endswith("042 is a trial: marked, nothing merged, branch renamed trial/042-x")
    assert not (repo / "src/t.cs").exists()
    # no branch any more: only the mark, which was written already
    assert complete(repo, running="job 043").msg == "042 is a trial: marked, nothing merged"


def test_a_trial_with_a_branch_is_refused_while_a_job_runs(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r", extra="   Trial: yes")
    add_task(repo, "task/042-x", {"src/t.cs": "task\n"})
    out = complete(repo, running="job 043")
    assert (out.ok, out.msg) == (False, "a job is running (job 043), try again after it")


def test_a_task_with_its_own_base_lands_there_without_touching_the_checkout(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r", extra="   Base: dev")
    git(repo, "branch", "dev", "master")
    add_task(repo, "task/042-x", {"src/t.cs": "task\n"})
    out = complete(repo)
    assert out.ok and out.merged and out.release == "merged"
    assert out.msg.startswith(f"{LINE}; 042 merged into dev") and out.msg.endswith("(its own base; nothing else moved)")
    assert git(repo, "show", "dev:src/t.cs") == "task"
    assert not (repo / "src/t.cs").exists() and git(repo, "rev-parse", "--abbrev-ref", "HEAD") == "auto/one"


def test_an_own_base_without_a_local_branch_is_refused_and_remembered(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r", extra="   Base: nope")
    add_task(repo, "task/042-x", {"src/t.cs": "task\n"})
    out = complete(repo)
    assert (out.ok, out.msg) == (False, "Base: no local branch 'nope'; nothing merged")
    assert (repo / "Docs/Reports/refusal-042.txt").read_text() == out.msg


# --- while a job runs on its own branch: the merge is made in a temp worktree


def running_repo(root: Path) -> Path:
    """The checkout is on the job's branch task/043-y; the batch branch auto/one is not checked out."""
    make_repo(root)
    (root / "agent_settings.json").write_text(json.dumps({"base_branch": "auto/one"}))
    add_task(root, "task/042-x", {"src/t.cs": "task\n"})
    git(root, "checkout", "-q", "-b", "task/043-y")
    commit_file(root, "src/job.cs", "job\n", "job")
    (root / QUEUE).write_text(
        "| 041 | a | done |  |  |\n| 042 | b | done | GREEN | merged |\n| 043 | c | running |  |  |\n"
    )
    return root


def test_during_a_job_the_batch_moves_by_ref_and_the_checkout_stays(tmp_path: Path) -> None:
    repo = running_repo(tmp_path / "r")
    temp = tmp_path / "tmp"
    out = complete(repo, running="043", temp=temp)
    assert out.ok and out.merged and out.worktree
    assert out.msg.startswith(f"{LINE}; 042 ") and out.msg.endswith(
        "; merged; the running job (043) keeps its old base"
    )
    assert git(repo, "rev-parse", "--abbrev-ref", "HEAD") == "task/043-y"
    assert not (repo / "src/t.cs").exists()
    assert git(repo, "show", "auto/one:src/t.cs") == "task"
    shared = git(repo, "show", "auto/one:" + QUEUE)
    assert "| 042 | b | done | GREEN | merged |" in shared and "043" not in shared
    assert LINE in git(repo, "show", "auto/one:Docs/Reports/completed.txt")
    assert not mark_worktree_path(repo, "042", temp).exists()
    assert git(repo, "worktree", "list").count("\n") == 0


def test_during_a_job_a_code_conflict_leaves_a_card_and_the_ref(tmp_path: Path) -> None:
    repo = running_repo(tmp_path / "r")
    git(repo, "checkout", "-q", "auto/one")
    commit_file(repo, "src/a.cs", "line1\nBATCH\nline3\n", "batch")
    git(repo, "checkout", "-q", "task/042-x")
    commit_file(repo, "src/a.cs", "line1\nTASK\nline3\n", "task a")
    git(repo, "checkout", "-q", "task/043-y")
    before = git(repo, "rev-parse", "auto/one")
    out = complete(repo, running="043", temp=tmp_path / "tmp")
    assert not out.ok and out.files == ["src/a.cs"] and out.card is not None
    assert out.msg.startswith("merge of task/042-x into auto/one refused, nothing changed: conflicts in: src/a.cs")
    assert git(repo, "rev-parse", "auto/one") == before
    assert read_merge_conflict(repo / "Docs/Reports", "042") is not None
    assert git(repo, "worktree", "list").count("\n") == 0


def test_during_a_job_a_batch_that_moved_is_not_overwritten(tmp_path: Path) -> None:
    repo = running_repo(tmp_path / "r")
    old = git(repo, "rev-parse", "auto/one")
    git(repo, "checkout", "-q", "auto/one")
    commit_file(repo, "src/other.cs", "x\n", "another merge landed")
    git(repo, "checkout", "-q", "task/043-y")
    moved = git(repo, "rev-parse", "auto/one")
    out = complete(repo, running="043", expect=old, temp=tmp_path / "tmp")
    assert not out.ok
    assert out.msg == (
        f"batch moved, try again: auto/one is no longer at {old[:7]} (another merge landed first); nothing merged"
    )
    assert git(repo, "rev-parse", "auto/one") == moved


def test_during_a_job_a_change_to_the_watcher_code_asks_for_a_restart(tmp_path: Path) -> None:
    repo = running_repo(tmp_path / "r")
    git(repo, "checkout", "-q", "task/042-x")
    commit_file(repo, "agent/core.ps1", "new code\n", "agent change")
    git(repo, "checkout", "-q", "task/043-y")
    out = complete(repo, running="043", temp=tmp_path / "tmp")
    assert out.ok and out.msg.endswith("; restart the watcher to load new code")
    assert "task 042 merged agent/ files" in (repo / "Docs/Reports/watcher_old_code.txt").read_text()


def test_during_a_job_an_unmerged_dependency_must_land_first(tmp_path: Path) -> None:
    repo = running_repo(tmp_path / "r")
    git(repo, "stash", "-q")
    add_task(repo, "task/041-z", {"src/z.cs": "z\n"}, back_to="task/043-y")
    git(repo, "stash", "pop", "-q")
    (repo / "Docs/Tasks/042-x.md").write_text(spec("041"))  # the checkout's spec names the dependency
    out = complete(repo, running="043", temp=tmp_path / "tmp")
    assert (out.ok, out.msg) == (False, "complete 041 first")


def test_leftover_mark_worktrees_are_cleared(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r")
    temp = tmp_path / "tmp"
    leftover = mark_worktree_path(repo, "042", temp)
    leftover.parent.mkdir(parents=True)
    git(repo, "worktree", "add", "-q", "--detach", str(leftover), "HEAD")
    stray = mark_worktree_path(repo, "043", temp)
    stray.mkdir()
    (stray / "x.txt").write_text("x")
    removed = clear_mark_merge_worktrees(repo, temp)
    assert sorted(Path(p).name for p in removed) == ["mark-042", "mark-043"]
    assert not leftover.exists() and not stray.exists()
    assert git(repo, "worktree", "list").count("\n") == 0


# --- Land this trial


def land(repo: Path, running: str = "") -> CompleteResult:
    return invoke_land_trial(repo, "042", RELS, repo / "agent_settings.json", running=running, now=NOW)


def test_landing_a_trial_merges_it_like_a_normal_task(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r", extra="   Trial: yes")
    add_task(repo, "task/042-x", {"src/t.cs": "task\n"})
    assert complete(repo).trial  # the trial is marked and its branch renamed trial/042-x
    (repo / "Docs/Reports/completed.txt").unlink()
    out = land(repo)
    assert out.ok and out.merged and out.msg.startswith("trial landed: ")
    assert (repo / "src/t.cs").read_text() == "task\n"
    assert git(repo, "branch", "--list", "trial/042-x") == ""
    assert "Trial" not in (repo / "Docs/Tasks/042-x.md").read_text()


def test_landing_needs_a_trial_and_no_running_job(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r")
    assert (land(repo).ok, land(repo).msg) == (False, "042 is not a trial")
    assert land(repo, running="043").msg == "a job is running (043), try again after it; nothing changed"
    with pytest.raises(ValueError, match="bad task"):
        invoke_land_trial(repo, "4", RELS, repo / "s.json", now=NOW)


def test_landing_refuses_when_a_task_branch_exists_already(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r", extra="   Trial: yes")
    git(repo, "branch", "trial/042-x")
    git(repo, "branch", "task/042-x")
    out = land(repo)
    assert (out.ok, out.msg) == (False, "042 has a task/ branch already; nothing changed")
