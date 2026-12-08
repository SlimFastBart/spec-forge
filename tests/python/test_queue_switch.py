"""Switching one job between todo and hold: QUEUE.md row, spec Status line, queue order, run file (DECISIONS 037).

Port of Set-QueueRowStatus and Set-QueueOrderAfterMove (core/queue_switch.ps1, core/board_lib.ps1).
"""

from pathlib import Path

import pytest

from spec_forge.queue_switch import QueueSwitchError, SwitchResult, switch_job

QUEUE = """| Num | File | Status | Verdict | Note |
|-----|------|--------|---------|------|
| 012 | 012-first.md | todo |  |  |
| 013 | 013-second.md | todo |  |  |
| 014 | 014-third.md | done | GREEN | Docs/Reports/014.md |
"""

SPEC = "Status: todo   Depends on: none\n# 012\nbody mentions Status: todo too\n"


@pytest.fixture
def project(tmp_path: Path) -> dict[str, Path]:
    tasks = tmp_path / "Tasks"
    tasks.mkdir()
    (tasks / "QUEUE.md").write_text(QUEUE, encoding="utf-8")
    (tasks / "012-first.md").write_text(SPEC, encoding="utf-8")
    (tasks / "013-second.md").write_text("Status: todo\n", encoding="utf-8")
    inbox = tasks / "inbox"
    inbox.mkdir()
    (inbox / "012.run").write_text("", encoding="utf-8")
    (inbox / "013.run").write_text("", encoding="utf-8")
    order = tmp_path / "queue-order.json"
    order.write_text('["012","013"]\n', encoding="utf-8")
    return {"tasks": tasks, "inbox": inbox, "order": order}


def sw(
    p: dict[str, Path],
    job: str,
    to: str,
    running: str | None = None,
    before: str | None = None,
) -> SwitchResult:
    return switch_job(
        queue=p["tasks"] / "QUEUE.md",
        tasks=p["tasks"],
        inbox=p["inbox"],
        order=p["order"],
        job=job,
        to=to,
        running=running,
        lock=p["tasks"].parent / "state.lock",
        before=before,
    )


def test_hold_changes_the_row_the_spec_the_order_and_the_run_file(project: dict[str, Path]) -> None:
    result = sw(project, "012", "hold", running=None)
    queue = (project["tasks"] / "QUEUE.md").read_text(encoding="utf-8")
    assert "| 012 | 012-first.md | hold | | |" in queue
    assert "| 013 | 013-second.md | todo |  |  |" in queue
    spec_lines = (project["tasks"] / "012-first.md").read_text(encoding="utf-8").splitlines()
    assert spec_lines[0] == "Status: hold   Depends on: none"
    assert spec_lines[2] == "body mentions Status: todo too"
    assert result.order == ["013"]
    assert result.moved == "inbox/012.run -> inbox/held/"
    assert (project["inbox"] / "held" / "012.run").exists()


def test_release_puts_the_job_back_at_the_end_of_the_order(project: dict[str, Path]) -> None:
    sw(project, "012", "hold", running=None)
    result = sw(project, "012", "todo", running=None)
    assert result.order == ["013", "012"]
    assert "| 012 | 012-first.md | todo |" in (project["tasks"] / "QUEUE.md").read_text(encoding="utf-8")


def test_release_before_another_job_inserts_it_there(project: dict[str, Path]) -> None:
    sw(project, "012", "hold", running=None)
    result = sw(project, "012", "todo", before="013")
    assert result.order == ["012", "013"]


def test_the_row_keeps_its_line_ending(project: dict[str, Path]) -> None:
    queue = project["tasks"] / "QUEUE.md"
    queue.write_bytes(QUEUE.replace("\n", "\r\n").encode("utf-8"))
    sw(project, "012", "hold", running=None)
    assert b"| 012 | 012-first.md | hold | | |\r\n" in queue.read_bytes()


def test_a_finished_job_cannot_be_switched(project: dict[str, Path]) -> None:
    with pytest.raises(QueueSwitchError, match="done"):
        sw(project, "014", "hold", running=None)


def test_the_running_job_cannot_be_switched(project: dict[str, Path]) -> None:
    with pytest.raises(QueueSwitchError, match="running"):
        sw(project, "012", "hold", running="012")


def test_an_unknown_job_is_not_found(project: dict[str, Path]) -> None:
    with pytest.raises(QueueSwitchError, match="not found"):
        sw(project, "099", "hold", running=None)


def test_switching_to_the_status_it_already_has_changes_nothing(project: dict[str, Path]) -> None:
    before = (project["tasks"] / "QUEUE.md").read_text(encoding="utf-8")
    result = sw(project, "012", "todo", running=None)
    assert (project["tasks"] / "QUEUE.md").read_text(encoding="utf-8") == before
    assert result.moved == ""
