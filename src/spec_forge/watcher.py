"""Watcher, slice 1 of phase 2b-1: limit-hit detection and the status line.

Port of Test-LimitHit and Write-Status in core/agent.ps1. The watcher loop itself comes in later
slices; these functions are used by it and by the dashboard.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path

LIMIT_TAIL_LINES = 15

_RESULT_TYPE = re.compile(r'"type"\s*:\s*"result"')
_IS_ERROR = re.compile(r'"is_error"\s*:\s*true')
_LIMIT_IN_RESULT = re.compile(r"usage limit|limit reached|rate.?limit|out of (extra )?usage|resets? ", re.IGNORECASE)
_LIMIT_IN_TEXT = re.compile(r"usage limit reached|limit reached|resets? at", re.IGNORECASE)


def limit_hit(lines: Sequence[str]) -> bool:
    """True when the last lines of a run log say the run was cut off by a usage limit."""
    for line in lines[-LIMIT_TAIL_LINES:]:
        if _RESULT_TYPE.search(line) and _IS_ERROR.search(line) and _LIMIT_IN_RESULT.search(line):
            return True
        if not line.lstrip().startswith("{") and _LIMIT_IN_TEXT.search(line):
            return True
    return False


def limit_hit_in_log(log: Path) -> bool:
    if not log.exists():
        return False
    return limit_hit(log.read_text(encoding="utf-8", errors="replace").splitlines())


def write_status(path: Path, text: str, now: datetime) -> None:
    """Replace the status file with one timestamped line (ISO 8601, seconds)."""
    path.write_text(f"{now.isoformat(timespec='seconds')} {text}\n", encoding="utf-8")
