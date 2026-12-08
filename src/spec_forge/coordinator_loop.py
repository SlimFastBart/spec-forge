"""The coordinator loop: ticks over several projects, one limit sample, one slot grant per tick (DECISIONS 121).

Each tick reads the sample once, asks `grant_slots` for the projects that have work, runs one watcher tick per granted
project in parallel threads, waits for them and frees the locks. A hot sample starts nothing; a job that already runs
is never cut off (stopping a running job is not done here). Clock, sleep and the sample are passed in for tests.
"""

from __future__ import annotations

import os
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from spec_forge.coordinator import grant_slots
from spec_forge.locks import Owner, release


@dataclass(frozen=True)
class ProjectRun:
    """One project as the coordinator sees it: a name, whether a job waits, and one watcher tick (jobs it started)."""

    name: str
    has_work: Callable[[], bool]
    run_tick: Callable[[], list[str]]


def _run_one(
    project: ProjectRun, lock: Path, owner: Owner, on_error: Callable[[str, Exception], None] | None
) -> list[str]:
    try:
        return project.run_tick()
    except Exception as error:  # noqa: BLE001 (one project must not stop the others; its lock is freed below)
        if on_error is not None:
            on_error(project.name, error)
        return []
    finally:
        release(lock, owner)


def run_coordinator(
    projects: Sequence[ProjectRun],
    lock_dir: Path,
    read_sample: Callable[[], Mapping[str, Any] | None],
    clock: Callable[[], datetime],
    sleep: Callable[[float], None],
    ticks: int,
    interval: float,
    *,
    slots: int,
    max_five: int,
    max_week: int,
    pid: int | None = None,
    stale_after: float = 3600.0,
    on_error: Callable[[str, Exception], None] | None = None,
) -> list[tuple[str, str]]:
    """Run ticks; return (project, job) for every job started, in tick order."""
    started: list[tuple[str, str]] = []
    my_pid = os.getpid() if pid is None else pid
    for _ in range(ticks):
        now = clock()
        by_name = {p.name: p for p in projects}
        wanting = [p.name for p in projects if p.has_work()]
        grants = grant_slots(wanting, lock_dir, read_sample(), max_five, max_week, slots, now, my_pid, stale_after)
        granted = [by_name[g.project] for g in grants if g.granted]
        if granted:
            with ThreadPoolExecutor(max_workers=len(granted)) as pool:
                futures = [
                    (
                        p.name,
                        pool.submit(
                            _run_one, p, lock_dir / f"{p.name}.lock", Owner(p.name, my_pid, now.timestamp()), on_error
                        ),
                    )
                    for p in granted
                ]
            for name, future in futures:
                started.extend((name, job) for job in future.result())
        sleep(interval)
    return started
