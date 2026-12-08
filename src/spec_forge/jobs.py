"""Watcher slice 2: lane of a job file and the order the watcher takes them.

Port of Test-LaneJob (core/dispatch_lib.ps1), Get-JobOrder and Get-QueueRunOrder (same file).
Names are the job file names without ".run". DECISIONS 024.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence

_DRAFTS = re.compile(r"(analyze|approve|queue|cancel)-[a-z]\d{2,3}")
_BUILDER = re.compile(r"\d{3}|batch|merge-\d{3}|scenario-[a-z0-9][a-z0-9-]{0,59}")
_NUMBERED = re.compile(r"\d{3}")
_ANALYZE_PREFIX = "analyze-"


def lane_of(name: str) -> str | None:
    """'drafts' for analyses, approvals, queue and cancel; 'builder' for numbered, batch, merge, scenario jobs."""
    if _DRAFTS.fullmatch(name):
        return "drafts"
    if _BUILDER.fullmatch(name):
        return "builder"
    return None


def queue_run_order(todo: Iterable[str], order: Sequence[str]) -> list[str]:
    """Task numbers to run: those listed in the queue order first (in that order), then the rest, lowest first."""
    wanted = {number for number in todo if number}
    out: list[str] = []
    for number in order:
        if number in wanted and number not in out:
            out.append(number)
    for number in sorted(wanted, key=int):
        if number not in out:
            out.append(number)
    return out


def run_order(names: Sequence[str], priority: Mapping[str, int], queue_order: Sequence[str]) -> list[str]:
    """Order in which the watcher takes job files: numbered jobs (queue order), then batch and the rest,
    then analyses by priority (missing priority = 2)."""
    numbered = [name for name in names if _NUMBERED.fullmatch(name)]
    rank = {name: position for position, name in enumerate(queue_run_order(numbered, queue_order))}

    def key(name: str) -> tuple[int, int, int, str]:
        is_analyze = name.startswith(_ANALYZE_PREFIX)
        position = rank.get(name)
        analyze_rank = priority.get(name[len(_ANALYZE_PREFIX) :], 2) if is_analyze else 0
        return (1 if is_analyze else 0, 1_000_000 if position is None else position, analyze_rank, name)

    return sorted(names, key=key)
