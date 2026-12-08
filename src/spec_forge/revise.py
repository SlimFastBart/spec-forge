"""Owner revision of a draft (DECISIONS 056).

Port of Revise-Draft (core/dispatch_lib.ps1). The owner's comment is appended to the draft's comments, the item
goes back to analysing, and analyze-<id> is queued again. A draft can be revised at most MAX_REVISIONS times;
after that only approve or reject is left.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from spec_forge.comments import add_draft_comment, revision_count
from spec_forge.numbering import create_job_file
from spec_forge.tracker import TrackerError, read_tracker, update_item

MAX_REVISIONS = 4
_REVISABLE = ("ready", "needs-answers")


class RevisionError(ValueError):
    pass


def revise_draft(
    drafts: Path,
    inbox: Path,
    tracker: Path,
    lock: Path,
    item_id: str,
    comment: str,
    now: datetime,
) -> None:
    """Revise a draft with the owner's comment. Refuses, with nothing written, when the item has no draft to
    revise (its flow is not ready or needs-answers) or when it has reached MAX_REVISIONS."""
    data = read_tracker(tracker)
    entry = next((item for item in data["items"] if item.get("id") == item_id), None)
    if entry is None:
        raise TrackerError("not found")
    if entry.get("flow", "idea") not in _REVISABLE:
        raise RevisionError(f"{item_id} has no draft to revise")
    if revision_count(drafts, item_id) >= MAX_REVISIONS:
        raise RevisionError(f"revision limit reached ({MAX_REVISIONS}): approve or reject")
    add_draft_comment(drafts, item_id, comment, now)
    update_item(tracker, item_id, {"flow": "analysing"}, lock=lock, now=now)
    create_job_file(inbox, f"analyze-{item_id}")
