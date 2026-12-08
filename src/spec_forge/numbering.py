"""Task numbers and their checks: the next free number, numbering problems, and the job file (DECISIONS 042).

Port of Get-NextTaskNumber, Get-NumberingProblems and New-JobFile (core/dispatch_lib.ps1). The PowerShell state lock is
not taken here; the caller holds the QueueSwitch lock (DECISIONS 038) when it writes QUEUE.md.
"""

from __future__ import annotations

import re
import time
from collections.abc import Callable
from contextlib import AbstractContextManager
from pathlib import Path

from spec_forge.locks import state_lock

_NUMBER_PREFIX = re.compile(r"(\d{3})(?!\d)")
_SPEC_NAME = re.compile(r"^(\d{3})(?!\d).*\.md$", re.IGNORECASE)
_QUEUE_ROW = re.compile(r"^\|\s*(\d{3})\s*\|\s*([^|\s]+)\s*\|")
_SKIPPED_STATUS = re.compile(r"Status:\s*(superseded|cancelled)", re.IGNORECASE)


def _queue_rows(queue: Path) -> list[tuple[str, str]]:
    if not queue.exists():
        return []
    rows: list[tuple[str, str]] = []
    for line in queue.read_bytes().decode("utf-8").splitlines():
        match = _QUEUE_ROW.match(line)
        if match is not None:
            rows.append((match.group(1), match.group(2)))
    return rows


def next_task_number(tasks: Path, reports: Path, queue: Path) -> str:
    """One more than the highest number in the task folder, the reports, the inbox (recursively) and QUEUE.md."""
    seen: list[str] = []
    for folder, recursive in ((tasks, False), (reports, False), (tasks / "inbox", True)):
        if not folder.exists():
            continue
        paths = folder.rglob("*") if recursive else folder.iterdir()
        seen.extend(path.name for path in paths if path.is_file())
    highest = 0
    for name in seen:
        match = _NUMBER_PREFIX.match(name)
        if match is not None:
            highest = max(highest, int(match.group(1)))
    for number, _ in _queue_rows(queue):
        highest = max(highest, int(number))
    return f"{highest + 1:03d}"


def numbering_problems(tasks: Path, queue: Path) -> list[str]:
    """Spec files without a queue row, and two spec files with one number.

    Superseded and cancelled specs are skipped.
    """
    problems: list[str] = []
    rows = {name for _, name in _queue_rows(queue)}
    by_number: dict[str, list[str]] = {}
    specs = sorted((p for p in tasks.iterdir() if p.is_file() and _SPEC_NAME.match(p.name)), key=lambda p: p.name)
    for spec in specs:
        head = "\n".join(spec.read_bytes().decode("utf-8").splitlines()[:6])
        if _SKIPPED_STATUS.search(head):
            continue
        by_number.setdefault(spec.name[:3], []).append(spec.name)
        if spec.name not in rows:
            problems.append(f"spec without a QUEUE row: {spec.name}")
    for number in sorted(by_number):
        if len(by_number[number]) > 1:
            problems.append(f"two spec files with number {number}: {', '.join(by_number[number])}")
    return problems


def create_job_file(inbox: Path, name: str) -> Path:
    """Create inbox/<name>.run if it is missing. An existing run file is left as it is."""
    inbox.mkdir(parents=True, exist_ok=True)
    run = inbox / f"{name}.run"
    if not run.exists():
        run.write_bytes(b"")
    return run


def numbering_lock(
    tasks: Path,
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.time,
) -> AbstractContextManager[None]:
    """The shared state lock for numbers and QUEUE.md, as the PowerShell side names it (Docs/Tasks/.numbering.lock).
    Hold it around next_task_number, the QUEUE.md write and create_job_file (DECISIONS 051)."""
    return state_lock(tasks / ".numbering.lock", "numbering", sleep=sleep, clock=clock)
