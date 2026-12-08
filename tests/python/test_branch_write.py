"""Branch library, part 2: the write operations (DECISIONS 095): Set-SpecBranchWords, Merge-IntoBranch,
Complete-TrialTask, Set-BaseBranchSetting, Set-MasterAsBase, Set-TaskBranchChoice of core/branch_lib.ps1.
Real temporary repositories."""

import json
import subprocess
from datetime import datetime
from pathlib import Path

import pytest

from spec_forge.branch_write import (
    complete_trial_task,
    merge_into_branch,
    set_base_branch_setting,
    set_master_as_base,
    set_spec_branch_words,
    set_task_branch_choice,
)
from spec_forge.merge_rules import DataRels, default_path_kinds

NOW = datetime(2026, 3, 5, 12, 0, 0)
RELS = DataRels()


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
    git(root, "init", "-q", "-b", "master")
    commit_file(root, "f.txt", "base\n", "base")
    return root


# --- Set-SpecBranchWords


SPEC = "# Title\nStatus: todo   Depends on: 041   Model: opus\nBody\n"


def test_words_add_a_base_and_a_trial_after_the_header() -> None:
    assert set_spec_branch_words(SPEC, "dev", False).splitlines()[1] == (
        "Status: todo   Depends on: 041   Model: opus   Base: dev"
    )
    assert set_spec_branch_words(SPEC, "", True).splitlines()[1].endswith("Model: opus   Trial: yes")
    both = set_spec_branch_words(SPEC, "dev", True).splitlines()[1]
    assert both.endswith("Base: dev   Trial: yes")


def test_words_replace_old_words_and_normal_removes_both() -> None:
    based = set_spec_branch_words(SPEC, "dev", True)
    assert set_spec_branch_words(based, "other", False).splitlines()[1] == (
        "Status: todo   Depends on: 041   Model: opus   Base: other"
    )
    assert set_spec_branch_words(based, "", False) == SPEC


def test_words_keep_crlf_and_ignore_a_status_line_after_line_eight() -> None:
    crlf = SPEC.replace("\n", "\r\n")
    assert set_spec_branch_words(crlf, "dev", False).split("\n")[1].endswith("Base: dev\r")
    late = "\n" * 9 + "Status: todo\n"
    assert set_spec_branch_words(late, "dev", False) == late
    assert set_spec_branch_words("no header\n", "dev", False) == "no header\n"


# --- Merge-IntoBranch


def task_and_dev(root: Path, diverge: bool = False, conflict: bool = False) -> None:
    git(root, "branch", "dev")
    git(root, "checkout", "-q", "-b", "task/042-x")
    commit_file(root, "t.txt", "task\n" if not conflict else "task side\n", "task")
    if conflict:
        commit_file(root, "f.txt", "task edit\n", "task f")
    git(root, "checkout", "-q", "master")
    if diverge:
        git(root, "checkout", "-q", "dev")
        commit_file(root, "d.txt", "dev\n", "dev")
        if conflict:
            commit_file(root, "f.txt", "dev edit\n", "dev f")
        git(root, "checkout", "-q", "master")


def test_merge_into_fast_forward_moves_the_ref_only(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r")
    task_and_dev(repo)
    out = merge_into_branch(repo, "042", "task/042-x", "dev")
    assert out.ok and out.msg == "merged into dev (fast-forward)"
    assert git(repo, "rev-parse", "dev") == git(repo, "rev-parse", "task/042-x")
    assert git(repo, "rev-parse", "--abbrev-ref", "HEAD") == "master"
    assert not (repo / "t.txt").exists()  # the checkout was never touched


def test_merge_into_a_diverged_branch_makes_a_merge_commit_and_cleans_up(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r")
    task_and_dev(repo, diverge=True)
    out = merge_into_branch(repo, "042", "task/042-x", "dev", temp_dir=tmp_path)
    assert out.ok and out.msg == "merged into dev"
    assert len(git(repo, "rev-list", "--parents", "-n", "1", "dev").split()) == 3
    assert git(repo, "log", "-1", "--format=%s", "dev") == "Merge task 042"
    assert git(repo, "worktree", "list").count("\n") == 0
    assert [p for p in tmp_path.iterdir() if p.name.startswith("task-merge")] == []


def test_merge_into_a_conflict_is_refused_and_leaves_the_branch(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r")
    task_and_dev(repo, diverge=True, conflict=True)
    before = git(repo, "rev-parse", "dev")
    out = merge_into_branch(repo, "042", "task/042-x", "dev", temp_dir=tmp_path)
    assert not out.ok
    assert out.msg == "merge of task/042-x into dev refused, nothing changed: conflicts in: f.txt"
    assert out.files == ["f.txt"]
    assert git(repo, "rev-parse", "dev") == before
    assert git(repo, "worktree", "list").count("\n") == 0


def test_merge_into_a_branch_checked_out_in_root_cannot_open_a_worktree(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r")
    task_and_dev(repo, diverge=True)
    git(repo, "checkout", "-q", "dev")
    out = merge_into_branch(repo, "042", "task/042-x", "dev", temp_dir=tmp_path)
    assert (out.ok, out.msg) == (False, "could not open dev in a temp worktree")


# --- Complete-TrialTask


def test_a_trial_is_marked_and_its_branch_renamed(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r")
    git(repo, "branch", "task/042-x")
    out = complete_trial_task(repo, "042", "task/042-x", repo / RELS.reports, NOW)
    assert out.ok and out.code == 200 and out.trial and not out.merged
    assert (
        out.msg
        == "042 COMPLETED 2026-03-05T12:00:00; 042 is a trial: marked, nothing merged, branch renamed trial/042-x"
    )
    assert git(repo, "branch", "--list", "trial/042-x") != "" and git(repo, "branch", "--list", "task/042-x") == ""


def test_a_failing_rename_is_reported_and_no_branch_is_fine(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r")
    git(repo, "branch", "task/042-x")
    git(repo, "branch", "trial/042-x")
    out = complete_trial_task(repo, "042", "task/042-x", repo / RELS.reports, NOW)
    assert out.msg.endswith("nothing merged, rename of task/042-x failed")
    again = complete_trial_task(repo, "042", "", repo / RELS.reports, NOW)
    assert again.msg == "042 is a trial: marked, nothing merged"  # the mark was written already


# --- Set-BaseBranchSetting


def test_the_base_branch_setting_keeps_every_other_field(tmp_path: Path) -> None:
    settings = tmp_path / "agent_settings.json"
    set_base_branch_setting(settings, "master")
    assert json.loads(settings.read_text()) == {"base_branch": "master"}
    settings.write_text(json.dumps({"merge_mode": "auto", "base_branch": "old", "note": "ąę"}), encoding="utf-8")
    set_base_branch_setting(settings, "dev")
    assert json.loads(settings.read_text(encoding="utf-8")) == {
        "merge_mode": "auto",
        "base_branch": "dev",
        "note": "ąę",
    }
    assert [p.name for p in tmp_path.iterdir()] == ["agent_settings.json"]


# --- Set-MasterAsBase


def batch_repo(root: Path) -> Path:
    make_repo(root)
    git(root, "checkout", "-q", "-b", "auto/one")
    commit_file(root, "b.txt", "batch\n", "batch")
    return root


def test_master_as_base_fast_forwards_switches_and_saves(tmp_path: Path) -> None:
    repo = batch_repo(tmp_path / "r")
    settings = repo / "agent_settings.json"
    tip = git(repo, "rev-parse", "HEAD")
    out = set_master_as_base(repo, settings, default_path_kinds(RELS))
    assert out.ok and out.code == 200
    assert out.msg == f"master fast-forwarded to {tip[:7]}, checked out, and is now the base branch (was auto/one)"
    assert git(repo, "rev-parse", "--abbrev-ref", "HEAD") == "master"
    assert git(repo, "rev-parse", "master") == tip
    assert json.loads(settings.read_text())["base_branch"] == "master"


@pytest.mark.parametrize(
    ("setup", "running", "text"),
    [
        ("batch", "job 043", "a job is running (job 043), try again after it; nothing changed"),
        ("master", "", "master is checked out already; nothing changed"),
        ("other", "", "the checkout is on 'other', not on the batch branch; nothing changed"),
        ("nomaster", "", "no local branch master; nothing changed"),
        ("own", "", "master has its own commits that are not on auto/one, it cannot fast-forward; nothing changed"),
    ],
)
def test_master_as_base_refusals_change_nothing(tmp_path: Path, setup: str, running: str, text: str) -> None:
    repo = batch_repo(tmp_path / "r")
    if setup == "master":
        git(repo, "checkout", "-q", "master")
    elif setup == "other":
        git(repo, "checkout", "-q", "-b", "other")
    elif setup == "nomaster":
        git(repo, "branch", "-m", "master", "main")
    elif setup == "own":
        git(repo, "checkout", "-q", "master")
        commit_file(repo, "m.txt", "own\n", "own")
        git(repo, "checkout", "-q", "auto/one")
    head = git(repo, "rev-parse", "--abbrev-ref", "HEAD")
    out = set_master_as_base(repo, repo / "agent_settings.json", default_path_kinds(RELS), running)
    assert (out.ok, out.code, out.msg) == (False, 409, text)
    assert git(repo, "rev-parse", "--abbrev-ref", "HEAD") == head
    assert not (repo / "agent_settings.json").exists()


# --- Set-TaskBranchChoice


def spec_repo(root: Path) -> Path:
    make_repo(root)
    git(root, "branch", "dev")
    commit_file(root, "Docs/Tasks/042-x.md", SPEC, "spec")
    return root


def choose(repo: Path, choice: str, base: str = "", running: str = ""):  # type: ignore[no-untyped-def]
    return set_task_branch_choice(
        repo, "042", choice, base, running, repo / RELS.tasks, RELS.tasks, repo / "agent_settings.json"
    )


def test_choosing_a_base_writes_the_header_words(tmp_path: Path) -> None:
    repo = spec_repo(tmp_path / "r")
    out = choose(repo, "based", " dev ")
    assert (out.ok, out.code, out.msg, out.warning) == (True, 200, "042 saved: base: dev", "")
    assert (repo / "Docs/Tasks/042-x.md").read_text().splitlines()[1].endswith("Base: dev")
    assert choose(repo, "trial").msg == "042 saved: trial"
    assert choose(repo, "normal").msg == "042 saved: normal"
    assert (repo / "Docs/Tasks/042-x.md").read_text() == SPEC


@pytest.mark.parametrize(
    ("choice", "base", "running", "code", "text"),
    [
        ("weird", "", "", 400, "unknown choice 'weird' (normal, based or trial)"),
        ("normal", "", "042", 409, "042 is running; change its branch after the job"),
        ("based", "nope", "", 409, "no local branch 'nope'; nothing saved"),
        ("based", "task/041-x", "", 409, "'task/041-x' is a task/ branch, pick a real base branch; nothing saved"),
    ],
)
def test_choice_refusals_write_nothing(
    tmp_path: Path, choice: str, base: str, running: str, code: int, text: str
) -> None:
    repo = spec_repo(tmp_path / "r")
    out = choose(repo, choice, base, running)
    assert (out.ok, out.code, out.msg) == (False, code, text)
    assert (repo / "Docs/Tasks/042-x.md").read_text() == SPEC


def test_choice_without_a_spec_is_a_404(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r")
    out = choose(repo, "trial")
    assert (out.ok, out.code, out.msg) == (False, 404, "no spec for 042")


def test_a_bad_task_number_raises(tmp_path: Path) -> None:
    repo = spec_repo(tmp_path / "r")
    with pytest.raises(ValueError, match="bad task"):
        set_task_branch_choice(repo, "42", "normal", "", "", repo / RELS.tasks, RELS.tasks, repo / "s.json")
