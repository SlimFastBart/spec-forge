"""Watcher slice 3: inbox reading, pause files, FORCE, and the next job for a lane.

Port of the inbox checks in core/agent.ps1 (PAUSE, PAUSE-DRAFTS, FORCE, the *.run listing and the
rejected-name check). Only files directly in the inbox count; done/ and held/ are subfolders.
DECISIONS 025.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path

from spec_forge.jobs import lane_of, run_order


def is_paused(inbox: Path, lane: str) -> bool:
    """PAUSE stops every lane; PAUSE-DRAFTS stops only the drafts lane."""
    if (inbox / "PAUSE").exists():
        return True
    return lane == "drafts" and (inbox / "PAUSE-DRAFTS").exists()


def force_requested(inbox: Path) -> bool:
    """A FORCE file lets one job start past the limit guard (DECISIONS 022 and 023 for the rule itself)."""
    return (inbox / "FORCE").exists()


def _run_names(inbox: Path) -> list[str]:
    return sorted(path.stem for path in inbox.glob("*.run") if path.is_file())


def list_jobs(inbox: Path, lane: str) -> list[str]:
    """Job names (without .run) that belong to this lane."""
    return [name for name in _run_names(inbox) if lane_of(name) == lane]


def rejected_jobs(inbox: Path) -> list[str]:
    """Run files whose name belongs to no lane. The watcher reports and skips them."""
    return [name for name in _run_names(inbox) if lane_of(name) is None]


def next_job(
    inbox: Path,
    lane: str,
    queue_order: Sequence[str],
    priority: Mapping[str, int],
) -> str | None:
    """The job the lane takes next, or None when nothing is waiting."""
    jobs = list_jobs(inbox, lane)
    if not jobs:
        return None
    return run_order(jobs, priority, queue_order)[0]
