"""The QUEUE.md row reader and the one row writer (DECISIONS 097).

Port of Read-QueueRows, Repair-QueueFile, Set-QueueRow, Update-QueueText and Get-ShortHash (core/progress_lib.ps1).
The planner writes QUEUE.md without the state lock, so a write re-reads the file just before replacing it: a file
that changed in between is never overwritten, it is read again and the change applied again (the outside rows stay).
"""

from __future__ import annotations

import hashlib
import os
import re
import time
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import NamedTuple

from spec_forge.queue_rows import format_queue_row, get_queue_cells, is_queue_row_valid, repair_queue_row

MAX_TRIES = 20
_STAMP = "%Y-%m-%dT%H:%M:%S"


class QueueRow(NamedTuple):
    num: str
    file: str
    status: str
    verdict: str
    note: str


class RowFix(NamedTuple):
    num: str
    line: str
    line_no: int


class QueueRows(NamedTuple):
    rows: list[QueueRow]
    bad: list[RowFix]
    repaired: list[RowFix]


def short_hash(data: bytes) -> str:
    """First 8 hex digits of the SHA-1 of the bytes (log stamp only)."""
    return hashlib.sha1(data, usedforsecurity=False).hexdigest()[:8]


def read_queue_rows(tasks_dir: Path) -> QueueRows:
    """The valid rows of QUEUE.md; a repairable row is returned repaired (and listed), a bad row is only listed."""
    result = QueueRows([], [], [])
    queue = tasks_dir / "QUEUE.md"
    if not queue.exists():
        return result
    for number, line in enumerate(queue.read_text(encoding="utf-8-sig", errors="replace").splitlines(), start=1):
        cells = get_queue_cells(line)
        if cells is None:
            continue
        use = line
        if not is_queue_row_valid(line, tasks_dir):
            fixed = repair_queue_row(line)
            if fixed and is_queue_row_valid(fixed, tasks_dir):
                use = fixed
                result.repaired.append(RowFix(cells[0], fixed, number))
            else:
                result.bad.append(RowFix(cells[0], line, number))
                continue
        cells = get_queue_cells(use) or cells
        result.rows.append(QueueRow(*cells[:5]))
    return result


def update_queue_text(
    queue: Path,
    log: Path,
    change: Callable[[str], str],
    now: datetime,
    *,
    wait_seconds: float = 10.0,
    race_hook: Callable[[], None] | None = None,
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.monotonic,
) -> None:
    """The one read-modify-write of QUEUE.md. `change` maps the text to the new text. A file open elsewhere is waited
    for up to `wait_seconds`; a file changed between the read and the write is re-read (20 tries). The log gets
    `QUEUE hash <before> -> <after>` per write and a line per retry. `race_hook` (tests) runs between read and write."""
    started = clock()
    waited_ms = 0

    def wait(since: float) -> None:
        nonlocal waited_ms
        if clock() - started >= wait_seconds:
            raise RuntimeError(f"QUEUE.md not written: {queue} stayed open by another handle for {wait_seconds:g} s")
        sleep(0.1)
        waited_ms += int((clock() - since) * 1000)

    tries = 0
    while tries < MAX_TRIES:
        since = clock()
        try:
            old = queue.read_bytes()
        except OSError:
            wait(since)
            continue
        new = change(old.decode("utf-8", errors="replace").lstrip("﻿")).encode("utf-8")
        if race_hook:
            race_hook()
        try:
            current = queue.read_bytes()
        except OSError:
            wait(since)
            continue
        tries += 1
        line = f"QUEUE changed by an outside writer between read and write (try {tries}): re-read, its rows kept"
        if current == old:
            tmp = queue.with_name(f"{queue.name}.{os.getpid()}.tmp")
            try:
                tmp.write_bytes(new)
                os.replace(tmp, queue)
            except OSError:
                tmp.unlink(missing_ok=True)
                wait(since)
                continue
            line = f"QUEUE hash {short_hash(old)} -> {short_hash(new)}"
        if waited_ms > 0:
            line += f" (waited {waited_ms} ms for a handle open elsewhere)"
        try:
            log.parent.mkdir(parents=True, exist_ok=True)
            with log.open("ab") as handle:
                handle.write(f"{now.strftime(_STAMP)} {line}\n".encode())
        except OSError:
            pass
        if line.startswith("QUEUE hash"):
            return
    raise RuntimeError("QUEUE.md not written: it kept changing for 20 tries")


def repair_queue_file(tasks_dir: Path, log: Path, now: datetime) -> list[str]:
    """Write repaired rows back and log 'repaired row NNN'. The caller holds the state lock. Returns the numbers."""
    found = read_queue_rows(tasks_dir)
    if not found.repaired:
        return []

    def change(text: str) -> str:
        lines = re.split(r"\r?\n", text.rstrip("\r\n"))
        for fix in found.repaired:  # only when that line still holds that row (an outside writer may have moved it)
            if fix.line_no <= len(lines):
                cells = get_queue_cells(lines[fix.line_no - 1])
                if cells and cells[0] == fix.num:
                    lines[fix.line_no - 1] = fix.line
        return "\n".join(lines) + "\n"

    update_queue_text(tasks_dir / "QUEUE.md", log, change, now)
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("ab") as handle:
        for fix in found.repaired:
            handle.write(f"{now.strftime(_STAMP)} repaired row {fix.num}\n".encode())
    return [fix.num for fix in found.repaired]


def set_queue_row(
    tasks_dir: Path, log: Path, now: datetime, num: str, file: str, status: str, verdict: str = "", note: str = ""
) -> str:
    """THE one QUEUE row writer: builds the row, validates it, replaces the row with that number or appends it.
    Raises ValueError 'invalid row: ...'. The caller holds the state lock."""
    row = format_queue_row(num, file, status, verdict, note)
    if not is_queue_row_valid(row, tasks_dir):
        raise ValueError(f"invalid row: {row}")
    pattern = re.compile(rf"^\|\s*{re.escape(num)}\s*\|[^\r\n]*", re.MULTILINE)

    def change(text: str) -> str:
        found = pattern.search(text)
        if found:
            return text[: found.start()] + row + text[found.end() :]
        return text.rstrip("\r\n") + "\n" + row + "\n"

    update_queue_text(tasks_dir / "QUEUE.md", log, change, now)
    return row
