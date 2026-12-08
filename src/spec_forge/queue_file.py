"""Readers for the QUEUE.md rows and the owner's verdict file (DECISIONS 040).

Port of Read-QueueRows (row part) and Read-OwnerVerdicts (REDO part), core/progress_lib.ps1.
Files are read as bytes, so CRLF and LF both work. A missing file gives an empty result.
"""

from __future__ import annotations

import re
from pathlib import Path

from spec_forge.deps import QueueState
from spec_forge.queue_rows import get_queue_cells

_VERDICT = re.compile(r"^(\d{3}) (OK|REDO|CLEAR) (\S+)(?: (.*))?$")


def read_queue_states(queue: Path) -> dict[str, QueueState]:
    """Status and verdict of every QUEUE.md row, by number. A row that is not five cells is skipped."""
    if not queue.exists():
        return {}
    states: dict[str, QueueState] = {}
    for line in queue.read_bytes().decode("utf-8").splitlines():
        cells = get_queue_cells(line)
        if cells is None or len(cells) != 5:
            continue
        states[cells[0]] = QueueState(status=cells[2], verdict=cells[3])
    return states


def read_redo(verdicts: Path) -> set[str]:
    """Numbers whose last owner verdict is REDO. CLEAR removes an earlier verdict; OK never redoes."""
    if not verdicts.exists():
        return set()
    last: dict[str, str] = {}
    for line in verdicts.read_bytes().decode("utf-8").splitlines():
        match = _VERDICT.match(line)
        if match is None:
            continue
        number, action = match.group(1), match.group(2)
        if action == "CLEAR":
            last.pop(number, None)
        else:
            last[number] = action
    return {number for number, action in last.items() if action == "REDO"}
