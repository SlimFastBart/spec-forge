"""Housekeeping, part 2: the git workflow of one housekeeping pass (DECISIONS 086).

Port of Invoke-Housekeeping and its inner functions (Switch-ToBatch, Get-Tree, CommitPlanner, LogFail and the repeat
file, the attention file) from core/housekeeping_lib.ps1. Every test runs on a real temporary git repository."""

import subprocess
from datetime import datetime
from pathlib import Path

import pytest

from spec_forge.housekeeping import (
    GitOut,
    HousekeepingConfig,
    HousekeepingDeps,
    HousekeepingResult,
    build_whitelist,
    invoke_housekeeping,
    make_git,
    tree_status,
)

NOW = datetime(2026, 3, 5, 12, 0, 0)
REPORTS = "Docs/Reports"


def git(root: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],
        cwd=root,
        check=True,
        capture_output=True,
        text=True,
    )
    return done.stdout.strip()


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode())


def commit_all(root: Path, message: str) -> None:
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", message)


def config() -> HousekeepingConfig:
    whitelist = build_whitelist(
        tasks_rel="Docs/Tasks",
        reports_rel=REPORTS,
        index_rel="Docs/Index",
        tracker_rel="Docs/Tasks/Tracker.json",
        knowledge_rel="Docs/Knowledge",
    )
    return HousekeepingConfig(
        reports_rel=REPORTS,
        tasks_rel="Docs/Tasks",
        docs_rel="Docs",
        tracker_base="Docs/Tasks/Tracker",
        whitelist=whitelist,
        permanent_tools=["verify.ps1"],
    )


class Calls:
    """Records the injected dependency calls."""

    def __init__(self, mode: str = "immediate") -> None:
        self.mode = mode
        self.notes: list[tuple[str, str]] = []
        self.restored: list[str] = []
        self.sleeps: list[float] = []

    def restore(self, root: Path, num: str) -> list[str]:
        self.restored.append(num)
        return []

    def deps(self) -> HousekeepingDeps:
        return HousekeepingDeps(
            base_branch=lambda root: "auto/b",
            is_batch_branch=lambda root, name: name.startswith("auto/"),
            merge_mode=lambda root, num: self.mode,
            set_queue_note=lambda root, num, note: self.notes.append((num, note)),
            restore_task_data_files=self.restore,
            sleep=self.sleeps.append,
            now=lambda: NOW,
        )


def run(root: Path, calls: Calls, dry: bool = False, branch_only: bool = False) -> HousekeepingResult:
    return invoke_housekeeping(root, config(), calls.deps(), dry=dry, branch_only=branch_only)


def log_text(root: Path) -> str:
    path = root / REPORTS / "housekeeping.log"
    return path.read_text(encoding="utf-8") if path.exists() else ""


def attention(root: Path) -> str:
    path = root / REPORTS / "needs_attention.txt"
    return path.read_text(encoding="utf-8") if path.exists() else ""


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    git(tmp_path, "init", "-q", "-b", "auto/b")
    write(tmp_path / ".gitignore", "Docs/Reports/*.log\nDocs/Reports/*.txt\n")
    write(tmp_path / "Docs/Tasks/QUEUE.md", "queue\n")
    write(tmp_path / "src/app.txt", "one\n")
    commit_all(tmp_path, "base")
    return tmp_path


def on_task_branch(root: Path, verdict: str = "GREEN") -> None:
    git(root, "checkout", "-q", "-b", "task/042-x")
    write(root / "src/work.txt", "work\n")
    write(root / REPORTS / "042.md", f"Verdict: {verdict}\n")
    commit_all(root, "work")


def test_not_a_repository_is_skipped(tmp_path: Path) -> None:
    result = run(tmp_path, Calls())
    assert result.skipped is True and "git error, skipped" in log_text(tmp_path)


def test_a_merge_in_progress_is_skipped(repo: Path) -> None:
    (repo / ".git/MERGE_HEAD").write_text("x\n", encoding="utf-8")
    assert run(repo, Calls()).skipped is True
    assert "git operation in progress, housekeeping skipped" in log_text(repo)


def test_a_green_task_branch_is_fast_forwarded_into_the_batch_branch(repo: Path) -> None:
    on_task_branch(repo)
    write(repo / "Docs/Tasks/QUEUE.md", "queue changed by the planner\n")
    calls = Calls()
    result = run(repo, calls)
    assert result.skipped is False
    assert git(repo, "rev-parse", "--abbrev-ref", "HEAD") == "auto/b"
    assert (repo / "src/work.txt").exists()
    assert "committed 1 data file(s) on task/042-x" in log_text(repo)
    assert "fast-forwarded auto/b to task/042-x" in log_text(repo)
    assert (repo / "Docs/Tasks/QUEUE.md").read_text(encoding="utf-8") == "queue changed by the planner\n"
    assert git(repo, "status", "--porcelain") == ""
    assert calls.restored == ["042"] and calls.notes == []


def test_a_red_task_branch_is_left_as_is_unless_it_runs_before_a_job(repo: Path) -> None:
    on_task_branch(repo, "RED")
    calls = Calls()
    result = run(repo, calls)
    assert result.skipped is True and git(repo, "rev-parse", "--abbrev-ref", "HEAD") == "task/042-x"
    assert "on task/042-x, not merged: verdict RED, left as is" in log_text(repo)
    result = run(repo, calls, branch_only=True)
    assert result.skipped is False and git(repo, "rev-parse", "--abbrev-ref", "HEAD") == "auto/b"
    assert not (repo / "src/work.txt").exists()  # not merged
    assert calls.notes == [("042", "not merged: verdict RED")]
    assert git(repo, "branch", "--list", "task/042-x") != ""


def test_an_unknown_verdict_counts_as_red(repo: Path) -> None:
    on_task_branch(repo, "MAYBE")
    assert run(repo, Calls()).skipped is True
    assert "verdict unknown, left as is" in log_text(repo)


def test_on_complete_mode_switches_without_merging(repo: Path) -> None:
    on_task_branch(repo)
    calls = Calls(mode="on-complete")
    result = run(repo, calls)
    assert result.skipped is False and git(repo, "rev-parse", "--abbrev-ref", "HEAD") == "auto/b"
    assert not (repo / "src/work.txt").exists()
    assert "on task/042-x, not merged: waits for Mark completed" in log_text(repo)
    assert calls.notes == []  # a GREEN task has no RED note


def test_a_task_branch_without_a_batch_ancestor_is_left(repo: Path) -> None:
    git(repo, "checkout", "-q", "--orphan", "task/042-x")
    git(repo, "rm", "-rfq", ".")
    write(repo / REPORTS / "042.md", "Verdict: GREEN\n")
    commit_all(repo, "orphan")
    assert run(repo, Calls()).skipped is True
    assert "no auto/* ancestor found: left as is" in log_text(repo)


def test_a_dry_run_changes_nothing_and_writes_no_log(repo: Path) -> None:
    on_task_branch(repo)
    write(repo / "Docs/Tasks/new.md", "n\n")
    before = git(repo, "status", "--porcelain")
    result = run(repo, Calls(), dry=True)
    assert result.skipped is False
    assert git(repo, "rev-parse", "--abbrev-ref", "HEAD") == "task/042-x"
    assert git(repo, "status", "--porcelain") == before and log_text(repo) == ""


def test_other_local_changes_are_stashed_for_the_switch_and_restored(repo: Path) -> None:
    git(repo, "checkout", "-q", "-b", "task/042-x")
    write(repo / "src/app.txt", "task version\n")
    write(repo / REPORTS / "042.md", "Verdict: GREEN\n")
    commit_all(repo, "work")
    write(repo / "src/app.txt", "task version\nlocal edit\n")  # blocks the switch: auto/b has "one"
    write(repo / "src/untracked.txt", "u\n")
    result = run(repo, Calls())
    log = log_text(repo)
    assert git(repo, "rev-parse", "--abbrev-ref", "HEAD") == "auto/b"
    assert "switch to auto/b failed" in log and "restored stash housekeeping-20260305-120000-task_042-x" in log
    assert result.skipped is False and git(repo, "stash", "list") == ""


def test_a_failing_switch_stays_on_the_task_branch_with_an_attention_line(repo: Path) -> None:
    on_task_branch(repo)
    deps = Calls().deps()
    real = make_git(repo)

    def failing(*args: str) -> GitOut:
        if args[:1] == ("switch",) or args[:2] == ("stash", "push"):
            return GitOut(1, ("fatal: no",))
        return real(*args)

    result = invoke_housekeeping(repo, config(), deps, git=failing)
    assert result.skipped is True and result.message == "Tree not clean: could not switch to auto/b"
    assert attention(repo).startswith("Tree not clean: cannot switch to auto/b")
    assert git(repo, "rev-parse", "--abbrev-ref", "HEAD") == "task/042-x"


def test_the_same_failure_is_logged_once_and_then_only_counted(repo: Path) -> None:
    on_task_branch(repo)
    real = make_git(repo)

    def failing(*args: str) -> GitOut:
        if args[:1] == ("switch",) or args[:2] == ("stash", "push"):
            return GitOut(1, ("fatal: no",))
        return real(*args)

    for _ in range(3):
        invoke_housekeeping(repo, config(), Calls().deps(), git=failing)
    assert log_text(repo).count("switch to auto/b failed: fatal: no") == 1
    assert (
        (repo / REPORTS / "housekeeping_repeat.txt")
        .read_text(encoding="utf-8")
        .startswith("2\tswitch to auto/b failed")
    )
    run(repo, Calls())  # healed: the repeat is flushed and the attention cleared
    assert "(repeated 2 times) switch to auto/b failed: fatal: no" in log_text(repo)
    assert (
        attention(repo).strip() == "" and (repo / REPORTS / "housekeeping_repeat.txt").read_text(encoding="utf-8") == ""
    )


def test_a_merge_attention_line_survives_the_clear(repo: Path) -> None:
    on_task_branch(repo)
    write(repo / REPORTS / "needs_attention.txt", "task 007 not merged to auto: waiting\n")
    run(repo, Calls())
    assert attention(repo) == "task 007 not merged to auto: waiting\n"


def test_a_diverged_batch_branch_gets_a_merge_commit(repo: Path) -> None:
    on_task_branch(repo)
    git(repo, "checkout", "-q", "auto/b")
    write(repo / "src/other.txt", "o\n")
    commit_all(repo, "batch moved on")
    git(repo, "checkout", "-q", "task/042-x")
    run(repo, Calls())
    assert "ff-only merge of task/042-x into auto/b failed" in log_text(repo)
    assert "merged task/042-x into auto/b with a merge commit" in log_text(repo)
    assert (repo / "src/work.txt").exists() and (repo / "src/other.txt").exists()


def test_a_conflicting_merge_is_aborted(repo: Path) -> None:
    git(repo, "checkout", "-q", "-b", "task/042-x")
    write(repo / "src/app.txt", "task\n")
    write(repo / REPORTS / "042.md", "Verdict: GREEN\n")
    commit_all(repo, "work")
    git(repo, "checkout", "-q", "auto/b")
    write(repo / "src/app.txt", "batch\n")
    commit_all(repo, "batch")
    git(repo, "checkout", "-q", "task/042-x")
    result = run(repo, Calls())
    assert "conflicted in [src/app.txt], aborted" in log_text(repo)
    assert "merge of task/042-x into auto/b conflicts in src/app.txt" in attention(repo)
    assert result.skipped is False and git(repo, "status", "--porcelain") == ""


def test_a_branch_that_is_not_a_batch_branch_is_skipped(repo: Path) -> None:
    git(repo, "checkout", "-q", "-b", "feature/x")
    assert run(repo, Calls()).skipped is True
    assert "on 'feature/x' (not auto/*), housekeeping skipped" in log_text(repo)


def test_branch_only_returns_before_any_commit(repo: Path) -> None:
    write(repo / "Docs/Tasks/new.md", "n\n")
    head = git(repo, "rev-parse", "HEAD")
    result = run(repo, Calls(), branch_only=True)
    assert result.skipped is False and git(repo, "rev-parse", "HEAD") == head


def test_planner_files_are_committed_and_other_dirty_files_are_counted(repo: Path) -> None:
    write(repo / "Docs/Tasks/new.md", "n\n")
    write(repo / "src/a.txt", "a\n")
    write(repo / "src/b.txt", "b\n")
    write(repo / "Tests/c.txt", "c\n")
    write(repo / "bin/out.dll", "junk\n")
    result = run(repo, Calls())
    assert "committed 1 planner file(s)" in log_text(repo)
    assert result.dirty == 3
    assert result.message == "dirty (not whitelisted): 3 files (top: src 2, Tests 1)"
    assert git(repo, "show", "--name-only", "--format=%s", "HEAD").splitlines() == [
        "chore: planner files (watcher)",
        "",
        "Docs/Tasks/new.md",
    ]


def test_a_skipped_planner_file_is_retried_after_the_wait(repo: Path) -> None:
    write(repo / REPORTS / "agent_status_drafts.txt", "RUNNING")
    write(repo / "Docs/Tasks/drafts/a.md", "fresh\n")
    import os

    now = datetime.now().timestamp()
    os.utime(repo / "Docs/Tasks/drafts/a.md", (now, now))
    calls = Calls()
    deps = calls.deps()
    deps = HousekeepingDeps(**{**deps.__dict__, "now": datetime.now})
    invoke_housekeeping(repo, config(), deps)
    log = log_text(repo)
    assert "planner file skipped (recent write): Docs/Tasks/drafts/a.md" in log and "planner retry in 5 s" in log
    assert calls.sleeps == [5]


def test_scratch_files_and_junk_are_handled(repo: Path) -> None:
    write(repo / "Docs/old.tmp", "t\n")
    write(repo / "Docs/kept.tmp", "t\n")
    git(repo, "add", "-f", "Docs/kept.tmp")
    write(repo / "Tools/verify.ps1", "keep\n")
    write(repo / "Tools/one.ps1", "move\n")
    write(repo / "Tools/tracked.ps1", "tracked\n")
    git(repo, "add", "-f", "Tools/tracked.ps1")
    write(repo / "obj/x.dll", "junk\n")
    git(repo, "add", "-f", "obj/x.dll")
    run(repo, Calls())
    log = log_text(repo)
    assert not (repo / "Docs/old.tmp").exists() and (repo / "Docs/kept.tmp").exists()
    assert "deleted scratch Docs/old.tmp" in log and "unstaged obj/x.dll" in log
    assert (repo / "agent/scratch/one.ps1").read_text(encoding="utf-8") == "move\n" and not (
        repo / "Tools/one.ps1"
    ).exists()
    assert (repo / "Tools/verify.ps1").exists() and (repo / "Tools/tracked.ps1").exists()
    assert "moved Tools/one.ps1 to agent/scratch/" in log


def test_the_config_dir_is_untracked_once_and_ignored(repo: Path) -> None:
    write(repo / ".claude/settings.json", "{}\n")
    git(repo, "add", "-f", ".claude/settings.json")
    git(repo, "commit", "-q", "-m", "config")
    run(repo, Calls())
    assert git(repo, "ls-files", ".claude") == ""
    assert ".claude/" in (repo / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert "untracked .claude, added to .gitignore, committed" in log_text(repo)
    assert (repo / ".claude/settings.json").exists()


def test_the_config_untrack_waits_while_other_files_are_staged(repo: Path) -> None:
    write(repo / ".claude/settings.json", "{}\n")
    git(repo, "add", "-f", ".claude/settings.json")
    git(repo, "commit", "-q", "-m", "config")
    write(repo / "src/staged.txt", "s\n")
    git(repo, "add", "src/staged.txt")
    run(repo, Calls())
    assert git(repo, "ls-files", ".claude") != "" and "other files are staged, .claude untrack postponed" in log_text(
        repo
    )


def test_nothing_destructive_is_ever_run(repo: Path) -> None:
    on_task_branch(repo)
    write(repo / "src/dirty.txt", "d\n")
    write(repo / "Docs/old.tmp", "t\n")
    seen: list[list[str]] = []
    real = make_git(repo, record=seen.append)
    invoke_housekeeping(repo, config(), Calls().deps(), git=real)
    flat = [" ".join(args) for args in seen]
    assert flat
    forbidden = (
        "push",
        "reset",
        "clean",
        "rebase",
        "branch -d",
        "branch -D",
        "checkout --",
        "stash drop",
        "--force",
        "-f ",
    )
    assert not [c for c in flat if any(word in c for word in forbidden)]


def test_tree_status_splits_data_files_from_other_dirty_files(repo: Path) -> None:
    write(repo / "Docs/Tasks/new.md", "n\n")
    write(repo / "Docs/Reports/housekeeping.log", "x\n")
    write(repo / "src/a/b.txt", "b\n")
    write(repo / "top.txt", "t\n")
    write(repo / "x.tmp", "t\n")
    tree = tree_status(repo, config().whitelist, REPORTS)
    assert tree.white == ["Docs/Tasks/new.md"] and tree.dirty == 2 and tree.dirs == {"src/a": 1, ".": 1}
