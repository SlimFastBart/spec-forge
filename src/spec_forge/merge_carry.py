"""Carry files: bookkeeping files that must not block a merge or a switch (DECISIONS 091).

Port of Split-GitOutput, Save-CarryFiles, Restore-CarryFiles, Switch-WithCarry, Restore-BranchFile, Get-DataRels,
Restore-TaskDataFiles, Hide-UntrackedCopies, Show-UntrackedCopies and Write-PathBytes of core/merge_lib.ps1.
Before a merge of, or a switch to, a ref every dirty path the ref changes is looked at: a path of a known kind is
carried (bytes saved, a tracked file restored from HEAD, an untracked one moved aside), any other is an owner file
and blocks.
"""

from __future__ import annotations

import re
import subprocess
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import NamedTuple

from spec_forge.job_review import git_lines
from spec_forge.merge_rules import (
    DataRels,
    add_missing_queue_rows,
    like,
    merge_queue_text,
    merge_union_text,
    path_kind_of,
)
from spec_forge.merge_state import branch_merged, task_branch_name

_WARNING = re.compile(r"^warning:|(CR)?LF will be replaced by")


@dataclass(frozen=True)
class Carried:
    kind: str
    untracked: bool
    data: bytes | None
    blob: str


@dataclass
class CarryResult:
    saved: dict[str, Carried] = field(default_factory=dict)
    blocked: list[str] = field(default_factory=list)


class SwitchResult(NamedTuple):
    ok: bool
    files: list[str]
    lines: list[str]


def split_git_output(lines: Sequence[str]) -> tuple[list[str], list[str]]:
    """Git output lines split into warnings (`warning: ...`, the CRLF/LF notes) and the real error lines."""
    warnings: list[str] = []
    errors: list[str] = []
    for line in lines:
        text = line.strip()
        if not text:
            continue
        (warnings if _WARNING.search(text) else errors).append(text)
    return warnings, errors


def write_path_bytes(file: Path, data: bytes) -> None:
    """Write data to file, creating its folder first (git drops a folder it emptied during a merge)."""
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_bytes(data)


def _run(root: Path, *args: str) -> tuple[int, list[str]]:
    done = subprocess.run(
        ["git", "-C", str(root), *args], capture_output=True, text=True, encoding="utf-8", errors="replace", check=False
    )
    return done.returncode, (done.stdout + done.stderr).splitlines()


def _status_entries(root: Path) -> list[tuple[str, str]]:
    """(status code, path) of every dirty path: untracked files one by one, no rename pairs."""
    done = subprocess.run(
        ["git", "-C", str(root), "-c", "core.quotepath=off", "status", "--porcelain=v1", "-uall", "--no-renames", "-z"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    return [(part[:2], part[3:]) for part in done.stdout.split("\0") if len(part) > 3]


def save_carry_files(root: Path, ref: str, kinds: Mapping[str, Sequence[str]], merge: bool = False) -> CarryResult:
    """Before a merge of (merge=True: what ref brings since the merge base) or a switch to `ref`: carry the dirty files
    ref changes. Returns what was saved and the owner files that block."""
    result = CarryResult()
    args = ["-c", "core.quotepath=off", "diff", "--name-only", "--no-renames", f"HEAD...{ref}" if merge else "HEAD"]
    incoming = {p for p in git_lines(root, *args, *([] if merge else [ref])) if p}
    for code, path in _status_entries(root):
        if path not in incoming:
            continue  # git leaves it alone
        kind = path_kind_of(path, kinds)
        if not kind:
            result.blocked.append(path)
            continue
        file = root / path
        blob = next(iter(git_lines(root, "rev-parse", "-q", "--verify", f"HEAD:{path}")), "")
        untracked = code == "??"
        result.saved[path] = Carried(kind, untracked, file.read_bytes() if file.is_file() else None, blob)
        if untracked:
            file.unlink()
        else:
            subprocess.run(
                ["git", "-C", str(root), "checkout", "-q", "HEAD", "--", path], capture_output=True, check=False
            )
    return result


def restore_carry_files(root: Path, carry: CarryResult, nums: Sequence[str] = ()) -> list[str]:
    """After the merge or switch (or after a refusal): a carried file comes back as it was when git did not change it;
    else union files get the line union, QUEUE.md the carried file with the merging task's row (nums[0]) from the new
    version, and the rest (generated, a stub report) keeps the new version. Returns the paths whose copy was dropped."""
    dropped: list[str] = []
    for path, saved in carry.saved.items():
        file = root / path
        if saved.untracked:
            if file.exists():
                dropped.append(path)
            elif saved.data is not None:
                write_path_bytes(file, saved.data)
            continue
        now = next(iter(git_lines(root, "rev-parse", "-q", "--verify", f"HEAD:{path}")), "")
        if now == saved.blob:
            if saved.data is None:
                file.unlink(missing_ok=True)
            else:
                write_path_bytes(file, saved.data)
            continue
        current = file.read_text(encoding="utf-8-sig") if file.exists() else ""
        mine = saved.data.decode("utf-8", "replace").lstrip("﻿") if saved.data is not None else ""
        if saved.kind == "union":
            file.write_bytes(merge_union_text(current, mine, path).encode("utf-8"))
        elif like(path, "*Tasks/QUEUE.md") and mine:
            merged = add_missing_queue_rows(merge_queue_text(mine, current, list(nums)), current)
            file.write_bytes(merged.encode("utf-8"))
        else:
            dropped.append(path)
    return dropped


def switch_with_carry(root: Path, target: str, kinds: Mapping[str, Sequence[str]]) -> SwitchResult:
    """git switch to `target`; when git refuses, the known-kind files are carried and the switch is tried once more.
    Returns ok, what still blocks and the git output."""
    code, lines = _run(root, "switch", "-q", target)
    if code == 0:
        return SwitchResult(True, [], lines)
    carry = save_carry_files(root, target, kinds)
    code, again = _run(root, "switch", "-q", target)
    restore_carry_files(root, carry)
    if code == 0:
        return SwitchResult(True, [], [f"carried: {', '.join(carry.saved)}", *again])
    files = [line.strip() for line in again if re.match(r"^\s+\S", line)]
    return SwitchResult(False, files or split_git_output(again)[1], again)


def restore_branch_file(root: Path, branch: str, rel: str) -> None:
    """Write repo-relative file `rel` from `branch` into the worktree when it is missing there (an unmerged commit
    holds it); the index is not touched, so the file stays untracked."""
    if not branch or not rel or (root / rel).exists():
        return
    subprocess.run(
        ["git", "-C", str(root), "restore", f"--source={branch}", "--worktree", "--", rel.replace("\\", "/")],
        capture_output=True,
        check=False,
    )


def _data_rels(rels: DataRels) -> list[str]:
    return [rels.tasks, rels.reports]


def restore_task_data_files(root: Path, num: str, rels: DataRels) -> list[str]:
    """After a job of task num went back to the batch branch: the spec, report and other data files its unmerged commit
    added come back into the worktree (untracked), so the QUEUE row stays valid. Returns the restored paths."""
    branch = task_branch_name(root, num)
    if not branch or branch_merged(root, branch, "HEAD"):
        return []
    added = git_lines(
        root,
        "-c",
        "core.quotepath=off",
        "diff",
        "--name-only",
        "--diff-filter=A",
        f"HEAD...{branch}",
        "--",
        *_data_rels(rels),
    )
    restored: list[str] = []
    for path in (p for p in added if p):
        if not (root / path).exists():
            restore_branch_file(root, branch, path)
            restored.append(path)
    return restored


def hide_untracked_copies(root: Path, ref: str, rels: DataRels) -> dict[str, bytes]:
    """Before a merge of / switch to `ref`: untracked worktree files that ref adds with the same content (copies written
    by restore_task_data_files) would make git refuse; they are taken out (bytes kept). Returns path -> bytes."""
    saved: dict[str, bytes] = {}
    added = git_lines(
        root, "-c", "core.quotepath=off", "diff", "--name-only", "--diff-filter=A", "HEAD", ref, "--", *_data_rels(rels)
    )
    for path in (p for p in added if p):
        file = root / path
        if not file.is_file():
            continue
        local = next(iter(git_lines(root, "hash-object", "--", path)), "")
        wanted = next(iter(git_lines(root, "rev-parse", f"{ref}:{path}")), "")
        if local != wanted:
            continue  # differs: git names it
        saved[path] = file.read_bytes()
        file.unlink()
    return saved


def show_untracked_copies(root: Path, saved: Mapping[str, bytes]) -> None:
    """Put back the hidden copies the merge or switch did not bring."""
    for path, data in saved.items():
        if not (root / path).exists():
            write_path_bytes(root / path, data)
