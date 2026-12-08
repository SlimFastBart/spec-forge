"""Switch one job between todo and hold: the QUEUE.md row, the spec's Status line, the queue order and the run file.

Port of Set-QueueRowStatus and Set-QueueOrderAfterMove (core/queue_switch.ps1, core/board_lib.ps1), DECISIONS 037.
Files are read and written as bytes, so the line endings (CRLF in the PowerShell era) stay as they were.
The state lock is the file lock of DECISIONS 017: a fresh lock from another writer stops the switch.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from spec_forge.hold import HoldError, set_job_status
from spec_forge.jobs import queue_run_order
from spec_forge.locks import StateLockTimeout, state_lock
from spec_forge.queue_order import read_order, write_order
from spec_forge.queue_rows import format_queue_row, get_queue_cells


class QueueSwitchError(ValueError):
    pass


@dataclass(frozen=True)
class SwitchResult:
    job: str
    status: str
    moved: str
    order: list[str]


_JOB = re.compile(r"^\d{3}$")
_STATUS_LINE = re.compile(r"^Status:\s*\S+")


def _read_lines(path: Path) -> list[str]:
    return path.read_bytes().decode("utf-8").splitlines(keepends=True)


def _write_lines(path: Path, lines: list[str]) -> None:
    path.write_bytes("".join(lines).encode("utf-8"))


def _find_row(lines: list[str], job: str) -> tuple[int, list[str]] | None:
    for index, line in enumerate(lines):
        cells = get_queue_cells(line)
        if cells is not None and cells[0] == job:
            return index, cells
    return None


def _todo_numbers(lines: list[str], skip: set[str]) -> list[str]:
    numbers: list[str] = []
    for line in lines:
        cells = get_queue_cells(line)
        if cells is not None and len(cells) > 2 and cells[2] == "todo" and cells[0] not in skip:
            numbers.append(cells[0])
    return numbers


def _set_spec_status(spec: Path, to: str) -> None:
    if not spec.exists():
        return
    lines = _read_lines(spec)
    for index in range(min(4, len(lines))):
        if _STATUS_LINE.match(lines[index]):
            lines[index] = _STATUS_LINE.sub(f"Status: {to}", lines[index], count=1)
            break
    _write_lines(spec, lines)


def switch_job(
    queue: Path,
    tasks: Path,
    inbox: Path,
    order: Path,
    job: str,
    to: str,
    running: str | None,
    lock: Path,
    before: str | None = None,
    lock_timeout: float = 15.0,
) -> SwitchResult:
    """Hold or release job under the state lock (DECISIONS 038). Raises QueueSwitchError when another switch
    holds the lock, for a bad request, a job that is not a todo or hold row, or the running job. The lock is
    released in every case. Switching to the status the row already has changes nothing."""
    try:
        with state_lock(lock, "queue-switch", timeout=lock_timeout):
            return _switch(queue, tasks, inbox, order, job, to, running, before)
    except StateLockTimeout as error:
        raise QueueSwitchError("busy: another switch holds the state lock") from error


def _switch(
    queue: Path,
    tasks: Path,
    inbox: Path,
    order: Path,
    job: str,
    to: str,
    running: str | None,
    before: str | None,
) -> SwitchResult:
    if not _JOB.fullmatch(job):
        raise QueueSwitchError(f"job is not three digits: {job!r}")
    if to not in ("todo", "hold"):
        raise QueueSwitchError(f"status must be todo or hold: {to!r}")
    lines = _read_lines(queue)
    found = _find_row(lines, job)
    if found is None:
        raise QueueSwitchError(f"not found: {job}")
    index, cells = found
    file = cells[1] if len(cells) > 1 else ""
    current = cells[2] if len(cells) > 2 else ""
    verdict = cells[3] if len(cells) > 3 else ""
    note = cells[4] if len(cells) > 4 else ""
    if job == running:
        raise QueueSwitchError("conflict: running")
    if current not in ("todo", "hold"):
        raise QueueSwitchError(f"conflict: {'RED' if verdict == 'RED' else current}")
    if current == to:
        return SwitchResult(job, to, "", read_order(order))

    try:
        moved = set_job_status(inbox, job, to, running)
    except HoldError as error:
        raise QueueSwitchError(str(error)) from error

    ending = lines[index][len(lines[index].rstrip("\r\n")) :]
    lines[index] = format_queue_row(job, file, to, verdict, note) + ending
    _write_lines(queue, lines)
    if file:
        _set_spec_status(tasks / file, to)

    todo = _todo_numbers(lines, skip={job, running or ""})
    numbers = queue_run_order(todo, read_order(order))
    if to == "todo":
        if before is not None and before in numbers:
            numbers.insert(numbers.index(before), job)
        else:
            numbers.append(job)
    write_order(order, numbers)
    return SwitchResult(job, to, moved, numbers)
