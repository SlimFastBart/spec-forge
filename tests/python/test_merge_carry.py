"""Carry files: bookkeeping files that must not block a merge or a switch (DECISIONS 091).

Port of Split-GitOutput, Save-CarryFiles, Restore-CarryFiles, Switch-WithCarry, Restore-BranchFile, Get-DataRels,
Restore-TaskDataFiles, Hide-UntrackedCopies, Show-UntrackedCopies and Write-PathBytes of core/merge_lib.ps1. Real
temporary repositories."""

import subprocess
from pathlib import Path

from spec_forge.merge_carry import (
    hide_untracked_copies,
    restore_branch_file,
    restore_carry_files,
    restore_task_data_files,
    save_carry_files,
    show_untracked_copies,
    split_git_output,
    switch_with_carry,
    write_path_bytes,
)
from spec_forge.merge_rules import DataRels, default_path_kinds

RELS = DataRels()
KINDS = default_path_kinds(RELS)
COMPLETED = "Docs/Reports/completed.txt"
QUEUE = "Docs/Tasks/QUEUE.md"
STAGE = "Docs/Reports/stage-times.md"


def git(root: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],
        cwd=root,
        check=True,
        capture_output=True,
        text=True,
    )
    return done.stdout.strip()


def write(path: Path, data: str | bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data.encode() if isinstance(data, str) else data)


def make_repo(root: Path) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    git(root, "init", "-q", "-b", "auto/one")
    write(root / COMPLETED, "001 done\n")
    write(root / QUEUE, "| 001 | a | done |  |  |\n| 042 | b | todo |  |  |\n")
    write(root / STAGE, "stage v1\n")
    write(root / "src/a.cs", "a\n")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "base")
    return root


def task_branch(root: Path, files: dict[str, str]) -> None:
    git(root, "checkout", "-q", "-b", "task/042-x", "auto/one")
    for rel, text in files.items():
        write(root / rel, text)
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "job")
    git(root, "checkout", "-q", "auto/one")


def test_git_output_is_split_into_warnings_and_errors() -> None:
    lines = [
        "warning: x",
        "  ",
        "LF will be replaced by CRLF in a.txt",
        "CRLF will be replaced by LF in b",
        "error: boom",
        " conflict ",
    ]
    assert split_git_output(lines) == (
        ["warning: x", "LF will be replaced by CRLF in a.txt", "CRLF will be replaced by LF in b"],
        ["error: boom", "conflict"],
    )


def test_write_path_bytes_creates_the_folder(tmp_path: Path) -> None:
    write_path_bytes(tmp_path / "a/b/c.bin", b"\x00\x01")
    assert (tmp_path / "a/b/c.bin").read_bytes() == b"\x00\x01"


def test_only_dirty_files_the_merge_brings_are_carried_and_owner_files_block(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r")
    task_branch(
        repo, {COMPLETED: "001 done\n042 done\n", STAGE: "stage v2\n", "src/a.cs": "task\n", "src/other.cs": "o\n"}
    )
    write(repo / COMPLETED, "001 done\nlocal line\n")  # tracked, union kind, incoming
    write(repo / STAGE, "local stage\n")  # tracked, generated kind, incoming
    write(repo / "src/a.cs", "my edit\n")  # tracked owner file, incoming: blocks
    write(repo / "src/other.cs", "mine\n")  # untracked owner file the branch adds: blocks
    write(repo / "Docs/Index/untouched.tsv", "x\n")  # untracked, not incoming: git leaves it alone
    carry = save_carry_files(repo, "task/042-x", KINDS, merge=True)
    assert sorted(carry.blocked) == ["src/a.cs", "src/other.cs"]
    assert sorted(carry.saved) == [COMPLETED, STAGE]
    assert carry.saved[COMPLETED].kind == "union" and carry.saved[COMPLETED].untracked is False
    assert (repo / COMPLETED).read_text(encoding="utf-8") == "001 done\n"  # restored from HEAD
    assert (repo / "Docs/Index/untouched.tsv").exists() and (repo / "src/a.cs").read_text(
        encoding="utf-8"
    ) == "my edit\n"


def test_an_untracked_file_of_a_known_kind_is_moved_aside_and_written_back(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r")
    task_branch(repo, {"Docs/Reports/042.md": "Verdict: GREEN\n"})
    write(repo / "Docs/Reports/042.md", "stub\n")
    carry = save_carry_files(repo, "task/042-x", KINDS, merge=True)
    assert carry.blocked == [] and carry.saved["Docs/Reports/042.md"].untracked is True
    assert not (repo / "Docs/Reports/042.md").exists()
    assert restore_carry_files(repo, carry) == []  # no merge happened: the file is written back as it was
    assert (repo / "Docs/Reports/042.md").read_text(encoding="utf-8") == "stub\n"


def test_a_carried_file_comes_back_as_it_was_after_a_refused_merge(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r")
    task_branch(repo, {COMPLETED: "001 done\n042 done\n", STAGE: "stage v2\n"})
    write(repo / COMPLETED, "001 done\nlocal line\n")
    write(repo / STAGE, "local stage\n")
    carry = save_carry_files(repo, "task/042-x", KINDS, merge=True)
    assert sorted(carry.saved) == [COMPLETED, STAGE]
    assert (repo / STAGE).read_text(encoding="utf-8") == "stage v1\n"  # moved out of git's way
    assert restore_carry_files(repo, carry) == []  # the merge was refused: HEAD is unchanged
    assert (repo / COMPLETED).read_text(encoding="utf-8") == "001 done\nlocal line\n"
    assert (repo / STAGE).read_text(encoding="utf-8") == "local stage\n"


def test_a_plain_switch_looks_at_the_difference_between_head_and_the_target(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r")
    task_branch(repo, {STAGE: "stage v2\n"})
    write(repo / STAGE, "local stage\n")
    write(repo / COMPLETED, "001 done\nlocal line\n")  # the target does not change it
    carry = save_carry_files(repo, "task/042-x", KINDS)
    assert sorted(carry.saved) == [STAGE] and carry.blocked == []


def test_restore_puts_the_bytes_back_or_merges_by_kind(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r")
    branch_queue = "| 001 | a | done |  |  |\n| 042 | b | done | GREEN |  |\n"
    task_branch(repo, {COMPLETED: "001 done\n042 done\n", QUEUE: branch_queue, STAGE: "stage v2\n"})
    write(repo / COMPLETED, "001 done\nlocal line\n")
    write(repo / QUEUE, "| 001 | a | done |  |  |\n| 042 | b | running |  |  |\n| 050 | mine | todo |  |  |\n")
    write(repo / STAGE, "local stage\n")
    carry = save_carry_files(repo, "task/042-x", KINDS, merge=True)
    assert sorted(carry.saved) == [COMPLETED, STAGE, QUEUE]
    git(repo, "merge", "-q", "--ff-only", "task/042-x")
    dropped = restore_carry_files(repo, carry, ["042"])
    assert dropped == [STAGE]  # generated: the new version stays
    assert (repo / STAGE).read_text(encoding="utf-8") == "stage v2\n"
    assert (repo / COMPLETED).read_text(encoding="utf-8") == "001 done\n042 done\nlocal line\n"
    queue = (repo / QUEUE).read_text(encoding="utf-8")
    assert (
        "| 042 | b | done | GREEN |" in queue and "| 042 | b | running |" not in queue
    )  # the merging task's row is the new one
    assert "| 050 | mine | todo |" in queue and queue.count("| 001 |") == 1  # the carried rows survive


def test_untracked_carried_files_are_written_back_unless_the_merge_brought_one(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r")
    task_branch(repo, {"Docs/Reports/042.md": "from branch\n", "Docs/Reports/043.md": "from branch\n"})
    write(repo / "Docs/Reports/042.md", "mine 42\n")
    write(repo / "Docs/Reports/043.md", "mine 43\n")
    carry = save_carry_files(repo, "task/042-x", KINDS, merge=True)
    git(repo, "merge", "-q", "--no-edit", "task/042-x")
    (repo / "Docs/Reports/043.md").unlink()
    assert restore_carry_files(repo, carry) == ["Docs/Reports/042.md"]
    assert (repo / "Docs/Reports/042.md").read_text(encoding="utf-8") == "from branch\n"
    assert (repo / "Docs/Reports/043.md").read_text(encoding="utf-8") == "mine 43\n"


def test_a_switch_carries_known_files_and_names_the_blocking_owner_files(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r")
    task_branch(repo, {STAGE: "stage v2\n", "src/a.cs": "task\n"})
    write(repo / STAGE, "local stage\n")
    ok = switch_with_carry(repo, "task/042-x", KINDS)
    assert ok.ok and ok.files == [] and ok.lines[0] == f"carried: {STAGE}"
    assert git(repo, "rev-parse", "--abbrev-ref", "HEAD") == "task/042-x"
    git(repo, "checkout", "-q", "-f", "auto/one")
    write(repo / "src/a.cs", "my edit\n")
    blocked = switch_with_carry(repo, "task/042-x", KINDS)
    assert not blocked.ok and blocked.files == ["src/a.cs"]
    assert git(repo, "rev-parse", "--abbrev-ref", "HEAD") == "auto/one"
    plain = switch_with_carry(repo, "auto/one", KINDS)
    assert plain.ok and plain.lines == []


def test_a_branch_file_is_restored_only_when_missing(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r")
    task_branch(repo, {"Docs/Tasks/042-x.md": "spec\n"})
    restore_branch_file(repo, "task/042-x", "Docs/Tasks/042-x.md")
    assert (repo / "Docs/Tasks/042-x.md").read_text(encoding="utf-8") == "spec\n"
    assert git(repo, "status", "--porcelain") == "?? Docs/Tasks/042-x.md"
    write(repo / "Docs/Tasks/042-x.md", "edited\n")
    restore_branch_file(repo, "task/042-x", "Docs/Tasks/042-x.md")
    assert (repo / "Docs/Tasks/042-x.md").read_text(encoding="utf-8") == "edited\n"
    restore_branch_file(repo, "", "x")


def test_the_data_files_of_an_unmerged_task_come_back_into_the_tree(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r")
    task_branch(repo, {"Docs/Tasks/042-x.md": "spec\n", "Docs/Reports/042.md": "Verdict: GREEN\n", "src/b.cs": "b\n"})
    restored = restore_task_data_files(repo, "042", RELS)
    assert sorted(restored) == ["Docs/Reports/042.md", "Docs/Tasks/042-x.md"] and not (repo / "src/b.cs").exists()
    assert restore_task_data_files(repo, "042", RELS) == []  # nothing missing now
    hidden = hide_untracked_copies(repo, "task/042-x", RELS)  # identical copies would make git refuse the merge
    assert sorted(hidden) == ["Docs/Reports/042.md", "Docs/Tasks/042-x.md"]
    git(repo, "merge", "-q", "--no-edit", "task/042-x")
    assert restore_task_data_files(repo, "042", RELS) == [] and restore_task_data_files(repo, "099", RELS) == []


def test_identical_untracked_copies_are_hidden_for_a_merge_and_shown_again(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r")
    task_branch(repo, {"Docs/Reports/042.md": "same\n", "Docs/Reports/043.md": "branch\n"})
    write(repo / "Docs/Reports/042.md", "same\n")
    write(repo / "Docs/Reports/043.md", "different\n")
    hidden = hide_untracked_copies(repo, "task/042-x", RELS)
    assert list(hidden) == ["Docs/Reports/042.md"] and not (repo / "Docs/Reports/042.md").exists()
    assert (repo / "Docs/Reports/043.md").exists()  # differs: git names it
    show_untracked_copies(repo, hidden)
    assert (repo / "Docs/Reports/042.md").read_text(encoding="utf-8") == "same\n"


def test_a_hidden_copy_is_not_written_over_the_file_a_merge_brought(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r")
    task_branch(repo, {"Docs/Reports/042.md": "same\n"})
    write(repo / "Docs/Reports/042.md", "same\n")
    hidden = hide_untracked_copies(repo, "task/042-x", RELS)
    git(repo, "merge", "-q", "--ff-only", "task/042-x")
    write(repo / "Docs/Reports/042.md", "edited after the merge\n")
    show_untracked_copies(repo, hidden)
    assert (repo / "Docs/Reports/042.md").read_text(encoding="utf-8") == "edited after the merge\n"
