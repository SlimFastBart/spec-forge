"""Release: the merge target and the release branch that follows the batch tip (DECISIONS 090).

Port of Move-ReleaseBranch, Invoke-ReleaseFollow, Test-MergeTargetBranch, Move-TargetToBatch, Get-MergeTargetInfo and
Read-ReleaseState of core/merge_lib.ps1. The release branch moves by fast-forward only (update-ref, the worktree is
untouched); its old commit is tagged once; a push is plain and never forced.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path
from typing import NamedTuple

from spec_forge.branch_plan import base_branch, is_batch_branch
from spec_forge.job_review import git_lines
from spec_forge.settings import AgentSettings, read_agent_settings

_BRANCH_NAME = re.compile(r"[A-Za-z0-9._/-]+")


class ReleaseResult(NamedTuple):
    state: str
    text: str


class MoveResult(NamedTuple):
    ok: bool
    code: int
    msg: str
    state: str = ""


class TargetInfo(NamedTuple):
    mode: str
    branch: str
    target_branch: str
    push: bool
    behind: int
    own: int
    exists: bool
    base: str
    restart: str


def _first(root: Path, *args: str) -> str:
    return next(iter(git_lines(root, *args)), "")


def _git_ok(root: Path, *args: str) -> bool:
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, check=False).returncode == 0


def move_release_branch(root: Path, settings: AgentSettings, text: str, tip_ref: str = "HEAD") -> ReleaseResult:
    """The settings' release branch follows `tip_ref` by update-ref when it is an ancestor (fast-forward only, worktree
    untouched), its old commit is tagged '<branch>-before-release' once, and with push_after_complete a plain
    `git push origin <branch>` follows. Returns the state and the message tail."""
    branch = settings.release_branch
    state, out = "merged", text
    if not branch:
        return ReleaseResult(state, out)
    tip = _first(root, "rev-parse", tip_ref)
    current = _first(root, "rev-parse", "-q", "--verify", f"refs/heads/{branch}")
    if not current:
        return ReleaseResult(state, out)  # no such branch in this repo: nothing follows
    if current != tip and not _git_ok(root, "merge-base", "--is-ancestor", current, tip):
        state = f"{branch} has its own commits, not moved"
        return ReleaseResult(state, f"{out}, {state}")
    tag = f"{branch}-before-release"
    if not _git_ok(root, "rev-parse", "-q", "--verify", f"refs/tags/{tag}"):
        subprocess.run(["git", "-C", str(root), "tag", tag, current], capture_output=True, check=False)
    if current != tip:
        subprocess.run(
            ["git", "-C", str(root), "update-ref", f"refs/heads/{branch}", tip, current],
            capture_output=True,
            check=False,
        )
    state = f"{branch} updated"
    out += f", {branch} now at {tip[:7]}"
    if settings.push_after_complete:
        pushed = subprocess.run(
            ["git", "-C", str(root), "push", "-q", "origin", branch],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        if pushed.returncode == 0:
            state, out = "pushed", out + ", pushed"
        else:
            lines = [x for x in (pushed.stdout + pushed.stderr).splitlines() if x.strip()]
            state = "push failed: " + re.sub(r"\s+", " ", " ".join(lines)).strip()
            out += f", {state}"
    return ReleaseResult(state, out)


def invoke_release_follow(
    root: Path, num: str, batch: str, reports_dir: Path, settings: AgentSettings, tip_ref: str = "HEAD"
) -> ReleaseResult:
    """After a merge of task num into the batch: move the release branch, write the state to release-NNN.txt."""
    result = move_release_branch(root, settings, f"merged into {batch}", tip_ref)
    if not settings.release_branch:
        result = ReleaseResult(result.state, result.text + ", nothing else moved (mode: batch only)")
    reports_dir.mkdir(parents=True, exist_ok=True)
    (reports_dir / f"release-{num}.txt").write_bytes(result.state.encode("utf-8"))
    return result


def read_release_state(reports_dir: Path, num: str) -> str:
    """The release state of task num (release-NNN.txt), '' when none."""
    file = reports_dir / f"release-{num}.txt"
    return file.read_text(encoding="utf-8").strip() if re.fullmatch(r"\d{3}", num) and file.exists() else ""


def check_merge_target(root: Path, name: str, settings_file: Path) -> tuple[bool, str]:
    """Is name a valid merge target? A local branch, not task/ or rejected/, not the checked-out branch unless that is
    the batch branch. ok=True carries a message saying whether it can fast-forward now; never creates a branch."""
    if not _BRANCH_NAME.fullmatch(name):
        return (False, f"'{name}' is not a branch name")
    lowered = name.lower()
    if lowered.startswith(("task/", "rejected/")):
        return (False, f"'{name}' is a {name.split('/')[0]}/ branch, pick a release branch")
    current = _first(root, "rev-parse", "-q", "--verify", f"refs/heads/{name}")
    if not current:
        return (False, f"no local branch '{name}' (the setting never creates one)")
    head = _first(root, "rev-parse", "--abbrev-ref", "HEAD")
    on_batch = is_batch_branch(head, settings_file)
    if name == head and not on_batch:
        return (False, f"'{name}' is checked out and is not the batch branch, the setting never moves it")
    if not on_batch:
        return (True, f"'{name}' saved; the checkout is on '{head}', not a batch branch")
    if _git_ok(root, "merge-base", "--is-ancestor", current, "HEAD"):
        return (True, f"'{name}' saved; it can fast-forward to {head}")
    return (True, f"'{name}' saved; it has its own commits and will not be moved until they are on {head}")


def move_target_to_batch(root: Path, settings_file: Path, running: str = "") -> MoveResult:
    """The button 'Move <target> to the batch tip now': refuses while a job runs, off the batch branch or in mode batch
    only; else the same fast-forward-only ref move as Mark completed."""
    if running:
        return MoveResult(False, 409, f"a job is running ({running}), try again after it; nothing moved")
    batch = _first(root, "rev-parse", "--abbrev-ref", "HEAD")
    if not is_batch_branch(batch, settings_file):
        return MoveResult(
            False, 409, f"the checkout is on '{batch}', not on the batch branch (auto/...); nothing moved"
        )
    settings = read_agent_settings(settings_file)
    if not settings.release_branch:
        return MoveResult(False, 409, "mode is batch only: no target branch to move")
    ok, message = check_merge_target(root, settings.release_branch, settings_file)
    if not ok:
        return MoveResult(False, 409, f"{message}; nothing moved")
    moved = move_release_branch(root, settings, f"target {settings.release_branch}")
    return MoveResult(
        moved.state != f"{settings.release_branch} has its own commits, not moved", 200, moved.text, moved.state
    )


def merge_target_info(root: Path, settings_file: Path, restart: str = "") -> TargetInfo:
    """The Git page's target line: mode, branch, commits of HEAD not on it (behind) and its commits not on HEAD (own).
    `restart` is the restart banner text (the old-code file is read by the dashboard)."""
    settings = read_agent_settings(settings_file)
    branch = settings.release_branch
    exists, own, behind = False, 0, 0
    if branch and _first(root, "rev-parse", "-q", "--verify", f"refs/heads/{branch}"):
        exists = True
        counts = re.match(r"^(\d+)\s+(\d+)", _first(root, "rev-list", "--left-right", "--count", f"{branch}...HEAD"))
        if counts:
            own, behind = int(counts.group(1)), int(counts.group(2))
    return TargetInfo(
        settings.merge_target, branch, settings.target_branch, settings.push_after_complete, behind, own, exists,
        base_branch(root, settings_file), restart,
    )  # fmt: skip
