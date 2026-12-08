"""Send to analysis and approve, without the tracker file (DECISIONS 044).

Port of Send-ToAnalysis and Request-Approve (core/dispatch_lib.ps1). What stays with the caller: reading and writing
Tracker.json, and the approval refusal that comes from the draft (Get-ApproveRefusal). This module chooses the
items, their order, and writes the job file.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from spec_forge.draft_checks import small_card_ok
from spec_forge.drafts import auto_allowed, next_flow
from spec_forge.numbering import create_job_file

MAX_IDS = 50
_TRACKER_ID = re.compile(r"[a-z]\d{2,3}")


class SendError(ValueError):
    pass


@dataclass(frozen=True)
class TrackerItem:
    id: str
    status: str
    flow: str
    priority: str
    order: int


def priority_rank(priority: str) -> int:
    """P0 to P3 as 0 to 3; anything else counts as P2 (as Get-PriorityRank does)."""
    return int(priority[1]) if re.fullmatch(r"P[0-3]", priority) else 2


def plan_send_to_analysis(items: Sequence[TrackerItem], ids: Sequence[str]) -> list[str]:
    """The ids to send, P0 first, then by order, then by id. All-or-nothing: any refusal raises."""
    if not ids:
        raise SendError("no ids")
    if len(ids) > MAX_IDS:
        raise SendError(f"too many ids (max {MAX_IDS})")
    by_id = {entry.id: entry for entry in items}
    chosen: list[TrackerItem] = []
    for wanted in ids:
        if not _TRACKER_ID.fullmatch(wanted):
            raise SendError("bad id")
        entry = by_id.get(wanted)
        if entry is None:
            raise SendError(f"not found: {wanted}")
        if entry.status != "todo":
            raise SendError(f"{wanted} is not open")
        if not next_flow(entry.flow, "send"):
            raise SendError(f"{wanted} is {entry.flow or 'idea'}")
        chosen.append(entry)
    chosen.sort(key=lambda entry: (priority_rank(entry.priority), entry.order, entry.id))
    return [entry.id for entry in chosen]


def request_approve(inbox: Path, item_id: str, flow: str, refusal: str, run: bool = True) -> str:
    """Write approve-<id>.run (or queue-<id>.run when run is False). Returns '' when written, or the refusal.
    The item must be ready or review. A new click removes the cancel marker, so an earlier cancel does not stop it."""
    if not _TRACKER_ID.fullmatch(item_id):
        raise SendError("bad id")
    if flow not in ("ready", "review"):
        raise SendError(f"{item_id} is not ready")
    if refusal:
        return refusal
    (inbox / f"cancel-{item_id}.marker").unlink(missing_ok=True)
    create_job_file(inbox, f"approve-{item_id}" if run else f"queue-{item_id}")
    return ""


def auto_approve_small(inbox: Path, item_id: str, kind: str, draft: str, enabled: bool, flow: str) -> str:
    """The small-card setting: approve a ready draft that passes the small-card rule. Returns 'auto-approved', a
    refusal from request_approve, or '' when nothing was done."""
    if not enabled or not small_card_ok(kind, draft):
        return ""
    refusal = request_approve(inbox, item_id, flow=flow, refusal="", run=True)
    return refusal or "auto-approved"


def auto_approve_mode(inbox: Path, item_id: str, priority: str, kind: str, draft: str, enabled: bool, flow: str) -> str:
    """The auto mode: approve a draft that passes the auto rule (P2 and P3, fix or docs, no questions, haiku)."""
    if not enabled or not auto_allowed(priority, kind, draft):
        return ""
    refusal = request_approve(inbox, item_id, flow=flow, refusal="", run=True)
    return refusal or "auto-approved"
