"""Branch plan of a task: spec words, base branch, plan, brief line, stacked bases, merge mode (DECISIONS 087).

Port of the pure and read-only parts of core/branch_lib.ps1 (Get-SpecBranch, Get-BranchPill, Get-BaseBranch,
Test-IsBatchBranch, Test-BaseBranchName, Get-WorktreeOf, Get-BaseBranchChoices, Get-TaskBranchPlan, Get-JobStartPoint,
Format-BranchBriefLine, Get-AnySpecText, Get-BaseConflict, Get-SpecDepsText) and Get-MergeModeOf / Get-MergeMode /
Get-TaskSpecText of core/merge_lib.ps1. Git cases run on real temporary repositories."""

import json
import subprocess
from pathlib import Path

from spec_forge.branch_plan import (
    BranchPlan,
    any_spec_text,
    base_branch,
    base_branch_choices,
    base_conflict,
    branch_pill,
    check_base_branch_name,
    format_branch_brief_line,
    get_spec_branch,
    is_batch_branch,
    job_start_point,
    merge_mode,
    merge_mode_of,
    spec_deps_text,
    task_branch_plan,
    task_spec_text,
    worktree_of,
)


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


def make_repo(root: Path) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    git(root, "init", "-q", "-b", "auto/one")
    write(root / "Docs/Tasks/001-a.md", "Status: todo\n")
    write(root / "f.txt", "x\n")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "base")
    return root


def test_spec_branch_words_come_from_the_status_line_in_the_first_eight_lines() -> None:
    assert get_spec_branch("Status: todo   Base: feature/x   Trial: yes\n") == ("feature/x", True)
    assert get_spec_branch("# t\nStatus: todo   base: a.b-c\n") == ("a.b-c", False)
    assert get_spec_branch("Status: todo   Trial: no\n") == ("", False)
    assert get_spec_branch("\n" * 8 + "Status: todo   Base: late\n") == ("", False)
    assert get_spec_branch("Goal\nBase: notstatus\n") == ("", False)
    assert get_spec_branch("Status: todo\r\nBase: x\r\n") == ("", False)


def test_the_pill_text() -> None:
    assert (
        branch_pill("", True) == "trial" and branch_pill("dev", False) == "base: dev" and branch_pill("", False) == ""
    )


def test_base_branch_prefers_the_setting_then_the_checkout_then_the_newest_auto_branch(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r")
    settings = tmp_path / "settings.json"
    assert base_branch(repo, settings) == "auto/one"  # the checked-out auto branch
    git(repo, "checkout", "-q", "-b", "feature/x")
    git(repo, "branch", "auto/two")
    assert base_branch(repo, settings) in ("auto/one", "auto/two")  # newest auto branch
    settings.write_text(json.dumps({"base_branch": "master"}), encoding="utf-8")
    assert base_branch(repo, settings) == "master"
    settings.write_text(json.dumps({"base_branch": "bad name"}), encoding="utf-8")
    assert base_branch(repo, settings) in ("auto/one", "auto/two")
    settings.write_text("not json", encoding="utf-8")
    assert base_branch(repo, settings) in ("auto/one", "auto/two")
    assert base_branch(tmp_path, settings) == ""  # no repository


def test_batch_branch_is_the_setting_or_any_auto_branch(tmp_path: Path) -> None:
    settings = tmp_path / "settings.json"
    assert is_batch_branch("auto/x", settings) and is_batch_branch("AUTO/x", settings)
    assert (
        not is_batch_branch("feature/x", settings)
        and not is_batch_branch("", settings)
        and not is_batch_branch("HEAD", settings)
    )
    settings.write_text(json.dumps({"base_branch": "master"}), encoding="utf-8")
    assert is_batch_branch("master", settings) and not is_batch_branch("auto/x", settings)


def test_a_base_name_must_be_a_real_free_local_branch(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r")
    for name in ("dev", "task/1-x", "rejected/1", "trial/1-x", "stale/a"):
        git(repo, "branch", name)
    other = tmp_path / "wt"
    git(repo, "worktree", "add", "-q", str(other), "dev")
    assert check_base_branch_name(repo, "bad name") == (False, "'bad name' is not a branch name")
    assert check_base_branch_name(repo, "task/1-x") == (False, "'task/1-x' is a task/ branch, pick a real base branch")
    assert check_base_branch_name(repo, "Trial/1-x")[0] is False
    assert check_base_branch_name(repo, "nope") == (False, "no local branch 'nope'")
    ok, message = check_base_branch_name(repo, "dev")
    assert ok is False and message.startswith("'dev' is checked out elsewhere (") and "cannot be merged into" in message
    assert check_base_branch_name(repo, "auto/one") == (True, "'auto/one' ok")  # the checkout of root itself is fine
    assert (
        Path(worktree_of(repo, "dev")) == other and worktree_of(repo, "auto/one") == "" and worktree_of(repo, "x") == ""
    )


def test_base_branch_choices_hide_the_working_branches(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r")
    for name in ("dev", "task/1-x", "rejected/1", "trial/1-x", "stale/a", "tasks-notes"):
        git(repo, "branch", name)
    assert sorted(base_branch_choices(repo)) == ["auto/one", "dev", "tasks-notes"]


def test_the_plan_builds_from_the_task_base_or_the_batch_branch(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r")
    settings = tmp_path / "settings.json"
    assert task_branch_plan(repo, "Status: todo\n", settings) == BranchPlan("auto/one", "auto/one", False, False)
    assert task_branch_plan(repo, "Status: todo   Base: dev\n", settings) == BranchPlan("dev", "dev", False, True)
    assert task_branch_plan(repo, "Status: todo   Trial: yes\n", settings) == BranchPlan("auto/one", "", True, False)
    assert task_branch_plan(repo, "Status: todo   Base: dev   Trial: yes\n", settings) == BranchPlan(
        "dev", "", True, True
    )


def test_the_brief_line() -> None:
    normal = format_branch_brief_line(BranchPlan("auto/one", "auto/one", False, False))
    assert (
        normal == "Base: auto/one. Lands in: auto/one "
        "(the owner's Mark completed merges the task branch there, the merge target follows)."
    )
    own = format_branch_brief_line(BranchPlan("dev", "dev", False, True), "task/001-a")
    assert own == (
        "Base: dev (stacked: the task branch starts from task/001-a, the unmerged dependency). "
        "Lands in: dev (the owner's Mark completed merges the task branch there)."
    )
    trial = format_branch_brief_line(BranchPlan("", "", True, False))
    assert trial.startswith("Base: the batch branch. Lands in: nowhere (trial:") and "never merges)." in trial
    assert format_branch_brief_line(BranchPlan("", "", False, False)).startswith(
        "Base: the batch branch. Lands in: the batch branch ("
    )


def test_the_depends_on_value() -> None:
    assert spec_deps_text("Status: todo   Depends on: 257, 256   Model: opus\n") == "257, 256"
    assert spec_deps_text("Status: todo   Depends on: 042\n") == "042"
    assert spec_deps_text("Status: todo   Model: opus\n") == ""
    assert spec_deps_text("Goal\nDepends on: 1\n") == ""


def test_the_spec_text_comes_from_the_worktree_then_a_task_or_trial_branch(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r")
    tasks = repo / "Docs/Tasks"
    assert (
        task_spec_text(tasks, "001") == "Status: todo\n"
        and task_spec_text(tasks, "9") == ""
        and task_spec_text(tasks, "002") == ""
    )
    git(repo, "checkout", "-q", "-b", "task/002-b")
    write(tasks / "002-b.md", "Status: todo   Base: dev\nline\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "spec")
    git(repo, "checkout", "-q", "-b", "trial/003-c", "auto/one")
    write(tasks / "003-c.md", "Status: todo   Trial: yes\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "spec3")
    git(repo, "checkout", "-q", "auto/one")
    assert not (tasks / "002-b.md").exists()
    assert any_spec_text(repo, tasks, "Docs/Tasks", "002") == "Status: todo   Base: dev\nline"
    assert any_spec_text(repo, tasks, "Docs/Tasks", "003") == "Status: todo   Trial: yes"
    assert any_spec_text(repo, tasks, "Docs/Tasks", "001") == "Status: todo\n"
    assert any_spec_text(repo, tasks, "Docs/Tasks", "004") == "" and any_spec_text(repo, tasks, "Docs/Tasks", "x") == ""


def test_stacked_tasks_need_the_same_base(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r")
    settings = tmp_path / "settings.json"
    tasks = repo / "Docs/Tasks"
    write(tasks / "002-b.md", "Status: todo   Base: dev\n")
    mine = "Status: todo   Depends on: 001, 002   Model: opus\n"
    message = base_conflict(repo, mine, "001, 002", settings, tasks, "Docs/Tasks")
    assert message == "dependency 002 builds on 'dev', this task on 'auto/one': stacked tasks need the same base"
    assert base_conflict(repo, mine, "001, 099", settings, tasks, "Docs/Tasks") == ""
    assert base_conflict(repo, "Status: todo   Base: dev\n", "002", settings, tasks, "Docs/Tasks") == ""


def test_the_job_start_point(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r")
    settings = tmp_path / "settings.json"
    git(repo, "branch", "dev")
    calls: list[tuple[str, str]] = []

    def stack(root: Path, deps: str, base: str) -> str:
        calls.append((deps, base))
        return "task/001-a" if deps == "001" else ""

    assert job_start_point(repo, "Status: todo\n", "", settings, stack) == ("", "")
    assert calls == [("", "HEAD")]
    assert job_start_point(repo, "Status: todo\n", "001", settings, stack) == ("task/001-a", "")
    assert job_start_point(repo, "Status: todo   Base: dev\n", "", settings, stack) == ("dev", "")
    assert calls[-1] == ("", "dev")
    assert job_start_point(repo, "Status: todo   Base: auto/one\n", "", settings, stack) == ("", "")
    assert job_start_point(repo, "Status: todo   Base: nope\n", "", settings, stack) == (
        "",
        "Base: no local branch 'nope'",
    )


def test_merge_mode_is_on_complete_unless_the_spec_or_setting_says_immediate() -> None:
    assert merge_mode_of("", "") == "on-complete"
    assert merge_mode_of('{"merge_mode":"immediate"}', "") == "immediate"
    assert merge_mode_of('{"merge_mode":"Immediate"}', "") == "on-complete"
    assert merge_mode_of("not json", "") == "on-complete"
    assert merge_mode_of("", "Status: todo   Merge: now\n") == "immediate"
    assert merge_mode_of('{"merge_mode":"on-complete"}', "Status: todo   Merge: NOW   Model: opus\n") == "immediate"
    assert merge_mode_of("", "Goal\nStatus: todo   Merge: later\n") == "on-complete"


def test_merge_mode_reads_the_settings_file_and_the_spec_of_the_task(tmp_path: Path) -> None:
    settings = tmp_path / "settings.json"
    tasks = tmp_path / "Tasks"
    write(tasks / "005-x.md", "Status: todo   Merge: now\n")
    assert merge_mode(tmp_path, "005", settings, tasks) == "immediate"
    assert merge_mode(tmp_path, "006", settings, tasks) == "on-complete"
    settings.write_text(json.dumps({"merge_mode": "immediate"}), encoding="utf-8")
    assert (
        merge_mode(tmp_path, "006", settings, tasks) == "immediate"
        and merge_mode(tmp_path, "", settings, tasks) == "immediate"
    )
