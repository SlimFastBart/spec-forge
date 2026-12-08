"""Coordinator: grants job slots for one tick, from one limit sample and the lock files.

One tick reads the limit sample once and asks the limit guard (DECISIONS 018). If the guard blocks
or wants a probe, nothing is granted. Otherwise free slots go to the projects in request order.
A project that holds a fresh lock is not started again. Running jobs are not stopped here; that is
the watcher's job and comes with the watcher port (DECISIONS 018).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from spec_forge.limit_guard import check_limit_guard, week_limit_for_tick
from spec_forge.locks import Owner, acquire, count_fresh, is_fresh


@dataclass(frozen=True)
class Grant:
    project: str
    granted: bool
    reason: str


def grant_slots(
    projects: Sequence[str],
    lock_dir: Path,
    sample: Mapping[str, Any] | None,
    max_five: int,
    max_week: int,
    slots: int,
    now: datetime,
    pid: int,
    stale_after: float,
    late_week_reset: bool = False,
) -> list[Grant]:
    week_limit = week_limit_for_tick(sample, now, max_five, max_week, enabled=late_week_reset)
    guard = check_limit_guard(sample, force=False, max_five=max_five, max_week=week_limit, now=now)
    if guard.block or guard.probe:
        return [Grant(project, False, guard.reason) for project in projects]

    lock_dir.mkdir(parents=True, exist_ok=True)
    now_unix = now.timestamp()
    running = count_fresh(lock_dir, now_unix, stale_after)
    grants: list[Grant] = []
    for project in projects:
        path = lock_dir / f"{project}.lock"
        if is_fresh(path, now_unix, stale_after):
            grants.append(Grant(project, False, "already running"))
        elif running >= slots:
            grants.append(Grant(project, False, "no free slot"))
        elif acquire(path, Owner(project=project, pid=pid, started=now_unix), stale_after, now_unix):
            running += 1
            grants.append(Grant(project, True, "slot granted"))
        else:
            grants.append(Grant(project, False, "already running"))
    return grants
