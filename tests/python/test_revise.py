"""Owner revision of a draft: comment, flow back to analysing, analysis queued again (DECISIONS 056).

Port of Revise-Draft (core/dispatch_lib.ps1). Max 4 revisions per item."""

import json
from datetime import datetime
from pathlib import Path

import pytest

from spec_forge.comments import revision_count
from spec_forge.revise import MAX_REVISIONS, RevisionError, revise_draft

NOW = datetime(2026, 12, 4, 0, 5, 0)


def tracker(tmp_path: Path, flow: str) -> Path:
    path = tmp_path / "Tracker.json"
    path.write_text(
        json.dumps({"version": 1, "items": [{"id": "a10", "kind": "fix", "status": "todo", "flow": flow}]}),
        encoding="utf-8",
    )
    return path


def run(tmp_path: Path, flow: str, comment: str = "make it smaller") -> Path:
    path = tracker(tmp_path, flow)
    revise_draft(
        drafts=tmp_path / "drafts",
        inbox=tmp_path / "inbox",
        tracker=path,
        lock=tmp_path / "state.lock",
        item_id="a10",
        comment=comment,
        now=NOW,
    )
    return path


@pytest.mark.parametrize("flow", ["ready", "needs-answers"])
def test_revision_keeps_the_comment_and_queues_the_analysis(tmp_path: Path, flow: str) -> None:
    path = run(tmp_path, flow)
    assert revision_count(tmp_path / "drafts", "a10") == 1
    assert json.loads(path.read_text(encoding="utf-8"))["items"][0]["flow"] == "analysing"
    assert (tmp_path / "inbox" / "analyze-a10.run").exists()


def test_revision_limit_refuses_with_nothing_written(tmp_path: Path) -> None:
    drafts = tmp_path / "drafts"
    drafts.mkdir()
    (drafts / "a10.comments.md").write_text(
        "".join(f"## 2026-12-03T10:0{n}:00\nold {n}\n\n" for n in range(MAX_REVISIONS)), encoding="utf-8"
    )
    path = tracker(tmp_path, "ready")
    before = path.read_text(encoding="utf-8")
    with pytest.raises(RevisionError, match="revision limit"):
        revise_draft(drafts, tmp_path / "inbox", path, tmp_path / "state.lock", "a10", "one more", NOW)
    assert path.read_text(encoding="utf-8") == before
    assert revision_count(drafts, "a10") == MAX_REVISIONS
    assert not (tmp_path / "inbox" / "analyze-a10.run").exists()


@pytest.mark.parametrize("flow", ["idea", "analysing", "review", "done"])
def test_only_items_with_a_draft_can_be_revised(tmp_path: Path, flow: str) -> None:
    path = tracker(tmp_path, flow)
    with pytest.raises(RevisionError, match="has no draft"):
        revise_draft(tmp_path / "drafts", tmp_path / "inbox", path, tmp_path / "state.lock", "a10", "x", NOW)
    assert not (tmp_path / "drafts" / "a10.comments.md").exists()


def test_the_limit_is_four() -> None:
    assert MAX_REVISIONS == 4
