"""Task branches: each job works on task/<job> and its changes are committed only there (DECISIONS 034).

Git runs as a subprocess in the project folder. Nothing is reset, rebased or pushed here (CLAUDE.md).
"""

from __future__ import annotations

import re
import subprocess
from collections.abc import Sequence
from pathlib import Path

_JOB = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


# Never part of a job's commit, whatever the project's own .gitignore says (DECISIONS 146): build output, the agent's
# own state folder and the raw logs of a run. The reports (Docs/Reports/*.md) are not in this list.
DEFAULT_EXCLUDE = ("**/__pycache__/**", "*.pyc", ".spec-forge/**", "Docs/Reports/*.log", "Docs/Reports/jobbase-*.txt")


class BranchError(RuntimeError):
    pass


def task_branch(job: str) -> str:
    if not _JOB.fullmatch(job):
        raise BranchError(f"job name is not a plain word: {job!r}")
    return f"task/{job}"


def _git(repo: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", *args], cwd=repo, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False
    )
    if result.returncode != 0:
        raise BranchError(f"git {' '.join(args)} failed: {result.stderr.strip()}")
    return result.stdout.strip()


def _branch_exists(repo: Path, branch: str) -> bool:
    result = subprocess.run(
        ["git", "rev-parse", "--verify", "--quiet", f"refs/heads/{branch}"],
        cwd=repo,
        capture_output=True,
        check=False,
    )
    return result.returncode == 0


def start_task_branch(repo: Path, job: str, base: str) -> str:
    """Switch to task/<job>, creating it from base if it does not exist. An existing branch is kept as it is."""
    branch = task_branch(job)
    if _branch_exists(repo, branch):
        _git(repo, "switch", branch)
    else:
        _git(repo, "switch", "-c", branch, base)
    return branch


def commit_job_changes(repo: Path, job: str, message: str, exclude: Sequence[str] = ()) -> bool:
    """Commit everything changed on task/<job> except the paths matching the exclude patterns (generated files,
    DECISIONS 131). Returns False when there is nothing to commit."""
    branch = task_branch(job)
    current = _git(repo, "branch", "--show-current")
    if current != branch:
        raise BranchError(f"checked out {current!r}, expected {branch!r}")
    if not _git(repo, "status", "--porcelain"):
        return False
    _git(repo, "add", "-A")
    patterns = (*DEFAULT_EXCLUDE, *exclude)
    # unstage after adding: an exclude pathspec makes git refuse paths that are also gitignored
    _git(repo, "reset", "-q", "--", *(f":(glob){pattern}" for pattern in patterns))
    if not _git(repo, "diff", "--cached", "--name-only"):
        return False
    _git(repo, "commit", "-q", "-m", message)
    return True
