"""Merge state: dirty paths, job start snapshot, commit plan, unmerged task branches, stacked builds (DECISIONS 088).

Port of the file and git level functions of core/merge_lib.ps1: Get-DirtyPaths, Get-PathHash, Save-DirtyAtStart,
Read-DirtyAtStart, Get-PlannerPaths, Get-CommitPlan, Get-NarrowChangedFiles, Set-MergeRefusal, Read-MergeRefusal,
Get-TaskBranchName, Test-BranchMerged, Get-UnmergedTaskNums, Get-MergeState and Get-StackBase. Real temporary repos."""

import hashlib
import json
import subprocess
from pathlib import Path

from spec_forge.merge_rules import DataRels
from spec_forge.merge_state import (
    branch_merged,
    commit_plan,
    dirty_paths,
    merge_state,
    narrow_changed_files,
    path_hash,
    planner_paths,
    read_dirty_at_start,
    read_merge_refusal,
    save_dirty_at_start,
    set_merge_refusal,
    stack_base,
    task_branch_name,
    unmerged_task_nums,
)

RELS = DataRels()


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
    write(root / "Tests/001-a.cs", "t\n")
    write(root / "src/a.cs", "a\n")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "base")
    return root


def test_dirty_paths_list_untracked_files_one_by_one(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r")
    write(repo / "src/a.cs", "changed\n")
    write(repo / "new/x.txt", "x\n")
    write(repo / "new/y.txt", "y\n")
    write(repo / "ünï.txt", "u\n")
    assert sorted(dirty_paths(repo)) == ["new/x.txt", "new/y.txt", "src/a.cs", "ünï.txt"]
    assert dirty_paths(tmp_path) == []


def test_path_hash_is_the_upper_case_sha1_or_missing(tmp_path: Path) -> None:
    write(tmp_path / "a.txt", "hello")
    assert path_hash(tmp_path, "a.txt") == hashlib.sha1(b"hello").hexdigest().upper()  # noqa: S324
    assert path_hash(tmp_path, "none.txt") == "missing" and path_hash(tmp_path, ".") == "missing"


def test_the_start_snapshot_is_written_even_when_clean_and_read_back(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r")
    reports = repo / RELS.reports
    assert read_dirty_at_start(reports, "042") is None
    save_dirty_at_start(repo, reports, "042")
    assert (reports / "dirty-at-start-042.txt").read_bytes() == b"\n" and read_dirty_at_start(reports, "042") == {}
    write(repo / "src/a.cs", "changed\n")
    save_dirty_at_start(repo, reports, "042")
    expected = path_hash(repo, "src/a.cs")
    text = (reports / "dirty-at-start-042.txt").read_text(encoding="utf-8")
    assert f"{expected}\tsrc/a.cs\n" in text
    assert read_dirty_at_start(reports, "042")["src/a.cs"] == expected  # type: ignore[index]


def test_planner_paths_default_and_setting(tmp_path: Path) -> None:
    settings = tmp_path / "s.json"
    assert planner_paths(settings, RELS) == ["Art/", "Docs/Design/", "Docs/Tasks/"]
    settings.write_text(json.dumps({"planner_paths": ["X/", 7]}), encoding="utf-8")
    assert planner_paths(settings, RELS) == ["X/", "7"]
    settings.write_text(json.dumps({"planner_paths": "Y/"}), encoding="utf-8")
    assert planner_paths(settings, RELS) == ["Y/"]
    settings.write_text(json.dumps({"planner_paths": None}), encoding="utf-8")
    assert planner_paths(settings, RELS) == ["Art/", "Docs/Design/", "Docs/Tasks/"]


def test_the_commit_plan_uses_the_snapshot_the_spec_and_the_tracked_tests(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r")
    settings = repo / RELS.reports / "agent_settings.json"
    write(repo / "src/old.cs", "dirty before the job\n")
    save_dirty_at_start(repo, repo / RELS.reports, "042")
    write(repo / "src/new.cs", "job\n")
    write(repo / "Tests/001-a.cs", "an edit of a tracked test\n")
    write(repo / "Tests/043-leftover.cs", "other\n")
    write(repo / "Art/pic.png", "p\n")
    write(repo / RELS.tasks / "042-x.md", "Status: todo\nScope: Art/pic.png\n")
    plan = commit_plan(repo, "042", settings, RELS)
    assert sorted(plan.add) == ["Art/pic.png", "Tests/001-a.cs", "src/new.cs"]
    left = {item.path: item.why for item in plan.left}
    assert left["src/old.cs"] == "dirty at start, untouched"
    assert left["Tests/043-leftover.cs"] == "test file of another task (task 043)"
    assert left[f"{RELS.tasks}/042-x.md"] == "planner path"


def test_without_a_snapshot_every_dirty_file_is_committed(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r")
    write(repo / "src/old.cs", "x\n")
    plan = commit_plan(repo, "042", repo / "none.json", RELS)
    assert plan.add == ["src/old.cs"] and plan.left == []


def test_narrow_files_are_the_diff_since_the_job_start_plus_the_dirty_adds(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r")
    start = git(repo, "rev-parse", "HEAD")
    git(repo, "checkout", "-q", "-b", "task/042-x")
    write(repo / "src/b.cs", "b\n")
    write(repo / f"{RELS.reports}/042.md", "Verdict: GREEN\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "job")
    write(repo / "src/c.cs", "c\n")
    files = narrow_changed_files(repo, start, repo / "none.json", RELS)
    assert files == ["src/b.cs", "src/c.cs"]
    assert narrow_changed_files(tmp_path, "abc", repo / "none.json", RELS) == []


def test_the_refusal_text_is_kept_per_task(tmp_path: Path) -> None:
    reports = tmp_path / "Reports"
    assert read_merge_refusal(reports, "042") == ""
    set_merge_refusal(reports, "042", "  conflicts in a.cs \n")
    assert (reports / "refusal-042.txt").read_text(encoding="utf-8") == "  conflicts in a.cs \n"
    assert read_merge_refusal(reports, "042") == "conflicts in a.cs" and read_merge_refusal(reports, "x") == ""


def test_task_branches_unmerged_and_stacked_builds(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r")
    for name, merged in (("task/001-a", True), ("task/002-b", False), ("task/003-c", False)):
        git(repo, "checkout", "-q", "-b", name, "auto/one")
        write(repo / f"{name.split('/')[1]}.txt", "x\n")
        git(repo, "add", "-A")
        git(repo, "commit", "-q", "-m", name)
        if merged:
            git(repo, "checkout", "-q", "auto/one")
            git(repo, "merge", "-q", "--ff-only", name)
    git(repo, "checkout", "-q", "auto/one")
    assert task_branch_name(repo, "002") == "task/002-b" and task_branch_name(repo, "009") == ""
    assert task_branch_name(repo, "2") == "" and task_branch_name(tmp_path, "002") == ""
    assert branch_merged(repo, "task/001-a") and not branch_merged(repo, "task/002-b") and branch_merged(repo, "")
    assert sorted(unmerged_task_nums(repo)) == ["002", "003"] and unmerged_task_nums(tmp_path) == []
    assert merge_state("002", ["002", "003"]) == "unmerged" and merge_state("001", ["002"]) == "merged"
    assert stack_base(repo, "001, 003, 002") == "task/003-c" and stack_base(repo, "001") == ""
    assert stack_base(repo, "009, 002", "auto/one") == "task/002-b" and stack_base(repo, "") == ""
