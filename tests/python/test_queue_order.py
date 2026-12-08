"""The queue order file and the move of a task in it (DECISIONS 059).

Port of Read-QueueOrder, Write-QueueOrder and Set-QueueOrderAfterMove (core/dispatch_lib.ps1, core/board_lib.ps1)."""

import json
from pathlib import Path

from spec_forge.queue_order import move_in_order, read_order, write_order


def test_a_missing_or_broken_file_reads_as_no_order(tmp_path: Path) -> None:
    assert read_order(tmp_path / "queue-order.json") == []
    broken = tmp_path / "queue-order.json"
    broken.write_text("not json", encoding="utf-8")
    assert read_order(broken) == []
    broken.write_text('{"a": 1}', encoding="utf-8")
    assert read_order(broken) == []


def test_write_then_read_round_trips(tmp_path: Path) -> None:
    path = tmp_path / "queue-order.json"
    write_order(path, ["003", "002"])
    assert path.read_text(encoding="utf-8") == '["003", "002"]\n'
    assert read_order(path) == ["003", "002"]


def test_a_new_task_goes_to_the_end_of_the_order(tmp_path: Path) -> None:
    path = tmp_path / "queue-order.json"
    rows = [("001", "done"), ("002", "todo"), ("003", "todo")]
    assert move_in_order(path, rows, job="003", to="todo") == ["002", "003"]
    assert read_order(path) == ["002", "003"]


def test_the_order_file_is_kept_and_new_tasks_follow_it(tmp_path: Path) -> None:
    path = tmp_path / "queue-order.json"
    write_order(path, ["003", "002"])
    rows = [("002", "todo"), ("003", "todo"), ("004", "todo")]
    assert move_in_order(path, rows, job="004", to="todo") == ["003", "002", "004"]


def test_before_puts_the_task_in_front_of_another(tmp_path: Path) -> None:
    path = tmp_path / "queue-order.json"
    write_order(path, ["003", "002"])
    rows = [("002", "todo"), ("003", "todo"), ("004", "todo")]
    assert move_in_order(path, rows, job="004", to="todo", before="002") == ["003", "004", "002"]


def test_held_or_running_tasks_are_left_out(tmp_path: Path) -> None:
    path = tmp_path / "queue-order.json"
    write_order(path, ["003", "002"])
    rows = [("002", "todo"), ("003", "hold")]
    assert move_in_order(path, rows, job="003", to="hold") == ["002"]
    assert move_in_order(path, [("002", "todo"), ("004", "todo")], job="005", to="todo", running="002") == [
        "004",
        "005",
    ]


def test_the_written_file_is_a_json_list(tmp_path: Path) -> None:
    path = tmp_path / "queue-order.json"
    move_in_order(path, [("010", "todo")], job="011", to="todo")
    assert json.loads(path.read_text(encoding="utf-8")) == ["010", "011"]
