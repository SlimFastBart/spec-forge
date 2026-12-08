"""QUEUE.md row helpers: parse, format, repair and check one table row.

Port of Get-QueueCells, Format-QueueRow, Repair-QueueRow and Test-QueueRow in core/progress_lib.ps1.
The PowerShell name Test-QueueRow is is_queue_row_valid here: pytest would collect a test_* name as a test.
Where PowerShell compared without case (-match, -notmatch) the regexes use IGNORECASE; the comparisons
with -ceq and -cnotin are exact.
"""

from __future__ import annotations

import re
from pathlib import Path

QUEUE_STATUSES: tuple[str, ...] = ("todo", "hold", "running", "done", "superseded", "failed")
QUEUE_VERDICTS: tuple[str, ...] = ("GREEN", "NEEDS-EYES", "RED", "OK", "REVIEW-FAIL")

_ROW_START = re.compile(r"^\|\s*\d{3}\s*\|")
_REPORT_CELL = re.compile(r"^(Docs/)?Reports/\d{3}\.md$", re.IGNORECASE)


def get_queue_cells(line: str) -> list[str] | None:
    """The trimmed cells of a row, or None when the line is not a row (it must start with a 3-digit number)."""
    if not _ROW_START.match(line):
        return None
    cells = [part.strip() for part in line.strip().split("|")[1:]]
    if line.rstrip().endswith("|"):
        cells = cells[:-1]  # the empty piece after the last pipe
    return cells


def format_queue_row(num: str, file: str, status: str, verdict: str, note: str) -> str:
    """Write a row. A pipe in the note becomes a slash, so the row keeps five cells; an empty cell is one space."""
    clean_note = re.sub(r"[\r\n]+", " ", note.replace("|", "/")).strip()
    cells = [num, file, status, verdict, clean_note]
    return "|" + "|".join(f" {c} " if c else " " for c in cells) + "|"


def repair_queue_row(line: str) -> str:
    """Put a row back into the five-cell shape, or return '' when it cannot be repaired."""
    cells = get_queue_cells(line)
    if cells is None or len(cells) < 4 or cells[2] not in QUEUE_VERDICTS:
        return ""
    rest = [c for c in cells[4:] if c]
    if _REPORT_CELL.match(cells[3]):
        note = cells[3] + (f" ({'; '.join(rest)})" if rest else "")
    elif cells[3] == cells[2]:
        note = "; ".join(rest)
    else:
        return ""
    status = "failed" if cells[2] == "RED" else "done"
    return format_queue_row(cells[0], cells[1], status, cells[2], note)


def is_queue_row_valid(line: str, tasks_dir: Path) -> bool:
    """A five-cell row with a known status, a known verdict (if any) and an existing spec file."""
    cells = get_queue_cells(line)
    if cells is None or len(cells) != 5 or not line.rstrip().endswith("|"):
        return False
    if not re.match(rf"^{re.escape(cells[0])}-[^/\\]+\.md$", cells[1], re.IGNORECASE):
        return False
    if cells[2] not in QUEUE_STATUSES:
        return False
    if cells[3] and cells[3] not in QUEUE_VERDICTS:
        return False
    return (tasks_dir / cells[1]).exists()
