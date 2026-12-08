"""The queue order file and the move of one task in it (DECISIONS 059).

Port of Read-QueueOrder, Write-QueueOrder and Set-QueueOrderAfterMove (core/dispatch_lib.ps1, core/board_lib.ps1).
The file is a JSON list of task numbers, the order the queued tasks run in. Tasks not in it run after it, lowest
number first (queue_run_order). The caller holds the numbering lock while it writes.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from pathlib import Path

from spec_forge.jobs import queue_run_order


def read_order(order: Path) -> list[str]:
    """The saved order, or [] when the file is missing, not JSON, or not a list of strings."""
    if not order.exists():
        return []
    try:
        data = json.loads(order.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return []
    if not isinstance(data, list) or not all(isinstance(item, str) for item in data):
        return []
    return list(data)


def write_order(order: Path, numbers: Iterable[str]) -> None:
    order.parent.mkdir(parents=True, exist_ok=True)
    order.write_text(json.dumps(list(numbers)) + "\n", encoding="utf-8")


def move_in_order(
    order: Path,
    rows: Iterable[tuple[str, str]],
    job: str,
    to: str,
    before: str | None = None,
    running: str | None = None,
) -> list[str]:
    """Write the order after a task moved. rows are (number, status) of the QUEUE.md rows. The task itself and the
    running one are left out of the todo list. With to 'todo' the job goes before the given task, or to the end;
    any other target (held) takes it out. Returns the new order."""
    todo = [number for number, status in rows if status == "todo" and number not in (job, running)]
    current = queue_run_order(todo, read_order(order))
    if to == "todo":
        if before is not None and before in current:
            current.insert(current.index(before), job)
        else:
            current.append(job)
    write_order(order, current)
    return current
