"""Limit samples from `rate_limit_event` lines of the run logs (DECISIONS 114).

Port of Get-LimitSamples, Get-LogLatestLimit and Get-LatestLimit (core/progress_lib.ps1). An event line holds a
`five_hour` and a `seven_day` object with `utilization` (a fraction) and `resetsAt` (unix seconds). The sample is in
percent points; a window whose reset time has passed is over and its old value is dropped. The sample feeds the limit
guard (limit_guard.check_limit_guard) as a mapping with five, five_resets, seven and seven_resets. Nothing is guessed:
no event anywhere means no sample.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from pathlib import Path
from typing import Any

MAX_LOGS = 12
_WINDOWS = (("five", "five_hour"), ("seven", "seven_day"))


def limit_samples(lines: Iterable[str]) -> list[dict[str, Any]]:
    """One sample per event line that carries at least one window: percent points (rounded) and reset times."""
    out: list[dict[str, Any]] = []
    for line in lines:
        if '"rate_limit_event"' not in line:
            continue
        sample: dict[str, Any] = {"five": None, "seven": None, "five_resets": None, "seven_resets": None}
        for key, name in _WINDOWS:
            window = re.search(r'"' + name + r'"\s*:\s*\{([^}]*)\}', line)
            if not window:
                continue
            used = re.search(r'"utilization"\s*:\s*([0-9.eE+-]+)', window.group(1))
            if used:
                sample[key] = round(100.0 * float(used.group(1)))
            reset = re.search(r'"resetsAt"\s*:\s*(\d+)', window.group(1))
            if reset:
                sample[f"{key}_resets"] = int(reset.group(1))
        if sample["five"] is not None or sample["seven"] is not None:
            out.append(sample)
    return out


def log_latest_limit(log: Path) -> dict[str, Any] | None:
    """The newest value of each window in one log; None when the log has no event or does not exist."""
    if not log.is_file():
        return None
    latest: dict[str, Any] = {"five": None, "five_resets": None, "seven": None, "seven_resets": None}
    with log.open(encoding="utf-8", errors="replace") as handle:
        events = (line for line in handle if '"rate_limit_event"' in line)
        for sample in limit_samples(events):
            for key, _ in _WINDOWS:
                if sample[key] is not None:
                    latest[key] = sample[key]
                    latest[f"{key}_resets"] = sample[f"{key}_resets"]
    return latest if latest["five"] is not None or latest["seven"] is not None else None


def latest_limit(reports: Path, now_unix: int) -> dict[str, Any] | None:
    """The newest sample from the newest run logs (up to 12 by write time) that have an event, with windows whose
    reset has passed dropped. None when there is no event anywhere or nothing is left."""
    if not reports.is_dir():
        return None
    logs = sorted(reports.glob("*run-*.log"), key=lambda p: p.stat().st_mtime, reverse=True)[:MAX_LOGS]
    for log in logs:
        got = log_latest_limit(log)
        if got is None:
            continue
        for key, _ in _WINDOWS:
            resets = got[f"{key}_resets"]
            if resets is not None and resets <= now_unix:
                got[key] = None
                got[f"{key}_resets"] = None
        if got["five"] is not None or got["seven"] is not None:
            return got
    return None
