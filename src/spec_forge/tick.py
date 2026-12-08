"""Watcher slice 4: what one tick decides, from the inbox, the limit sample and the flags.

Order of checks, as in core/agent.ps1: pause first, then the next job for the lane, then FORCE, then
the limit guard. The job runner, hold checks and the drafts-lane week exception are not here yet.
DECISIONS 026.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from spec_forge.inbox import force_requested, is_paused, list_jobs, next_job
from spec_forge.jobs import run_order
from spec_forge.limit_guard import check_limit_guard, week_limit_for_tick


@dataclass(frozen=True)
class TickDecision:
    action: str  # "paused" | "idle" | "limit" | "run"
    job: str | None = None
    reason: str = ""


def decide_tick(
    inbox: Path,
    lane: str,
    queue_order: list[str],
    priority: Mapping[str, int],
    sample: Mapping[str, Any] | None,
    now: datetime,
    max_five: int,
    max_week: int,
    late_week_reset: bool = False,
    blocked: Callable[[str], list[str]] | None = None,
    haiku_analysis: Callable[[str], bool] | None = None,
) -> TickDecision:
    if is_paused(inbox, lane):
        return TickDecision("paused", reason="PAUSE file in the inbox")
    if blocked is None:
        job = next_job(inbox, lane, queue_order, priority)
        if job is None:
            return TickDecision("idle")
    else:
        waiting = run_order(list_jobs(inbox, lane), priority, queue_order)
        if not waiting:
            return TickDecision("idle")
        job, reasons = _first_ready(waiting, blocked)
        if job is None:
            return TickDecision("held", reason="; ".join(reasons))
    if force_requested(inbox):
        return TickDecision("run", job, reason="FORCE: one job past the limit")
    week_limit = week_limit_for_tick(sample, now, max_five, max_week, enabled=late_week_reset)
    guard = check_limit_guard(sample, force=False, max_five=max_five, max_week=week_limit, now=now)
    if guard.block and lane == "drafts" and haiku_analysis is not None and guard.reason.startswith("limit week"):
        cheap = _first_cheap_analysis(inbox, lane, queue_order, priority, blocked, haiku_analysis)
        if cheap is not None:
            return TickDecision("run", cheap, reason="week limit: only a haiku analysis runs")
    if guard.block or guard.probe:
        return TickDecision("limit", reason=guard.reason)
    return TickDecision("run", job)


def _first_cheap_analysis(
    inbox: Path,
    lane: str,
    queue_order: list[str],
    priority: Mapping[str, int],
    blocked: Callable[[str], list[str]] | None,
    haiku_analysis: Callable[[str], bool],
) -> str | None:
    """The first waiting analysis that runs on Haiku and is not held, in run order (DECISIONS 062)."""
    for job in run_order(list_jobs(inbox, lane), priority, queue_order):
        if not haiku_analysis(job):
            continue
        if blocked is None or not blocked(job):
            return job
    return None


def _first_ready(waiting: list[str], blocked: Callable[[str], list[str]]) -> tuple[str | None, list[str]]:
    """The first job in order whose dependencies are all finished, and the reasons of the ones skipped."""
    reasons: list[str] = []
    for job in waiting:
        block = blocked(job)
        if not block:
            return job, reasons
        reasons.extend(f"{job} waits: {item}" for item in block)
    return None, reasons
