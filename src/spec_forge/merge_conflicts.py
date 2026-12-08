"""Merge conflicts: resolution by rule, hunks, the resolver card, the refusal text, the merge record (DECISIONS 092).

Port of Resolve-MergeConflicts, Get-ConflictHunks, New-MergeCard, Save-MergeConflict, Read-MergeConflict,
Format-MergeRefusal, Add-MergeRecord, Clear-MergeConflict, Get-MergeRawText (core/merge_lib.ps1),
Get-MergeWorktreePath and Remove-MergeWorktree (core/merge_agent_lib.ps1) and Get-PostJobChild. Bookkeeping files are
resolved by rule; code files wait for the owner's choice (task or keep).
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import tempfile
from collections.abc import Mapping, Sequence
from datetime import datetime
from pathlib import Path
from typing import Any, NamedTuple

from spec_forge.job_review import git_lines
from spec_forge.merge_rules import like, merge_path_kind, merge_queue_text, merge_union_text

CARD_SIDE_LIMIT = 40
CARD_FILE_LIMIT = 2 * 1024 * 1024
_STAMP = "%Y-%m-%dT%H:%M:%S"
_HOW_WORDS = {
    "rows": "batch file plus the task's QUEUE rows",
    "union": "line union of both sides",
    "task": "the task's version",
    "keep": "the current (batch) version",
    "agent": "job file for the agent written",
    "agentok": "the merge agent's resolution, verify passed, accepted",
    "cancel": "cancelled, nothing changed",
}


class Resolved(NamedTuple):
    path: str
    kind: str
    how: str


class Resolution(NamedTuple):
    left: list[str]
    done: list[Resolved]


class ConflictClear(NamedTuple):
    ok: bool
    code: int
    msg: str


def _git(wt: Path, *args: str) -> int:
    return subprocess.run(["git", "-C", str(wt), *args], capture_output=True, check=False).returncode


def _read(file: Path) -> str:
    return file.read_text(encoding="utf-8-sig", errors="replace") if file.exists() else ""


def resolve_merge_conflicts(
    wt: Path,
    num: str,
    nums: Sequence[str],
    patterns: Sequence[str],
    choices: Mapping[str, str] | None,
    union: Sequence[str],
) -> Resolution:
    """Resolve the conflicts of a stopped merge in worktree `wt`: bookkeeping by rule (QUEUE rows, line union, the
    task's report, the batch's data), code paths by `choices` (path -> 'task' | 'keep'). Returns the unresolved paths
    and what was done."""
    left: list[str] = []
    done: list[Resolved] = []
    for path in (p for p in git_lines(wt, "-c", "core.quotepath=off", "diff", "--name-only", "--diff-filter=U") if p):
        kind = "union" if any(u and like(path, u) for u in union) else merge_path_kind(path, patterns, num)
        rules = {"queue": "rows", "union": "union", "task": "task", "data": "keep"}
        how = rules.get(kind, choices.get(path, "") if choices is not None else "")
        if how not in ("rows", "union", "task", "keep"):
            left.append(path)
            continue
        file = wt / path
        if how in ("rows", "union"):
            _git(wt, "checkout", "-q", "--ours", "--", path)
            ours = _read(file)
            _git(wt, "checkout", "-q", "--theirs", "--", path)
            theirs = _read(file)
            text = merge_queue_text(ours, theirs, nums) if how == "rows" else merge_union_text(ours, theirs, path)
            file.write_bytes(text.encode("utf-8"))
            _git(wt, "add", "--", path)
        else:
            side = "--theirs" if how == "task" else "--ours"
            if _git(wt, "checkout", "-q", side, "--", path) == 0:
                _git(wt, "add", "--", path)
            else:
                _git(wt, "rm", "-q", "--", path)  # that side deleted it
        done.append(Resolved(path, kind, how))
    return Resolution(left, done)


def conflict_hunks(text: str) -> list[dict[str, list[str]]]:
    """The conflict hunks of a diff3-style conflicted text: ours, base and theirs lines of each."""
    hunks: list[dict[str, list[str]]] = []
    current: dict[str, list[str]] | None = None
    part = "ours"
    for line in text.replace("\r", "").split("\n"):
        if line.startswith("<<<<<<<"):
            current, part = {"ours": [], "base": [], "theirs": []}, "ours"
        elif current is None:
            continue
        elif line.startswith("|||||||"):
            part = "base"
        elif line.startswith("======="):
            part = "theirs"
        elif line.startswith(">>>>>>>"):
            hunks.append(current)
            current = None
        else:
            current[part].append(line)
    return hunks


def merge_card(
    root: Path, num: str, branch: str, batch: str, nums: Sequence[str], res: Resolution, now: datetime
) -> dict[str, Any]:
    """The resolver card of a stopped merge in `root` (before the abort): per code file its hunks (each side at most 40
    lines, cut = longer), the bookkeeping files the rules resolved, the branch names and the QUEUE numbers."""
    files: list[dict[str, Any]] = []
    for path in res.left:
        file = root / path
        text = _read(file) if file.is_file() and file.stat().st_size < CARD_FILE_LIMIT else ""
        hunks = [
            {
                "ours": h["ours"][:CARD_SIDE_LIMIT],
                "base": h["base"][:CARD_SIDE_LIMIT],
                "theirs": h["theirs"][:CARD_SIDE_LIMIT],
                "cut": any(len(h[side]) > CARD_SIDE_LIMIT for side in ("ours", "base", "theirs")),
            }
            for h in conflict_hunks(text)
        ]
        files.append({"path": path, "kind": "code", "hunks": hunks})
    files += [{"path": d.path, "kind": d.kind, "hunks": []} for d in res.done]
    return {
        "num": num,
        "branch": branch,
        "batch": batch,
        "nums": list(nums),
        "at": now.strftime(_STAMP),
        "files": files,
    }


def merge_card_path(reports_dir: Path, num: str) -> Path:
    """Where the open resolver card of task num lives: merge-NNN.json in the reports folder."""
    return reports_dir / f"merge-{num}.json"


def save_merge_conflict(reports_dir: Path, num: str, card: Mapping[str, Any]) -> None:
    reports_dir.mkdir(parents=True, exist_ok=True)
    merge_card_path(reports_dir, num).write_bytes(json.dumps(card, indent=2, ensure_ascii=False).encode("utf-8"))


def read_merge_conflict(reports_dir: Path, num: str) -> dict[str, Any] | None:
    """The open card, None when there is none or it is broken."""
    file = merge_card_path(reports_dir, num)
    if not re.fullmatch(r"\d{3}", num) or not file.exists():
        return None
    try:
        card = json.loads(file.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError):
        return None
    return card if isinstance(card, dict) else None


def clear_merge_conflict(reports_dir: Path, num: str) -> ConflictClear:
    """Cancel on the resolver card: the card goes away, git is not touched."""
    if read_merge_conflict(reports_dir, num) is None:
        return ConflictClear(False, 409, f"no open merge conflict for {num}")
    merge_card_path(reports_dir, num).unlink(missing_ok=True)
    return ConflictClear(
        True, 200, "cancelled: nothing merged, the batch branch is unchanged. Mark completed shows the conflict again."
    )


def merge_kind_words(kind: str) -> str:
    """Plain words for a conflicting path kind."""
    return "code file, you decide" if kind == "code" else "bookkeeping file, resolved automatically"


def format_merge_refusal(card: Mapping[str, Any]) -> str:
    """The refusal text of a card: every file with its plain words, code files first."""
    files = sorted(card.get("files", []), key=lambda f: 0 if f.get("kind") == "code" else 1)
    listed = "; ".join(f"{f['path']} ({merge_kind_words(f.get('kind', ''))})" for f in files)
    return f"conflicts in: {listed}. Pick a version per code file on the report page."


def add_merge_record(reports_dir: Path, num: str, rows: Sequence[Resolved], by: str, now: datetime) -> None:
    """Append the decisions to merge-NNN.md: one line per file with the time, path, what was taken and by whom."""
    file = reports_dir / f"merge-{num}.md"
    text = "" if file.exists() else f"# Merge decisions for task {num}\n\n"
    for row in rows:
        text += f"- {now.strftime(_STAMP)} {row.path}: {_HOW_WORDS.get(row.how, '')} (by {by})\n"
    reports_dir.mkdir(parents=True, exist_ok=True)
    with file.open("ab") as handle:
        handle.write(text.encode("utf-8"))


def merge_raw_text(root: Path, num: str, side: str, path: str, reports_dir: Path) -> str | None:
    """The whole file `path` of one side ('task' = the task branch, else the batch branch) of the open card; only a path
    the card lists (exact case). None when there is no such card or path, '' when git has no such file."""
    card = read_merge_conflict(reports_dir, num)
    if card is None or not any(f.get("path") == path for f in card.get("files", [])):
        return None
    ref = card["branch"] if side == "task" else card["batch"]
    done = subprocess.run(
        ["git", "-C", str(root), "-c", "core.quotepath=off", "show", f"{ref}:{path}"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    return "\n".join(done.stdout.splitlines()) if done.returncode == 0 else ""


def merge_worktree_path(root: Path, num: str, temp_dir: Path | None = None) -> Path:
    """The temp worktree of the merge of task num: <temp>/agent-merge-<hash of the root>/merge-NNN."""
    key = str(root).rstrip("\\/").lower()
    digest = hashlib.sha1(key.encode("utf-8"), usedforsecurity=False).hexdigest().upper()[:8]
    return (temp_dir or Path(tempfile.gettempdir())) / f"agent-merge-{digest}" / f"merge-{num}"


def remove_merge_worktree(root: Path, wt: Path | None) -> None:
    """Remove the worktree `wt` (also a half-made or unregistered folder) and prune; branches are not touched."""
    if wt is None:
        return
    subprocess.run(["git", "-C", str(root), "worktree", "remove", "--force", str(wt)], capture_output=True, check=False)
    if wt.exists():
        shutil.rmtree(wt, ignore_errors=True)
    subprocess.run(["git", "-C", str(root), "worktree", "prune"], capture_output=True, check=False)


def post_job_child(command_lines: Sequence[str], root: str, status: str = "") -> str:
    """The FINISHING guard: the name of a post-job step, scout refresh or housekeeping process of this project that is
    still running, '' when none. `command_lines` are the command lines of the live processes."""
    base = root.rstrip("\\/").lower()
    for command in command_lines:
        if not command or not base or base not in command.lower():
            continue
        if re.search(r"post_job\.ps1", command, re.IGNORECASE):
            step = re.search(r"FINISHING \d{3}: ([^(\r\n]+)", status, re.IGNORECASE)
            return f"post-job step '{step.group(1).strip()}'" if step else "post-job steps"
        if re.search(r"scout\.ps1.*-Refresh", command, re.IGNORECASE):
            return "scout refresh"
        if re.search(r"housekeeping", command, re.IGNORECASE):
            return "housekeeping"
    return ""
