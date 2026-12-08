"""Send to analysis and approve, without the tracker file (DECISIONS 044).

Port of Send-ToAnalysis and Request-Approve (core/dispatch_lib.ps1). The tracker read and write and the
approval refusal from the draft stay with the caller; this module picks the items, their order and the job file.
"""

from pathlib import Path

import pytest

from spec_forge.send import SendError, TrackerItem, plan_send_to_analysis, request_approve


def item(id_: str, status: str = "todo", flow: str = "idea", priority: str = "P2", order: int = 0) -> TrackerItem:
    return TrackerItem(id=id_, status=status, flow=flow, priority=priority, order=order)


def test_items_go_in_priority_then_order_then_id() -> None:
    items = [
        item("b10", priority="P1", order=1),
        item("a20", priority="P0", order=5),
        item("a11", priority="P1", order=1),
    ]
    assert plan_send_to_analysis(items, ["b10", "a20", "a11"]) == ["a20", "a11", "b10"]


def test_an_open_item_with_an_idle_flow_can_be_sent() -> None:
    assert plan_send_to_analysis([item("a10", flow="ready")], ["a10"]) == ["a10"]


def test_a_done_or_running_item_is_refused_with_its_flow() -> None:
    with pytest.raises(SendError, match="a10 is done"):
        plan_send_to_analysis([item("a10", flow="done")], ["a10"])


def test_an_item_that_is_not_open_is_refused() -> None:
    with pytest.raises(SendError, match="a10 is not open"):
        plan_send_to_analysis([item("a10", status="done")], ["a10"])


def test_the_request_is_checked_before_anything_is_planned() -> None:
    with pytest.raises(SendError, match="bad id"):
        plan_send_to_analysis([item("a10")], ["A10"])
    with pytest.raises(SendError, match="no ids"):
        plan_send_to_analysis([item("a10")], [])
    with pytest.raises(SendError, match="too many ids"):
        plan_send_to_analysis([item("a10")], ["a10"] * 51)
    with pytest.raises(SendError, match="not found"):
        plan_send_to_analysis([item("a10")], ["a11"])


def test_approve_writes_the_approve_job_file(tmp_path: Path) -> None:
    inbox = tmp_path / "inbox"
    assert request_approve(inbox, "a10", flow="ready", refusal="", run=True) == ""
    assert (inbox / "approve-a10.run").exists()


def test_queue_only_writes_the_queue_job_file(tmp_path: Path) -> None:
    inbox = tmp_path / "inbox"
    assert request_approve(inbox, "a10", flow="review", refusal="", run=False) == ""
    assert (inbox / "queue-a10.run").exists()


def test_approve_needs_a_ready_or_review_item(tmp_path: Path) -> None:
    with pytest.raises(SendError, match="a10 is not ready"):
        request_approve(tmp_path / "inbox", "a10", flow="idea", refusal="", run=True)


def test_a_refusal_from_the_draft_writes_nothing(tmp_path: Path) -> None:
    inbox = tmp_path / "inbox"
    assert request_approve(inbox, "a10", flow="ready", refusal="a10 has no draft", run=True) == "a10 has no draft"
    assert not inbox.exists()


def test_a_new_approve_removes_the_cancel_marker(tmp_path: Path) -> None:
    inbox = tmp_path / "inbox"
    inbox.mkdir()
    marker = inbox / "cancel-a10.marker"
    marker.write_text("", encoding="utf-8")
    request_approve(inbox, "a10", flow="ready", refusal="", run=True)
    assert not marker.exists()


def test_a_bad_id_is_refused_for_approve(tmp_path: Path) -> None:
    with pytest.raises(SendError, match="bad id"):
        request_approve(tmp_path / "inbox", "10", flow="ready", refusal="", run=True)
