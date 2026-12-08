"""One state lock for every writer: wait up to a timeout, then refuse; a stale lock is taken over (DECISIONS 051).

Port of Invoke-NumberLocked (core/dispatch_lib.ps1): wait for the lock file, stale after 30 s, give up after 15 s."""

from pathlib import Path

import pytest

from spec_forge.locks import StateLockTimeout, state_lock


def test_the_lock_is_held_inside_the_block_and_released_after(tmp_path: Path) -> None:
    lock = tmp_path / ".numbering.lock"
    with state_lock(lock, "test", timeout=0, stale_after=30, sleep=lambda s: None, clock=lambda: 1000.0):
        assert lock.exists()
    assert not lock.exists()


def test_a_busy_lock_is_waited_for_until_it_is_released(tmp_path: Path) -> None:
    lock = tmp_path / ".numbering.lock"
    lock.write_text('{"project": "other", "pid": 1, "started": 1000.0}', encoding="utf-8")
    waits: list[float] = []

    def release_after_first_wait(seconds: float) -> None:
        waits.append(seconds)
        lock.unlink()

    with state_lock(lock, "test", timeout=15, stale_after=30, sleep=release_after_first_wait, clock=lambda: 1001.0):
        assert lock.exists()
    assert waits == [0.2]


def test_a_lock_still_busy_after_the_timeout_is_refused(tmp_path: Path) -> None:
    lock = tmp_path / ".numbering.lock"
    lock.write_text('{"project": "other", "pid": 1, "started": 1000.0}', encoding="utf-8")
    now = [1000.0]

    def tick(seconds: float) -> None:
        now[0] += seconds

    with pytest.raises(StateLockTimeout):
        with state_lock(lock, "test", timeout=1, stale_after=3600, sleep=tick, clock=lambda: now[0]):
            pass
    assert lock.exists()


def test_a_stale_lock_is_taken_over_at_once(tmp_path: Path) -> None:
    lock = tmp_path / ".numbering.lock"
    lock.write_text('{"project": "dead", "pid": 1, "started": 1000.0}', encoding="utf-8")
    with state_lock(lock, "test", timeout=0, stale_after=30, sleep=lambda s: None, clock=lambda: 2000.0):
        assert lock.exists()
    assert not lock.exists()


def test_the_numbering_lock_is_the_shared_file_in_the_task_folder(tmp_path: Path) -> None:
    from spec_forge.numbering import numbering_lock

    tasks = tmp_path / "Tasks"
    tasks.mkdir()
    with numbering_lock(tasks, sleep=lambda s: None, clock=lambda: 1000.0):
        assert (tasks / ".numbering.lock").exists()
    assert not (tasks / ".numbering.lock").exists()
