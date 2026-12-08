"""Watcher housekeeping, part 1: the rules and file-level pieces (DECISIONS 085).

Port of the pure and file-level parts of core/housekeeping_lib.ps1. Strictly whitelisted and non-destructive: never
push, reset, clean or rebase, never delete branches. Every action goes to housekeeping.log in the reports folder; a git
error is logged, never raised. Project data (folders, extra whitelist patterns, the scratch folder) are arguments, so
this module holds no game paths. Times are naive local datetimes, as Get-Date was.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from contextlib import ExitStack
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from spec_forge.verdicts import get_report_text_verdict

MB = 1024 * 1024
HK_JUNK = r"(^|/)(bin|obj|TestResults)/|\.tmp$"
MERGE_ATTENTION = r"^task \d{3} not merged to auto"
DRAFTS_LANE_FILES = r"[\\/]Tasks[\\/]drafts[\\/]|[\\/]Tracker\.(json|log)$"
_STAMP = "%Y-%m-%dT%H:%M:%S"


@dataclass(frozen=True)
class RetentionResult:
    moved: int
    rotated: int


@dataclass(frozen=True)
class FolderStats:
    files: int
    bytes: int
    line: str


def hk_glob_regex(glob: str) -> str:
    """A glob as an anchored regex: ** crosses folders, * does not."""
    escaped = re.escape(glob.replace("\\", "/"))
    return "^" + escaped.replace(r"\*\*/", "(.+/)?").replace(r"\*\*", ".+").replace(r"\*", "[^/]*") + "$"


def build_whitelist(
    *,
    tasks_rel: str,
    reports_rel: str,
    index_rel: str,
    tracker_rel: str,
    knowledge_rel: str,
    ignore_globs: Iterable[str] = (),
    extra: Iterable[str] = (),
) -> list[str]:
    """The regexes of the files the pipeline itself writes (planner files, data files, analyst drafts, verdicts, bot
    metrics, the engine's .uid sidecars from the adapter's ignore globs) plus the project's own extra patterns."""
    tasks, reports = re.escape(tasks_rel), re.escape(reports_rel)
    tracker_base = re.escape(os.path.splitext(tracker_rel)[0])
    patterns = [
        f"^{tasks}/[^/]+\\.md$",
        f"^{reports}/[^/]+\\.md$",
        f"^{re.escape(index_rel)}/",
        f"^{tracker_base}\\.(json|log)$",
        f"^{re.escape(knowledge_rel)}/[^/]+\\.md$",
        f"^{tasks}/drafts/.+\\.md$",
        f"^{reports}/owner_verdicts\\.txt$",
        f"^{reports}/bot_[^/]+\\.json$",
        *extra,
    ]
    patterns += [hk_glob_regex(glob) for glob in ignore_globs if glob.endswith(".uid")]
    return patterns


def _is_whitelisted(path: str, whitelist: Iterable[str]) -> bool:
    return any(re.search(pattern, path) for pattern in whitelist)


def format_top_dirs(dirs: Mapping[str, int]) -> str:
    """The 3 directories with the most dirty files (count descending, then name): 'Tests/Unit 92, Docs 1'."""
    top = sorted(dirs.items(), key=lambda item: (-item[1], item[0]))[:3]
    return ", ".join(f"{name} {count}" for name, count in top)


def scratch_moves(
    files: Iterable[str], permanent: Iterable[str], tracked: Iterable[str] = (), folder: str = "Tools"
) -> list[str]:
    """From repo-relative paths, those directly in the folder that are .ps1 or .bat and not on the permanent list
    (leaf names, case-insensitive) and not tracked. Subfolders and other file types are never returned."""
    keep = {name.lower() for name in permanent}
    tracked_set = {name.lower() for name in tracked}
    pattern = re.compile(rf"^{re.escape(folder)}/([^/]+\.(ps1|bat))$", re.IGNORECASE)
    out: list[str] = []
    for file in files:
        match = pattern.match(file)
        if match and match.group(1).lower() not in keep and file.lower() not in tracked_set:
            out.append(file)
    return out


def recently_written(
    reports_dir: Path, file: Path, seconds: float = 5, now: datetime | None = None, lane_files: str = DRAFTS_LANE_FILES
) -> bool:
    """True when a drafts lane exists (its status file) and the file changed in the last `seconds`. Only the files the
    drafts lane writes count; QUEUE.md and the other planner files are never skipped."""
    if not re.search(lane_files, str(file)):
        return False
    if not (reports_dir / "agent_status_drafts.txt").exists() or not file.is_file():
        return False
    moment = now or datetime.now()
    return (moment - datetime.fromtimestamp(file.stat().st_mtime)).total_seconds() < seconds


def planner_retry_wait(skipped: Mapping[str, str]) -> int:
    """Seconds before the planner commit retries skipped files: 5 after a drafts-lane write, else 1."""
    return 5 if any(reason == "recent write" for reason in skipped.values()) else 1


def git_ok(root: Path, *args: str) -> bool:
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, check=False).returncode == 0


def _git_text(root: Path, *args: str) -> list[str]:
    done = subprocess.run(
        ["git", "-C", str(root), *args], capture_output=True, text=True, encoding="utf-8", errors="replace", check=False
    )
    return done.stdout.splitlines() if done.returncode == 0 else []


def merge_attention_lines(lines: Sequence[str], num: str, merged: bool, reason: str) -> list[str]:
    """The needs_attention lines with the line of task num dropped, then added again when it is not merged."""
    out = [line for line in lines if line and not re.match(rf"task {num} not merged to auto", line, re.IGNORECASE)]
    if not merged:
        out.append(f"task {num} not merged to auto: {reason or 'see housekeeping.log'}")
    return out


def update_merge_attention(
    root: Path, num: str, reports_rel: str, base_branches: Sequence[str], merge_mode: str
) -> bool:
    """After a non-RED job: is task/<num>-* an ancestor of the base branch? Writes or drops its needs_attention line.
    Returns True when merged. No task branch or no base branch: nothing to check. When the merge mode is on-complete an
    unmerged task is the normal state until the owner's Mark completed, never an attention line."""
    reports = root / reports_rel
    task_branches = [
        b for b in _git_text(root, "for-each-ref", "--format=%(refname:short)", f"refs/heads/task/{num}-*") if b
    ]
    bases = [b for b in base_branches if b]
    if not task_branches or not bases:
        return True
    merged = git_ok(root, "merge-base", "--is-ancestor", task_branches[0], bases[0])
    if not merged and merge_mode == "on-complete":
        merged = True
    attention = reports / "needs_attention.txt"
    old = attention.read_text(encoding="utf-8").splitlines() if attention.exists() else []
    reason = ""
    if not merged:
        reason = next(
            (re.sub(r"^Tree not clean: ", "", line) for line in old if line.startswith("Tree not clean: ")), ""
        )
        log = reports / "housekeeping.log"
        if not reason and log.exists():
            recent = [
                x
                for x in log.read_text(encoding="utf-8").splitlines()[-30:]
                if re.search(r"dirty|failed|conflict|left as is", x)
            ]
            reason = re.sub(r"^\S+ ", "", recent[-1]) if recent else ""
    new = merge_attention_lines(old, num, merged, reason)
    reports.mkdir(parents=True, exist_ok=True)
    attention.write_bytes(("\n".join(new) + ("\n" if new else "")).encode("utf-8"))
    return merged


def write_hk_log(reports_dir: Path, message: str, dry: bool = False, now: datetime | None = None) -> None:
    """The one housekeeping.log writer: a console line and a timestamped file line (none on a dry run)."""
    print(f"HOUSEKEEPING: {message}")
    if dry:
        return
    try:
        reports_dir.mkdir(parents=True, exist_ok=True)
        with (reports_dir / "housekeeping.log").open("ab") as handle:
            handle.write(f"{(now or datetime.now()).strftime(_STAMP)} {message}\n".encode())
    except OSError:
        pass  # a logging error must not stop housekeeping


def dirty_planner_files(root: Path, whitelist: Iterable[str]) -> list[str]:
    """Dirty (modified or untracked) whitelisted files of the tree, repo-relative."""
    done = subprocess.run(
        ["git", "-C", str(root), "status", "--porcelain=v1", "-z", "-uall"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    parts = done.stdout.split("\0")
    patterns = list(whitelist)
    out: list[str] = []
    index = 0
    while index < len(parts):
        part = parts[index]
        index += 1
        if len(part) < 4:
            continue
        if part[0] in "RC":
            index += 1
        path = part[3:]
        if _is_whitelisted(path, patterns):
            out.append(path)
    return out


def save_planner_files(root: Path, paths: Iterable[str]) -> dict[str, bytes | None]:
    """The bytes of the given repo-relative files (None = missing), taken before a branch switch."""
    return {p: (root / p).read_bytes() if (root / p).is_file() else None for p in paths}


def restore_planner_files(
    root: Path, saved: Mapping[str, bytes | None], reports_dir: Path, now: datetime | None = None
) -> list[str]:
    """After a switch or merge, write back every saved file whose bytes changed (an older copy came back, or it
    vanished). Returns the paths whose text changed; a line-ending-only rewrite by git is restored silently. Only git's
    copy is replaced: a file that now differs from HEAD was written by an outside writer during the switch, and that
    newer copy is kept and logged."""
    changed: list[str] = []
    inside = _git_text(root, "rev-parse", "--is-inside-work-tree") == ["true"]
    for path, before in saved.items():
        if before is None:
            continue
        target = root / path
        current = target.read_bytes() if target.is_file() else None
        if current is not None and current == before:
            continue
        if inside and current is not None:
            differs = subprocess.run(
                ["git", "-C", str(root), "diff", "--quiet", "HEAD", "--", path], capture_output=True, check=False
            )
            if differs.returncode == 1:
                write_hk_log(
                    reports_dir, f"{path} changed by an outside writer during the switch: its copy kept", now=now
                )
                continue
        if current is None or current.decode("utf-8", "replace").replace("\r", "") != before.decode(
            "utf-8", "replace"
        ).replace("\r", ""):
            changed.append(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(before)
    return changed


def per_job_number(name: str) -> str:
    """The job number of a per-job reports file (run-, brief-, jobbase-, dirty-at-start-NNN, review-*NNN)."""
    match = re.match(r"(?:run|brief|jobbase|dirty-at-start)-(\d{3})\.(?:log|md|txt)$", name, re.IGNORECASE)
    if match:
        return match.group(1)
    match = re.match(r"review-(?:.*-)?(\d{3})\.(?:log|md|txt|json)$", name, re.IGNORECASE)
    return match.group(1) if match else ""


def retention_moves(names: Sequence[str], tracked: Iterable[str], keep: int = 40, running: str = "") -> list[str]:
    """The per-job file names to archive: all but the newest `keep` job numbers and the running one. Tracked files
    never move."""
    tracked_set = {t.lower() for t in tracked if t}
    numbers = sorted({per_job_number(n) for n in names} - {""}, reverse=True)
    kept = set(numbers[:keep])
    if running:
        kept.add(running)
    return [n for n in names if per_job_number(n) and per_job_number(n) not in kept and n.lower() not in tracked_set]


def log_rotation_needed(name: str, length: int, run_log_limit: int = 5 * MB, other_log_limit: int = 20 * MB) -> bool:
    """A log to rotate: run-batch.log and run-scout.log above 5 MB, any other .log above 20 MB."""
    if not name.lower().endswith(".log"):
        return False
    return length > (run_log_limit if name in ("run-batch.log", "run-scout.log") else other_log_limit)


def archive_dir(root: Path, settings_file: Path) -> Path:
    """The archive folder for old reports files: the archiveDir setting (relative = from the repo root), default
    <repo>/../_reports_archive; a path inside the repo falls back to the default."""
    full = Path(os.path.abspath(root))
    default = full.parent / "_reports_archive"
    value = ""
    try:
        data = json.loads(settings_file.read_text(encoding="utf-8")) if settings_file.exists() else {}
        value = str(data.get("archiveDir", "")) if isinstance(data, dict) else ""
    except (OSError, json.JSONDecodeError):
        value = ""
    if not value:
        return default
    candidate = Path(os.path.abspath(Path(value) if os.path.isabs(value) else full / value))
    lowered, base = str(candidate).lower(), str(full).lower()
    if lowered == base or lowered.startswith(base + os.sep) or lowered.startswith(base + "/"):
        return default
    return candidate


def report_folder_stats(reports_dir: Path) -> FolderStats:
    """One line with the reports folder's file count and size."""
    files = [p for p in reports_dir.rglob("*") if p.is_file()] if reports_dir.is_dir() else []
    size = sum(p.stat().st_size for p in files)
    return FolderStats(len(files), size, f"reports folder: {len(files)} files, {round(size / MB, 1):g} MB")


def report_retention(
    root: Path,
    reports_rel: str,
    archive_folder: Path,
    running: str = "",
    archive_old: bool = True,
    keep: int = 40,
    now: datetime | None = None,
    run_log_limit: int = 5 * MB,
    other_log_limit: int = 20 * MB,
    keep_bytes: int = 5 * MB,
) -> RetentionResult:
    """Archive old per-job files (untracked only) and rotate big logs (the whole file goes to the archive, the last
    `keep_bytes` stay). Files written in the last 2 minutes and the running job's files stay. Fail safe: every error is
    logged, never raised; an unknown tracked set means nothing is moved."""
    moment = now or datetime.now()
    reports = root / reports_rel
    moved = rotated = 0
    try:
        archive_folder.mkdir(parents=True, exist_ok=True)
        files = sorted(p for p in reports.iterdir() if p.is_file())
        stamp = moment.strftime("%Y%m%d-%H%M%S")
        if archive_old:
            listed = subprocess.run(
                ["git", "-C", str(root), "ls-files", "--", reports_rel],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
            )
            if listed.returncode != 0:
                raise RuntimeError("git ls-files failed, nothing archived")
            tracked = [os.path.basename(line) for line in listed.stdout.splitlines()]
            for name in retention_moves([p.name for p in files], tracked, keep, running):
                source = reports / name
                if (moment - datetime.fromtimestamp(source.stat().st_mtime)).total_seconds() < 120:
                    continue
                target = archive_folder / name
                if target.exists():
                    target = archive_folder / f"{Path(name).stem}-{stamp}{Path(name).suffix}"
                try:
                    shutil.move(str(source), str(target))
                    moved += 1
                except OSError as error:
                    write_hk_log(reports, f"archive: {name} not moved: {error}", now=moment)
        for file in files:
            if (
                not log_rotation_needed(
                    file.name, file.stat().st_size if file.exists() else 0, run_log_limit, other_log_limit
                )
                or (running and file.name == f"run-{running}.log")
                or not file.exists()
                or (moment - datetime.fromtimestamp(file.stat().st_mtime)).total_seconds() < 120
            ):
                continue
            try:
                target = archive_folder / f"{file.stem}-{stamp}.log"
                shutil.move(str(file), str(target))
                with target.open("rb") as handle:
                    size = target.stat().st_size
                    length = min(keep_bytes, size)
                    handle.seek(size - length)
                    buffer = handle.read(length)
                newline = buffer.find(b"\n")
                file.write_bytes(buffer[newline + 1 :] if newline >= 0 else buffer)  # no half line at the top
                rotated += 1
            except OSError as error:
                write_hk_log(reports, f"rotate: {file.name} failed: {error}", now=moment)
        if moved or rotated:
            write_hk_log(
                reports, f"archive: {moved} file(s) moved, {rotated} log(s) rotated to {archive_folder}", now=moment
            )
    except (OSError, RuntimeError) as error:
        write_hk_log(reports, f"archive skipped: {error}", now=moment)
    return RetentionResult(moved, rotated)


# ---- the housekeeping pass (DECISIONS 086) ----


@dataclass(frozen=True)
class GitOut:
    """One git call: the exit code and the output lines (stderr is added to the lines of a failed call)."""

    code: int
    lines: tuple[str, ...]

    @property
    def ok(self) -> bool:
        return self.code == 0


GitRun = Callable[..., GitOut]


def make_git(root: Path, record: Callable[[list[str]], None] | None = None) -> GitRun:
    """The real git runner for `root`. `record` receives the argument list of every call, so a test can assert that
    nothing destructive ran."""

    def run(*args: str) -> GitOut:
        if record:
            record(list(args))
        done = subprocess.run(
            ["git", "-C", str(root), *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        lines = done.stdout.splitlines()
        if done.returncode != 0:
            lines += done.stderr.splitlines()
        return GitOut(done.returncode, tuple(lines))

    return run


@dataclass(frozen=True)
class HousekeepingConfig:
    """What differs between projects: folders, whitelist and the scratch rules. No game paths live in this module."""

    reports_rel: str
    tasks_rel: str
    docs_rel: str
    tracker_base: str
    whitelist: Sequence[str]
    permanent_tools: Sequence[str] = ()
    tools_dir: str = "Tools"
    scratch_dir: str = "agent/scratch"
    config_dir: str = ".claude"
    config_note: str = "# installed by the watcher"


@dataclass(frozen=True)
class HousekeepingDeps:
    """Functions the pass needs from the branch and merge libraries (not ported yet) and the clock."""

    base_branch: Callable[[Path], str]
    is_batch_branch: Callable[[Path, str], bool]
    merge_mode: Callable[[Path, str], str]
    set_queue_note: Callable[[Path, str, str], None]
    restore_task_data_files: Callable[[Path, str], Sequence[str]]
    sleep: Callable[[float], None] = time.sleep
    now: Callable[[], datetime] = datetime.now


@dataclass(frozen=True)
class HousekeepingResult:
    skipped: bool = False
    message: str = ""
    dirty: int = 0


@dataclass(frozen=True)
class TreeStatus:
    white: list[str]
    dirty: int
    dirs: dict[str, int]


def tree_status(root: Path, whitelist: Iterable[str], reports_rel: str) -> TreeStatus:
    """Dirty paths split into whitelisted data files and the count (and directories) of all other dirty files. The
    housekeeping log and build junk are ignored."""
    done = subprocess.run(
        ["git", "-C", str(root), "status", "--porcelain=v1", "-z", "-uall"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    parts = done.stdout.split("\0")
    patterns = list(whitelist)
    white: list[str] = []
    dirs: dict[str, int] = {}
    dirty = 0
    index = 0
    while index < len(parts):
        part = parts[index]
        index += 1
        if len(part) < 4:
            continue
        if part[0] in "RC":
            index += 1
        path = part[3:]
        if path == f"{reports_rel}/housekeeping.log" or re.search(HK_JUNK, path):
            continue
        if _is_whitelisted(path, patterns):
            white.append(path)
        else:
            dirty += 1
            match = re.match(r"^(.+)/[^/]+$", path)
            folder = match.group(1) if match else "."
            dirs[folder] = dirs.get(folder, 0) + 1
    return TreeStatus(white, dirty, dirs)


def _short(lines: Iterable[str]) -> str:
    text = " ".join(lines).strip()
    return text[:300]


def _report_verdict(path: Path) -> str:
    if not path.is_file():
        return ""
    head = "\n".join(path.read_text(encoding="utf-8", errors="replace").splitlines()[:10])
    return get_report_text_verdict(head) or ""


class _Pass:
    """One housekeeping pass. All state is in files (the log, the repeat file, the attention file); this object only
    carries the arguments, so every step is a small method."""

    def __init__(self, root: Path, cfg: HousekeepingConfig, deps: HousekeepingDeps, git: GitRun, dry: bool) -> None:
        self.root, self.cfg, self.deps, self.g, self.dry = root, cfg, deps, git, dry
        self.reports = root / cfg.reports_rel
        self.repeat_file = self.reports / "housekeeping_repeat.txt"
        self.attention_file = self.reports / "needs_attention.txt"

    # logging: a failure is logged once per distinct reason, the same reason again only counts
    def log(self, message: str) -> None:
        write_hk_log(self.reports, message, self.dry, self.deps.now())

    def _read_repeat(self) -> list[str]:
        if not self.repeat_file.exists():
            return []
        return [line for line in self.repeat_file.read_text(encoding="utf-8").splitlines() if line]

    def flush_repeat(self) -> None:
        if self.dry:
            return
        for line in self._read_repeat():
            count, _, reason = line.partition("\t")
            if int(count) > 0:
                self.log(f"(repeated {count} times) {reason}")
        if self.repeat_file.exists():
            self.repeat_file.write_text("", encoding="utf-8")

    def log_fail(self, message: str) -> None:
        if self.dry:
            self.log(message)
            return
        lines = self._read_repeat()
        hit = False
        for index, line in enumerate(lines):
            count, _, reason = line.partition("\t")
            if reason == message:
                lines[index] = f"{int(count) + 1}\t{message}"
                hit = True
                print(f"HOUSEKEEPING: {message} (repeat)")
        if not hit:
            self.log(message)
            lines.append(f"0\t{message}")
        self.reports.mkdir(parents=True, exist_ok=True)
        self.repeat_file.write_text("\n".join(lines) + "\n", encoding="utf-8")

    # the attention file: "task NNN not merged to auto" lines survive, only update_merge_attention adds or drops them
    def _keep_merge(self) -> list[str]:
        if not self.attention_file.exists():
            return []
        text = self.attention_file.read_text(encoding="utf-8").splitlines()
        return [line for line in text if re.match(MERGE_ATTENTION, line, re.IGNORECASE)]

    def set_attention(self, message: str) -> None:
        if self.dry:
            return
        try:
            self.reports.mkdir(parents=True, exist_ok=True)
            lines = [f"Tree not clean: {message}", *self._keep_merge()]
            self.attention_file.write_text("\n".join(lines) + "\n", encoding="utf-8")
        except OSError:
            pass

    def clear_attention(self) -> None:
        if self.dry or not self.attention_file.exists():
            return
        try:
            kept = self._keep_merge()
            self.attention_file.write_text("\n".join(kept) + "\n" if kept else "", encoding="utf-8")
        except OSError:
            pass

    def tree(self) -> TreeStatus:
        return tree_status(self.root, self.cfg.whitelist, self.cfg.reports_rel)

    def switch_to_batch(self, branch: str, batch: str, merge: bool) -> bool:
        """Self-heal back to the batch branch: data files committed on the task branch, other changes stashed, no
        rebase, reset, clean, force or delete. With `merge` the task branch is also brought into the batch branch
        (fast-forward, else a merge commit). True when HEAD is on the batch branch afterwards."""
        g = self.g
        tree = self.tree()
        data_commit = ""
        if tree.white:
            g("add", "--", *tree.white)
            out = g("commit", "-m", "housekeeping: data files", "--", *tree.white)
            if out.ok:
                self.log(f"committed {len(tree.white)} data file(s) on {branch}")
                data_commit = "".join(g("rev-parse", "HEAD").lines)
            else:
                self.log_fail(f"data commit on {branch} failed: {_short(out.lines)}")
        saved = save_planner_files(self.root, tree.white)
        stash = ""
        out = g("switch", batch)
        if not out.ok:
            self.log_fail(f"switch to {batch} failed: {_short(out.lines)}")
            stamp = self.deps.now().strftime("%Y%m%d-%H%M%S")
            stash = f"housekeeping-{stamp}-{branch.replace('/', '_')}"
            rep = self.cfg.reports_rel
            out = g(
                "stash", "push", "--include-untracked", "-m", stash, "--", ".",
                f":(exclude){rep}/*.log", f":(exclude){rep}/*.txt", f":(exclude){self.cfg.tasks_rel}/*.md",
                f":(exclude){rep}/*.md", f":(exclude){self.cfg.tracker_base}.*",
            )  # fmt: skip
            if not out.ok:
                self.log_fail(f"stash failed: {_short(out.lines)}")
                self.set_attention(f"cannot switch to {batch}: {_short(out.lines)}")
                return False
            out = g("switch", batch)
            if not out.ok:
                self.log_fail(f"switch to {batch} still failed after stash: {_short(out.lines)}")
                if not g("stash", "pop").ok:
                    self.log(f"stash pop conflicted, stash {stash} kept")
                    self.set_attention(f"stash {stash} kept (pop conflicted), switch to {batch} failed")
                else:
                    self.set_attention(f"cannot switch to {batch}: {_short(out.lines)}")
                return False
        ok = True
        if merge:
            out = g("merge", "--ff-only", branch)
            if not out.ok:
                self.log_fail(f"ff-only merge of {branch} into {batch} failed: {_short(out.lines)}")
                out = g("merge", "--no-ff", "-m", f"Merge {branch} into {batch} (housekeeping)", branch)
                if not out.ok:
                    files = ", ".join(g("diff", "--name-only", "--diff-filter=U").lines)
                    g("merge", "--abort")
                    self.log_fail(f"merge of {branch} into {batch} conflicted in [{files}], aborted")
                    self.set_attention(f"merge of {branch} into {batch} conflicts in {files}")
                    ok = False
                else:
                    self.log(f"merged {branch} into {batch} with a merge commit")
            else:
                self.log(f"fast-forwarded {batch} to {branch}")
        if stash:
            if not g("stash", "pop").ok:
                files = ", ".join(g("diff", "--name-only", "--diff-filter=U").lines)
                self.log(f"stash pop conflicted, stash {stash} kept, files: {files}")
                self.set_attention(f"stash {stash} kept (pop conflicted in {files})")
                ok = False
            else:
                self.log(f"restored stash {stash}")
        # the planner commit did not land in HEAD (branch left, merge aborted): the planner's bytes win
        landed = bool(data_commit) and g("merge-base", "--is-ancestor", data_commit, "HEAD").ok
        back = [] if landed else restore_planner_files(self.root, saved, self.reports, self.deps.now())
        if back:
            for path in back:
                self.log(f"planner file changed under us: {path}")
            g("add", "--", *back)
            if [x for x in g("diff", "--cached", "--name-only", "--", *back).lines if x]:
                out = g("commit", "-m", "housekeeping: planner files kept across the switch", "--", *back)
                if not out.ok:
                    self.log_fail(f"planner keep commit on {batch} failed: {_short(out.lines)}")
        if ok:
            self.flush_repeat()
            self.clear_attention()
        return True

    def leave_task_branch(self, branch: str, num: str, branch_only: bool) -> tuple[HousekeepingResult | None, str]:
        """Step 6: back to the batch branch from task/*. Returns (a result when the pass ends here, the new branch)."""
        g = self.g
        verdict = _report_verdict(self.reports / f"{num}.md")
        leave = verdict not in ("GREEN", "NEEDS-EYES")  # RED or unknown is never merged
        shown = verdict or "unknown"
        if leave and not branch_only:
            self.log(f"on {branch}, not merged: verdict {shown}, left as is")
            return HousekeepingResult(skipped=True), branch
        if leave:
            self.log(f"on {branch}, not merged: verdict {shown}")
        listed = g("for-each-ref", "--sort=-committerdate", "--format=%(refname:short)", "refs/heads/auto/").lines
        autos = list(dict.fromkeys(b for b in [self.deps.base_branch(self.root), *listed] if b))
        batch = next((b for b in autos if g("merge-base", "--is-ancestor", b, branch).ok), None)
        if batch is None:  # the batch branch moved on: the newest auto/* that still shares history
            batch = next((b for b in autos if g("merge-base", b, branch).ok), None)
        if batch is None:
            self.log(f"on {branch}, no auto/* ancestor found: left as is")
            return HousekeepingResult(skipped=True), branch
        if not leave and self.deps.merge_mode(self.root, num) == "on-complete":
            leave = True
            self.log(f"on {branch}, not merged: waits for Mark completed")
        if self.dry:
            self.log(f"would switch to {batch} and merge {branch}")
        elif not self.switch_to_batch(branch, batch, not leave):
            return HousekeepingResult(skipped=True, message=f"Tree not clean: could not switch to {batch}"), branch
        elif verdict == "RED":
            try:
                self.deps.set_queue_note(self.root, num, "not merged: verdict RED")
            except Exception as error:  # a note failure must not stop the pass
                self.log(f"row note skipped: {error}")
        if not self.dry:
            try:
                restored = list(self.deps.restore_task_data_files(self.root, num))
                if restored:
                    self.log(f"kept {len(restored)} data file(s) of unmerged {branch} in the tree")
            except Exception as error:
                self.log(f"data file restore skipped: {error}")
        return None, batch

    def scratch_tmp_files(self) -> None:
        """Step 4: Docs/*.tmp, untracked only."""
        docs = self.root / self.cfg.docs_rel
        if not docs.is_dir():
            return
        for file in sorted(p for p in docs.iterdir() if p.is_file() and p.suffix.lower() == ".tmp"):
            rel = f"{self.cfg.docs_rel}/{file.name}"
            if self.g("ls-files", "--error-unmatch", rel).ok:
                continue
            if self.dry:
                self.log(f"would delete {rel}")
            else:
                file.unlink()
                self.log(f"deleted scratch {rel}")

    def unstage_junk(self) -> None:
        """Step 2: build output must never be committed."""
        for path in [x for x in self.g("diff", "--cached", "--name-only").lines if re.search(HK_JUNK, x)]:
            if self.dry:
                self.log(f"would unstage {path}")
            else:
                self.g("restore", "--staged", "--", path)
                self.log(f"unstaged {path}")

    def untrack_config_dir(self) -> None:
        """Step 5: the installed config folder out of git (one time), only when nothing else is staged."""
        g, cdir = self.g, self.cfg.config_dir
        tracked = [x for x in g("ls-files", cdir).lines if x]
        foreign = [
            x
            for x in g("diff", "--cached", "--name-only").lines
            if not re.match(rf"^(\.gitignore$|{re.escape(cdir)}/)", x) and (self.dry or not re.search(HK_JUNK, x))
        ]
        if tracked and foreign:
            self.log(f"other files are staged, {cdir} untrack postponed")
        elif tracked:
            if self.dry:
                self.log(f"would untrack {cdir} ({len(tracked)} files) and ignore it")
                return
            ignore = self.root / ".gitignore"
            text = ignore.read_text(encoding="utf-8") if ignore.exists() else ""
            if not re.search(rf"(?m)^{re.escape(cdir)}/\s*$", text):
                sep = "\n" if text and not text.endswith("\n") else ""
                with ignore.open("ab") as handle:
                    handle.write(f"{sep}{self.cfg.config_note}\n{cdir}/\n".encode())
            g("rm", "-r", "--cached", "-q", cdir)
            g("add", "--", ".gitignore")
            out = g("commit", "-m", f"chore: {cdir} is installed by the watcher")
            if out.ok:
                self.log(f"untracked {cdir}, added to .gitignore, committed")
            else:
                self.log(f"commit of {cdir} change failed: {' '.join(out.lines)}")

    def move_scratch_scripts(self) -> None:
        """Step 7: one-off scripts in the tools folder go to the scratch folder (moved, never deleted, never
        overwritten). Tracked files are never moved."""
        g, cfg = self.g, self.cfg
        folder = self.root / cfg.tools_dir
        names = sorted(f"{cfg.tools_dir}/{p.name}" for p in folder.iterdir() if p.is_file()) if folder.is_dir() else []
        tracked = [x for x in g("ls-files", cfg.tools_dir).lines if x]
        moves = scratch_moves(names, cfg.permanent_tools, tracked, cfg.tools_dir)
        if not moves:
            return
        scratch = self.root / cfg.scratch_dir
        removed: list[str] = []
        for rel in moves:
            leaf = Path(rel).name
            if self.dry:
                self.log(f"would move {rel} to {cfg.scratch_dir}/")
                continue
            scratch.mkdir(parents=True, exist_ok=True)
            dest = scratch / leaf
            if dest.exists():
                stamp = self.deps.now().strftime("%Y%m%d%H%M%S")
                dest = scratch / f"{Path(leaf).stem}-{stamp}{Path(leaf).suffix}"
            if g("ls-files", "--error-unmatch", rel).ok:
                g("rm", "--cached", "-q", "--", rel)
                removed.append(rel)
            shutil.move(str(self.root / rel), str(dest))
            self.log(f"moved {rel} to {cfg.scratch_dir}/")
        if removed:
            out = g("commit", "-m", "chore: move scratch scripts (watcher)", "--", *removed)
            if out.ok:
                self.log(f"committed removal of {len(removed)} scratch script(s) from git")
            else:
                self.log(f"scratch commit failed: {' '.join(out.lines)}")

    def commit_planner(self, paths: Sequence[str]) -> dict[str, str]:
        """Step 3: the whitelist commit. Every file is held open for reading through add and commit, so a file another
        writer has locked is skipped, never committed half-written. Returns path -> skip reason."""
        skip: dict[str, str] = {}
        ok: list[str] = []
        with ExitStack() as stack:
            for path in paths:
                file = self.root / path
                if recently_written(self.reports, file, now=self.deps.now()):
                    skip[path] = "recent write"
                    continue
                if file.is_file():
                    try:
                        stack.enter_context(file.open("rb"))
                    except OSError:
                        skip[path] = "open by another writer"
                        continue
                ok.append(path)
            if ok:
                self.g("add", "--", *ok)
                out = self.g("commit", "-m", "chore: planner files (watcher)", "--", *ok)
                if out.ok:
                    self.log(f"committed {len(ok)} planner file(s)")
                else:
                    self.log(f"planner commit failed: {' '.join(out.lines)}")
        return skip


def invoke_housekeeping(
    root: Path,
    cfg: HousekeepingConfig,
    deps: HousekeepingDeps,
    dry: bool = False,
    branch_only: bool = False,
    git: GitRun | None = None,
) -> HousekeepingResult:
    """One housekeeping pass: leave a finished task branch, commit the pipeline's data files, tidy scratch files.
    Whitelisted and non-destructive; every action goes to housekeeping.log, an error is logged, never raised.
    `branch_only` (before a job) only leaves a task branch and returns before any commit."""
    run = _Pass(root, cfg, deps, git or make_git(root), dry)
    try:
        head = run.g("rev-parse", "--abbrev-ref", "HEAD")
        if not head.ok:
            run.log(f"git error, skipped: {_short(head.lines)}")
            return HousekeepingResult(skipped=True)
        branch = "".join(head.lines)
        git_dir = root / ".git"
        if (git_dir / "MERGE_HEAD").exists() or list(git_dir.glob("rebase-*")):
            run.log("git operation in progress, housekeeping skipped")
            return HousekeepingResult(skipped=True)
        task = re.match(r"^task/(\d{3})-", branch)
        if task:
            ended, branch = run.leave_task_branch(branch, task.group(1), branch_only)
            if ended:
                return ended
        if branch_only:
            return HousekeepingResult()
        if not deps.is_batch_branch(root, branch):
            run.log(f"on '{branch}' (not auto/*), housekeeping skipped")
            return HousekeepingResult(skipped=True)
        run.scratch_tmp_files()
        run.unstage_junk()
        run.untrack_config_dir()
        run.move_scratch_scripts()
        tree = run.tree()
        if tree.white:
            if dry:
                run.log(f"would commit {len(tree.white)} planner file(s): {', '.join(tree.white)}")
            else:
                skipped = run.commit_planner(tree.white)
                if skipped:  # one retry instead of giving up for the whole run
                    for path, reason in skipped.items():
                        run.log(f"planner file skipped ({reason}): {path}")
                    wait = planner_retry_wait(skipped)
                    run.log(f"planner retry in {wait} s")
                    deps.sleep(wait)
                    for path, reason in run.commit_planner(list(skipped)).items():
                        run.log(f"planner file skipped ({reason}, after retry): {path}")
        message = ""
        if tree.dirty:
            message = f"dirty (not whitelisted): {tree.dirty} files (top: {format_top_dirs(tree.dirs)})"
            run.log(message)
        return HousekeepingResult(message=message, dirty=tree.dirty)
    except Exception as error:  # housekeeping must never stop the watcher
        run.log(f"error: {error}")
        return HousekeepingResult()
