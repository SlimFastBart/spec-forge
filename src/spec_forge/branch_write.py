"""Branch library, part 2: the write operations (DECISIONS 095).

Port of Set-SpecBranchWords, Merge-IntoBranch, Complete-TrialTask, Set-TaskBranchChoice, Set-MasterAsBase and
Set-BaseBranchSetting (core/branch_lib.ps1). Branches that are not checked out only move by ref; a merge that needs a
tree is made in a temp worktree that is always removed. Paths and settings are arguments.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import NamedTuple

from spec_forge.branch_plan import (
    base_conflict,
    branch_pill,
    check_base_branch_name,
    get_spec_branch,
    is_batch_branch,
    spec_deps_text,
)
from spec_forge.completed_marks import add_completed_mark
from spec_forge.job_review import git_lines
from spec_forge.merge_carry import switch_with_carry
from spec_forge.merge_rules import read_settings_dict


@dataclass
class CompleteResult:
    """The result shape of every Mark completed flow."""

    ok: bool
    code: int
    msg: str
    merged: bool = False
    files: list[str] = field(default_factory=list)
    trial: bool = False
    release: str = ""
    card: dict[str, object] | None = None
    worktree: bool = False
    warnings: list[str] = field(default_factory=list)


class IntoResult(NamedTuple):
    ok: bool
    msg: str
    files: list[str] = []  # noqa: RUF012


class SimpleResult(NamedTuple):
    ok: bool
    code: int
    msg: str


class ChoiceResult(NamedTuple):
    ok: bool
    code: int
    msg: str
    warning: str = ""


def _git(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(root), *args], capture_output=True, text=True, encoding="utf-8", errors="replace", check=False
    )


def set_spec_branch_words(spec_text: str, base: str, trial: bool) -> str:
    """The spec with the Base: / Trial: words of its Status: line set (base '' and trial False = Normal: both
    removed). No Status: line in the first 8 lines = unchanged."""
    lines = spec_text.split("\n")
    for i, line in enumerate(lines[:8]):
        if not re.match(r"Status:", line, re.IGNORECASE):
            continue
        cr = line.endswith("\r")
        head = line.rstrip("\r")
        head = re.sub(r"\s*\bBase:\s*[A-Za-z0-9._/-]+", "", head, flags=re.IGNORECASE)
        head = re.sub(r"\s*\bTrial:\s*\S+", "", head, flags=re.IGNORECASE)
        if base:
            head += f"   Base: {base}"
        if trial:
            head += "   Trial: yes"
        lines[i] = head + ("\r" if cr else "")
        break
    return "\n".join(lines)


def merge_into_branch(root: Path, num: str, branch: str, into: str, temp_dir: Path | None = None) -> IntoResult:
    """Merge task branch into `into`, which is not checked out in root: a fast-forward is a ref move, else a 'Merge task
    NNN' commit made in a temp worktree. A conflict is aborted; `into` stays where it was."""
    tip = _git(root, "rev-parse", into).stdout.strip()
    if _git(root, "merge-base", "--is-ancestor", into, branch).returncode == 0:
        target = _git(root, "rev-parse", branch).stdout.strip()
        moved = _git(root, "update-ref", f"refs/heads/{into}", target, tip).returncode == 0
        return IntoResult(moved, f"merged into {into} (fast-forward)")
    wt = (temp_dir or Path(tempfile.gettempdir())) / f"task-merge-{num}-{os.getpid()}"
    if _git(root, "worktree", "add", "-q", str(wt), into).returncode != 0:
        return IntoResult(False, f"could not open {into} in a temp worktree")
    merged = _git(wt, "merge", "-q", "--no-ff", "-m", f"Merge task {num}", branch)
    files: list[str] = []
    if merged.returncode != 0:
        files = [p for p in git_lines(wt, "diff", "--name-only", "--diff-filter=U") if p]
        _git(wt, "merge", "--abort")
    _git(root, "worktree", "remove", "--force", str(wt))
    _git(root, "worktree", "prune")
    if merged.returncode != 0:
        why = (
            f"conflicts in: {', '.join(files)}" if files else re.sub(r"\s+", " ", merged.stdout + merged.stderr).strip()
        )
        return IntoResult(False, f"merge of {branch} into {into} refused, nothing changed: {why}", files)
    return IntoResult(True, f"merged into {into}")


def complete_trial_task(root: Path, num: str, branch: str, reports_dir: Path, now: datetime) -> CompleteResult:
    """Mark completed of a trial: the mark only; task/NNN-x is renamed trial/NNN-x (never deleted), nothing merged."""
    msg = f"{num} is a trial: marked, nothing merged"
    if branch.lower().startswith("task/"):
        target = "trial/" + branch[5:]
        renamed = _git(root, "branch", "-m", branch, target).returncode == 0
        msg += f", branch renamed {target}" if renamed else f", rename of {branch} failed"
    line = add_completed_mark(reports_dir, num, "COMPLETED", now)
    return CompleteResult(True, 200, f"{line}; {msg}" if line else msg, trial=True)


def set_base_branch_setting(settings_file: Path, name: str) -> None:
    """Write base_branch into the settings file, every other field kept (atomic: temp file, then replace)."""
    data = read_settings_dict(settings_file)
    data["base_branch"] = name
    settings_file.parent.mkdir(parents=True, exist_ok=True)
    tmp = settings_file.with_name(f"{settings_file.name}.{os.getpid()}.tmp")
    tmp.write_bytes(json.dumps(data, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))
    os.replace(tmp, settings_file)


def set_master_as_base(
    root: Path, settings_file: Path, kinds: Mapping[str, Sequence[str]], running: str = ""
) -> SimpleResult:
    """Make master the base branch: refused while a job runs, off the batch branch, without master or when master has
    its own commits; else master is fast-forwarded to the batch tip, the checkout switches to it and the setting is
    saved."""

    def no(reason: str) -> SimpleResult:
        return SimpleResult(False, 409, f"{reason}; nothing changed")

    if running:
        return no(f"a job is running ({running}), try again after it")
    head = next(iter(git_lines(root, "rev-parse", "--abbrev-ref", "HEAD")), "")
    if head.lower() == "master":
        return no("master is checked out already")
    if not is_batch_branch(head, settings_file):
        return no(f"the checkout is on '{head}', not on the batch branch")
    master = next(iter(git_lines(root, "rev-parse", "-q", "--verify", "refs/heads/master")), "")
    if not master:
        return no("no local branch master")
    if _git(root, "merge-base", "--is-ancestor", master, "HEAD").returncode != 0:
        return no(f"master has its own commits that are not on {head}, it cannot fast-forward")
    tip = next(iter(git_lines(root, "rev-parse", "HEAD")), "")
    if master != tip and _git(root, "update-ref", "refs/heads/master", tip, master).returncode != 0:
        return no("the ref move failed")
    switched = switch_with_carry(root, "master", kinds)
    if not switched.ok:
        return SimpleResult(
            False,
            409,
            f"master fast-forwarded to {tip[:7]} but the switch failed ({', '.join(switched.files)}); "
            "setting not changed",
        )
    set_base_branch_setting(settings_file, "master")
    return SimpleResult(
        True, 200, f"master fast-forwarded to {tip[:7]}, checked out, and is now the base branch (was {head})"
    )


def set_task_branch_choice(
    root: Path,
    num: str,
    choice: str,
    base: str,
    running: str,
    tasks_dir: Path,
    tasks_rel: str,
    settings_file: Path,
) -> ChoiceResult:
    """The Branch block of the task window: choice is normal | based | trial; a based choice is validated. Refused
    while that task runs. Writes the spec's header words."""
    if not re.fullmatch(r"\d{3}", num):
        raise ValueError(f"bad task '{num}'")
    if choice not in ("normal", "based", "trial"):
        return ChoiceResult(False, 400, f"unknown choice '{choice}' (normal, based or trial)")
    if running == num:
        return ChoiceResult(False, 409, f"{num} is running; change its branch after the job")
    base = base.strip()
    if choice == "based":
        ok, why = check_base_branch_name(root, base)
        if not ok:
            return ChoiceResult(False, 409, f"{why}; nothing saved")
    else:
        base = ""
    spec = next(iter(sorted(tasks_dir.glob(f"{num}-*.md"))), None)
    if spec is None:
        return ChoiceResult(False, 404, f"no spec for {num}")
    new = set_spec_branch_words(spec.read_text(encoding="utf-8-sig"), base, choice == "trial")
    spec.write_bytes(new.encode("utf-8"))
    warning = base_conflict(root, new, spec_deps_text(new), settings_file, tasks_dir, tasks_rel)
    words = "normal" if choice == "normal" else branch_pill(*get_spec_branch(new))
    return ChoiceResult(True, 200, f"{num} saved: {words}", warning)
