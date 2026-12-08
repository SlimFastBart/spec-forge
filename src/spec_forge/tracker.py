"""Tracker.json: read it, and update one item with validated fields (DECISIONS 045).

Port of Read-Tracker, Test-TrackerFields (the fields the watcher uses), Get-DoneStamp and Update-TrackerItem
(core/progress_lib.ps1). The update runs under the state lock of DECISIONS 017 and 038. The Tracker.log lines and
the fields for images, analysis, analysed, branch and question_count are not ported yet and are refused.
"""

from __future__ import annotations

import json
import os
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from spec_forge.locks import StateLockTimeout, state_lock

KINDS = ("fix", "feature", "art", "docs")
STATUSES = ("todo", "done", "wontfix")
PRIORITIES = ("P0", "P1", "P2", "P3")
QUEUES = ("backlog", "now")
FLOWS = ("idea", "analysing", "needs-answers", "ready", "queued", "running", "review", "done")
DEFAULTS: dict[str, Any] = {"priority": "P2", "queue": "backlog", "flow": "idea"}
LIMITS = {"area": 40, "title": 200, "note": 1000, "link": 200}
UPDATABLE = (
    "kind",
    "status",
    "priority",
    "queue",
    "flow",
    "area",
    "title",
    "note",
    "link",
    "tested",
    "order",
    "analysis",
    "question_count",
    "images",
    "branch",
    "analysed",
)
_TRACKER_ID = re.compile(r"[a-z]\d{2,3}")
_LINK = re.compile(r"[A-Za-z0-9_./ :#?=&%~-]+")
_ANALYSIS = re.compile(r"(|[^\\\n]+/drafts/[a-z]\d{2,3}-analysis\.md)")
_IMAGES = re.compile(r"(|[a-z]\d{2,3}-\d{1,2}\.(png|jpg|webp|gif)(,[a-z]\d{2,3}-\d{1,2}\.(png|jpg|webp|gif)){0,5})")
_BRANCH = re.compile(r"(|trial|base:[A-Za-z0-9._/-]{1,100})")
_ANALYSED = re.compile(r"(|\S+ \d{4}-\d{2}-\d{2})")


class TrackerError(ValueError):
    pass


def read_tracker(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {"version": 1, "items": []}
    data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    data["items"] = list(data.get("items", []))
    return data


def _write_tracker(path: Path, data: dict[str, Any]) -> None:
    temp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    temp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    temp.replace(path)


def validate_fields(fields: dict[str, Any]) -> str:
    """The first problem with the fields as an error text, or '' when they are fine."""
    for key in fields:
        if key not in UPDATABLE:
            return f"unknown field: {key}"
    if "area" in fields and str(fields["area"]).strip() == "":
        return "area required"
    for key, limit in LIMITS.items():
        if key in fields and len(str(fields[key])) > limit:
            return f"{key} too long (max {limit})"
    checks: list[tuple[str, tuple[Any, ...], str]] = [
        ("kind", KINDS, "bad kind"),
        ("status", STATUSES, "bad status"),
        ("priority", PRIORITIES, "bad priority"),
        ("queue", QUEUES, "bad queue"),
        ("flow", FLOWS, "bad flow"),
    ]
    for key, allowed, message in checks:
        if key in fields and fields[key] not in allowed:
            return message
    if "tested" in fields and not isinstance(fields["tested"], bool):
        return "bad tested"
    if "order" in fields:
        value = fields["order"]
        if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 100000:
            return "bad order"
    if "link" in fields and str(fields["link"]) != "" and not _LINK.fullmatch(str(fields["link"])):
        return "bad link"
    if "title" in fields and str(fields["title"]).strip() == "":
        return "title required"
    if "analysis" in fields and not _ANALYSIS.fullmatch(str(fields["analysis"])):
        return "bad analysis"
    if "images" in fields and not _IMAGES.fullmatch(str(fields["images"])):
        return "bad images"
    if "branch" in fields and not _BRANCH.fullmatch(str(fields["branch"])):
        return "bad branch"
    if "analysed" in fields and not _ANALYSED.fullmatch(str(fields["analysed"])):
        return "bad analysed"
    if "question_count" in fields:
        value = fields["question_count"]
        if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 50:
            return "bad question_count"
    return ""


def format_log_line(time: datetime, item_id: str, field: str, old: object, new: object) -> str:
    """One line of Tracker.log: time, id, field, old and new value.

    Tabs and line breaks become spaces; a value is cut at 1000 characters.
    """

    def clean(value: object) -> str:
        return re.sub(r"[\t\r\n]+", " ", str(value))[:1000]

    return f"{time.isoformat(timespec='seconds')}\t{item_id}\t{field}\t{clean(old)}\t{clean(new)}"


def _done_stamp(old: str, new: str, old_done: str, now: datetime) -> str:
    if new == "done" and old != "done":
        return now.isoformat(timespec="seconds")
    if new == "todo":
        return ""
    return old_done


def update_item(
    path: Path,
    item_id: str,
    fields: dict[str, Any],
    lock: Path,
    now: datetime,
    lock_timeout: float = 15.0,
) -> dict[str, Any]:
    """Change the given fields of one item and return it. Raises TrackerError for a bad id, a bad field,
    an unknown item or a busy lock; nothing is written in those cases."""
    if not _TRACKER_ID.fullmatch(item_id):
        raise TrackerError("bad id")
    problem = validate_fields(fields)
    if problem:
        raise TrackerError(problem)
    try:
        with state_lock(lock, "tracker", timeout=lock_timeout):
            return _update(path, item_id, fields, now)
    except StateLockTimeout as error:
        raise TrackerError("busy: another writer holds the state lock") from error


def _update(path: Path, item_id: str, fields: dict[str, Any], now: datetime) -> dict[str, Any]:
    data = read_tracker(path)
    hit: dict[str, Any] | None = next((entry for entry in data["items"] if entry.get("id") == item_id), None)
    if hit is None:
        raise TrackerError("not found")
    changes = dict(fields)
    if "status" not in changes:
        if changes.get("flow") == "done":
            changes["status"] = "done"
        elif changes.get("flow") == "ready" and hit.get("status") == "done":
            changes["status"] = "todo"
    log: list[str] = []
    for key, value in changes.items():
        old = hit.get(key, DEFAULTS.get(key, ""))
        if old == value:
            continue
        if key == "status":
            hit["doneAt"] = _done_stamp(str(old), str(value), str(hit.get("doneAt", "")), now)
        hit[key] = value
        log.append(format_log_line(now, item_id, key, old, value))
    if hit.get("flow") == "done" and hit.get("status") == "done" and not hit.get("doneAt"):
        hit["doneAt"] = now.isoformat(timespec="seconds")
    finished = hit.get("status") == "done" or hit.get("flow") == "done"
    if finished and "queue" not in changes and hit.get("queue") == "now":
        log.append(format_log_line(now, item_id, "queue", hit.get("queue"), "backlog"))
        hit["queue"] = "backlog"
    if log:
        _write_tracker(path, data)
        with path.with_name("Tracker.log").open("a", encoding="utf-8") as handle:
            handle.write("".join(line + "\n" for line in log))
    return hit


def priority_ranks(path: Path) -> dict[str, int]:
    """Item id to rank (P0 is 0, P3 is 3; missing or unknown counts as P2), for the watcher's job order."""
    ranks: dict[str, int] = {}
    for item in read_tracker(path)["items"]:
        priority = str(item.get("priority", "P2"))
        ranks[str(item.get("id", ""))] = int(priority[1]) if priority in PRIORITIES else 2
    return ranks
