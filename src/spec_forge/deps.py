"""Dependency hold check: a job waits while a number on its spec's Depends on line is not finished (DECISIONS 039).

Port of Get-SpecDeps and Get-DepBlock (core/progress_lib.ps1). Pure functions. Satisfied means: the queue row is done
with any verdict except RED, and the owner did not ask for a redo. NEEDS-EYES does not wait for the owner's OK.
"""

from __future__ import annotations

import re
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass

_DEPENDS = re.compile(r"Depends on:\s*([0-9, ]+)", re.IGNORECASE)
_NUMBER = re.compile(r"\d{3}")


@dataclass(frozen=True)
class QueueState:
    status: str
    verdict: str


def spec_deps(spec_lines: Sequence[str]) -> list[str]:
    """The job numbers on the spec's Depends on line; only the first six lines count."""
    match = _DEPENDS.search("\n".join(spec_lines[:6]))
    return _NUMBER.findall(match.group(1)) if match else []


def dep_block(deps: Sequence[str], rows: Mapping[str, QueueState], redo: Collection[str]) -> list[str]:
    """The unsatisfied dependencies with the reason, e.g. ['012 (RED)']. Empty means the job may run."""
    blocking: list[str] = []
    for dep in deps:
        row = rows.get(dep)
        if row is None:
            reason = "not in queue"
        elif dep in redo:
            reason = "redo"
        elif row.verdict == "RED" or row.status in ("RED", "failed"):
            reason = "RED"
        elif row.status != "done":
            reason = row.status
        else:
            continue
        blocking.append(f"{dep} ({reason})")
    return blocking
