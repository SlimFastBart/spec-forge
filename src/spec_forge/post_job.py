"""Post-job slice: the outcome of a job from its report (DECISIONS 033).

The report must carry a "Status:" line with GREEN, NEEDS-EYES or RED (the brief asks for it, DECISIONS 032).
Returns green, needs-eyes, red, unknown (no status line) or missing (no report file).
"""

from __future__ import annotations

import re
from pathlib import Path

_STATUS = re.compile(r"status\s*[:=]\s*\**\s*(GREEN|NEEDS-EYES|RED)\b", re.IGNORECASE)


def job_outcome(report: Path) -> str:
    if not report.exists():
        return "missing"
    match = _STATUS.search(report.read_text(encoding="utf-8", errors="replace"))
    return match.group(1).lower() if match else "unknown"
