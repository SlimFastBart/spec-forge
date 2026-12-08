"""Redo of an unmerged task and the planner files of a stacked branch (DECISIONS 098).

Port of Move-RejectedTask and Add-StackedPlannerFiles (core/merge_lib.ps1). A rejected task branch is renamed, never
deleted; stacked branches that contain its tip are sent back to todo.
"""

from __future__ import annotations

import re
import subprocess
from datetime import datetime
from pathlib import Path
from typing import NamedTuple

from spec_forge.job_review import git_lines
from spec_forge.merge_carry import restore_branch_file, restore_task_data_files
from spec_forge.merge_rules import DataRels, like, merge_queue_text
from spec_forge.merge_state import branch_merged, task_branch_name
from spec_forge.queue_write import read_queue_rows, set_queue_row


class RejectResult(NamedTuple):
    renamed: str
    dependents: list[str]


def _git(root: Path, *args: str) -> int:
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, check=False).returncode


def move_rejected_task(root: Path, num: str, rels: DataRels, now: datetime, spec_rel: str = "") -> RejectResult:
    """Redo of an unmerged task: its branch is renamed rejected/NNN-... (a second one gets a time suffix) after its spec
    is brought back from it. Rows of tasks stacked on it (their branch contains its tip) go to todo with the note
    'rebuild: NNN was redone'. A merged task or none: no change."""
    branch = task_branch_name(root, num)
    if not branch or branch_merged(root, branch, "HEAD"):
        return RejectResult("", [])
    if spec_rel:
        restore_branch_file(root, branch, spec_rel)
    tip = next(iter(git_lines(root, "rev-parse", branch)), "")
    dependents: list[str] = []
    for other in git_lines(root, "for-each-ref", "--format=%(refname:short)", "refs/heads/task/"):
        found = re.match(r"^task/(\d{3})-", other)
        if not other or other == branch or not found:
            continue
        if _git(root, "merge-base", "--is-ancestor", tip, other) == 0:
            dependents.append(found.group(1))
    target = f"rejected/{branch[5:]}"
    if git_lines(root, "for-each-ref", "--format=%(refname)", f"refs/heads/{target}"):
        target += "-" + now.strftime("%Y%m%d%H%M%S")
    if _git(root, "branch", "-m", branch, target) != 0:
        raise RuntimeError(f"could not rename {branch} to {target}")
    tasks_dir = root / rels.tasks
    log = root / rels.reports / "housekeeping.log"
    for dep in dependents:
        restore_task_data_files(root, dep, rels)  # the row reader and writer need the spec in the worktree
        row = next((r for r in read_queue_rows(tasks_dir).rows if r.num == dep), None)
        if row:
            set_queue_row(tasks_dir, log, now, dep, row.file, "todo", "", f"rebuild: {num} was redone")
    return RejectResult(target, dependents)


def add_stacked_planner_files(root: Path, num: str, from_ref: str, rels: DataRels) -> str:
    """A stacked task branch (made from an unmerged dependency's branch) gets the task's spec and QUEUE row from
    `from_ref` (the batch branch) as one planner commit, so the builder always sees its spec. Returns a note ('' =
    nothing was missing)."""
    paths: list[str] = []
    listing = git_lines(root, "-c", "core.quotepath=off", "ls-tree", "--name-only", from_ref, "--", f"{rels.tasks}/")
    for path in (p for p in listing if p and like(p.rsplit("/", 1)[-1], f"{num}-*.md")):
        if _git(root, "cat-file", "-e", f"HEAD:{path}") == 0:
            continue
        if _git(root, "checkout", "-q", from_ref, "--", path) == 0:
            paths.append(path)
    queue_rel = f"{rels.tasks}/QUEUE.md"
    queue = root / queue_rel
    shown = subprocess.run(
        ["git", "-C", str(root), "show", f"{from_ref}:{queue_rel}"], capture_output=True, text=True, check=False
    )
    from_queue = "\n".join(shown.stdout.splitlines()) if shown.returncode == 0 else ""
    if re.search(rf"^\|\s*{re.escape(num)}\s*\|", from_queue, re.MULTILINE) and queue.exists():
        current = queue.read_text(encoding="utf-8-sig")
        merged = merge_queue_text(current, from_queue, [num])
        if merged != current.replace("\r", ""):
            queue.write_bytes(merged.encode("utf-8"))
            _git(root, "add", "--", queue_rel)
            paths.append(queue_rel)
    if not paths:
        return ""
    message = f"chore: planner files ({num} spec and row, stacked)"
    if _git(root, "commit", "-q", "-m", message, "--", *paths) == 0:
        return f"stacked branch: planner files from {from_ref}: {', '.join(paths)}"
    return f"stacked branch: planner commit failed for {', '.join(paths)}"
