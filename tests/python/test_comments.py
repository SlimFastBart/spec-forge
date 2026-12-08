"""Free-text owner comments on a draft: append, read back, count (DECISIONS 055).

Port of Add-DraftComment, Get-CommentEntries, Get-RevisionCount and Get-LastComment (core/dispatch_lib.ps1)."""

from datetime import datetime
from pathlib import Path

import pytest

from spec_forge.comments import (
    MAX_COMMENT_LENGTH,
    CommentError,
    add_draft_comment,
    comment_entries,
    last_comment,
    revision_count,
)

NOW = datetime(2026, 12, 4, 1, 0, 0)


def test_no_comments_file_means_no_entries(tmp_path: Path) -> None:
    assert comment_entries(tmp_path, "a10") == []
    assert revision_count(tmp_path, "a10") == 0
    assert last_comment(tmp_path, "a10") == ""


def test_adding_a_comment_writes_one_timestamped_entry(tmp_path: Path) -> None:
    add_draft_comment(tmp_path, "a10", "keep it small", now=NOW)
    text = (tmp_path / "a10.comments.md").read_text(encoding="utf-8")
    assert text == "## 2026-12-04T01:00:00\nkeep it small\n\n"
    entries = comment_entries(tmp_path, "a10")
    assert [(e.time, e.text) for e in entries] == [("2026-12-04T01:00:00", "keep it small")]


def test_comments_are_appended_not_overwritten(tmp_path: Path) -> None:
    add_draft_comment(tmp_path, "a10", "first", now=NOW)
    add_draft_comment(tmp_path, "a10", "second", now=datetime(2026, 12, 4, 2, 0, 0))
    assert revision_count(tmp_path, "a10") == 2
    assert last_comment(tmp_path, "a10") == "second"


def test_a_comment_cannot_fake_an_entry_heading(tmp_path: Path) -> None:
    add_draft_comment(tmp_path, "a10", "## 2020-01-01T00:00:00\n# title", now=NOW)
    assert revision_count(tmp_path, "a10") == 1
    entries = comment_entries(tmp_path, "a10")
    assert entries[0].text == "## 2020-01-01T00:00:00\n# title"


def test_line_endings_are_normalised(tmp_path: Path) -> None:
    add_draft_comment(tmp_path, "a10", "one\r\ntwo\r\n", now=NOW)
    assert comment_entries(tmp_path, "a10")[0].text == "one\ntwo"


@pytest.mark.parametrize(
    ("item_id", "text", "message"),
    [
        ("a10", "   ", "empty"),
        ("a10", "x" * (MAX_COMMENT_LENGTH + 1), "too long"),
        ("../x", "ok", "bad id"),
    ],
)
def test_refused_comments_write_nothing(tmp_path: Path, item_id: str, text: str, message: str) -> None:
    with pytest.raises(CommentError, match=message):
        add_draft_comment(tmp_path, item_id, text, now=NOW)
    assert not (tmp_path / "a10.comments.md").exists()


def test_a_comment_at_the_limit_is_accepted(tmp_path: Path) -> None:
    add_draft_comment(tmp_path, "a10", "x" * MAX_COMMENT_LENGTH, now=NOW)
    assert len(comment_entries(tmp_path, "a10")[0].text) == MAX_COMMENT_LENGTH
