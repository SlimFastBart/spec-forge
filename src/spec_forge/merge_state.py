"""Merge state: dirty paths, job start snapshot, commit plan, unmerged task branches, stacked builds (DECISIONS 088).

Port of the file and git level functions of core/merge_lib.ps1. Git is only read. Data folders are a DataRels value and
the settings file is an argument.
"""

from __future__ import annotations

import hashlib
import re
import subprocess
from collections.abc import Sequence
from pathlib import Path

from spec_forge.branch_plan import task_spec_text
from spec_forge.job_review import git_lines
from spec_forge.merge_rules import (
    CommitSelection,
    DataRels,
    default_path_kinds,
    read_path_kinds,
    read_settings_dict,
    select_commit_paths,
    select_narrow_files,
    string_list,
)


def dirty_paths(root: Path) -> list[str]:
    """The dirty paths of the working tree ('/' separators, untracked files one by one, no rename pairs)."""
    done = subprocess.run(
        ["git", "-C", str(root), "-c", "core.quotepath=off", "status", "--porcelain=v1", "-uall", "--no-renames", "-z"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    if done.returncode != 0:
        return []
    return [part[3:] for part in done.stdout.split("\0") if len(part) > 3]


def path_hash(root: Path, rel: str) -> str:
    """SHA1 of a worktree file in upper case ('missing' when it is gone)."""
    path = root / rel
    if not path.is_file():
        return "missing"
    return hashlib.sha1(path.read_bytes(), usedforsecurity=False).hexdigest().upper()


def save_dirty_at_start(root: Path, reports_dir: Path, num: str) -> None:
    """The job start snapshot dirty-at-start-NNN.txt: `hash<TAB>path` per dirty path, written even when clean."""
    lines = [f"{path_hash(root, p)}\t{p}" for p in dirty_paths(root)]
    reports_dir.mkdir(parents=True, exist_ok=True)
    (reports_dir / f"dirty-at-start-{num}.txt").write_bytes(("\n".join(lines) + "\n").encode("utf-8"))


def read_dirty_at_start(reports_dir: Path, num: str) -> dict[str, str] | None:
    """path -> hash of the snapshot; None when there is none (old jobs: everything dirty is committed as before)."""
    file = reports_dir / f"dirty-at-start-{num}.txt"
    if not file.exists():
        return None
    snapshot: dict[str, str] = {}
    for line in file.read_text(encoding="utf-8").splitlines():
        digest, _, path = line.partition("\t")
        if path:
            snapshot[path] = digest
    return snapshot


def planner_paths(settings_file: Path, rels: DataRels) -> list[str]:
    """Planner-owned path prefixes: the `planner_paths` setting, default Art/, Docs/Design/ and the tasks folder."""
    configured = read_settings_dict(settings_file).get("planner_paths")
    if configured is not None:
        return string_list(configured)
    return ["Art/", "Docs/Design/", f"{rels.tasks}/"]


def commit_plan(root: Path, num: str, settings_file: Path, rels: DataRels) -> CommitSelection:
    """select_commit_paths on the worktree of root for task num."""
    tracked = [p for p in git_lines(root, "-c", "core.quotepath=off", "ls-files", "--", "Tests") if p]
    kinds = read_path_kinds(settings_file, default_path_kinds(rels))
    return select_commit_paths(
        dirty_paths(root),
        read_dirty_at_start(root / rels.reports, num),
        lambda p: path_hash(root, p),
        planner_paths(settings_file, rels),
        task_spec_text(root / rels.tasks, num),
        rels,
        kinds["ephemeral"],
        num,
        tracked,
    )


def narrow_changed_files(root: Path, from_commit: str, settings_file: Path, rels: DataRels) -> list[str]:
    """The files a narrow verify tests in root for the job that started at commit `from_commit` (the task number comes
    from the task/NNN- branch, for dirty-at-start-NNN.txt)."""
    head = next(iter(git_lines(root, "rev-parse", "--abbrev-ref", "HEAD")), "")
    match = re.match(r"^task/(\d{3})-", head)
    committed = git_lines(root, "diff", "--name-only", from_commit, "HEAD")
    kinds = read_path_kinds(settings_file, default_path_kinds(rels))
    return select_narrow_files(
        committed, commit_plan(root, match.group(1) if match else "", settings_file, rels).add, kinds
    )


def set_merge_refusal(reports_dir: Path, num: str, message: str) -> None:
    """refusal-NNN.txt keeps the last Mark completed refusal of task num (the report page shows it)."""
    try:
        reports_dir.mkdir(parents=True, exist_ok=True)
        (reports_dir / f"refusal-{num}.txt").write_bytes(message.encode("utf-8"))
    except OSError:
        pass


def read_merge_refusal(reports_dir: Path, num: str) -> str:
    """The last refusal text of task num, '' when none (a merge removes the file)."""
    file = reports_dir / f"refusal-{num}.txt"
    if re.fullmatch(r"\d{3}", num) and file.exists():
        return file.read_text(encoding="utf-8").strip()
    return ""


def task_branch_name(root: Path, num: str) -> str:
    """The task branch task/NNN-* of num ('' when none). Only a root that is itself a checkout (a .git folder or file)
    counts: a test root inside another repo never sees, merges or renames its branches."""
    if not re.fullmatch(r"\d{3}", num) or not (root / ".git").exists():
        return ""
    return next(
        (b for b in git_lines(root, "for-each-ref", "--format=%(refname:short)", f"refs/heads/task/{num}-*") if b), ""
    )


def branch_merged(root: Path, branch: str, into: str = "HEAD") -> bool:
    """True when branch is an ancestor of `into` (merged); a missing branch counts as merged (nothing to merge)."""
    if not branch:
        return True
    done = subprocess.run(
        ["git", "-C", str(root), "merge-base", "--is-ancestor", branch, into], capture_output=True, check=False
    )
    return done.returncode == 0


def unmerged_task_nums(root: Path, into: str = "HEAD") -> list[str]:
    """Task numbers of the task branches not merged into `into` (one git call)."""
    if not (root / ".git").exists():
        return []
    names = git_lines(
        root, "--no-optional-locks", "branch", "--no-merged", into, "--format=%(refname:short)", "--list", "task/*"
    )
    return [m.group(1) for m in (re.match(r"^task/(\d{3})-", n) for n in names) if m]


def merge_state(num: str, unmerged: Sequence[str]) -> str:
    """The merge pill of an In Review task: 'unmerged' when num is in `unmerged`, else 'merged'."""
    return "unmerged" if num in unmerged else "merged"


def stack_base(root: Path, deps: str, batch: str = "HEAD") -> str:
    """Stacked builds: the start point of a new task branch whose spec depends on deps ('257, 256'): the branch of the
    first dependency that is not merged into `batch`, else '' (start from the batch tip as before)."""
    for dep in re.findall(r"\d{3}", deps):
        branch = task_branch_name(root, dep)
        if branch and not branch_merged(root, branch, batch):
            return branch
    return ""
