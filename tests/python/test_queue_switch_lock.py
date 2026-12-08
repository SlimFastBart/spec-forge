"""The switch takes the state lock (lock file rules of DECISIONS 017) and releases it in every case (DECISIONS 038)."""

import json
import os
import time
from pathlib import Path

import pytest

from spec_forge.queue_switch import QueueSwitchError, switch_job

QUEUE = (
    "| Num | File | Status | Verdict | Note |\n"
    "|-----|------|--------|---------|------|\n"
    "| 012 | 012-a.md | todo |  |  |\n"
)


def make_project(tmp_path: Path) -> dict[str, Path]:
    tasks = tmp_path / "Tasks"
    tasks.mkdir()
    (tasks / "QUEUE.md").write_text(QUEUE, encoding="utf-8")
    inbox = tasks / "inbox"
    inbox.mkdir()
    (inbox / "012.run").write_text("", encoding="utf-8")
    order = tmp_path / "order.json"
    order.write_text("[]", encoding="utf-8")
    return {"tasks": tasks, "inbox": inbox, "order": order, "lock": tmp_path / "state.lock"}


def call(p: dict[str, Path], job: str, to: str, lock_timeout: float = 15.0) -> None:
    switch_job(
        queue=p["tasks"] / "QUEUE.md",
        tasks=p["tasks"],
        inbox=p["inbox"],
        order=p["order"],
        job=job,
        to=to,
        running=None,
        lock=p["lock"],
        lock_timeout=lock_timeout,
    )


def test_a_fresh_lock_held_by_someone_else_stops_the_switch(tmp_path: Path) -> None:
    p = make_project(tmp_path)
    p["lock"].write_text(json.dumps({"project": "other", "pid": 1, "started": time.time()}), encoding="utf-8")
    with pytest.raises(QueueSwitchError, match="busy"):
        call(p, "012", "hold", lock_timeout=0)
    assert "| 012 | 012-a.md | todo |" in (p["tasks"] / "QUEUE.md").read_text(encoding="utf-8")
    assert (p["inbox"] / "012.run").exists()


def test_the_lock_is_released_after_a_switch(tmp_path: Path) -> None:
    p = make_project(tmp_path)
    call(p, "012", "hold")
    assert not p["lock"].exists()


def test_the_lock_is_released_when_the_switch_is_refused(tmp_path: Path) -> None:
    p = make_project(tmp_path)
    with pytest.raises(QueueSwitchError, match="not found"):
        call(p, "099", "hold")
    assert not p["lock"].exists()


def test_a_stale_lock_is_taken_over(tmp_path: Path) -> None:
    p = make_project(tmp_path)
    old = time.time() - 3600
    p["lock"].write_text(json.dumps({"project": "dead", "pid": 1, "started": old}), encoding="utf-8")
    os.utime(p["lock"], (old, old))
    call(p, "012", "hold")
    assert (p["inbox"] / "held" / "012.run").exists()
