"""Merge rules, part 1: path kinds, commit selection, queue and union text (DECISIONS 088).

Port of the pure functions of core/merge_lib.ps1. Data folders are a DataRels value and the settings file is an
argument, so no folder name is fixed here. PowerShell's -like and -eq compare without case, so `like` and the name
comparisons here do too (as in lint.py).
"""

from __future__ import annotations

import fnmatch
import json
import os
import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, NamedTuple

PathKinds = dict[str, list[str]]
KIND_ORDER = ("union", "ephemeral", "generated", "data")
_NAMED = re.compile(r"[A-Za-z0-9_.*-]+(?:/[A-Za-z0-9_.*-]*)+|\b[A-Za-z0-9_.-]+\.[A-Za-z0-9]{1,8}\b")


@dataclass(frozen=True)
class DataRels:
    """The repo-relative data folders and files of a project (the layout of Docs/ by default)."""

    tasks: str = "Docs/Tasks"
    reports: str = "Docs/Reports"
    index: str = "Docs/Index"
    tracker: str = "Docs/Tasks/Tracker.json"
    tracker_log: str = "Docs/Tasks/Tracker.log"
    knowledge: str = "Docs/Knowledge"

    @property
    def tracker_base(self) -> str:
        """The tracker path without its extension: 'Docs/Tasks/Tracker'."""
        return os.path.splitext(self.tracker)[0]


class LeftOut(NamedTuple):
    path: str
    why: str


class CommitSelection(NamedTuple):
    add: list[str]
    left: list[LeftOut]


def like(path: str, pattern: str) -> bool:
    """PowerShell -like: a wildcard match (* ? [set]) without case."""
    return fnmatch.fnmatchcase(path.lower(), pattern.lower())


def read_settings_dict(settings_file: Path) -> dict[str, Any]:
    try:
        data: Any = json.loads(settings_file.read_text(encoding="utf-8")) if settings_file.exists() else {}
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def string_list(value: Any) -> list[str]:
    return [str(v) for v in value] if isinstance(value, list) else [str(value)]


def default_path_kinds(rels: DataRels) -> PathKinds:
    """The default path kinds (-like patterns, '/' separators). generated = rewritten by the watcher after every job;
    ephemeral = job files that never go into git; union = merged line by line; data = bookkeeping with its own rule."""
    r, x, t = rels.reports, rels.index, rels.tasks
    return {
        "generated": [
            f"{r}/refused-commands.md", f"{r}/stage-times.md", f"{r}/background_checks.json", f"{r}/flaky-tests.md",
            f"{r}/watcher_script.txt", f"{r}/watcher_old_code.txt", f"{x}/*.tsv", f"{rels.knowledge}/*",
        ],
        "ephemeral": [
            f"{r}/dirty-at-start-*.txt", f"{r}/jobbase-*.txt", f"{r}/brief-*.md", f"{r}/run-*.log", f"{r}/*-usage.md",
            f"{r}/refusal-*.txt",
        ],
        "union": [
            f"{x}/agent_notes.tsv", f"{x}/agent_symbols.tsv", f"{x}/agent_calls.tsv", f"{x}/test_symbols.tsv",
            f"{x}/symbols.tsv", "Docs/Tests.md", f"{r}/completed.txt",
        ],
        "data": [f"{t}/QUEUE.md", f"{r}/[0-9][0-9][0-9].md", f"{rels.tracker_base}*", f"{t}/inbox/*"],
    }  # fmt: skip


def read_path_kinds(settings_file: Path, defaults: PathKinds) -> PathKinds:
    """The path kinds of a project: the `path_kinds` setting (any of the four keys overrides its default list)."""
    kinds = {name: list(patterns) for name, patterns in defaults.items()}
    configured = read_settings_dict(settings_file).get("path_kinds")
    if isinstance(configured, dict):
        for name in kinds:
            if configured.get(name) is not None:
                kinds[name] = string_list(configured[name])
    return kinds


def path_kind_of(path: str, kinds: Mapping[str, Sequence[str]]) -> str:
    """The kind of a path: union first, then ephemeral, generated, data; '' = an owner file."""
    for name in KIND_ORDER:
        if any(pattern and like(path, pattern) for pattern in kinds.get(name, ())):
            return name
    return ""


def merge_data_paths(settings_file: Path, rels: DataRels) -> list[str]:
    """Bookkeeping path patterns that never block a merge: the `data_paths` setting, else the default."""
    configured = read_settings_dict(settings_file).get("data_paths")
    if configured is not None:
        return string_list(configured)
    return [
        f"{rels.tasks}/QUEUE.md",
        f"{rels.tasks}/inbox/*",
        f"{rels.reports}/*",
        f"{rels.tracker_base}*",
        f"{rels.index}/*.tsv",
    ]


def merge_path_kind(path: str, patterns: Iterable[str], num: str) -> str:
    """Kind of a conflicting path: 'queue' (QUEUE.md: rows merged), 'task' (a file of task num: the task's side), 'data'
    (other bookkeeping: the batch side) or 'code' (the owner decides)."""
    if not any(pattern and like(path, pattern) for pattern in patterns):
        return "code"
    if like(path, "*/QUEUE.md") or path.lower() == "queue.md":
        return "queue"
    leaf = path.rsplit("/", 1)[-1]
    if num and (
        re.match(rf"^{num}([-.]|$)", leaf, re.IGNORECASE)
        or re.search(rf"-{num}\.[A-Za-z0-9]+$", leaf, re.IGNORECASE)
        or re.search(rf"/{num}/", path, re.IGNORECASE)
    ):
        return "task"
    return "data"


def _row(text: str, num: str) -> str:
    match = re.search(rf"(?m)^\|\s*{re.escape(num)}\s*\|.*$", text)
    return match.group(0) if match else ""


def merge_queue_text(batch: str, task: str, nums: Iterable[str]) -> str:
    """The batch QUEUE text with the task's rows put back: the first of nums (the merging task) replaces its batch row,
    every other (stacked dependency) row is only added when the batch has none; no other row is touched."""
    out = batch.replace("\r", "")
    task_text = task.replace("\r", "")
    first = True
    for num in nums:
        task_row, batch_row = _row(task_text, num), _row(out, num)
        if task_row and batch_row and first:
            out = out.replace(batch_row, task_row)
        elif task_row and not batch_row:
            out = out.rstrip("\n") + "\n" + task_row + "\n"
        first = False
    return out


def add_missing_queue_rows(text: str, other: str) -> str:
    """text with every numbered row of other (`| NNN | ...`) that text has no row for appended; nothing else changes."""
    out = text.replace("\r", "")
    for match in re.finditer(r"(?m)^\|\s*(\d{3})\s*\|.*$", other.replace("\r", "")):
        if not re.search(rf"(?m)^\|\s*{match.group(1)}\s*\|", out):
            out = out.rstrip("\n") + "\n" + match.group(0) + "\n"
    return out


def _split_lines(text: str) -> list[str]:
    clean = text.replace("\r", "").lstrip("﻿")
    clean = clean[:-1] if clean.endswith("\n") else clean
    return clean.split("\n") if clean else []


def _index_from(items: list[str], value: str, start: int) -> int:
    for index in range(min(start, len(items)), len(items)):
        if items[index] == value:
            return index
    return -1


def merge_union_text(ours: str, theirs: str, path: str) -> str:
    """Line union of two versions of a union file. .tsv: every non-empty line of both, sorted and de-duplicated;
    completed.txt: ours plus theirs' missing lines appended; else (Tests.md rows): theirs' missing lines inserted
    after their nearest earlier line."""
    mine, other = _split_lines(ours), _split_lines(theirs)
    if like(path, "*.tsv"):
        return "\n".join(sorted({line for line in mine + other if line})) + "\n"
    out = list(mine)
    have = set(mine)
    append = like(path, "*completed.txt")
    pos = 0
    for line in other:
        if line == "":
            continue
        if line in have:
            index = _index_from(out, line, pos)
            if index < 0:
                index = out.index(line)
            pos = index + 1
            continue
        if append:
            out.append(line)
        else:
            out.insert(pos, line)
            pos += 1
        have.add(line)
    return "\n".join(out) + "\n"


def select_commit_paths(
    dirty: Iterable[str],
    start: Mapping[str, str] | None,
    current_hash: Callable[[str], str],
    planner: Sequence[str],
    spec_text: str,
    rels: DataRels,
    ephemeral: Sequence[str] = (),
    num: str = "",
    tracked: Sequence[str] = (),
) -> CommitSelection:
    """Which dirty paths a job commits. `start` is the dirty-at-start snapshot (None = no snapshot), `current_hash` the
    hash of a path now, `planner` the planner prefixes; a planner path the spec names (path, folder or file name) is
    committed. Returns the paths to add and the paths left out with the reason."""
    named = [m.group(0).rstrip(".") for m in _NAMED.finditer(spec_text)]
    tracked_set = set(tracked)
    add: list[str] = []
    left: list[LeftOut] = []
    for path in dirty:
        if not path:
            continue
        if like(path, "*Tasks/QUEUE.md"):
            left.append(LeftOut(path, "watcher file (the watcher writes the row on the batch branch)"))
            continue
        if like(path, f"*{rels.tracker}") or like(path, f"*{rels.tracker_log}"):
            left.append(LeftOut(path, "dashboard file (the watcher's planner commit takes it)"))
            continue
        if like(path, "*Reports/completed.txt"):
            left.append(LeftOut(path, "dashboard file (Mark completed writes it on the batch branch)"))
            continue
        if any(pattern and like(path, pattern) for pattern in ephemeral):
            left.append(LeftOut(path, "ephemeral job file (kept out of git)"))
            continue
        leaf = path.rsplit("/", 1)[-1]
        other = re.match(r"^(\d{3})-", leaf)
        if num and like(path, "Tests/*") and other and other.group(1) != num and path not in tracked_set:
            left.append(LeftOut(path, f"test file of another task (task {other.group(1)})"))
            continue
        is_planner = any(prefix and (path.lower() == prefix.lower() or path.startswith(prefix)) for prefix in planner)
        is_named = any(
            path.lower() == n.lower() or leaf.lower() == n.lower() or path.startswith(n.rstrip("/") + "/")
            for n in named
        )
        if is_planner and not is_named:
            left.append(LeftOut(path, "planner path"))
            continue
        if start is not None and path in start and start[path].lower() == current_hash(path).lower():
            left.append(LeftOut(path, "dirty at start, untouched"))
            continue
        add.append(path)
    return CommitSelection(add, left)


def select_narrow_files(
    committed: Iterable[str], dirty_add: Iterable[str], kinds: Mapping[str, Sequence[str]]
) -> list[str]:
    """The files a narrow verify tests: the job's committed diff plus the dirty files it adds, owner files only (no
    generated, union, data or ephemeral bookkeeping), each once."""
    out: list[str] = []
    for path in [*committed, *dirty_add]:
        if path and path not in out and not path_kind_of(path, kinds):
            out.append(path)
    return out
