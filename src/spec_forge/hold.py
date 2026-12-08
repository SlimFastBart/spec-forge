"""Hold and release a job by moving its run file (DECISIONS 036).

Port of the file part of Set-QueueRowStatus (core/queue_switch.ps1): hold moves inbox/<job>.run into
inbox/held/, release moves it back. The QUEUE.md row and the spec's Status line are not changed here yet;
the PowerShell side still does that until the queue switch is ported.
"""

from __future__ import annotations

import re
from pathlib import Path


class HoldError(ValueError):
    pass


_JOB = re.compile(r"^\d{3}$")


def set_job_status(inbox: Path, job: str, to: str, running: str | None) -> str:
    """Hold or release job. Returns what moved, or '' when there was no run file to move."""
    if not _JOB.fullmatch(job):
        raise HoldError(f"job is not three digits: {job!r}")
    if to not in ("todo", "hold"):
        raise HoldError(f"status must be todo or hold: {to!r}")
    if job == running:
        raise HoldError("conflict: running")
    run = inbox / f"{job}.run"
    held = inbox / "held" / f"{job}.run"
    if to == "hold":
        if not run.exists():
            return ""
        held.parent.mkdir(exist_ok=True)
        run.replace(held)
        return f"inbox/{job}.run -> inbox/held/"
    if not held.exists():
        return ""
    run.parent.mkdir(exist_ok=True)
    held.replace(run)
    return "inbox/held -> inbox/"
