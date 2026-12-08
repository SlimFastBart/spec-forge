"""Release: the settings keys, the merge target and the release branch that follows the batch tip (DECISIONS 090).

Port of the release keys of Read-AgentSettings (core/model_policy_lib.ps1), Get-ReleaseBranchOf and, from
core/merge_lib.ps1, Move-ReleaseBranch, Invoke-ReleaseFollow, Test-MergeTargetBranch, Move-TargetToBatch,
Get-MergeTargetInfo and Read-ReleaseState. Real temporary repositories, a local bare repository as the remote."""

import json
import subprocess
from pathlib import Path

from spec_forge.release import (
    check_merge_target,
    invoke_release_follow,
    merge_target_info,
    move_release_branch,
    move_target_to_batch,
    read_release_state,
)
from spec_forge.settings import AgentSettings, read_agent_settings, release_branch_of


def git(root: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],
        cwd=root,
        check=True,
        capture_output=True,
        text=True,
    )
    return done.stdout.strip()


def commit(root: Path, name: str) -> str:
    (root / name).write_text(name, encoding="utf-8")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", name)
    return git(root, "rev-parse", "HEAD")


def make_repo(root: Path) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    git(root, "init", "-q", "-b", "auto/one")
    commit(root, "base")
    git(root, "branch", "master")
    commit(root, "work")
    return root


def settings(**kwargs: object) -> AgentSettings:
    return AgentSettings(**kwargs)  # type: ignore[arg-type]


def test_release_settings_defaults_and_the_target_rule(tmp_path: Path) -> None:
    file = tmp_path / "s.json"
    defaults = read_agent_settings(file)
    assert (defaults.merge_target, defaults.release_branch, defaults.target_branch) == ("master", "master", "")
    assert defaults.push_after_complete is False and defaults.merge_agent is True
    assert release_branch_of("batch", "x") == "" and release_branch_of("branch", "dev") == "dev"
    assert release_branch_of("master", "x") == "master" and release_branch_of("other", "x") == "master"


def test_a_merge_target_in_the_file_wins(tmp_path: Path) -> None:
    file = tmp_path / "s.json"
    file.write_text(
        json.dumps({"merge_target": "branch", "target_branch": "release/1", "release_branch": "x"}), encoding="utf-8"
    )
    got = read_agent_settings(file)
    assert (got.merge_target, got.target_branch, got.release_branch) == ("branch", "release/1", "release/1")
    file.write_text(json.dumps({"merge_target": "batch", "target_branch": "ignored"}), encoding="utf-8")
    got = read_agent_settings(file)
    assert (got.merge_target, got.release_branch) == ("batch", "")
    file.write_text(json.dumps({"merge_target": "branch", "target_branch": "bad name"}), encoding="utf-8")
    assert read_agent_settings(file).release_branch == ""  # an invalid target branch keeps the default (empty)


def test_the_old_release_branch_setting_is_migrated(tmp_path: Path) -> None:
    file = tmp_path / "s.json"
    for old, expected in (("", ("batch", "")), ("master", ("master", "master")), ("dev", ("branch", "dev"))):
        file.write_text(json.dumps({"release_branch": old}), encoding="utf-8")
        got = read_agent_settings(file)
        assert (got.merge_target, got.release_branch) == expected
    file.write_text(
        json.dumps({"release_branch": "bad name", "push_after_complete": True, "merge_agent": False}), encoding="utf-8"
    )
    got = read_agent_settings(file)
    assert (got.release_branch, got.push_after_complete, got.merge_agent) == ("master", True, False)
    file.write_text(json.dumps({"push_after_complete": "yes", "merge_agent": 0}), encoding="utf-8")
    got = read_agent_settings(file)
    assert got.push_after_complete is False and got.merge_agent is True


def test_the_release_branch_is_moved_by_fast_forward_and_tagged_once(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r")
    old = git(repo, "rev-parse", "master")
    tip = git(repo, "rev-parse", "HEAD")
    result = move_release_branch(repo, settings(), "merged into auto/one")
    assert result.state == "master updated" and result.text == f"merged into auto/one, master now at {tip[:7]}"
    assert git(repo, "rev-parse", "master") == tip and git(repo, "rev-parse", "master-before-release") == old
    commit(repo, "more")
    move_release_branch(repo, settings(), "x")
    assert git(repo, "rev-parse", "master-before-release") == old  # the tag is never moved
    assert git(repo, "rev-parse", "master") == git(repo, "rev-parse", "HEAD")


def test_the_release_branch_is_left_alone_when_off_missing_or_diverged(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r")
    assert move_release_branch(repo, settings(merge_target="batch", release_branch=""), "t") == ("merged", "t")
    assert move_release_branch(repo, settings(release_branch="nope"), "t") == ("merged", "t")
    git(repo, "checkout", "-q", "master")
    commit(repo, "own commit")
    git(repo, "checkout", "-q", "auto/one")
    before = git(repo, "rev-parse", "master")
    result = move_release_branch(repo, settings(), "t")
    assert result == ("master has its own commits, not moved", "t, master has its own commits, not moved")
    assert git(repo, "rev-parse", "master") == before


def test_the_tip_ref_can_be_a_branch_that_is_not_checked_out(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r")
    git(repo, "checkout", "-q", "-b", "task/001-x", "master")
    commit(repo, "job")
    result = move_release_branch(repo, settings(), "t", tip_ref="auto/one")
    assert result.state == "master updated" and git(repo, "rev-parse", "master") == git(repo, "rev-parse", "auto/one")


def test_push_after_complete_pushes_without_force_and_reports_a_failure(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r")
    remote = tmp_path / "remote.git"
    remote.mkdir()
    git(remote, "init", "-q", "--bare")
    git(repo, "remote", "add", "origin", str(remote))
    assert move_release_branch(repo, settings(push_after_complete=True), "t").state == "pushed"
    assert git(remote, "rev-parse", "master") == git(repo, "rev-parse", "master")
    commit(repo, "more")
    git(repo, "remote", "set-url", "origin", str(tmp_path / "missing.git"))
    failed = move_release_branch(repo, settings(push_after_complete=True), "t")
    assert failed.state.startswith("push failed: ") and failed.text.endswith(failed.state)


def test_release_follow_writes_the_state_file(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r")
    reports = repo / "Docs/Reports"
    reports.mkdir(parents=True)
    follow = invoke_release_follow(repo, "042", "auto/one", reports, settings())
    assert follow.state == "master updated" and "nothing else moved" not in follow.text
    assert read_release_state(reports, "042") == "master updated"
    off = invoke_release_follow(repo, "043", "auto/one", reports, settings(merge_target="batch", release_branch=""))
    assert (
        off.text == "merged into auto/one, nothing else moved (mode: batch only)"
        and read_release_state(reports, "043") == "merged"
    )
    assert read_release_state(reports, "044") == "" and read_release_state(reports, "x") == ""


def test_the_merge_target_must_be_a_real_branch_that_is_safe_to_move(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r")
    sf = tmp_path / "s.json"
    git(repo, "branch", "task/001-x")
    assert check_merge_target(repo, "bad name", sf) == (False, "'bad name' is not a branch name")
    assert check_merge_target(repo, "task/001-x", sf) == (
        False,
        "'task/001-x' is a task/ branch, pick a release branch",
    )
    assert check_merge_target(repo, "rejected/1", sf)[0] is False
    assert check_merge_target(repo, "nope", sf) == (False, "no local branch 'nope' (the setting never creates one)")
    assert check_merge_target(repo, "master", sf) == (True, "'master' saved; it can fast-forward to auto/one")
    git(repo, "checkout", "-q", "master")
    assert check_merge_target(repo, "master", sf) == (
        False,
        "'master' is checked out and is not the batch branch, the setting never moves it",
    )
    assert check_merge_target(repo, "auto/one", sf) == (
        True,
        "'auto/one' saved; the checkout is on 'master', not a batch branch",
    )
    git(repo, "checkout", "-q", "auto/one")
    git(repo, "checkout", "-q", "master")
    commit(repo, "own")
    git(repo, "checkout", "-q", "auto/one")
    assert check_merge_target(repo, "master", sf) == (
        True,
        "'master' saved; it has its own commits and will not be moved until they are on auto/one",
    )


def test_the_move_to_batch_button_refuses_while_a_job_runs_and_off_the_batch_branch(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r")
    sf = tmp_path / "s.json"
    running = move_target_to_batch(repo, sf, running="042")
    assert (running.ok, running.code) == (
        False,
        409,
    ) and running.msg == "a job is running (042), try again after it; nothing moved"
    git(repo, "checkout", "-q", "-b", "feature/x")
    assert (
        move_target_to_batch(repo, sf).msg
        == "the checkout is on 'feature/x', not on the batch branch (auto/...); nothing moved"
    )
    git(repo, "checkout", "-q", "auto/one")
    sf.write_text(json.dumps({"merge_target": "batch"}), encoding="utf-8")
    assert move_target_to_batch(repo, sf).msg == "mode is batch only: no target branch to move"
    sf.write_text(json.dumps({"merge_target": "branch", "target_branch": "nope"}), encoding="utf-8")
    assert move_target_to_batch(repo, sf).msg == "no local branch 'nope' (the setting never creates one); nothing moved"


def test_the_move_to_batch_button_moves_the_target_by_fast_forward(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r")
    sf = tmp_path / "s.json"
    tip = git(repo, "rev-parse", "HEAD")
    done = move_target_to_batch(repo, sf)
    assert (done.ok, done.code, done.state) == (True, 200, "master updated")
    assert done.msg == f"target master, master now at {tip[:7]}"
    git(repo, "checkout", "-q", "master")
    commit(repo, "own")
    git(repo, "checkout", "-q", "auto/one")
    refused = move_target_to_batch(repo, sf)
    assert refused.ok is False and refused.code == 200 and refused.state == "master has its own commits, not moved"


def test_the_target_line_counts_commits_on_both_sides(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r")
    sf = tmp_path / "s.json"
    info = merge_target_info(repo, sf, restart="restart please")
    assert (info.mode, info.branch, info.exists, info.own, info.behind) == ("master", "master", True, 0, 1)
    assert info.base == "auto/one" and info.restart == "restart please" and info.push is False
    sf.write_text(json.dumps({"merge_target": "batch"}), encoding="utf-8")
    off = merge_target_info(repo, sf)
    assert (off.branch, off.exists, off.own, off.behind) == ("", False, 0, 0)
