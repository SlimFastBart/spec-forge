"""The branch plan of a task: spec words, base branch, brief line, stacked bases, merge mode (DECISIONS 087).

Port of the pure and read-only parts of core/branch_lib.ps1 and the merge mode of core/merge_lib.ps1. A spec header may
carry `Base: <branch>` (built from that branch, merged back there) and `Trial: yes` (built from the base branch, never
merged). A spec without them is Normal: built from the base branch and merged there. Git is only read; the settings
file path and the tasks folders are arguments.
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, NamedTuple

from spec_forge.job_review import git_lines
from spec_forge.settings import read_agent_settings

_BRANCH_NAME = re.compile(r"[A-Za-z0-9._/-]+")
_WORKING_PREFIXES = ("task", "rejected", "trial", "stale")
_BASE_WORD = re.compile(r"\bBase:\s*([A-Za-z0-9._/-]+)", re.IGNORECASE)
_TRIAL_WORD = re.compile(r"\bTrial:\s*yes\b", re.IGNORECASE)
_DEPENDS = re.compile(
    r"^Status:.*?\bDepends on:\s*([\d,\s]+?)(?:\s{2,}|\s*$|\s+[A-Z][a-z]+:)", re.IGNORECASE | re.MULTILINE
)
_MERGE_NOW = re.compile(r"^Status:.*\bMerge:\s*now\b", re.IGNORECASE | re.MULTILINE)


@dataclass(frozen=True)
class BranchPlan:
    """Where a task builds from (base), where it lands ('' = nowhere, a trial), and whether Base: words were set."""

    base: str
    lands: str
    trial: bool
    own: bool


class StartPoint(NamedTuple):
    start: str
    error: str


def get_spec_branch(spec_text: str) -> tuple[str, bool]:
    """(base, trial) from the Status: line in the first 8 lines. base '' = the base branch setting."""
    for line in re.split(r"\r?\n", spec_text)[:8]:
        if not re.match(r"Status:", line, re.IGNORECASE):
            continue
        base = _BASE_WORD.search(line)
        return (base.group(1) if base else "", _TRIAL_WORD.search(line) is not None)
    return ("", False)


def branch_pill(base: str, trial: bool) -> str:
    """The pill text of a task's branch choice ('' = Normal)."""
    if trial:
        return "trial"
    return f"base: {base}" if base else ""


def base_branch(root: Path, settings_file: Path) -> str:
    """The base branch: the setting, else the checked-out auto/ branch, else the newest auto/ branch, else ''."""
    setting = read_agent_settings(settings_file).base_branch
    if setting:
        return setting
    head = next(iter(git_lines(root, "rev-parse", "--abbrev-ref", "HEAD")), "")
    if head.lower().startswith("auto/"):
        return head
    newest = git_lines(
        root, "for-each-ref", "--sort=-committerdate", "--count=1", "--format=%(refname:short)", "refs/heads/auto/"
    )
    return newest[0] if newest else ""


def is_batch_branch(name: str, settings_file: Path) -> bool:
    """True when name is the batch branch: the base_branch setting, or (no setting) any auto/ branch."""
    if not name or name == "HEAD":
        return False
    setting = read_agent_settings(settings_file).base_branch
    if setting:
        return name == setting
    return name.lower().startswith("auto/")


def worktree_of(root: Path, name: str) -> str:
    """The other worktree that has branch name checked out ('' = none; the worktree of root itself does not count)."""
    me = os.path.abspath(root).rstrip("\\/")
    path = ""
    for line in git_lines(root, "worktree", "list", "--porcelain"):
        if line.startswith("worktree "):
            path = line[9:]
        elif line == f"branch refs/heads/{name}" and os.path.abspath(path).rstrip("\\/") != me:
            return path
    return ""


def check_base_branch_name(root: Path, name: str) -> tuple[bool, str]:
    """Is name usable as a task's own base? A local branch, not task/ rejected/ trial/ stale/, not checked out in
    another worktree. Never creates a branch. Returns (ok, message)."""
    if not _BRANCH_NAME.fullmatch(name):
        return (False, f"'{name}' is not a branch name")
    for prefix in _WORKING_PREFIXES:
        if name.lower().startswith(f"{prefix}/"):
            return (False, f"'{name}' is a {prefix}/ branch, pick a real base branch")
    if not git_lines(root, "rev-parse", "-q", "--verify", f"refs/heads/{name}"):
        return (False, f"no local branch '{name}'")
    elsewhere = worktree_of(root, name)
    if elsewhere:
        return (False, f"'{name}' is checked out elsewhere ({elsewhere}), it cannot be merged into")
    return (True, f"'{name}' ok")


def base_branch_choices(root: Path) -> list[str]:
    """Local branches the Branch block offers (no task/ rejected/ trial/ stale/ ones)."""
    names = git_lines(root, "for-each-ref", "--format=%(refname:short)", "refs/heads/")
    return [n for n in names if n and not re.match(r"^(task|rejected|trial|stale)/", n)]


def task_branch_plan(root: Path, spec_text: str, settings_file: Path) -> BranchPlan:
    """The branch plan of a task: where it builds from, where it lands, trial, own."""
    base, trial = get_spec_branch(spec_text)
    chosen = base or base_branch(root, settings_file)
    return BranchPlan(chosen, "" if trial else chosen, trial, bool(base))


def format_branch_brief_line(plan: BranchPlan, stack: str = "") -> str:
    """The brief's branch line: base, stack, landing."""
    if not plan.base:
        plan = BranchPlan("the batch branch", "" if plan.trial else "the batch branch", plan.trial, plan.own)
    stacked = f" (stacked: the task branch starts from {stack}, the unmerged dependency)" if stack else ""
    line = f"Base: {plan.base}{stacked}."
    if plan.trial:
        return (
            f"{line} Lands in: nowhere (trial: Mark completed only records the mark and renames the branch "
            "trial/NNN-...; it never merges)."
        )
    follows = ", the merge target follows" if not plan.own else ""
    return f"{line} Lands in: {plan.lands} (the owner's Mark completed merges the task branch there{follows})."


def spec_deps_text(spec_text: str) -> str:
    """The Depends on: value of a spec header ('' = none)."""
    match = _DEPENDS.search(spec_text)
    return match.group(1).strip() if match else ""


def task_spec_text(tasks_dir: Path, num: str) -> str:
    """The spec text of task num in the tasks folder ('' when none)."""
    if not re.fullmatch(r"\d{3}", num) or not tasks_dir.is_dir():
        return ""
    found = sorted(p for p in tasks_dir.glob(f"{num}-*.md") if p.is_file())
    return found[0].read_text(encoding="utf-8") if found else ""


def any_spec_text(root: Path, tasks_dir: Path, tasks_rel: str, num: str) -> str:
    """The spec text of task num: the worktree, else its task (or trial) branch ('' = none)."""
    text = task_spec_text(tasks_dir, num)
    if text or not re.fullmatch(r"\d{3}", num):
        return text
    branches = git_lines(
        root, "for-each-ref", "--format=%(refname:short)", f"refs/heads/task/{num}-*", f"refs/heads/trial/{num}-*"
    )
    for branch in branches:
        listing = git_lines(root, "-c", "core.quotepath=off", "ls-tree", "--name-only", branch, f"{tasks_rel}/")
        spec = next((f for f in listing if re.search(rf"/{num}-[^/]*\.md$", f)), "")
        if spec:
            return "\n".join(git_lines(root, "show", f"{branch}:{spec}"))
    return ""


def base_conflict(root: Path, spec_text: str, deps: str, settings_file: Path, tasks_dir: Path, tasks_rel: str) -> str:
    """Stacked tasks: the message when a dependency names another base than the task itself ('' = none)."""
    mine = task_branch_plan(root, spec_text, settings_file).base
    for dep in re.findall(r"\d{3}", deps):
        dep_text = any_spec_text(root, tasks_dir, tasks_rel, dep)
        if not dep_text:
            continue
        theirs = task_branch_plan(root, dep_text, settings_file).base
        if theirs != mine:
            return f"dependency {dep} builds on '{theirs}', this task on '{mine}': stacked tasks need the same base"
    return ""


def job_start_point(
    root: Path, spec_text: str, deps: str, settings_file: Path, stack_base: Callable[[Path, str, str], str]
) -> StartPoint:
    """Job start: the start ref of the task branch (the unmerged dependency's branch, else the task's base when it is
    not the checkout, else '' = HEAD) and an error when its Base: fails check_base_branch_name (the job is not started).
    `stack_base(root, deps, base)` is the dependency lookup of the merge library."""
    plan = task_branch_plan(root, spec_text, settings_file)
    if plan.own:
        ok, message = check_base_branch_name(root, plan.base)
        if not ok:
            return StartPoint("", f"Base: {message}")
    head = next(iter(git_lines(root, "rev-parse", "--abbrev-ref", "HEAD")), "")
    elsewhere = bool(plan.base) and plan.base != head
    stacked = stack_base(root, deps, plan.base if elsewhere else "HEAD")
    if stacked:
        return StartPoint(stacked, "")
    if elsewhere and git_lines(root, "rev-parse", "-q", "--verify", f"refs/heads/{plan.base}"):
        return StartPoint(plan.base, "")
    return StartPoint("", "")


def merge_mode_of(settings_text: str, spec_text: str = "") -> str:
    """'immediate' when the spec header says `Merge: now` or the merge_mode setting is immediate, else 'on-complete'
    (also for a missing or broken settings file)."""
    if _MERGE_NOW.search(spec_text):
        return "immediate"
    try:
        data: Any = json.loads(settings_text) if settings_text else {}
    except json.JSONDecodeError:
        return "on-complete"
    if isinstance(data, dict) and data.get("merge_mode") == "immediate":
        return "immediate"
    return "on-complete"


def merge_mode(root: Path, num: str, settings_file: Path, tasks_dir: Path) -> str:
    """The merge mode of task num: the settings file plus the spec header of the worktree. `root` is kept so the
    function fits HousekeepingDeps.merge_mode with a lambda."""
    _ = root
    settings = settings_file.read_text(encoding="utf-8") if settings_file.exists() else ""
    return merge_mode_of(settings, task_spec_text(tasks_dir, num))
