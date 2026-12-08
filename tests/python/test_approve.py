"""Approve a draft: the numbered spec, its queue row, the tracker flow and the job file (DECISIONS 057).

Port of Approve-DraftUnlocked and the spec header rewrite (core/dispatch_lib.ps1)."""

import json
from datetime import datetime
from pathlib import Path

import pytest

from spec_forge.approve import ApproveError, approve_draft, build_spec, spec_placeholders

NOW = datetime(2026, 12, 4, 10, 0, 0)
SPEC = (
    "# Task NNN: Old title\nStatus: draft   Depends on: 001   Model: opus   Profile: quick   Tracker: none\n\n"
    "Goal: keep it small.\n\n## Acceptance criteria\n\n- it works\n"
)


def draft(text_spec: str = SPEC) -> str:
    fence = "`" * 3
    return f"---\nmodel: opus\n---\n## Proposed spec\n\n{fence}\n{text_spec}{fence}\n"


def setup(tmp_path: Path, flow: str = "ready", text_spec: str = SPEC) -> dict[str, Path]:
    tasks = tmp_path / "tasks"
    (tasks / "drafts").mkdir(parents=True)
    (tmp_path / "reports").mkdir()
    (tasks / "001-first.md").write_text("# Task 001: First\n", encoding="utf-8")
    (tasks / "QUEUE.md").write_text(
        "| num | file | status | verdict | note |\n| --- | --- | --- | --- | --- |\n"
        "| 001 | 001-first.md | done | OK | |\n",
        encoding="utf-8",
    )
    (tasks / "drafts" / "a10-analysis.md").write_text(draft(text_spec), encoding="utf-8")
    tracker = tmp_path / "Tracker.json"
    tracker.write_text(
        json.dumps(
            {
                "version": 1,
                "items": [{"id": "a10", "kind": "fix", "title": "Make it small", "status": "todo", "flow": flow}],
            }
        ),
        encoding="utf-8",
    )
    return {
        "tasks": tasks,
        "reports": tmp_path / "reports",
        "tracker": tracker,
        "inbox": tmp_path / "inbox",
        "order": tmp_path / "queue-order.json",
    }


def approve(paths: dict[str, Path]) -> str:
    return approve_draft(
        tasks=paths["tasks"],
        reports=paths["reports"],
        inbox=paths["inbox"],
        tracker=paths["tracker"],
        lock=paths["tasks"] / ".numbering.lock",
        order=paths["order"],
        item_id="a10",
        now=NOW,
    )


def test_approve_writes_the_numbered_spec_queue_row_job_and_flow(tmp_path: Path) -> None:
    paths = setup(tmp_path)
    num = approve(paths)
    assert num == "002"
    spec = (paths["tasks"] / "002-old-title.md").read_text(encoding="utf-8")
    assert spec.splitlines()[0] == "# Task 002: Old title"
    assert "Status: todo" in spec and "Depends on: 001" in spec and "Tracker: a10" in spec and "Model: opus" in spec
    queue = (paths["tasks"] / "QUEUE.md").read_text(encoding="utf-8")
    assert "| 002 | 002-old-title.md | todo" in queue
    assert (paths["inbox"] / "002.run").exists()
    flow = json.loads(paths["tracker"].read_text(encoding="utf-8"))["items"][0]["flow"]
    assert flow == "queued"
    assert json.loads(paths["order"].read_text(encoding="utf-8")) == ["002"]


@pytest.mark.parametrize("flow", ["idea", "queued", "running", "done", "needs-answers"])
def test_only_ready_or_review_drafts_can_be_approved(tmp_path: Path, flow: str) -> None:
    paths = setup(tmp_path, flow=flow)
    with pytest.raises(ApproveError, match="is not ready"):
        approve(paths)
    assert not (paths["tasks"] / "002-old-title.md").exists()


def test_open_values_refuse_with_nothing_written(tmp_path: Path) -> None:
    paths = setup(tmp_path, text_spec="# Task NNN: X\nStatus: draft\n\nTBD: pick a size\n")
    before = (paths["tasks"] / "QUEUE.md").read_text(encoding="utf-8")
    with pytest.raises(ApproveError, match="open values: TBD"):
        approve(paths)
    assert (paths["tasks"] / "QUEUE.md").read_text(encoding="utf-8") == before
    assert not (paths["inbox"] / "002.run").exists()


def test_placeholders_in_the_title_line_are_not_counted() -> None:
    assert spec_placeholders("# Task NNN: Title\nStatus: todo\n") == []
    assert spec_placeholders("# Task 002: Title\nowner decides the size\n") == ["owner decides"]
    assert spec_placeholders("body NNN and ???\n") == ["???", "NNN"]


def test_header_is_rewritten_for_the_new_task() -> None:
    out = build_spec(SPEC, num="002", item_title="Make it small", item_id="a10", dep="001", model="opus")
    lines = out.splitlines()
    assert lines[0] == "# Task 002: Old title"
    assert lines[1] == "Status: todo   Depends on: 001   Model: opus   Profile: quick   Tracker: a10"


def test_a_spec_without_a_title_or_status_gets_both() -> None:
    out = build_spec("Goal: small.\n", num="003", item_title="Tidy", item_id="a10", dep="none", model=None)
    lines = out.splitlines()
    assert lines[0] == "# Task 003: Tidy"
    assert "Status: todo" in out and "Depends on: none" in out and "Tracker: a10" in out


def test_a_spec_that_fails_the_lint_is_refused_with_nothing_written(tmp_path: Path) -> None:
    paths = setup(
        tmp_path,
        text_spec=(
            "# Task NNN: X\nStatus: draft   Depends on: none   Model: sonnet   Profile: quick\n\n"
            "Goal only, no criteria.\n"
        ),
    )
    before = (paths["tasks"] / "QUEUE.md").read_text(encoding="utf-8")
    with pytest.raises(ApproveError, match="spec lint: line 1: no ## Acceptance criteria section"):
        approve(paths)
    assert (paths["tasks"] / "QUEUE.md").read_text(encoding="utf-8") == before
    assert not (paths["inbox"] / "002.run").exists()
    assert not (paths["tasks"] / "002-old-title.md").exists()


def test_branch_and_pictures_go_into_the_new_spec(tmp_path: Path) -> None:
    paths = setup(tmp_path)
    tracker = json.loads(paths["tracker"].read_text(encoding="utf-8"))
    tracker["items"][0].update({"branch": "trial", "images": "a10-1.png"})
    paths["tracker"].write_text(json.dumps(tracker), encoding="utf-8")
    approve(paths)
    spec = (paths["tasks"] / "002-old-title.md").read_text(encoding="utf-8")
    assert "Trial: yes" in spec
    assert "Screenshots: Docs/Tasks/attachments/a10-1.png" in spec
