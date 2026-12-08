"""Reading a task's files from its branch: report, files, diff, changes page, shot links (DECISIONS 089).

Port of the read-only branch readers of core/merge_lib.ps1. Nothing is checked out: files come from `git show` style
reads. The file cache of Read-BranchFile is an argument (the caller owns it), not a module global.
"""

from __future__ import annotations

import html
import posixpath
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import NamedTuple

from spec_forge.job_review import git_lines

BRANCH_FILE_TYPES = {
    "png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "webp": "image/webp", "gif": "image/gif",
    "md": "text/plain; charset=utf-8", "txt": "text/plain; charset=utf-8", "log": "text/plain; charset=utf-8",
    "json": "text/plain; charset=utf-8", "html": "text/plain; charset=utf-8",
}  # fmt: skip
CACHE_LIMIT = 64
_VERDICT = re.compile(r"^Verdict:\s*(GREEN|NEEDS-EYES|RED)\b", re.IGNORECASE | re.MULTILINE)
_BUDGET = re.compile(r"^turn budget reached\s*$", re.IGNORECASE | re.MULTILINE)
_REL = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_./-]{0,200}")
_IMAGE = re.compile(r"\.(png|jpe?g|webp|gif)$", re.IGNORECASE)


class GitBytes(NamedTuple):
    ok: bool
    data: bytes
    err: str


@dataclass(frozen=True)
class BranchFile:
    ok: bool = False
    data: bytes = b""
    type: str = ""
    branch: str = ""
    error: str = ""


class ReportSource(NamedTuple):
    text: str
    branch: str
    error: str


class BranchDiff(NamedTuple):
    branch: str
    stat: str
    diff: str
    cut: bool
    error: str


def any_task_branch(root: Path, num: str) -> str:
    """The branch of task num for reading its files: task/NNN-*, trial/NNN-*, rejected/NNN-* (newest commit first);
    '' when none or root is not a checkout."""
    if not re.fullmatch(r"\d{3}", num) or not (root / ".git").exists():
        return ""
    refs = [f"refs/heads/{kind}/{num}-*" for kind in ("task", "trial", "rejected")]
    names = git_lines(root, "for-each-ref", "--sort=-committerdate", "--format=%(refname:short)", *refs)
    return next((n for n in names if n), "")


def is_report_stub(text: str) -> bool:
    """True when a report text is a stub: empty, no Verdict line, or the watcher's 'turn budget reached' placeholder."""
    if not text or not _VERDICT.search(text):
        return True
    return len(text) < 600 and _BUDGET.search(text) is not None


def git_bytes(root: Path, args: list[str], timeout: float = 15) -> GitBytes:
    """One read-only git command with binary output; killed after `timeout` seconds."""
    command = ["git", "-C", str(root), "-c", "core.quotepath=off", "--no-optional-locks", *args]
    try:
        done = subprocess.run(command, capture_output=True, timeout=timeout, check=False)
    except FileNotFoundError:
        return GitBytes(False, b"", "git not found")
    except subprocess.TimeoutExpired:
        return GitBytes(False, b"", "git timed out")
    return GitBytes(done.returncode == 0, done.stdout, done.stderr.decode("utf-8", "replace").strip())


def read_branch_file(
    root: Path, num: str, rel: str, reports_rel: str, cap: int = 8388608, cache: dict[str, BranchFile] | None = None
) -> BranchFile:
    """A file under the reports folder of task num's branch (`rel` relative to it, e.g. scenarios/x/a.png), read
    without a checkout. A bad name, a missing branch or file, or a file over `cap` bytes gives ok=False and a clear
    error. A successful read is kept in `cache` (keyed by the branch tip), when the caller gives one."""
    extension = posixpath.splitext(rel)[1].lstrip(".").lower()
    if not re.fullmatch(r"\d{3}", num) or ".." in rel or not _REL.fullmatch(rel) or extension not in BRANCH_FILE_TYPES:
        return BranchFile(error="bad file name")
    branch = any_task_branch(root, num)
    if not branch:
        return BranchFile(error=f"branch not found: no task/{num}-*, trial/{num}-* or rejected/{num}-* branch")
    sha = next(iter(git_lines(root, "rev-parse", "-q", "--verify", f"refs/heads/{branch}")), "")
    path = f"{reports_rel}/{rel}"
    key = f"{sha}|{path}|{cap}"
    if cache is not None and key in cache:
        return cache[key]
    size = git_bytes(root, ["cat-file", "-s", f"{sha}:{path}"])
    if not size.ok:
        return BranchFile(branch=branch, error=f"not on branch {branch}: {path}")
    length = int(size.data.decode("ascii", "replace").strip())
    if length > cap:
        return BranchFile(branch=branch, error=f"file too large: {path} is {length} bytes, the limit is {cap} bytes")
    blob = git_bytes(root, ["cat-file", "blob", f"{sha}:{path}"])
    if not blob.ok:
        return BranchFile(branch=branch, error=f"git error: {blob.err}")
    result = BranchFile(True, blob.data, BRANCH_FILE_TYPES[extension], branch, "")
    if cache is not None:
        if len(cache) >= CACHE_LIMIT:
            cache.clear()
        cache[key] = result
    return result


def task_report_source(root: Path, num: str, reports_dir: Path, reports_rel: str) -> ReportSource:
    """The report of task num: the tree's NNN.md unless it is missing or a stub and the branch has a real one (the
    branch wins over a stub). `branch` is where it was read from ('' = the tree); `error` says why nothing was found."""
    file = reports_dir / f"{num}.md"
    tree = file.read_text(encoding="utf-8-sig", errors="replace") if file.exists() else ""
    if tree and not is_report_stub(tree):
        return ReportSource(tree, "", "")
    found = read_branch_file(root, num, f"{num}.md", reports_rel)
    if found.ok:
        text = found.data.decode("utf-8", "replace")
        if not tree or not is_report_stub(text):
            return ReportSource(text, found.branch, "")
    return ReportSource(tree, "", "" if tree else found.error)


def read_task_report_text(root: Path, num: str, reports_dir: Path, reports_rel: str) -> str:
    """The report text of task num: the tree, else its unmerged task branch ('' = none)."""
    return task_report_source(root, num, reports_dir, reports_rel).text


def task_branch_diff(root: Path, num: str, cap: int = 400000) -> BranchDiff:
    """The changes of task num's branch against HEAD (`git diff HEAD...<branch>`, read only). Text over `cap` is cut."""
    branch = any_task_branch(root, num)
    if not branch:
        error = f"branch not found: no task/{num}-*, trial/{num}-* or rejected/{num}-* branch"
        return BranchDiff("", "", "", False, error)
    stat = git_bytes(root, ["diff", "--stat=200", f"HEAD...{branch}"])
    if not stat.ok:
        return BranchDiff(branch, "", "", False, f"git error: {stat.err}")
    full = git_bytes(root, ["diff", f"HEAD...{branch}"]).data.decode("utf-8", "replace")
    cut = len(full) > cap
    return BranchDiff(branch, stat.data.decode("utf-8", "replace"), full[:cap] if cut else full, cut, "")


def _encode(text: str) -> str:
    return html.escape(text, quote=True).replace("&#x27;", "&#39;")


def task_diff_page_html(num: str, diff: BranchDiff) -> str:
    """The read-only Changes page of task num."""
    if diff.error:
        body = f"<p class='bad'>{_encode(diff.error)}</p>"
    else:
        branch = _encode(diff.branch)
        cut = "<p class='muted'>diff cut at the size limit</p>" if diff.cut else ""
        body = (
            f"<p class='muted'>read from branch {branch}, not merged yet: git diff HEAD...{branch}</p>"
            f"<h2>Files</h2><pre>{_encode(diff.stat)}</pre><h2>Diff</h2><pre>{_encode(diff.diff)}</pre>{cut}"
        )
    style = (
        "body{background:#16181c;color:#eee;font:14px system-ui;margin:1rem auto;max-width:min(96vw,1560px)}"
        "pre{background:#1d2025;padding:.6rem;overflow:auto;font:12px monospace}.muted{color:#8a93a6}.bad{color:#f88}"
        "a{color:#7db7ff}"
    )
    return (
        f"<!doctype html><html><head><meta charset='utf-8'><title>Changes {num}</title><style>{style}</style></head>"
        f"<body><a href='/report?n={num}'>&larr; report {num}</a><h1>Changes of task {num}</h1>{body}</body></html>"
    )


def branch_shot_links(root: Path, num: str, report_text: str, reports_rel: str) -> list[str]:
    """Shot links of task num's branch for the report page: pictures in <reports>/shots/NNN/ and the scenarios/ paths
    the report text names (at most 12), relative to the reports folder."""
    branch = any_task_branch(root, num)
    if not branch:
        return []
    names: list[str] = []
    listing = git_lines(
        root, "-c", "core.quotepath=off", "ls-tree", "--name-only", branch, f"{reports_rel}/shots/{num}/"
    )
    for entry in listing:
        if _IMAGE.search(entry):
            names.append(entry[len(reports_rel) + 1 :])
    pattern = re.compile(rf"(?:{re.escape(reports_rel)}/)?(scenarios/[A-Za-z0-9_./-]+?\.(?:png|jpe?g|webp|gif))\b")
    for match in pattern.finditer(report_text):
        value = match.group(1)
        if value not in names and ".." not in value:
            names.append(value)
    return names[:12]
