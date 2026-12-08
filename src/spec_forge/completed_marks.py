"""Completed marks: the owner's Mark completed / Back to Done clicks, kept in reports/completed.txt (DECISIONS 093).

Port of Get-CompletedMarks, Format-CompletedLine and Add-CompletedMark (core/board_lib.ps1). Only the owner's click
writes this file, never the watcher.
"""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path

_MARK = re.compile(r"(\d{3}) (COMPLETED|OPEN) (\S+)\s*")
_STAMP = "%Y-%m-%dT%H:%M:%S"


def get_completed_marks(text: str) -> dict[str, str]:
    """Number -> latest state (COMPLETED or OPEN); lines that do not fit are ignored."""
    marks: dict[str, str] = {}
    for line in re.split(r"\r?\n", text):
        found = _MARK.fullmatch(line)
        if found:
            marks[found.group(1)] = found.group(2)
    return marks


def format_completed_line(num: str, state: str, now: datetime) -> str:
    """The one line a click writes; raises ValueError on a bad number or state (state is exact upper case)."""
    if not re.fullmatch(r"\d{3}", num) or state not in ("COMPLETED", "OPEN"):
        raise ValueError(f"bad mark '{num}' '{state}'")
    return f"{num} {state} {now.strftime(_STAMP)}"


def add_completed_mark(reports_dir: Path, num: str, state: str, now: datetime) -> str:
    """Append the mark to completed.txt and return the line; '' when the latest line already says this state (a
    double click). The file is read fresh each time."""
    state = state.upper()
    line = format_completed_line(num, state, now)
    file = reports_dir / "completed.txt"
    old = file.read_text(encoding="utf-8", errors="replace") if file.exists() else ""
    if get_completed_marks(old).get(num) == state:
        return ""
    reports_dir.mkdir(parents=True, exist_ok=True)
    with file.open("ab") as handle:
        handle.write((line + "\n").encode("utf-8"))
    return line
