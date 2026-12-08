"""Free-text owner comments on a draft (DECISIONS 055).

Port of Add-DraftComment, Get-CommentEntries, Get-RevisionCount and Get-LastComment (core/dispatch_lib.ps1).
A comment is appended to drafts/<id>.comments.md under a '## <time>' heading. Lines that start with '#' are
escaped so a comment cannot fake an entry heading; reading turns the escape back.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

MAX_COMMENT_LENGTH = 4000
_TRACKER_ID = re.compile(r"[a-z]\d{2,3}")
_HEADING = re.compile(r"^## (\d{4}-\d\d-\d\dT[\d:]+)\s*$")
_ESCAPED = re.compile(r"^\\#", re.MULTILINE)


class CommentError(ValueError):
    pass


@dataclass(frozen=True)
class CommentEntry:
    time: str
    text: str


def _path(drafts: Path, item_id: str) -> Path:
    return drafts / f"{item_id}.comments.md"


def comment_entries(drafts: Path, item_id: str) -> list[CommentEntry]:
    """Every comment in the item's file, oldest first (an empty list when there is no file)."""
    path = _path(drafts, item_id)
    if not path.exists():
        return []
    entries: list[CommentEntry] = []
    time: str | None = None
    body: list[str] = []
    for line in path.read_bytes().decode("utf-8").splitlines():
        heading = _HEADING.match(line)
        if heading:
            if time is not None:
                entries.append(_entry(time, body))
            time, body = heading.group(1), []
        elif time is not None:
            body.append(line)
    if time is not None:
        entries.append(_entry(time, body))
    return entries


def _entry(time: str, body: list[str]) -> CommentEntry:
    text = _ESCAPED.sub("#", "\n".join(body)).strip()
    return CommentEntry(time=time, text=text)


def revision_count(drafts: Path, item_id: str) -> int:
    return len(comment_entries(drafts, item_id))


def last_comment(drafts: Path, item_id: str) -> str:
    entries = comment_entries(drafts, item_id)
    return entries[-1].text if entries else ""


def add_draft_comment(drafts: Path, item_id: str, text: str, now: datetime) -> None:
    """Append one timestamped comment. Refuses, with nothing written, an invalid id, an empty comment or one
    longer than MAX_COMMENT_LENGTH characters (after line endings are normalised and the text is trimmed)."""
    if not _TRACKER_ID.fullmatch(item_id):
        raise CommentError("bad id")
    cleaned = text.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not cleaned:
        raise CommentError("comment is empty")
    if len(cleaned) > MAX_COMMENT_LENGTH:
        raise CommentError(f"comment too long (max {MAX_COMMENT_LENGTH})")
    body = re.sub(r"^#", r"\\#", cleaned, flags=re.MULTILINE)
    drafts.mkdir(parents=True, exist_ok=True)
    with _path(drafts, item_id).open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(f"## {now.strftime('%Y-%m-%dT%H:%M:%S')}\n{body}\n\n")
