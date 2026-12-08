"""Limit guard: decides whether a new job may start, from the newest usage-limit sample.

Port of Test-LimitGuard and Format-ResetTime in core/progress_lib.ps1 (named check_limit_guard here).
A sample is a mapping with five, five_resets, seven and seven_resets: percent, and reset time as
Unix seconds or None. A sample older than 10 minutes, or one written before the watcher started,
is probed once; if the probe did not refresh it, the guard blocks.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any

STALE_MINUTES = 10
_DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


@dataclass(frozen=True)
class LimitGuardResult:
    block: bool = False
    forced: bool = False
    reason: str = ""
    until: datetime | None = None
    probe: bool = False


def format_reset_time(unix: int | None, with_day: bool) -> str:
    """A reset time in local time: 'HH:mm', or 'Thu HH:mm' for the week window. '?' when unknown."""
    if unix is None:
        return "?"
    when = datetime.fromtimestamp(int(unix))  # naive, local time
    hhmm = f"{when.hour:02d}:{when.minute:02d}"
    return f"{_DAYS[when.weekday()]} {hhmm}" if with_day else hhmm


def check_limit_guard(
    sample: Mapping[str, Any] | None,
    force: bool,
    max_five: int,
    max_week: int,
    now: datetime,
    sample_at: datetime | None = None,
    watcher_start: datetime | None = None,
    probe_tried: bool = False,
) -> LimitGuardResult:
    """Block a new job while a window is at its threshold and its reset is still ahead."""
    if sample is None:
        return LimitGuardResult()
    now_unix = int(now.timestamp())
    reasons: list[str] = []
    until_unix = 0
    windows = (("five", max_five, "5h", False), ("seven", max_week, "week", True))
    for key, limit, label, with_day in windows:
        value = sample.get(key)
        resets = sample.get(f"{key}_resets")
        if value is not None and value >= limit and (resets is None or resets > now_unix):
            reasons.append(f"limit {label} {value}% (resets {format_reset_time(resets, with_day)})")
            if resets is not None and resets > until_unix:
                until_unix = resets
    if not reasons:
        return LimitGuardResult()

    reason = ", ".join(reasons)
    until = datetime.fromtimestamp(until_unix) if until_unix > 0 else None
    if force:
        return LimitGuardResult(forced=True, reason=reason, until=until)

    stale = sample_at is not None and (
        (now - sample_at).total_seconds() / 60 > STALE_MINUTES
        or (watcher_start is not None and sample_at < watcher_start)
    )
    if stale and not probe_tried:
        return LimitGuardResult(reason=f"probing (stale sample: {reason})", until=until, probe=True)
    return LimitGuardResult(block=True, reason=reason, until=until)


LATE_RESET_HOURS = 12
LATE_WEEK_LIMIT = 99


def week_limit_for_tick(
    sample: Mapping[str, Any] | None,
    now: datetime,
    max_five: int,
    max_week: int,
    enabled: bool = False,
    late_hours: int = LATE_RESET_HOURS,
    late_week_limit: int = LATE_WEEK_LIMIT,
) -> int:
    """The weekly threshold for this tick. Rises to late_week_limit only when the rule is on, the weekly
    reset is less than late_hours away, and the five-hour window is below its threshold (DECISIONS 022)."""
    if not enabled or sample is None:
        return max_week
    five = sample.get("five")
    resets = sample.get("seven_resets")
    if five is None or resets is None:
        return max_week
    seconds_left = resets - now.timestamp()
    if not 0 < seconds_left <= late_hours * 3600:
        return max_week
    if five >= max_five:
        return max_week
    return late_week_limit
